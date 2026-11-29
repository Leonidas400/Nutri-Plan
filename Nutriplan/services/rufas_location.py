"""Resolve the RuFaS source checkout used by NutriPlan.

Precedence: ``--rufas-path`` > ``RUFAS_PATH`` > ``nutriplan.config.json`` in the
NutriPlan root. The resolved checkout must contain both the ``RUFAS`` package and
the NASEM feed library used by the optimizer.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from functools import lru_cache
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = APP_ROOT / 'nutriplan.config.json'
FEED_RELATIVE = Path('input/data/feed/NASEM_Comp_with_TDN.csv')
_override = None


class RufasLocationError(RuntimeError):
    """Raised when the RuFaS checkout is missing or not configured."""


def _config_value():
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict):
        value = data.get('rufas_path')
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _candidate(cli_value):
    for source, value in (
        ('--rufas-path', cli_value),
        ('RUFAS_PATH', os.environ.get('RUFAS_PATH')),
        ('nutriplan.config.json', _config_value()),
    ):
        if value and str(value).strip():
            return source, Path(str(value).strip()).expanduser()
    return None, None


def validate_rufas_path(path):
    root = Path(path).expanduser().resolve()
    if not (root / 'RUFAS').is_dir():
        raise RufasLocationError(
            f'RuFaS package not found at {root / "RUFAS"}. Point to a RuFaS source checkout.'
        )
    if not (root / FEED_RELATIVE).is_file():
        raise RufasLocationError(
            f'NASEM feed library not found at {root / FEED_RELATIVE}.'
        )
    return root


def configure(cli_value=None):
    """Resolve, validate and cache the RuFaS checkout location."""
    global _override
    _, candidate = _candidate(cli_value)
    if candidate is None:
        raise RufasLocationError(
            'RuFaS location not configured. Use --rufas-path, set RUFAS_PATH, '
            f'or create {CONFIG_FILE} with {{"rufas_path": "..."}}.'
        )
    _override = validate_rufas_path(candidate)
    os.environ['RUFAS_PATH'] = str(_override)
    # The configured checkout is authoritative: put it ahead of any installed copy.
    root = str(_override)
    while root in sys.path:
        sys.path.remove(root)
    sys.path.insert(0, root)
    rufas_root.cache_clear()
    return _override


def configure_from_argv(argv=None):
    """Read ``--rufas-path`` from the process arguments, ignoring other flags."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--rufas-path', dest='rufas_path')
    args, _ = parser.parse_known_args(argv)
    return configure(args.rufas_path)


@lru_cache(maxsize=1)
def rufas_root():
    """Return the validated RuFaS checkout root."""
    if _override is not None:
        return _override
    return configure()


def feed_csv():
    """Return the NASEM feed library path inside the RuFaS checkout."""
    return rufas_root() / FEED_RELATIVE
