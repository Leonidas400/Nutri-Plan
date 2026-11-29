"""Tests for the LP/native sensitivity analysis service."""
import math
import unittest

from services.linear_ration import optimize_linear
from services.native_ration import automatic_candidates
from services.sensitivity import run_sensitivity
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import guelph_payload


def linear_configuration():
    payload = guelph_payload()
    payload['feeds'] = automatic_candidates()
    return payload


class SensitivityTests(unittest.TestCase):
    def test_duals_are_formatted_in_linear_result(self):
        result = optimize_linear(linear_configuration())
        self.assertTrue(result.get('ok'), result.get('message'))
        sensitivity = result['sensitivity']
        self.assertTrue(sensitivity['shadow_prices'])
        self.assertTrue(sensitivity['reduced_costs'])
        energy = next(
            item for item in sensitivity['shadow_prices']
            if item['constraint'] == 'NASEM_net_energy_constraint'
        )
        self.assertEqual(energy['unit'], 'BRL/Mcal')
        self.assertTrue(math.isfinite(energy['dual']))
        self.assertTrue(math.isfinite(energy['marginal_cost_if_tightened']))
        feed_ids = {item['rufas_id'] for item in sensitivity['reduced_costs']}
        self.assertIn(52, feed_ids)
        self.assertIn('binding_constraints', sensitivity)

    def test_price_sensitivity_linear_baseline_matches_diet_cost(self):
        configuration = linear_configuration()
        base = optimize_linear(configuration)
        self.assertTrue(base.get('ok'), base.get('message'))
        response = run_sensitivity({
            'solver': 'linear',
            'mode': 'price_sensitivity',
            'configuration': configuration,
            'rufas_id': 52,
            'variations': [-10, 0, 10],
        })
        self.assertTrue(response['ok'])
        self.assertEqual(response['solver'], 'linear')
        self.assertEqual(len(response['experiments']), 3)
        baseline = next(
            item for item in response['experiments'] if item['label'].endswith('+0%')
        )
        self.assertEqual(baseline['status'], 'success')
        self.assertAlmostEqual(baseline['cost_day'], base['cost_day'], places=6)
        self.assertEqual(response['summary']['total'], 3)
        self.assertGreaterEqual(response['summary']['feasible'], 1)

    def test_availability_sensitivity_linear(self):
        response = run_sensitivity({
            'solver': 'linear',
            'mode': 'availability_sensitivity',
            'configuration': linear_configuration(),
            'rufas_id': 52,
            'variations': [{'type': 'baseline'}, {'type': 'exclude'}],
        })
        self.assertTrue(response['ok'])
        self.assertEqual(response['solver'], 'linear')
        self.assertEqual(len(response['experiments']), 2)
        self.assertEqual(response['experiments'][0]['status'], 'success')

    def test_native_solver_option(self):
        response = run_sensitivity({
            'solver': 'rufas_native',
            'mode': 'price_sensitivity',
            'configuration': linear_configuration(),
            'rufas_id': 52,
            'variations': [0],
        })
        self.assertTrue(response['ok'])
        self.assertEqual(response['solver'], 'rufas_native')
        self.assertEqual(response['experiments'][0]['engine'], 'RuFaS RationOptimizer')

    def test_deprecated_milk_fields_are_rejected(self):
        configuration = linear_configuration()
        configuration['milk_targets'] = [25.062, 27.062]
        response = run_sensitivity({
            'solver': 'linear',
            'mode': 'price_sensitivity',
            'configuration': configuration,
            'rufas_id': 52,
            'variations': [0],
        })
        self.assertTrue(response['ok'])
        self.assertEqual(response['experiments'][0]['error_code'], 'milk_maximization_removed')


if __name__ == '__main__':
    unittest.main()
