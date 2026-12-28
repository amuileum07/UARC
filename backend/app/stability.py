"""Static stability of a compiled design, from the flight's own RocketPy surfaces."""

from collections.abc import Callable
from pathlib import Path

import numpy as np

from app.schemas import (
    RocketConfig,
    SimulationConfig,
    StabilityPoint,
    StabilityReport,
)

REFERENCE_MACH = 0.3
MARGINAL_CALIBERS = 1.0
BURN_SAMPLES = 41


def _load_motor(config: SimulationConfig, resolve: Callable[[str], Path] | None):
    if config.motor is None:
        return None
    from app.simulation.engine import build_motor, build_tanks

    hardware = config.motor.model_copy()
    tanks = [tank.model_copy() for tank in config.tanks]
    curves = [(hardware, "thrust_source")]
    for tank in tanks:
        curves += [(tank, "liquid_mass"), (tank, "gas_mass")]
    for model, field in curves:
        source = getattr(model, field)
        if resolve is not None and isinstance(source, str):
            setattr(model, field, str(resolve(source)))
    return build_motor(hardware, tanks=build_tanks(tanks))


def _without_drag(rocket: RocketConfig) -> RocketConfig:
    """Drag neither moves the CP nor needs its files read for a margin."""
    return rocket.model_copy(
        update={
            "power_off_drag": 0.0,
            "power_on_drag": 0.0,
            "automatic_drag": None,
            "su2_drag": None,
            "component_drag": [],
            "angle_of_attack_drag": "off",
            "parachutes": [],
        }
    )


def _status(margin: float | None) -> str:
    if margin is None:
        return "undefined"
    if margin < 0:
        return "unstable"
    return "marginal" if margin < MARGINAL_CALIBERS else "stable"


def stability_report(
    config: SimulationConfig, *, resolve: Callable[[str], Path] | None = None
) -> StabilityReport:
    """Low-speed CP and static margin from ignition to burnout.

    The CP is the small-angle Barrowman value RocketPy flies with. Body lift at
    high incidence, Mach effects above the reference and flexing are excluded.
    ``resolve`` maps imported asset names to files, as a run snapshot does.
    """
    from app.simulation.engine import build_rocket, build_surface

    motor = _load_motor(config, resolve)
    rocket = build_rocket(
        motor,
        _without_drag(config.rocket),
        surfaces=[(build_surface(s), s.position) for s in config.surfaces],
    )
    lift = float(rocket.total_lift_coeff_der(REFERENCE_MACH))
    # Without a net positive slope there is no aerodynamic restoring point.
    cp = float(rocket.cp_position(REFERENCE_MACH)) if lift > 1e-9 else None
    diameter = 2 * config.rocket.radius
    if motor is None:
        centers = [config.rocket.center_of_mass_without_motor]
    else:
        times = np.linspace(0, motor.burn_out_time, BURN_SAMPLES)
        centers = [float(rocket.center_of_mass(time)) for time in times]
    points = [
        StabilityPoint(
            center_of_mass_m=center,
            margin_calibers=None if cp is None else (center - cp) / diameter,
        )
        for center in centers
    ]
    minimum = None if cp is None else min(p.margin_calibers for p in points)
    return StabilityReport(
        mach=REFERENCE_MACH,
        reference_diameter_m=diameter,
        includes_motor=motor is not None,
        center_of_pressure_m=cp,
        lift_slope_per_rad=lift,
        ignition=points[0],
        burnout=points[-1],
        minimum_margin_calibers=minimum,
        status=_status(minimum),
    )
