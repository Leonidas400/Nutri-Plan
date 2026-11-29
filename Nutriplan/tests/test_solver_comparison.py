"""Tests for the linear versus native solver comparison."""
import math
import unittest

from services.solver_comparison import compare_solvers
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import guelph_payload


def heifer_payload():
    return {
        'animal_category': 'heifer_II',
        'body_weight_kg': 450,
        'parameters': {
            'mature_body_weight': 700,
            'body_condition_score_5': 3.5,
            'average_daily_gain_heifer': 0.8,
            'housing': 'Barn',
            'distance': 0,
        },
        'feeds': [],
    }


class SolverComparisonTests(unittest.TestCase):
    def test_guelph_compares_linear_and_native(self):
        result = compare_solvers(guelph_payload())
        self.assertTrue(result.get('ok'), result.get('message'))
        self.assertEqual(result['status'], 'compared')
        self.assertTrue(result['linear']['ok'], result['linear'].get('message'))
        self.assertTrue(result['native']['ok'], result['native'].get('message'))
        self.assertIn('PuLP', result['linear']['engine'])
        self.assertIn('RuFaS', result['native']['engine'])
        self.assertAlmostEqual(
            result['inputs']['milk_reference_kg_day'],
            result['linear']['milk_potential']['reference_kg_day'],
            places=6,
        )
        self.assertTrue(math.isfinite(result['differences']['cost_day']))
        self.assertTrue(math.isfinite(result['differences']['cost_percent']))
        self.assertEqual(len(result['differences']['constraints']), 11)
        self.assertTrue(result['differences']['ingredients'])
        for key in ('target_results', 'frontier', 'highest_feasible_result'):
            self.assertNotIn(key, result['linear'])
            self.assertNotIn(key, result['native'])

    def test_heifer_comparison_has_no_milk_potential(self):
        result = compare_solvers(heifer_payload())
        self.assertTrue(result.get('ok'), result.get('message'))
        self.assertEqual(result['status'], 'compared')
        self.assertIsNone(result['linear']['milk_potential'])
        self.assertIsNone(result['native']['milk_potential'])

    def test_deprecated_milk_fields_are_rejected(self):
        payload = guelph_payload()
        payload['milk_targets'] = [25.062, 27.062]
        result = compare_solvers(payload)
        self.assertFalse(result.get('ok'))
        self.assertEqual(result.get('error_code'), 'milk_maximization_removed')

    def test_invalid_input_returns_error(self):
        result = compare_solvers({'feeds': []})
        self.assertFalse(result.get('ok'))
        self.assertEqual(result.get('error_code'), 'invalid_input')


if __name__ == '__main__':
    unittest.main()
