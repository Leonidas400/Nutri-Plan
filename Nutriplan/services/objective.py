"""Guards that keep the ration objective single: minimize cost only."""
from __future__ import annotations

DEPRECATED_MILK_FIELDS = (
    'evaluate_milk_targets',
    'milk_targets',
    'explore_alternatives',
    'beyond_optimum_attempts',
    'alternative_samples',
    'alternative_samples_per_target',
    'allow_below_reference',
)


def milk_maximization_error(payload):
    """Return an error when a payload asks for the removed milk scan."""
    if not isinstance(payload, dict):
        return None
    found = [field for field in DEPRECATED_MILK_FIELDS if field in payload]
    if not found:
        return None
    return {
        'ok': False,
        'status': 'invalid_input',
        'error_code': 'milk_maximization_removed',
        'message': (
            'Milk-target scan and milk maximization were removed. '
            'The only objective is minimum cost; current milk production is a hard floor.'
        ),
        'deprecated_fields': found,
    }
