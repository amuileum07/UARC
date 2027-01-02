"""Seeded dispersion analysis inside one supervised UARC run."""

from collections.abc import Callable, Iterator, Sequence
from functools import partial
from math import ceil, exp, hypot, log1p, sqrt
from time import perf_counter

import numpy as np

from app.schemas import (
    CompiledStageConfig,
    Distribution,
    MonteCarloConfig,
    MonteCarloDraw,
    MonteCarloReport,
    MonteCarloTrial,
    SimulationConfig,
    StageDispersion,
)
from app.schemas.recovery import LandingRegion
from app.simulation.engine import (
    build_simulation,
    run_simulation,
    sample_flight,
    summarize_flight,
)
from app.simulation.ignition import unopened_parachutes

# Starting helper processes takes a few seconds.
PARALLEL_SECONDS = 15


def _factor(std_pct: float, normal: float) -> float:
    """Lognormal multiplier with arithmetic mean 1 and the requested spread."""
    variance = log1p((std_pct / 100) ** 2)
    return exp(sqrt(variance) * normal - variance / 2)


def sample_inputs(
    settings: MonteCarloConfig, *, parachutes: int = 0, separations: int = 0
) -> Iterator[MonteCarloDraw]:
    rng = np.random.default_rng(settings.seed)
    # A separate stream keeps wind, mass and drag draws of existing seeds unchanged.
    extra = np.random.default_rng((settings.seed, 1))
    layers = np.random.default_rng((settings.seed, 2))
    canopies = np.random.default_rng((settings.seed, 3))
    # Stream 4 belongs to the igniter circuits, see ignition.py.
    joints = np.random.default_rng((settings.seed, 5))
    for trial in range(1, settings.samples + 1):
        east, north, mass, drag = rng.standard_normal(4)
        thrust, tilt, side, canopy, delay = extra.standard_normal(5)
        upper = None
        if settings.wind_transition_m:
            upper = tuple(layers.standard_normal(2) * settings.upper_wind_std_m_s)
        others = []
        if settings.independent_parachutes:
            for _ in range(1, parachutes):
                area, lag = canopies.standard_normal(2)
                others.append(
                    (
                        _factor(settings.parachute_drag_std_pct, area),
                        float(lag * settings.parachute_delay_std_s),
                    )
                )
        yield MonteCarloDraw(
            trial=trial,
            upper_wind_offset_m_s=upper,
            extra_parachutes=others,
            separation_factors=[
                _factor(settings.separation_std_pct, normal)
                for normal in joints.standard_normal(separations)
            ]
            if settings.separation_std_pct
            else [],
            recovery_seed=int(rng.integers(2**32)),
            wind_east_offset_m_s=float(east * settings.wind_east_std_m_s) + 0.0,
            wind_north_offset_m_s=float(north * settings.wind_north_std_m_s) + 0.0,
            mass_factor=_factor(settings.mass_std_pct, mass),
            drag_factor=_factor(settings.drag_std_pct, drag),
            thrust_factor=_factor(settings.thrust_std_pct, thrust),
            rail_tilt_offset_deg=float(tilt * settings.rail_angle_std_deg) + 0.0,
            rail_side_offset_deg=float(side * settings.rail_angle_std_deg) + 0.0,
            parachute_drag_factor=_factor(settings.parachute_drag_std_pct, canopy),
            parachute_delay_offset_s=float(delay * settings.parachute_delay_std_s)
            + 0.0,
        )


def _distribution(values: list[float]) -> Distribution | None:
    if not values:
        return None
    low, median, high = np.percentile(values, [5, 50, 95])
    return Distribution(
        count=len(values),
        mean=np.mean(values),
        std=np.std(values),
        p05=low,
        p50=median,
        p95=high,
    )


def landing_region(impacts: list[tuple[float, float]]) -> LandingRegion | None:
    """Joint containment, using nearest ranks on distances from the same centre."""
    if len(impacts) < 2:
        return None
    xy = np.asarray(impacts)
    center = np.median(xy, axis=0)
    distances = np.sort(np.linalg.norm(xy - center, axis=1))
    radii = [float(distances[ceil(len(xy) * p / 100) - 1]) for p in (50, 90, 95)]
    return LandingRegion(
        center_m=tuple(center),
        count=len(xy),
        radius50_m=radii[0],
        radius90_m=radii[1],
        radius95_m=radii[2],
    )


def _landing_statistics(impacts: list[tuple[float, float]]) -> dict:
    return {
        "impact_x_m": _distribution([x for x, _ in impacts]),
        "impact_y_m": _distribution([y for _, y in impacts]),
        "impact_distance_m": _distribution([hypot(x, y) for x, y in impacts]),
        "landing_region": landing_region(impacts),
    }


def summarize_trials(
    settings: MonteCarloConfig,
    trials: list[MonteCarloTrial],
    stages: Sequence[CompiledStageConfig] = (),
) -> MonteCarloReport:
    """Only actual event observations contribute to each distribution."""
    apogees = [t.apogee_agl_m for t in trials if t.apogee_agl_m is not None]
    impacts = [
        (t.impact_x_m, t.impact_y_m)
        for t in trials
        if t.impact_x_m is not None and t.impact_y_m is not None
    ]
    return MonteCarloReport(
        settings=settings,
        trials=trials,
        apogee_agl_m=_distribution(apogees),
        **_landing_statistics(impacts),
        stages=[
            StageDispersion(
                stage_id=stage.id,
                name=stage.name,
                order=index + 1,
                parachutes=[position + 1 for position in stage.parachute_indices],
                **_landing_statistics(
                    [
                        t.stage_impacts_m[index]
                        for t in trials
                        if t.stage_impacts_m[index] is not None
                    ]
                ),
            )
            for index, stage in enumerate(stages)
        ],
    )


def _run_trial(config: SimulationConfig, draw: MonteCarloDraw) -> MonteCarloTrial:
    # RocketPy 1.13 parachutes draw from NumPy's legacy process RNG. Seed
    # before construction, separately from the local input generator.
    np.random.seed(draw.recovery_seed)
    sampled_flight = sample_flight(config.flight, draw)
    if config.stages:
        from app.simulation.multistage import run_multistage_simulation

        trial_cfg = config.model_copy(update={"flight": sampled_flight})
        summary = run_multistage_simulation(trial_cfg, draw=draw).summary
    else:
        rocket, environment = build_simulation(config, draw=draw)
        summary = summarize_flight(
            run_simulation(rocket, environment, sampled_flight),
            loads=False,
        )
    return MonteCarloTrial(
        **draw.model_dump(),
        termination_reason=summary["termination_reason"],
        apogee_agl_m=summary["apogee_agl_m"],
        impact_x_m=summary["impact_x_m"],
        impact_y_m=summary["impact_y_m"],
        weather_extended_below_m=summary.get("weather_extended_below_m"),
        stage_impacts_m=[
            (stage["impact_x_m"], stage["impact_y_m"])
            if stage["impact_x_m"] is not None
            else None
            for stage in summary.get("stages") or ()
        ],
        failed_separations=[
            order
            for order, stage in enumerate(config.stages, 1)
            for joint in summary.get("separations") or ()
            if joint["lower_stage_id"] == stage.id and not joint["separated"]
        ],
    )


def _checked_trial(config: SimulationConfig, draw: MonteCarloDraw) -> MonteCarloTrial:
    try:
        return _run_trial(config, draw)
    except (ArithmeticError, RuntimeError, ValueError) as error:
        raise RuntimeError(f"Monte Carlo trial {draw.trial}: {error}") from error


def _solve_together(
    config: SimulationConfig,
    draws: list[MonteCarloDraw],
    helpers: int,
    progress: Callable[[int, int], None],
) -> list[MonteCarloTrial]:
    from app.simulation.trial_pool import solve_in_helpers

    total = draws[-1].trial
    progress(draws[0].trial, total)
    found = {}
    for index, trial in solve_in_helpers(
        partial(_checked_trial, config), draws, helpers
    ):
        found[index] = trial
        progress(min(draws[0].trial + len(found), total), total)
    return [found[index] for index in range(len(draws))]


def run_monte_carlo(
    config: SimulationConfig,
    *,
    progress: Callable[[int, int], None],
    helpers: Callable[[int], int] | None = None,
) -> MonteCarloReport:
    """Solve independent RocketPy flights using the frozen site and hardware.

    ``progress`` receives the flight being solved, or the next one to finish when
    ``helpers`` allows several processes. Every flight has its own seeds, so the
    report does not depend on the number of processes.
    """
    settings = config.flight.monte_carlo
    if settings is None:
        raise ValueError("Missing Monte Carlo settings.")
    # Sensors record the nominal flight only. Do not keep trial trajectories.
    flight = config.flight.model_copy(update={"sensors": None, "record": None})
    base = config.model_copy(update={"flight": flight})
    trials: list[MonteCarloTrial] = []
    unopened: list[list[int]] = [[] for _ in range(settings.samples)]
    if flight.ignition is not None:
        unopened = unopened_parachutes(
            flight.ignition,
            seed=settings.seed,
            samples=settings.samples,
            parachutes=len(config.rocket.parachutes),
        )
    draws = list(
        sample_inputs(
            settings,
            parachutes=len(config.rocket.parachutes),
            separations=max(0, len(config.stages) - 1),
        )
    )
    for draw, closed in zip(draws, unopened, strict=True):
        draw.unopened_parachutes = closed
    elapsed = 0.0
    state = np.random.get_state()
    try:
        for draw in draws:
            left = len(draws) - len(trials)
            # The first flight shows whether starting other processes pays off.
            if helpers and len(trials) == 1 and left * elapsed > PARALLEL_SECONDS:
                count = helpers(left)
                if count > 1:
                    trials += _solve_together(base, draws[1:], count, progress)
                    break
            progress(draw.trial, settings.samples)
            started = perf_counter()
            trials.append(_checked_trial(base, draw))
            elapsed = perf_counter() - started
    finally:
        np.random.set_state(state)
    return summarize_trials(settings, trials, config.stages)
