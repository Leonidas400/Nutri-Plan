"""Interface local NutriPlan e integração com um checkout do RuFaS."""
from __future__ import annotations

import json
import os
import sys
import traceback
import subprocess
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from services.rufas_location import (
    RufasLocationError, configure_from_argv, feed_csv, rufas_root,
)

try:
    configure_from_argv()
except RufasLocationError as exc:
    raise SystemExit(str(exc))

from services.messages import validation_error
from services.nutrition import categories, calculate
from services.objective import milk_maximization_error

HOST = '127.0.0.1'
PORT = int(os.environ.get('PORT', '8765'))
MAX_BODY = 2_000_000


class Handler(BaseHTTPRequestHandler):
    def _send(self, data, status=200):
        raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        request_path = self.path.partition('?')[0]
        if request_path in ('/', '/index.html'):
            data = (ROOT / 'index.html').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif request_path == '/styles.css':
            data = (ROOT / 'styles.css').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/css; charset=utf-8')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif request_path == '/api/nasem-feeds':
            from services.native_ration import available_feeds
            self._send({'feeds': available_feeds()})
        elif request_path == '/api/animal-categories':
            self._send({'categories': categories()})
        elif request_path == '/api/health':
            feed_path = feed_csv()
            rufas_path = rufas_root()
            try:
                revision = subprocess.run(['git', '-C', str(rufas_path), 'rev-parse', 'HEAD'],
                                          capture_output=True, text=True, check=False)
                commit = revision.stdout.strip() if revision.returncode == 0 else None
            except OSError:
                commit = None
            self._send({'ok': True, 'objective': 'minimum_cost',
                        'solver': 'SLSQP', 'linear_solver': 'PuLP/CBC',
                        'numerical_library': 'SciPy',
                        'native': (rufas_path / 'RUFAS' / 'biophysical' / 'animal' / 'ration' / 'ration_optimizer.py').is_file(),
                        'rufas_path': str(rufas_path),
                        'rufas_commit': commit,
                        'feed_library_sha256': hashlib.sha256(feed_path.read_bytes()).hexdigest() if feed_path.is_file() else None})
        else:
            self._send({'error_code': 'unknown_route'}, 404)

    def do_POST(self):
        if self.path not in ('/api/rufas-native', '/api/linear-ration', '/api/nutritional-requirements',
                             '/api/sensitivity-analysis', '/api/economic-comparison',
                             '/api/solver-comparison'):
            return self._send({'error_code': 'unknown_route'}, 404)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size <= 0 or size > MAX_BODY:
                return self._send({'error_code': 'invalid_request_size'}, 413)
            payload = json.loads(self.rfile.read(size))
            if self.path in ('/api/rufas-native', '/api/linear-ration', '/api/solver-comparison'):
                removed = milk_maximization_error(payload)
                if removed is not None:
                    return self._send(removed, 422)
            if self.path == '/api/nutritional-requirements':
                if isinstance(payload, dict) and payload.get('previous_ration'):
                    from services.native_ration import prepare_animal_payload
                    payload = prepare_animal_payload(payload)
                data = calculate(payload)
            elif self.path == '/api/sensitivity-analysis':
                from services.sensitivity import run_sensitivity
                data = run_sensitivity(payload)
            elif self.path == '/api/economic-comparison':
                from services.economic_comparison import compare_diets_economically
                from services.native_ration import feed_library
                if not isinstance(payload, dict):
                    raise ValueError('Economic comparison input must be an object.')
                data = compare_diets_economically(
                    baseline_ration=payload.get('baseline_ration'),
                    optimized_ration=payload.get('optimized_ration'),
                    price_records=payload.get('price_records'),
                    feed_catalog=feed_library(),
                    batch_size=payload.get('batch_size'),
                    milk_data=payload.get('milk_data'),
                )
            elif self.path == '/api/linear-ration':
                if not isinstance(payload, dict) or 'animal_category' not in payload:
                    return self._send({'error_code': 'invalid_input'}, 422)
                from services.linear_ration import optimize_linear
                data = optimize_linear(payload)
            elif self.path == '/api/solver-comparison':
                if not isinstance(payload, dict) or 'animal_category' not in payload:
                    return self._send({'error_code': 'invalid_input'}, 422)
                from services.solver_comparison import compare_solvers
                data = compare_solvers(payload)
            else:
                if not isinstance(payload, dict) or 'animal_category' not in payload:
                    return self._send({'error_code': 'invalid_input'}, 422)
                from services.native_ration import optimize_native
                data = optimize_native(payload)
            if data.get('ok') is False:
                data.setdefault('error_code', data.get('status', 'solver_failure'))
            self._send(data)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            self._send(validation_error(exc), 422)
        except Exception:
            traceback.print_exc()
            self._send({'error_code': 'calculation_error'}, 500)


if __name__ == '__main__':
    print(f'RuFaS Dietas - abrir http://{HOST}:{PORT}')
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
