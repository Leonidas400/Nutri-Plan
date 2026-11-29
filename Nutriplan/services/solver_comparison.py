"""Compare the LP/PuLP-CBC ration with the native RuFaS SLSQP ration.

Both solvers receive the same payload, use the current milk production as a hard
floor and minimize cost. The comparison is diagnostic; it does not change the
primary result or claim a global optimum.
"""
from __future__ import annotations

import math
import time

from services.linear_ration import optimize_linear
from services.native_ration import optimize_native
from services.objective import milk_maximization_error

NDF_CONTEXT_TOLERANCE = 0.01
COST_WARNING_PERCENT = 5.0


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _difference(left, right):
    if left is None or right is None:
        return None
    return float(left) - float(right)


def _percent_difference(left, right):
    if left is None or right is None or right == 0:
        return None
    return 100.0 * (float(left) - float(right)) / float(right)


def _ingredient_map(result):
    items = {}
    for item in result.get('ingredients') or []:
        try:
            identifier = int(item.get('id'))
        except (TypeError, ValueError):
            continue
        items[identifier] = {
            'rufas_id': identifier,
            'name': item.get('name'),
            'kg_dm': _finite(item.get('kg_dm')),
            'percent_dm': _finite(item.get('percent_dm')),
            'cost_day': _finite(item.get('cost_day')),
        }
    return items


def _constraint_map(result):
    items = {}
    for item in result.get('constraints') or []:
        name = item.get('name')
        if name is None:
            continue
        items[name] = {
            'name': name,
            'slack': _finite(item.get('slack')),
            'minimum': _finite(item.get('minimum')),
            'maximum': _finite(item.get('maximum')),
            'supply': _finite(item.get('supply')),
            'satisfied': bool(item.get('satisfied')),
            'unit': item.get('unit'),
        }
    return items


def _ingredient_comparison(linear, native):
    linear_items = _ingredient_map(linear)
    native_items = _ingredient_map(native)
    rows = []
    for identifier in sorted(set(linear_items) | set(native_items)):
        left = linear_items.get(identifier)
        right = native_items.get(identifier)
        source = left or right
        linear_dm = left['kg_dm'] if left else 0.0
        native_dm = right['kg_dm'] if right else 0.0
        rows.append({
            'rufas_id': identifier,
            'name': source.get('name'),
            'linear_kg_dm': linear_dm,
            'native_kg_dm': native_dm,
            'difference': _difference(linear_dm, native_dm),
            'linear_percent_dm': left['percent_dm'] if left else 0.0,
            'native_percent_dm': right['percent_dm'] if right else 0.0,
        })
    return rows


def _constraint_comparison(linear, native):
    linear_items = _constraint_map(linear)
    native_items = _constraint_map(native)
    rows = []
    for name in sorted(set(linear_items) | set(native_items)):
        left = linear_items.get(name)
        right = native_items.get(name)
        source = left or right
        linear_slack = left['slack'] if left else None
        native_slack = right['slack'] if right else None
        rows.append({
            'name': name,
            'unit': source.get('unit'),
            'linear_slack': linear_slack,
            'native_slack': native_slack,
            'difference': _difference(linear_slack, native_slack),
            'linear_supply': left['supply'] if left else None,
            'native_supply': right['supply'] if right else None,
            'linear_satisfied': left['satisfied'] if left else None,
            'native_satisfied': right['satisfied'] if right else None,
            'linear_binding': (
                linear_slack is not None and abs(linear_slack) <= 1e-4
            ),
            'native_binding': (
                native_slack is not None and abs(native_slack) <= 1e-4
            ),
        })
    return rows


def _summary(result):
    return {
        'ok': bool(result.get('ok')),
        'status': result.get('status'),
        'error_code': result.get('error_code'),
        'message': result.get('message'),
        'engine': result.get('engine'),
        'selection_mode': result.get('selection_mode'),
        'currency': result.get('currency'),
        'cost_day': _finite(result.get('cost_day')),
        'cost_month': _finite(result.get('cost_month')),
        'dmi': _finite(result.get('dmi')),
        'milk_potential': result.get('milk_potential'),
        'requirements': result.get('requirements'),
        'nutrient_supply': result.get('nutrient_supply'),
        'emissions': result.get('emissions'),
        'ration_context': result.get('ration_context'),
        'linear_solver': result.get('linear_solver'),
        'solver_status': result.get('solver_status'),
        'ingredients': result.get('ingredients'),
        'constraints': result.get('constraints'),
    }


def _milk_value(result, key):
    potential = result.get('milk_potential') or {}
    return _finite(potential.get(key))


def _ndf_value(result):
    context = result.get('ration_context') or {}
    return _finite(context.get('ndf_percentage'))


def compare_solvers(payload):
    """Run both solvers on the same payload and return a diagnostic comparison."""
    if not isinstance(payload, dict) or 'animal_category' not in payload:
        return {
            'ok': False,
            'status': 'invalid_input',
            'error_code': 'invalid_input',
            'message': 'Solver comparison input must be an object with animal_category.',
        }
    removed = milk_maximization_error(payload)
    if removed is not None:
        return removed

    started = time.perf_counter()
    linear = optimize_linear(payload)
    linear_seconds = time.perf_counter() - started
    started = time.perf_counter()
    native = optimize_native(payload)
    native_seconds = time.perf_counter() - started

    linear_summary = _summary(linear)
    native_summary = _summary(native)
    both = linear_summary['ok'] and native_summary['ok']
    one = linear_summary['ok'] or native_summary['ok']
    status = 'compared' if both else ('partial' if one else 'failed')

    linear_ndf = _ndf_value(linear)
    native_ndf = _ndf_value(native)
    warnings = []
    if not linear_summary['ok']:
        warnings.append('The linear solver did not produce a feasible ration.')
    if not native_summary['ok']:
        warnings.append('The native RuFaS solver did not produce a feasible ration.')
    if both:
        margin = _finite((linear.get('linear_solver') or {}).get('margin_fraction'))
        if margin is not None and margin > 0:
            warnings.append(
                f'The LP used a {100 * margin:.1f}% safety margin to enforce the milk floor.'
            )
        if linear_ndf is not None and native_ndf is not None \
                and abs(linear_ndf - native_ndf) > NDF_CONTEXT_TOLERANCE:
            warnings.append(
                'The two diets have different NDF contexts; the requirement basis differs.'
            )
        cost_difference = _difference(linear_summary['cost_day'], native_summary['cost_day'])
        cost_percent = _percent_difference(
            linear_summary['cost_day'], native_summary['cost_day']
        )
        if cost_percent is not None and abs(cost_percent) > COST_WARNING_PERCENT:
            warnings.append(
                f'The cost difference between solvers is {cost_percent:.1f}% of the native cost.'
            )
    else:
        cost_difference = None
        cost_percent = None

    ingredients = _ingredient_comparison(linear, native)
    constraints = _constraint_comparison(linear, native)
    return {
        'ok': bool(one),
        'status': status,
        'inputs': {
            'animal_category': payload.get('animal_category'),
            'milk_reference_kg_day': (
                _milk_value(linear, 'reference_kg_day')
                or _milk_value(native, 'reference_kg_day')
                or _finite(payload.get('milk_reference_kg_day'))
            ),
            'milk_reference_source': (
                linear.get('milk_reference_source') or native.get('milk_reference_source')
            ),
            'currency': linear_summary['currency'] or native_summary['currency'],
            'selection_mode': (
                linear_summary['selection_mode'] or native_summary['selection_mode']
            ),
        },
        'linear': linear_summary,
        'native': native_summary,
        'differences': {
            'cost_day': cost_difference,
            'cost_percent': cost_percent,
            'dmi': _difference(linear_summary['dmi'], native_summary['dmi']),
            'milk_allowed': _difference(
                _milk_value(linear, 'allowed_kg_day'),
                _milk_value(native, 'allowed_kg_day'),
            ),
            'milk_margin': _difference(
                _milk_value(linear, 'margin_kg_day'),
                _milk_value(native, 'margin_kg_day'),
            ),
            'ndf_context': _difference(linear_ndf, native_ndf),
            'ingredients': ingredients,
            'constraints': constraints,
        },
        'runtime': {
            'linear_seconds': linear_seconds,
            'native_seconds': native_seconds,
        },
        'warnings': warnings,
    }
