"""Minimum-cost ration formulated as a linear program with PuLP and CBC.

The nonlinear RuFaS NASEM energy and protein supplies are frozen at a reference
ration and re-linearized after each LP solve (successive linear programming).
The final diet is always re-evaluated with the exact RuFaS functions.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pulp

from RUFAS.biophysical.animal.animal_module_constants import AnimalModuleConstants
from RUFAS.biophysical.animal.nutrients.nutrition_supply_calculator import (
    FeedInRation, NutritionSupplyCalculator,
)
from RUFAS.biophysical.animal.ration.ration_manager import RationManager
from RUFAS.biophysical.animal.ration.ration_optimizer import RationConfig, RationOptimizer
from RUFAS.data_structures.feed_storage_to_animal_connection import NutrientStandard

from services.emissions import (
    CandidateEmissionEstimationError, calculate_candidate_ration_emissions,
)
from services.linearization import SupplyEvaluator, feed_linear_coefficients, linearize
from services.milk_potential import (
    FLOOR_TOLERANCE_KG_DAY, evaluate as evaluate_milk_potential, resolve_reference,
)
from services.native_ration import (
    OPTIMIZATION_READY, _allocate_candidate_seed, _enrich_constraints, _explicit_emissions,
    _payload_with_ndf, animal_model, automatic_candidates, build_feed, feed_library,
    prepare_animal_payload,
)
from services.nutrition import calculate
from services.objective import milk_maximization_error
from services.prices import resolve_price

MAX_ITERATIONS = 10
X_TOLERANCE_KG_DM = 1e-3
COST_TOLERANCE = 1e-4
CONSTRAINT_TOLERANCE = 1e-4
MAX_MARGIN_RETRIES = 3
MARGIN_STEP = 0.005

# Label, unit basis, sense and percentage flag for LP dual interpretation.
CONSTRAINT_SENSITIVITY = {
    'DMI_constraint_lower': ('Consumo mínimo de MS', 'kg DM', 'lower', False),
    'DMI_constraint_upper': ('Consumo máximo de MS', 'kg DM', 'upper', False),
    'NASEM_net_energy_constraint': ('Energia líquida', 'Mcal', 'lower', False),
    'protein_constraint_lower': ('Proteína metabolizável mínima', 'g', 'lower', False),
    'protein_constraint_upper': ('Proteína metabolizável máxima', 'g', 'upper', False),
    'calcium_constraint': ('Cálcio', 'g', 'lower', False),
    'phosphorus_constraint': ('Fósforo', 'g', 'lower', False),
    'NDF_constraint_lower': ('FDN mínimo', '% DM', 'lower', True),
    'NDF_constraint_upper': ('FDN máximo', '% DM', 'upper', True),
    'forage_NDF_constraint': ('FDN de forragem mínimo', '% DM', 'lower', True),
    'fat_constraint': ('Gordura máxima', '% DM', 'upper', True),
    'milk_energy_floor': ('Piso de leite (energia)', 'kg milk', 'lower', False),
    'milk_protein_floor': ('Piso de leite (proteína)', 'kg milk', 'lower', False),
}


@dataclass
class LinearContext:
    payload: dict
    category: str
    group: object
    calculation_type: str
    is_lactating: bool
    animal: dict
    requirements: object
    feeds: list
    selected_prices: dict
    selection_mode: str
    reference_milk: float | None
    reference_source: str | None
    emissions: dict
    bounds: list[tuple[float, float]]
    prices: list[float]
    currency: str | None
    ndf: float
    seed: list[float]


def _failure(status, message, error_code=None, **extra):
    result = {'ok': False, 'status': status, 'message': message}
    if error_code is not None:
        result['error_code'] = error_code
    result.update(extra)
    return result


def _ndf_percent(feeds, quantities):
    dry_matter = float(sum(quantities))
    if not math.isfinite(dry_matter) or dry_matter <= 0:
        return 30.0
    ration = [
        FeedInRation(amount=float(amount), info=feed)
        for amount, feed in zip(quantities, feeds)
    ]
    ndf = NutritionSupplyCalculator._calculate_nutritive_content(ration, 'NDF')
    value = 100.0 * ndf / dry_matter
    return value if math.isfinite(value) else 30.0


def _clip(quantities, feeds):
    return [
        min(max(float(value), feed.lower_limit), feed.limit)
        for value, feed in zip(quantities, feeds)
    ]


def _initial_seed(payload, feeds, requirements):
    fallback = _allocate_candidate_seed(feeds, requirements.dry_matter)
    previous = payload.get('previous_ration')
    if not previous:
        return fallback
    amounts = {}
    for item in previous:
        try:
            amounts[int(item['rufas_id'])] = float(item['kg_dm_day'])
        except (KeyError, TypeError, ValueError):
            continue
    candidate = [amounts.get(feed.rufas_id, 0.0) for feed in feeds]
    if sum(candidate) > 0:
        return _clip(candidate, feeds)
    return fallback


def _prepare(payload):
    if not isinstance(payload, dict):
        return None, _failure('invalid_input', 'Ration input must be an object.')
    if payload.get('previous_ration') == []:
        payload = {**payload, 'previous_ration': None}
    category = payload.get('animal_category')
    try:
        _, group, calculation_type = animal_model(category)
    except ValueError as error:
        return None, _failure('unsupported_category', str(error))
    if category not in OPTIMIZATION_READY:
        return None, _failure(
            'unsupported_category',
            'This animal category is not enabled for native ration formulation.',
        )
    is_lactating = calculation_type == 'lactating'

    emission_keys = ('enteric_methane_g_day', 'urine_nitrogen_kg_day')
    missing_emissions = [
        key for key in emission_keys
        if payload.get(key) is None or str(payload[key]).strip() == ''
    ]
    if len(missing_emissions) == 1:
        return None, _failure(
            'incomplete_input',
            'Provide both methane and urinary nitrogen, or leave both blank for automatic estimation.',
            'emissions_pair_required',
            missing_inputs=missing_emissions,
        )
    explicit_emissions = _explicit_emissions(payload) if not missing_emissions else None

    parameters = dict(payload.get('parameters') or {})
    reference_milk = None
    reference_source = None
    if is_lactating:
        try:
            reference_milk, reference_source = resolve_reference(payload)
        except (TypeError, ValueError) as error:
            return None, _failure('invalid_input', str(error))
        parameters['milk_production'] = reference_milk
        payload = {**payload, 'parameters': parameters}

    selected = payload.get('feeds')
    if selected is None:
        selected = []
    if not isinstance(selected, list):
        return None, _failure('invalid_input', 'Feeds must be a list.')
    selection_mode = 'manual'
    if not selected:
        selection_mode = 'automatic'
        selected = automatic_candidates()
        if len(selected) < 2:
            return None, _failure(
                'incomplete_input',
                'No priced feeds are available for automatic selection.',
            )
    elif len(selected) < 2:
        return None, _failure('incomplete_input', 'Select at least two NASEM feeds.')
    if any(not isinstance(item, dict) for item in selected):
        return None, _failure('invalid_input', 'Each selected feed must be an object.')

    library = feed_library()
    try:
        selected_prices = {
            int(item['rufas_id']): resolve_price(item, library)
            for item in selected if item.get('available', True)
        }
        currencies = {
            record['currency'] for record in selected_prices.values() if record is not None
        }
        if len(currencies) > 1:
            return None, _failure('invalid_input', 'Candidate feed prices use incompatible currencies.')
        feeds = sorted(
            (build_feed(item, library) for item in selected if item.get('available', True)),
            key=lambda feed: feed.rufas_id,
        )
    except (KeyError, TypeError, ValueError) as error:
        return None, _failure('invalid_input', str(error))
    if len(feeds) < 2 or len({feed.rufas_id for feed in feeds}) != len(feeds):
        return None, _failure('invalid_input', 'Select at least two distinct available feeds.')

    has_previous_ration = payload.get('previous_ration') is not None
    try:
        if has_previous_ration:
            payload = prepare_animal_payload(payload)
            supplied = (payload.get('parameters') or {}).get('ndf_percentage')
            ndf = float(supplied) if supplied not in (None, '') else 30.0
        else:
            midpoint = [(feed.lower_limit + feed.limit) / 2.0 for feed in feeds]
            ndf = _ndf_percent(feeds, midpoint)
    except (KeyError, TypeError, ValueError) as error:
        return None, _failure('invalid_input', str(error))

    animal = calculate(_payload_with_ndf(payload, ndf), include_native=True)
    if animal.get('status') != 'success':
        return None, _failure(
            animal.get('status', 'incomplete_input'),
            animal.get('message', 'Complete the animal profile.'),
            animal.get('error_code'),
            missing_inputs=animal.get('missing_inputs', []),
        )
    requirements = animal.pop('_native_requirements')

    seed = _clip(_initial_seed(payload, feeds, requirements), feeds)
    if sum(seed) <= 0:
        return None, _failure(
            'incomplete_input',
            'Available feed bounds do not allow a positive seed ration.',
        )
    seed_feeds = [
        FeedInRation(amount=amount, info=feed) for amount, feed in zip(seed, feeds)
    ]
    if explicit_emissions is not None:
        emissions = explicit_emissions
    else:
        try:
            emissions = calculate_candidate_ration_emissions(seed_feeds, animal, calculation_type)
        except CandidateEmissionEstimationError:
            return None, _failure(
                'calculation_error',
                'Automatic emission estimation failed for the reference ration.',
                'emissions_unavailable',
            )

    context = LinearContext(
        payload=payload,
        category=category,
        group=group,
        calculation_type=calculation_type,
        is_lactating=is_lactating,
        animal=animal,
        requirements=requirements,
        feeds=feeds,
        selected_prices=selected_prices,
        selection_mode=selection_mode,
        reference_milk=reference_milk,
        reference_source=reference_source,
        emissions=emissions,
        bounds=[(feed.lower_limit, feed.limit) for feed in feeds],
        prices=[feed.purchase_cost for feed in feeds],
        currency=next(iter(currencies)) if currencies else None,
        ndf=ndf,
        seed=seed,
    )
    return context, None


def _requirements_at(context, ndf):
    payload = _payload_with_ndf(context.payload, ndf)
    if context.is_lactating:
        parameters = dict(payload.get('parameters') or {})
        parameters['milk_production'] = context.reference_milk
        payload = {**payload, 'parameters': parameters}
    animal = calculate(payload, include_native=True)
    if animal.get('status') != 'success':
        return None, _failure(
            animal.get('status', 'incomplete_input'),
            animal.get('message', 'Could not calculate requirements for the LP ration.'),
            animal.get('error_code'),
            missing_inputs=animal.get('missing_inputs', []),
        )
    requirements = animal.pop('_native_requirements')
    return (animal, requirements), None


def _build_lp(context, requirements, linear_model, margin):
    count = len(context.feeds)
    problem = pulp.LpProblem('nutriplan_lp', pulp.LpMinimize)
    variables = [
        pulp.LpVariable(
            f'x_{feed.rufas_id}', lowBound=lower, upBound=upper,
        )
        for feed, (lower, upper) in zip(context.feeds, context.bounds)
    ]
    problem += pulp.lpSum(context.prices[index] * variables[index] for index in range(count))
    names = []

    def add(name, expression, sense, rhs):
        nonlocal problem
        if not math.isfinite(rhs):
            raise ValueError(f'Non-finite right-hand side for {name}.')
        if sense == 'lower':
            problem += (expression >= rhs, name)
        else:
            problem += (expression <= rhs, name)
        names.append(name)

    fraction = RationManager.effective_dmi_constraint_fraction(context.group)
    dry_matter = requirements.dry_matter
    add('DMI_constraint_lower', pulp.lpSum(variables), 'lower', dry_matter * (1 - fraction))
    add('DMI_constraint_upper', pulp.lpSum(variables), 'upper', dry_matter * (1 + fraction))

    factor = 1.0 + margin
    nel_coefficients, nel_intercept = linear_model.nel
    if nel_coefficients is None:
        raise ValueError('NEL linearization is unavailable.')
    add(
        'NASEM_net_energy_constraint',
        pulp.lpSum(nel_coefficients[index] * variables[index] for index in range(count)),
        'lower',
        requirements.total_energy_requirement * factor - nel_intercept,
    )

    mp_coefficients, mp_intercept = linear_model.mp
    if mp_coefficients is None:
        raise ValueError('Metabolizable protein linearization is unavailable.')
    mp_requirement = requirements.metabolizable_protein
    mp_expression = pulp.lpSum(mp_coefficients[index] * variables[index] for index in range(count))
    add('protein_constraint_lower', mp_expression, 'lower', mp_requirement * factor - mp_intercept)
    add(
        'protein_constraint_upper', mp_expression, 'upper',
        mp_requirement * AnimalModuleConstants.PROTEIN_UPPER_LIMIT_FACTOR * factor - mp_intercept,
    )

    add(
        'calcium_constraint',
        pulp.lpSum(linear_model.calcium[index] * variables[index] for index in range(count)),
        'lower', requirements.calcium * factor,
    )
    phosphorus_requirement = max(
        requirements.phosphorus, requirements.process_based_phosphorus
    )
    add(
        'phosphorus_constraint',
        pulp.lpSum(linear_model.phosphorus[index] * variables[index] for index in range(count)),
        'lower', phosphorus_requirement * factor,
    )
    add(
        'NDF_constraint_lower',
        pulp.lpSum(
            (linear_model.ndf_fraction[index] - AnimalModuleConstants.MINIMUM_RATION_NDF / 100.0)
            * variables[index] for index in range(count)
        ),
        'lower', 0.0,
    )
    add(
        'NDF_constraint_upper',
        pulp.lpSum(
            (linear_model.ndf_fraction[index] - AnimalModuleConstants.MAXIMUM_RATION_NDF / 100.0)
            * variables[index] for index in range(count)
        ),
        'upper', 0.0,
    )
    add(
        'forage_NDF_constraint',
        pulp.lpSum(
            (linear_model.forage_ndf_fraction[index] - AnimalModuleConstants.MINIMUM_RATION_FORAGE_NDF / 100.0)
            * variables[index] for index in range(count)
        ),
        'lower', 0.0,
    )
    add(
        'fat_constraint',
        pulp.lpSum(
            (linear_model.fat_fraction[index] - AnimalModuleConstants.MAXIMUM_RATION_FAT / 100.0)
            * variables[index] for index in range(count)
        ),
        'upper', 0.0,
    )

    if context.is_lactating:
        milk_target = (context.reference_milk or 0.0) * factor
        energy_coefficients, energy_intercept = linear_model.milk_energy
        if energy_coefficients is not None:
            add(
                'milk_energy_floor',
                pulp.lpSum(energy_coefficients[index] * variables[index] for index in range(count)),
                'lower', milk_target - energy_intercept,
            )
        protein_coefficients, protein_intercept = linear_model.milk_protein
        if protein_coefficients is not None:
            add(
                'milk_protein_floor',
                pulp.lpSum(protein_coefficients[index] * variables[index] for index in range(count)),
                'lower', milk_target - protein_intercept,
            )
    return problem, variables, names


def _solve_lp(problem, variables, names, feeds):
    solver = pulp.PULP_CBC_CMD(msg=False, timeLimit=30, threads=1)
    try:
        problem.solve(solver)
    except pulp.PulpSolverError as error:
        return None, str(error), {}, {}
    status_text = pulp.LpStatus.get(problem.status, 'Undefined')
    if problem.status != pulp.LpStatusOptimal:
        return None, status_text, {}, {}
    quantities = [float(variable.value() or 0.0) for variable in variables]
    duals = {}
    for name in names:
        constraint = problem.constraints.get(name)
        if constraint is not None and constraint.pi is not None:
            duals[name] = float(constraint.pi)
    reduced = {
        int(feed.rufas_id): float(variable.dj) if variable.dj is not None else None
        for feed, variable in zip(feeds, variables)
    }
    return quantities, status_text, duals, reduced


def _final_emissions(context, animal, quantities):
    ration = [
        FeedInRation(amount=float(amount), info=feed)
        for amount, feed in zip(quantities, context.feeds)
    ]
    try:
        return calculate_candidate_ration_emissions(ration, animal, context.calculation_type)
    except CandidateEmissionEstimationError:
        return None


def _exact_constraints(context, requirements, animal, emissions, quantities):
    config = RationConfig(
        NutrientStandard.NASEM,
        requirements,
        context.feeds,
        requirements.dry_matter,
        requirements.metabolizable_protein,
        animal['body_weight_kg'],
        emissions.get('enteric_methane_g_day'),
        emissions.get('urine_nitrogen_kg_day'),
        context.group,
    )
    optimizer = RationOptimizer()
    optimizer.set_constraints(config)
    vector = np.asarray(quantities, dtype=float)
    constraints = []
    for item in optimizer._select_constraints(context.group):
        function = item['fun']
        try:
            slack = float(function(vector, config))
        except (ArithmeticError, TypeError, ValueError):
            slack = float('nan')
        satisfied = math.isfinite(slack) and slack >= -CONSTRAINT_TOLERANCE
        constraints.append({
            'name': function.__name__,
            'slack': slack,
            'tolerance': CONSTRAINT_TOLERANCE,
            'status': 'satisfied' if satisfied else 'violated',
            'satisfied': satisfied,
        })
    _enrich_constraints(constraints, requirements, config)
    return constraints


def _exact_milk(context, animal, requirements, emissions, quantities):
    if not context.is_lactating:
        return None
    ration = [
        FeedInRation(amount=float(amount), info=feed)
        for amount, feed in zip(quantities, context.feeds)
    ]
    return evaluate_milk_potential(
        ration, animal, requirements, emissions, context.reference_milk
    )


def _linear_reference(context, requirements):
    """Find a feasible reference using only the exactly linear constraints."""
    count = len(context.feeds)
    exact = feed_linear_coefficients(context.feeds)
    problem = pulp.LpProblem('nutriplan_linear_reference', pulp.LpMinimize)
    variables = [
        pulp.LpVariable(f'r_{feed.rufas_id}', lowBound=lower, upBound=upper)
        for feed, (lower, upper) in zip(context.feeds, context.bounds)
    ]
    problem += pulp.lpSum(context.prices[index] * variables[index] for index in range(count))
    fraction = RationManager.effective_dmi_constraint_fraction(context.group)
    dry_matter = requirements.dry_matter
    problem += pulp.lpSum(variables) >= dry_matter * (1 - fraction)
    problem += pulp.lpSum(variables) <= dry_matter * (1 + fraction)
    problem += pulp.lpSum(
        (exact['ndf_fraction'][index] - AnimalModuleConstants.MINIMUM_RATION_NDF / 100.0)
        * variables[index] for index in range(count)
    ) >= 0
    problem += pulp.lpSum(
        (exact['ndf_fraction'][index] - AnimalModuleConstants.MAXIMUM_RATION_NDF / 100.0)
        * variables[index] for index in range(count)
    ) <= 0
    problem += pulp.lpSum(
        (exact['forage_ndf_fraction'][index] - AnimalModuleConstants.MINIMUM_RATION_FORAGE_NDF / 100.0)
        * variables[index] for index in range(count)
    ) >= 0
    problem += pulp.lpSum(
        (exact['fat_fraction'][index] - AnimalModuleConstants.MAXIMUM_RATION_FAT / 100.0)
        * variables[index] for index in range(count)
    ) <= 0
    problem += pulp.lpSum(
        exact['calcium'][index] * variables[index] for index in range(count)
    ) >= requirements.calcium
    phosphorus_requirement = max(
        requirements.phosphorus, requirements.process_based_phosphorus
    )
    problem += pulp.lpSum(
        exact['phosphorus'][index] * variables[index] for index in range(count)
    ) >= phosphorus_requirement
    try:
        problem.solve(pulp.PULP_CBC_CMD(msg=False, timeLimit=30, threads=1))
    except pulp.PulpSolverError:
        return None
    if problem.status != pulp.LpStatusOptimal:
        return None
    return [float(variable.value() or 0.0) for variable in variables]


def _solve_slp(context):
    reference = _linear_reference(context, context.requirements) or list(context.seed)
    best = None
    last_failure = None
    previous_feasible_x = None
    previous_feasible_cost = None
    iterations = 0
    converged = False
    for iteration in range(MAX_ITERATIONS):
        iterations = iteration + 1
        ndf = _ndf_percent(context.feeds, reference)
        prepared, error = _requirements_at(context, ndf)
        if error is not None:
            return None, error
        animal, requirements = prepared
        evaluator = SupplyEvaluator(
            context.feeds, animal, requirements, context.emissions,
            context.reference_milk, context.calculation_type,
        )
        linear_model = linearize(evaluator, reference, context.bounds)
        if context.is_lactating and (
            linear_model.milk_energy[0] is None or linear_model.milk_protein[0] is None
        ):
            return None, _failure(
                'calculation_error',
                'The native milk potential could not be linearized for this ration.',
                'milk_potential_unavailable',
            )
        current = None
        last_quantities = None
        last_cost = None
        for attempt in range(MAX_MARGIN_RETRIES + 1):
            margin = MARGIN_STEP * attempt
            try:
                problem, variables, names = _build_lp(
                    context, requirements, linear_model, margin
                )
            except (ArithmeticError, TypeError, ValueError) as error:
                return None, _failure('calculation_error', str(error))
            quantities, status_text, duals, reduced = _solve_lp(
                problem, variables, names, context.feeds
            )
            if quantities is None:
                last_failure = _failure(
                    'solver_failure', f'LP solver returned {status_text}.',
                    solver_status=status_text,
                )
                break
            last_quantities = quantities
            last_cost = math.fsum(
                amount * feed.purchase_cost
                for amount, feed in zip(quantities, context.feeds)
            )
            final_ndf = _ndf_percent(context.feeds, quantities)
            prepared_final, error = _requirements_at(context, final_ndf)
            if error is not None:
                return None, error
            final_animal, final_requirements = prepared_final
            if context.emissions.get('provenance') == 'user_supplied':
                emissions = context.emissions
            else:
                emissions = _final_emissions(context, final_animal, quantities)
                if emissions is None:
                    return None, _failure(
                        'calculation_error',
                        'Automatic emission estimation failed for the LP ration.',
                        'emissions_unavailable',
                    )
            constraints = _exact_constraints(
                context, final_requirements, final_animal, emissions, quantities
            )
            milk_potential = _exact_milk(
                context, final_animal, final_requirements, emissions, quantities
            )
            milk_ok = True
            if context.is_lactating:
                if milk_potential is None or milk_potential.get('status') == 'unavailable':
                    return None, _failure(
                        'calculation_error',
                        'The native milk potential could not be calculated for the LP ration.',
                        'milk_potential_unavailable',
                        milk_potential=milk_potential,
                    )
                milk_ok = (
                    milk_potential['allowed_kg_day']
                    >= context.reference_milk - FLOOR_TOLERANCE_KG_DAY
                )
            satisfied = all(item['satisfied'] for item in constraints)
            if satisfied and milk_ok:
                current = {
                    'x': quantities,
                    'animal': final_animal,
                    'requirements': final_requirements,
                    'emissions': emissions,
                    'constraints': constraints,
                    'milk_potential': milk_potential,
                    'duals': duals,
                    'reduced': reduced,
                    'status_text': status_text,
                    'status_code': int(problem.status),
                    'cost': last_cost,
                    'margin': margin,
                    'ndf': final_ndf,
                }
                break
            last_failure = _failure(
                'constraint_violation',
                'The LP ration failed the exact RuFaS post-check.',
                'constraint_violation',
                constraints=constraints,
                milk_potential=milk_potential,
            )
        if current is None:
            if last_quantities is not None:
                reference = last_quantities
                continue
            if best is not None:
                break
            return None, last_failure or _failure(
                'solver_failure', 'The LP could not find a feasible ration.'
            )
        if best is None or current['cost'] < best['cost'] - 1e-9:
            best = current
        max_delta = max(
            abs(new - old) for new, old in zip(current['x'], previous_feasible_x)
        ) if previous_feasible_x else float('inf')
        cost_delta = (
            abs(current['cost'] - previous_feasible_cost)
            if previous_feasible_cost is not None else float('inf')
        )
        reference = current['x']
        previous_feasible_x = current['x']
        previous_feasible_cost = current['cost']
        if max_delta <= X_TOLERANCE_KG_DM or cost_delta <= COST_TOLERANCE:
            converged = True
            best = current
            break
    if best is None:
        return None, last_failure or _failure(
            'solver_failure', 'The LP could not find a feasible ration.'
        )
    best['iterations'] = iterations
    best['converged'] = converged
    return best, None


def _format_sensitivity(context, solution, constraints, quantities, total_dry_matter):
    currency = context.currency or 'currency'
    exact = {item['name']: item for item in constraints}
    milk = solution.get('milk_potential') or {}
    shadow_prices = []
    for name, dual in (solution.get('duals') or {}).items():
        meta = CONSTRAINT_SENSITIVITY.get(name)
        if meta is None or dual is None or not math.isfinite(float(dual)):
            continue
        label, basis, sense, percentage = meta
        if name.startswith('milk_'):
            slack = milk.get('margin_kg_day')
        else:
            slack = exact.get(name, {}).get('slack')
        binding = (
            slack is not None and math.isfinite(float(slack))
            and abs(float(slack)) <= CONSTRAINT_TOLERANCE
        )
        dual_value = float(dual)
        marginal = dual_value if sense == 'lower' else -dual_value
        entry = {
            'constraint': name,
            'label': label,
            'dual': dual_value,
            'unit': f'{currency}/constraint unit' if percentage else f'{currency}/{basis}',
            'sense': sense,
            'binding': bool(binding),
            'slack': float(slack) if slack is not None and math.isfinite(float(slack)) else None,
            'marginal_cost_if_tightened': marginal,
        }
        if percentage:
            normalized = dual_value * 0.01 * total_dry_matter
            if sense == 'upper':
                normalized = -normalized
            entry['normalized_per_percent'] = normalized
            entry['normalized_unit'] = f'{currency}/percentage point'
        shadow_prices.append(entry)
    shadow_prices.sort(key=lambda item: abs(item['dual']), reverse=True)
    feed_by_id = {feed.rufas_id: feed for feed in context.feeds}
    amount_by_id = {
        feed.rufas_id: amount for feed, amount in zip(context.feeds, quantities)
    }
    reduced_costs = []
    for feed_id, value in (solution.get('reduced') or {}).items():
        feed = feed_by_id.get(int(feed_id))
        if feed is None:
            continue
        amount = float(amount_by_id.get(int(feed_id), 0.0))
        reduced_costs.append({
            'rufas_id': int(feed_id),
            'name': feed.Name,
            'reduced_cost': float(value) if value is not None and math.isfinite(float(value)) else None,
            'kg_dm': amount,
            'in_diet': amount > 1e-6,
        })
    reduced_costs.sort(key=lambda item: item['rufas_id'])
    return {
        'shadow_prices': shadow_prices,
        'reduced_costs': reduced_costs,
        'binding_constraints': [
            item['constraint'] for item in shadow_prices if item['binding']
        ],
        'notes': (
            'Duals are from the final LP linearization (SLP) and are valid locally. '
            'Percentage-constraint duals use the constraint expression; '
            'normalized_per_percent converts them to one percentage point using final DMI.'
        ),
    }


def _build_result(context, solution):
    quantities = solution['x']
    ordered = context.feeds
    animal = solution['animal']
    requirements = solution['requirements']
    emissions = solution['emissions']
    milk_potential = solution['milk_potential']
    constraints = solution['constraints']
    total_dry_matter = math.fsum(quantities)
    cost = math.fsum(
        amount * feed.purchase_cost for amount, feed in zip(quantities, ordered)
    )
    ingredients = []
    for amount, feed in zip(quantities, ordered):
        if context.selection_mode == 'automatic' and amount <= 1e-6:
            continue
        ingredients.append({
            'id': feed.rufas_id,
            'name': feed.Name,
            'kg_dm': amount,
            'kg_as_fed': amount / (feed.DM / 100),
            'price_as_fed': feed.purchase_cost * feed.DM / 100,
            'cost_day': amount * feed.purchase_cost,
            'percent_dm': 100.0 * amount / total_dry_matter if total_dry_matter > 0 else None,
            'percent_cost': 100.0 * amount * feed.purchase_cost / cost if cost > 0 else None,
            'price_record': context.selected_prices.get(feed.rufas_id),
        })
    fixed_inclusions = [
        {'id': feed.rufas_id, 'name': feed.Name, 'kg_dm': feed.lower_limit}
        for feed in ordered if abs(feed.limit - feed.lower_limit) <= 1e-9
    ]
    ration = [
        FeedInRation(amount=float(amount), info=feed)
        for amount, feed in zip(quantities, ordered)
    ]
    nutrient_supply = {
        'dry_matter': {
            'value': total_dry_matter,
            'unit': 'kg/day',
            'source': 'PuLP LP solution',
        }
    }
    for label, field_name in (
        ('ndf', 'NDF'), ('crude_protein', 'CP'), ('starch', 'starch'),
        ('fat', 'EE'), ('calcium', 'calcium'), ('phosphorus', 'phosphorus'),
    ):
        value = NutritionSupplyCalculator._calculate_nutritive_content(ration, field_name)
        if math.isfinite(value):
            nutrient_supply[label] = {
                'value': value,
                'unit': 'kg/day',
                'source': 'RuFaS NASEM feed composition',
            }
    final_ndf = solution.get('ndf')
    if final_ndf is None or not math.isfinite(final_ndf):
        final_ndf = _ndf_percent(ordered, quantities)
    return {
        'ok': True,
        'status': 'success',
        'engine': 'NutriPlan LP (PuLP/CBC)',
        'nutritional_standard': 'NASEM_2021',
        'selection_mode': context.selection_mode,
        'animal_category': context.category,
        'stage_type': context.calculation_type,
        'lactating': context.is_lactating,
        'cost_day': cost,
        'cost_month': cost * 30,
        'currency': context.currency,
        'dmi': total_dry_matter,
        'ingredients': ingredients,
        'fixed_inclusions': fixed_inclusions,
        'requirements': animal['requirements'],
        'constraints': constraints,
        'requirement_units': {
            name: item['unit'] for name, item in animal['constraints'].items()
        },
        'nutrient_supply': nutrient_supply,
        'baseline_comparison': {
            'status': 'not_available',
            'source': context.payload.get('previous_ration_source'),
            'missing_price_ids': [],
            'price_records': [],
        },
        'profile': {
            'animal_category': animal['animal_category'],
            'source': animal['profile_source'],
            'assumption_type': animal['assumption_type'],
        },
        'solver_status': solution['status_code'],
        'emissions': emissions,
        'milk_potential': milk_potential,
        'milk_reference_source': context.reference_source,
        'milk_floor_enforced': context.is_lactating,
        'price_unit': 'currency/kg as-fed input; currency/kg dry matter optimizer',
        'ration_context': {
            'ndf_percentage': final_ndf,
            'dry_matter_intake_kg_day': total_dry_matter,
            'source': 'PuLP LP solution evaluated with RuFaS composition',
        },
        'linear_solver': {
            'library': 'PuLP',
            'solver': 'CBC',
            'status': solution['status_text'],
            'iterations': solution['iterations'],
            'converged': solution['converged'],
            'margin_fraction': solution['margin'],
            'objective': cost,
        },
        'sensitivity': _format_sensitivity(
            context, solution, constraints, quantities, total_dry_matter
        ),
        'lp_duals': {
            'shadow_prices': solution['duals'],
            'reduced_costs': solution['reduced'],
        },
    }


def optimize_linear(payload):
    """Formulate the minimum-cost ration with a PuLP/CBC linear program."""
    removed = milk_maximization_error(payload)
    if removed is not None:
        return removed
    context, error = _prepare(payload)
    if error is not None:
        return error
    if not pulp.PULP_CBC_CMD().available():
        return _failure(
            'calculation_error',
            'The CBC solver is not available in the PuLP installation.',
            'linear_solver_unavailable',
        )
    solution, error = _solve_slp(context)
    if error is not None:
        return error
    return _build_result(context, solution)
