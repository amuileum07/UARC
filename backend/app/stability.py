"""Static stability of a compiled design, from the flight's own RocketPy surfaces."""

from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

from app.schemas import (
    MassBasedTankConfig,
    MotorConfig,
    RocketConfig,
    SimulationConfig,
    StabilityPoint,
    StabilityReport,
    StageStabilityReport,
    SurfaceConfig,
)

REFERENCE_MACH = 0.3
MARGINAL_CALIBERS = 1.0
BURN_SAMPLES = 41


def _load_stage_motor(
    motor_cfg: MotorConfig | None,
    tanks_cfg: Sequence[MassBasedTankConfig],
    resolve: Callable[[str], Path] | None,
):
    if motor_cfg is None:
        return None
    from app.simulation.engine import build_motor, build_tanks

    hardware = motor_cfg.model_copy()
    tanks = [tank.model_copy() for tank in tanks_cfg]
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


def _evaluate_stack_stability(
    rocket_cfg: RocketConfig,
    surfaces_cfg: Sequence[SurfaceConfig],
    active_motor,
    upper_motors: Sequence[tuple[object, float]],
) -> tuple[
    float, bool, float | None, float, StabilityPoint, StabilityPoint, float | None, str
]:
    from app.simulation.engine import (
        build_rocket,
        build_surface,
        combine_loaded_motors,
    )

    effective_body = combine_loaded_motors(_without_drag(rocket_cfg), upper_motors)
    rocket = build_rocket(
        active_motor,
        effective_body,
        surfaces=[(build_surface(s), s.position) for s in surfaces_cfg],
    )
    lift = float(rocket.total_lift_coeff_der(REFERENCE_MACH))
    cp = float(rocket.cp_position(REFERENCE_MACH)) if lift > 1e-9 else None
    diameter = 2 * effective_body.radius
    if active_motor is None:
        centers = [effective_body.center_of_mass_without_motor]
    else:
        times = np.linspace(0, active_motor.burn_out_time, BURN_SAMPLES)
        centers = [float(rocket.center_of_mass(time)) for time in times]
    points = [
        StabilityPoint(
            center_of_mass_m=center,
            margin_calibers=None
            if cp is None
            else (center - cp) * rocket._csys / diameter,
        )
        for center in centers
    ]
    minimum = None if cp is None else min(p.margin_calibers for p in points)
    return (
        diameter,
        active_motor is not None or bool(upper_motors),
        cp,
        lift,
        points[0],
        points[-1],
        minimum,
        _status(minimum),
    )


def stability_report(
    config: SimulationConfig, *, resolve: Callable[[str], Path] | None = None
) -> StabilityReport:
    """Low-speed CP and static margin from ignition to burnout.

    The CP is the small-angle Barrowman value RocketPy flies with. Body lift at
    high incidence, Mach effects above the reference and flexing are excluded.
    ``resolve`` maps imported asset names to files, as a run snapshot does.
    """
    primary_motor = _load_stage_motor(config.motor, config.tanks, resolve)
    upper_loaded: list[tuple[object, float]] = []
    stage_motors: list[object | None] = []
    if config.stages:
        stage_motors.append(primary_motor)
        for stage in config.stages[1:]:
            loaded = _load_stage_motor(stage.motor, stage.tanks, resolve)
            stage_motors.append(loaded)
            if loaded is not None:
                upper_loaded.append((loaded, stage.rocket.motor_position))

    diameter, has_motor, cp, lift, ignition, burnout, minimum, status = (
        _evaluate_stack_stability(
            config.rocket,
            config.surfaces,
            primary_motor,
            upper_loaded,
        )
    )
    stage_reports: list[StageStabilityReport] = []
    if config.stages:
        stacks_by_index = {s.from_stage_index: s for s in config.upper_stacks}
        for idx, stage in enumerate(config.stages):
            if idx == 0:
                stage_reports.append(
                    StageStabilityReport(
                        stage_id=stage.id,
                        name=f"{stage.name} (전체 발사체)",
                        order=1,
                        reference_diameter_m=diameter,
                        includes_motor=has_motor,
                        center_of_pressure_m=cp,
                        lift_slope_per_rad=lift,
                        ignition=ignition,
                        burnout=burnout,
                        minimum_margin_calibers=minimum,
                        status=status,
                    )
                )
                continue
            if idx in stacks_by_index:
                sub_rocket = stacks_by_index[idx].rocket
                sub_surfaces = stacks_by_index[idx].surfaces
            else:
                sub_rocket = stage.rocket
                sub_surfaces = stage.surfaces
            above = [
                (stage_motors[j], config.stages[j].rocket.motor_position)
                for j in range(idx + 1, len(config.stages))
                if stage_motors[j] is not None
            ]
            (
                s_diam,
                s_has_motor,
                s_cp,
                s_lift,
                s_ign,
                s_burn,
                s_min,
                s_status,
            ) = _evaluate_stack_stability(
                sub_rocket, sub_surfaces, stage_motors[idx], above
            )
            stage_reports.append(
                StageStabilityReport(
                    stage_id=stage.id,
                    name=stage.name,
                    order=idx + 1,
                    reference_diameter_m=s_diam,
                    includes_motor=s_has_motor,
                    center_of_pressure_m=s_cp,
                    lift_slope_per_rad=s_lift,
                    ignition=s_ign,
                    burnout=s_burn,
                    minimum_margin_calibers=s_min,
                    status=s_status,
                )
            )

    return StabilityReport(
        mach=REFERENCE_MACH,
        reference_diameter_m=diameter,
        includes_motor=primary_motor is not None or bool(upper_loaded),
        center_of_pressure_m=cp,
        lift_slope_per_rad=lift,
        ignition=ignition,
        burnout=burnout,
        minimum_margin_calibers=minimum,
        status=status,
        stages=stage_reports,
    )
