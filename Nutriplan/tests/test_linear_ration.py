"""Tests for the PuLP/CBC linear ration solver."""
import math
import unittest

from services.linear_ration import optimize_linear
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


class LinearRationTests(unittest.TestCase):
    def test_guelph_linear_ration_is_feasible(self):
        result = optimize_linear(guelph_payload())
        self.assertTrue(result.get('ok'), result.get('message'))
        self.assertEqual(result['status'], 'success')
        self.assertIn('PuLP', result['engine'])
        self.assertGreater(result['cost_day'], 0)
        self.assertGreater(result['dmi'], 0)
        self.assertEqual(len(result['constraints']), 11)
        self.assertTrue(all(item['satisfied'] for item in result['constraints']))
        potential = result['milk_potential']
        self.assertGreaterEqual(
            potential['allowed_kg_day'],
            potential['reference_kg_day'] - 1e-4,
        )
        self.assertAlmostEqual(
            result['cost_day'],
            math.fsum(item['cost_day'] for item in result['ingredients']),
            places=6,
        )

    def test_linear_result_uses_single_objective_only(self):
        result = optimize_linear(guelph_payload())
        self.assertTrue(result.get('ok'), result.get('message'))
        for key in ('target_results', 'frontier', 'highest_feasible_result',
                    'alternative_solutions', 'beyond_optimum_solutions'):
            self.assertNotIn(key, result)
        self.assertEqual(result['linear_solver']['solver'], 'CBC')
        self.assertLessEqual(result['linear_solver']['iterations'], 10)
        self.assertTrue(result['milk_floor_enforced'])

    def test_linear_heifer_stage_has_no_milk_potential(self):
        result = optimize_linear(heifer_payload())
        self.assertTrue(result.get('ok'), result.get('message'))
        self.assertEqual(result['stage_type'], 'growth')
        self.assertIsNone(result['milk_potential'])
        self.assertTrue(all(item['satisfied'] for item in result['constraints']))

    def test_linear_rejects_unpaired_emissions(self):
        payload = guelph_payload()
        payload['enteric_methane_g_day'] = 100
        result = optimize_linear(payload)
        self.assertFalse(result.get('ok'))
        self.assertEqual(result.get('error_code'), 'emissions_pair_required')

    def test_linear_rejects_milk_scan_fields(self):
        payload = guelph_payload()
        payload['milk_targets'] = [25.062, 27.062]
        result = optimize_linear(payload)
        self.assertFalse(result.get('ok'))
        self.assertEqual(result.get('error_code'), 'milk_maximization_removed')
        self.assertIn('milk_targets', result.get('deprecated_fields', []))


if __name__ == '__main__':
    unittest.main()
