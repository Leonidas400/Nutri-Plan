"""First-order linearization of the nonlinear RuFaS ration supply functions.

The RuFaS NASEM energy and protein supplies depend on the whole ration
(digestibility, starch intake, concentrate ratio and microbial protein). For a
linear program those functions are frozen at a reference ration and represented
as ``f(x) ~= sum(a_i * x_i) + b``. The reference is refreshed by the caller in
the successive-linear-programming loop.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from RUFAS.biophysical.animal.nutrients.nutrition_supply_calculator import (
    FeedInRation, NutritionSupplyCalculator,
)
from RUFAS.data_structures.feed_storage_to_animal_connection import FeedComponentType
from RUFAS.general_constants import GeneralConstants

from services.milk_potential import evaluate as evaluate_milk_potential

DEFAULT_STEP_KG_DM = 0.01
MIN_STEP_KG_DM = 1e-4
FINITE_KEYS = ('nel', 'mp', 'milk_energy', 'milk_protein')


@dataclass
class Linearization:
    """Coefficients ``a_i`` and intercept ``b`` for each linearized supply."""

    nel: tuple[list[float] | None, float | None]
    mp: tuple[list[float] | None, float | None]
    milk_energy: tuple[list[float] | None, float | None]
    milk_protein: tuple[list[float] | None, float | None]
    calcium: list[float]
    phosphorus: list[float]
    ndf_fraction: list[float]
    forage_ndf_fraction: list[float]
    fat_fraction: list[float]


class SupplyEvaluator:
    """Evaluate the exact RuFaS supply functions for a ration vector."""

    def __init__(self, feeds, animal, requirements, emissions, reference_milk, calculation_type):
        self.feeds = feeds
        self.animal = animal
        self.requirements = requirements
        self.emissions = emissions
        self.reference_milk = reference_milk
        self.calculation_type = calculation_type
        self.body_weight = float(animal['body_weight_kg'])
        self.methane = emissions.get('enteric_methane_g_day')
        self.urine_nitrogen = emissions.get('urine_nitrogen_kg_day')

    def rations(self, quantities):
        return [
            FeedInRation(amount=float(amount), info=feed)
            for amount, feed in zip(quantities, self.feeds)
        ]

    def supplies(self, quantities):
        feeds = self.rations(quantities)
        dry_matter = float(sum(quantities))
        total_starch = sum(
            float(amount) * feed.starch * GeneralConstants.PERCENTAGE_TO_FRACTION
            for amount, feed in zip(quantities, self.feeds)
        )
        metabolizable_energy = NutritionSupplyCalculator.calculate_NASEM_metabolizable_energy(
            feeds=feeds,
            dry_matter_intake=dry_matter,
            body_weight=self.body_weight,
            total_starch=total_starch,
            enteric_methane=self.methane,
            urinary_nitrogen=self.urine_nitrogen,
        )
        net_energy = NutritionSupplyCalculator.calculate_NASEM_net_energy(metabolizable_energy)
        discount = NutritionSupplyCalculator.calculate_nutrient_intake_discount(
            feeds=feeds, body_weight=self.body_weight
        )
        actual_tdn = {
            feed.info.rufas_id: feed.info.TDN * discount for feed in feeds
        }
        metabolizable_protein = NutritionSupplyCalculator.calculate_metabolizable_protein_supply(
            feeds=feeds,
            dry_matter_intake=dry_matter,
            actual_tdn_percentages=actual_tdn,
            body_weight=self.body_weight,
        )
        values = {
            'nel': net_energy,
            'mp': metabolizable_protein,
            'calcium': NutritionSupplyCalculator.calculate_calcium_supply(feeds),
            'phosphorus': NutritionSupplyCalculator.calculate_phosphorus_supply(feeds),
            'ndf': NutritionSupplyCalculator._calculate_nutritive_content(feeds, 'NDF'),
            'forage_ndf': NutritionSupplyCalculator.calculate_forage_neutral_detergent_fiber_content(feeds),
            'fat': NutritionSupplyCalculator._calculate_nutritive_content(feeds, 'EE'),
            'milk_energy': None,
            'milk_protein': None,
        }
        if self.reference_milk is not None:
            potential = evaluate_milk_potential(
                feeds, self.animal, self.requirements, self.emissions, self.reference_milk
            )
            values['milk_energy'] = potential.get('allowed_energy_kg_day')
            values['milk_protein'] = potential.get('allowed_protein_kg_day')
        return values


def _partial(evaluator, base, reference, bounds, index, key, step):
    """Central (or one-sided at a bound) finite difference for one feed."""
    lower, upper = bounds[index]
    if lower == upper:
        return 0.0
    current = reference[index]
    plus = min(upper, current + step)
    minus = max(lower, current - step)
    if plus - current > MIN_STEP_KG_DM and current - minus > MIN_STEP_KG_DM:
        forward = list(reference)
        backward = list(reference)
        forward[index] = plus
        backward[index] = minus
        return (
            evaluator.supplies(forward)[key] - evaluator.supplies(backward)[key]
        ) / (plus - minus)
    if plus - current > MIN_STEP_KG_DM:
        forward = list(reference)
        forward[index] = plus
        return (evaluator.supplies(forward)[key] - base[key]) / (plus - current)
    if current - minus > MIN_STEP_KG_DM:
        backward = list(reference)
        backward[index] = minus
        return (base[key] - evaluator.supplies(backward)[key]) / (current - minus)
    return 0.0


def _finite_linearization(evaluator, reference, bounds, key):
    base = evaluator.supplies(reference)
    value = base[key]
    if value is None or not math.isfinite(value):
        return None, None
    coefficients = [
        _partial(evaluator, base, reference, bounds, index, key, DEFAULT_STEP_KG_DM)
        for index in range(len(reference))
    ]
    if any(not math.isfinite(coefficient) for coefficient in coefficients):
        return None, None
    intercept = value - math.fsum(
        coefficient * amount for coefficient, amount in zip(coefficients, reference)
    )
    return coefficients, intercept


def calcium_coefficient(feed):
    if feed.feed_type is FeedComponentType.FORAGE:
        digestibility = 0.3
    elif feed.feed_type is FeedComponentType.CONC:
        digestibility = 0.6
    elif feed.feed_type is FeedComponentType.MINERAL:
        digestibility = 0.95
    else:
        digestibility = 0.0
    return (
        digestibility
        * feed.calcium
        * GeneralConstants.PERCENTAGE_TO_FRACTION
        * GeneralConstants.KG_TO_GRAMS
    )


def phosphorus_coefficient(feed):
    if feed.feed_type is FeedComponentType.FORAGE:
        digestibility = 0.64
    elif feed.feed_type is FeedComponentType.CONC:
        digestibility = 0.7
    elif feed.feed_type is FeedComponentType.MINERAL:
        digestibility = 0.8
    else:
        digestibility = 0.0
    return (
        digestibility
        * feed.phosphorus
        * GeneralConstants.PERCENTAGE_TO_FRACTION
        * GeneralConstants.KG_TO_GRAMS
    )


def feed_linear_coefficients(feeds):
    """Return the exactly linear feed coefficients used by the LP."""
    return {
        'calcium': [calcium_coefficient(feed) for feed in feeds],
        'phosphorus': [phosphorus_coefficient(feed) for feed in feeds],
        'ndf_fraction': [
            feed.NDF * GeneralConstants.PERCENTAGE_TO_FRACTION for feed in feeds
        ],
        'forage_ndf_fraction': [
            feed.NDF * GeneralConstants.PERCENTAGE_TO_FRACTION
            if feed.feed_type is FeedComponentType.FORAGE else 0.0
            for feed in feeds
        ],
        'fat_fraction': [
            feed.EE * GeneralConstants.PERCENTAGE_TO_FRACTION for feed in feeds
        ],
    }


def linearize(evaluator, reference, bounds):
    """Return coefficients and intercepts frozen at the reference ration."""
    nel = _finite_linearization(evaluator, reference, bounds, 'nel')
    mp = _finite_linearization(evaluator, reference, bounds, 'mp')
    milk_energy = _finite_linearization(evaluator, reference, bounds, 'milk_energy')
    milk_protein = _finite_linearization(evaluator, reference, bounds, 'milk_protein')
    exact = feed_linear_coefficients(evaluator.feeds)
    return Linearization(
        nel=nel,
        mp=mp,
        milk_energy=milk_energy,
        milk_protein=milk_protein,
        calcium=exact['calcium'],
        phosphorus=exact['phosphorus'],
        ndf_fraction=exact['ndf_fraction'],
        forage_ndf_fraction=exact['forage_ndf_fraction'],
        fat_fraction=exact['fat_fraction'],
    )
