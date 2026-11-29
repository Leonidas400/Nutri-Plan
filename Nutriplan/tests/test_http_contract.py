"""HTTP contract tests for the local NutriPlan server."""
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from server import Handler
from services.native_ration import automatic_candidates
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import guelph_payload


class HttpContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Handler.log_message = lambda *args, **kwargs: None
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_address[1]}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def post(self, path, payload):
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_requirements_endpoint_returns_native_requirements(self):
        status, data = self.post('/api/nutritional-requirements', guelph_payload())
        self.assertEqual(status, 200)
        self.assertEqual(data['status'], 'success')
        self.assertIn('net_energy', data['requirements'])

    def test_formulation_endpoint_returns_milk_potential(self):
        status, data = self.post('/api/rufas-native', guelph_payload())
        self.assertEqual(status, 200)
        self.assertTrue(data.get('ok'), data.get('message'))
        self.assertIn('milk_potential', data)
        self.assertIn('fixed_inclusions', data)
        self.assertNotIn('target_results', data)
        self.assertNotIn('frontier', data)
        self.assertNotIn('highest_feasible_result', data)
        self.assertGreaterEqual(
            data['milk_potential']['allowed_kg_day'],
            data['milk_potential']['reference_kg_day'] - 1e-4,
        )

    def test_linear_formulation_endpoint_returns_lp_result(self):
        status, data = self.post('/api/linear-ration', guelph_payload())
        self.assertEqual(status, 200)
        self.assertTrue(data.get('ok'), data.get('message'))
        self.assertIn('PuLP', data['engine'])
        self.assertIn('linear_solver', data)
        self.assertNotIn('highest_feasible_result', data)
        self.assertNotIn('target_results', data)
        self.assertNotIn('frontier', data)
        self.assertGreaterEqual(
            data['milk_potential']['allowed_kg_day'],
            data['milk_potential']['reference_kg_day'] - 1e-4,
        )

    def test_invalid_bounds_are_rejected(self):
        payload = guelph_payload()
        payload['feeds'] = [
            {'rufas_id': 51, 'price_as_fed': 0.35,
             'minimum_kg_dm': 5, 'maximum_kg_dm': 2, 'available': True},
            {'rufas_id': 31, 'price_as_fed': 1.57,
             'minimum_kg_dm': 0, 'maximum_kg_dm': 10, 'available': True},
        ]
        status, data = self.post('/api/rufas-native', payload)
        self.assertEqual(status, 422)
        self.assertIn(data.get('error_code'), {'ingredient', 'invalid_input', 'price'})

    def test_sensitivity_endpoint_uses_linear_solver(self):
        configuration = guelph_payload()
        configuration['feeds'] = automatic_candidates()
        status, data = self.post('/api/sensitivity-analysis', {
            'solver': 'linear',
            'mode': 'price_sensitivity',
            'configuration': configuration,
            'rufas_id': 52,
            'variations': [0],
        })
        self.assertEqual(status, 200)
        self.assertTrue(data.get('ok'), data.get('message'))
        self.assertEqual(data.get('solver'), 'linear')
        self.assertEqual(len(data.get('experiments', [])), 1)
        self.assertEqual(data['experiments'][0]['status'], 'success')

    def test_solver_comparison_endpoint(self):
        status, data = self.post('/api/solver-comparison', guelph_payload())
        self.assertEqual(status, 200)
        self.assertTrue(data.get('ok'), data.get('message'))
        self.assertEqual(data.get('status'), 'compared')
        self.assertIn('PuLP', data['linear']['engine'])
        self.assertIn('RuFaS', data['native']['engine'])
        self.assertEqual(len(data['differences']['constraints']), 11)

    def test_milk_scan_fields_are_rejected_on_both_routes(self):
        for path in ('/api/rufas-native', '/api/linear-ration'):
            payload = guelph_payload()
            payload['milk_targets'] = [25.062, 27.062]
            status, data = self.post(path, payload)
            self.assertEqual(status, 422)
            self.assertEqual(data.get('error_code'), 'milk_maximization_removed')
            self.assertIn('milk_targets', data.get('deprecated_fields', []))

    def test_heifer_stage_has_no_milk_potential(self):
        payload = {
            'animal_category': 'heifer_I',
            'body_weight_kg': 300,
            'parameters': {
                'mature_body_weight': 700,
                'body_condition_score_5': 3,
                'average_daily_gain_heifer': 0.8,
                'housing': 'Barn',
                'distance': 0,
                'ndf_percentage': 30,
            },
        }
        status, data = self.post('/api/rufas-native', payload)
        self.assertEqual(status, 200)
        self.assertTrue(data.get('ok'), data.get('message'))
        self.assertEqual(data['stage_type'], 'growth')
        self.assertIsNone(data.get('milk_potential'))
        self.assertNotIn('target_results', data)


if __name__ == '__main__':
    unittest.main()
