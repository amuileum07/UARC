"""Coupled multi-stage flight, separation events, and 3D viscoelastic tether dynamics."""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib.metadata import version
from itertools import pairwise
from math import acos, atan2, degrees, hypot, isfinite, pi, sqrt
from types import SimpleNamespace
from typing import Any, override

import numpy as np
from rocketpy import Environment, Motor, Rocket
from rocketpy.mathutils.vector_matrix import Matrix, Vector
from scipy.integrate import BDF, DOP853, LSODA, RK23, RK45, Radau
from scipy.optimize import brentq

from app.schemas import (
    CompiledStageConfig,
    FlightSummary,
    MonteCarloDraw,
    ParachuteConfig,
    RocketConfig,
    SeparationConfig,
    SeparationSummary,
    SimulationConfig,
    StageFlightSummary,
    StageParachuteEvent,
    StageTetherConfig,
    TetherSummary,
)
from app.simulation.ejection import fire_charge
from app.simulation.engine import (
    WEATHER_EXTENSION_M,
    _recovery_wind,
    _scale_thrust,
    _wind_layers,
    altimeter_height,
    build_environment,
    build_motor,
    build_rocket,
    build_surface,
    build_tanks,
    combine_loaded_motors,
    run_simulation,
    sampled_canopies,
)
from app.simulation.flight_dynamics import CenteredFlight
from app.terrain import GroundSurface, coordinates

_SOLVERS = {
    "LSODA": LSODA,
    "RK23": RK23,
    "RK45": RK45,
    "DOP853": DOP853,
    "Radau": Radau,
    "BDF": BDF,
}


class _BodyDynamics(CenteredFlight):
    """Initialize RocketPy aerodynamic/mass derivative methods without integrating."""

    # RocketPy descends with the dry mass; an unlit or partly burned motor is heavier.
    descent_mass_kg: float | None = None

    @override
    def _Flight__simulate(self, verbose):
        return

    @override
    def u_dot_parachute(self, t, u, post_processing=False):
        if self.descent_mass_kg is None:
            return super().u_dot_parachute(t, u, post_processing)
        rocket = self.rocket
        self.rocket = SimpleNamespace(dry_mass=self.descent_mass_kg)
        try:
            return super().u_dot_parachute(t, u, post_processing)
        finally:
            self.rocket = rocket


@dataclass
class MultiStageResult:
    """Complete nominal or Monte Carlo output of a multi-stage / tethered flight."""

    solution: np.ndarray
    derivatives: np.ndarray
    instruments: np.ndarray
    summary: dict[str, Any]
    stage_tracks: list[tuple[CompiledStageConfig, int, np.ndarray]]
    tether_tracks: list[tuple[str, str, str, float, np.ndarray]]
    environment: Environment
    primary_rocket: Rocket


@dataclass
class _ActiveBody:
    stage_indices: tuple[int, ...]
    rocket: Rocket
    helper: _BodyDynamics
    state: np.ndarray
    has_active_motor: bool
    motor_ignited: bool
    motor_ignition_time_s: float | None
    scheduled_ignition_s: float | None
    max_ignition_tilt_deg: float | None
    ignition_inhibited: bool = False
    burn_end_time_s: float | None = None
    separation: SeparationConfig | None = None
    scheduled_separation_s: float | None = None
    pending_parachutes: list[Any] = field(default_factory=list)
    scheduled_openings: list[tuple[float, Any]] = field(default_factory=list)
    active_canopy: Any | None = None
    opened_canopies: list[tuple[float, Any]] = field(default_factory=list)
    apogee_time_s: float | None = None
    landed: bool = False
    landed_time_s: float | None = None

    def motor_clock(self, time_s: float) -> float:
        if not self.has_active_motor:
            return 0.0
        if not self.motor_ignited or self.motor_ignition_time_s is None:
            return -1.0
        return max(0.0, time_s - self.motor_ignition_time_s)

    def mass_at(self, time_s: float) -> float:
        if self.active_canopy is not None:
            return float(self.helper.descent_mass_kg)
        return float(self.rocket.total_mass.get_value_opt(self.motor_clock(time_s)))

    def effective_inertia_mass(self, time_s: float, z_asl_m: float) -> float:
        if self.active_canopy is not None:
            rho = float(self.helper.env.density.get_value_opt(z_asl_m))
            added = (
                float(self.active_canopy.added_mass_coefficient)
                * rho
                * (2.0 / 3.0)
                * pi
                * float(self.active_canopy.radius) ** 2
                * float(self.active_canopy.height)
            )
            return self.mass_at(time_s) + added
        return self.mass_at(time_s)

    def activate_canopy(self, chute: Any, open_time_s: float) -> None:
        if self.active_canopy is None:
            self.helper.descent_mass_kg = self.mass_at(open_time_s)
            # The low-level wind trend is timed from the first canopy opening.
            self.helper.parachute_events = [[open_time_s - chute.lag, chute]]
        self.active_canopy = chute
        # The canopy model holds the attitude, so no station moves relative to another.
        self.state[10:13] = 0.0
        self.opened_canopies.append((open_time_s, chute))
        self.helper.parachute_cd_s = chute.cd_s
        self.helper.parachute_radius = chute.radius
        self.helper.parachute_height = chute.height
        self.helper.parachute_porosity = chute.porosity
        self.helper.parachute_added_mass_coefficient = chute.added_mass_coefficient

    def free_derivative(self, time_s: float, u: np.ndarray) -> np.ndarray:
        if self.landed:
            return np.zeros(13, dtype=float)
        u_clean = _normalized_state(u)
        tau = self.motor_clock(time_s)
        if self.active_canopy is not None:
            return np.asarray(
                self.helper.u_dot_parachute(time_s, u_clean.tolist()), dtype=float
            )
        if self.helper.simulation_mode == "3 DOF":
            return np.asarray(
                self.helper.u_dot_generalized_3dof(tau, u_clean.tolist()), dtype=float
            )
        return np.asarray(
            self.helper.u_dot_generalized(tau, u_clean.tolist()), dtype=float
        )


@dataclass
class _ActiveTether:
    index: int
    lower_stage_index: int
    upper_stage_index: int
    name: str
    config: StageTetherConfig
    is_taut: bool = False
    ruptured: bool = False
    rupture_time_s: float | None = None
    first_taut_time_s: float | None = None
    taut_event_count: int = 0
    last_transient_s: float = -1e9
    max_tension_n: float = 0.0
    max_tension_time_s: float | None = None
    max_distance_m: float = 0.0
    max_elongation_m: float = 0.0
    max_snatch_speed_m_s: float = 0.0
    samples: list[tuple[float, float, float, float, float]] = field(
        default_factory=list
    )


def _quat_to_matrix(q: np.ndarray) -> np.ndarray:
    e0, e1, e2, e3 = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    n = hypot(e0, e1, e2, e3)
    if n > 0:
        e0, e1, e2, e3 = e0 / n, e1 / n, e2 / n, e3 / n
    return np.array(
        [
            [
                1 - 2 * (e2 * e2 + e3 * e3),
                2 * (e1 * e2 - e0 * e3),
                2 * (e1 * e3 + e0 * e2),
            ],
            [
                2 * (e1 * e2 + e0 * e3),
                1 - 2 * (e1 * e1 + e3 * e3),
                2 * (e2 * e3 - e0 * e1),
            ],
            [
                2 * (e1 * e3 - e0 * e2),
                2 * (e2 * e3 + e0 * e1),
                1 - 2 * (e1 * e1 + e2 * e2),
            ],
        ],
        dtype=float,
    )


def _cross3(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.array(
        [
            float(a[1] * b[2] - a[2] * b[1]),
            float(a[2] * b[0] - a[0] * b[2]),
            float(a[0] * b[1] - a[1] * b[0]),
        ],
        dtype=float,
    )


def _normalized_state(u: np.ndarray) -> np.ndarray:
    out = np.array(u, dtype=float, copy=True)
    norm = hypot(float(out[6]), float(out[7]), float(out[8]), float(out[9]))
    if norm > 1e-12:
        out[6:10] /= norm
    else:
        out[6:10] = [1.0, 0.0, 0.0, 0.0]
    return out


def _body_point_from_cdm(rocket: Rocket, station_m: float) -> np.ndarray:
    """Body-frame vector from RocketPy's CDM origin to an axial rocket station."""
    csys = float(rocket._csys)
    return np.array(
        [
            -float(rocket.cm_eccentricity_x) * csys,
            -float(rocket.cm_eccentricity_y),
            (station_m - float(rocket.center_of_dry_mass_position)) * csys,
        ],
        dtype=float,
    )


def _cdm_offset_between(source: Rocket, target: Rocket) -> np.ndarray:
    """Body-frame vector from source Rocket CDM to target Rocket CDM."""
    csys = float(source._csys)
    return np.array(
        [
            (float(target.cm_eccentricity_x) - float(source.cm_eccentricity_x)) * csys,
            float(target.cm_eccentricity_y) - float(source.cm_eccentricity_y),
            (
                float(target.center_of_dry_mass_position)
                - float(source.center_of_dry_mass_position)
            )
            * csys,
        ],
        dtype=float,
    )


def _shift_state_to_rocket(
    u_parent: np.ndarray, parent_rocket: Rocket, child_rocket: Rocket
) -> np.ndarray:
    """Map a 13-element parent CDM state to a child Rocket's CDM state continuously."""
    u = _normalized_state(u_parent)
    rot = _quat_to_matrix(u[6:10])
    delta_body = _cdm_offset_between(parent_rocket, child_rocket)
    omega_body = u[10:13]
    u_child = u.copy()
    u_child[0:3] = u[0:3] + rot @ delta_body
    u_child[3:6] = u[3:6] + rot @ _cross3(omega_body, delta_body)
    return u_child


def _attachment_kinematics(
    body: _ActiveBody, u: np.ndarray, station_m: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (pos_enu, vel_enu, rot_matrix, rho_body) for an axial attachment point."""
    rot = _quat_to_matrix(u[6:10])
    rho = _body_point_from_cdm(body.rocket, station_m)
    pos = u[0:3] + rot @ rho
    if body.landed:
        vel = np.zeros(3, dtype=float)
    elif body.active_canopy is not None or body.helper.simulation_mode == "3 DOF":
        vel = u[3:6].copy()
    else:
        vel = u[3:6] + rot @ _cross3(u[10:13], rho)
    return pos, vel, rot, rho


def _apply_external_force(
    body: _ActiveBody,
    time_s: float,
    u: np.ndarray,
    u_dot: np.ndarray,
    force_enu: np.ndarray,
    rot: np.ndarray,
    rho_body: np.ndarray,
) -> None:
    """Add linear and 6-DOF angular acceleration from an external force at rho_body."""
    if body.landed or not np.any(force_enu):
        return
    if body.active_canopy is not None or body.helper.simulation_mode == "3 DOF":
        m_eff = body.effective_inertia_mass(time_s, float(u[2]))
        u_dot[3:6] += force_enu / m_eff
        return
    tau = body.motor_clock(time_s)
    total_mass = float(body.rocket.total_mass.get_value_opt(tau))
    r_cm_z = float(body.rocket.com_to_cdm_function.get_value_opt(tau))
    r_cm = Vector([0.0, 0.0, r_cm_z])
    inertia_tensor = body.rocket.get_inertia_tensor_at_time(tau)
    h_mat = (r_cm.cross_matrix @ -r_cm.cross_matrix) * total_mass
    i_cm = inertia_tensor - h_mat
    f_body = Vector((rot.T @ force_enu).tolist())
    rho_vec = Vector(rho_body.tolist())
    # r_cm points from the center of mass to the CDM, so the lever is r_cm + rho.
    moment_cm = (r_cm + rho_vec) ^ f_body
    dw_dot = i_cm.inverse @ moment_cm
    dv_dot_enu = Matrix(rot.tolist()) @ (f_body / total_mass - (r_cm ^ dw_dot))
    u_dot[3:6] += np.array([dv_dot_enu.x, dv_dot_enu.y, dv_dot_enu.z], dtype=float)
    u_dot[10:13] += np.array([dw_dot.x, dw_dot.y, dw_dot.z], dtype=float)


def _find_body_for_stage(
    bodies: list[_ActiveBody], stage_index: int
) -> tuple[int, _ActiveBody]:
    for idx, body in enumerate(bodies):
        if stage_index in body.stage_indices:
            return idx, body
    raise RuntimeError(f"Stage index {stage_index} has no active body.")


def _tether_state(
    tether: _ActiveTether,
    bodies: list[_ActiveBody],
    states: list[np.ndarray],
    time_s: float,
    *,
    force_taut: bool | None = None,
) -> tuple[
    float,
    float,
    float,
    float,
    np.ndarray,
    int,
    int,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
]:
    """Compute (tension_n, distance_m, elongation_m, ext_rate_m_s, unit_dir, ...)."""
    low_idx, low_body = _find_body_for_stage(bodies, tether.lower_stage_index)
    up_idx, up_body = _find_body_for_stage(bodies, tether.upper_stage_index)
    u_low, u_up = states[low_idx], states[up_idx]
    p_low, v_low, rot_low, rho_low = _attachment_kinematics(
        low_body, u_low, tether.config.lower_attachment_m
    )
    p_up, v_up, rot_up, rho_up = _attachment_kinematics(
        up_body, u_up, tether.config.upper_attachment_m
    )
    diff = p_up - p_low
    dist = hypot(float(diff[0]), float(diff[1]), float(diff[2]))
    unit = diff / dist if dist > 1e-12 else np.array([0.0, 0.0, 1.0], dtype=float)
    ext_rate = (
        float(
            (v_up[0] - v_low[0]) * unit[0]
            + (v_up[1] - v_low[1]) * unit[1]
            + (v_up[2] - v_low[2]) * unit[2]
        )
        if dist > 1e-12
        else 0.0
    )
    elongation = max(0.0, dist - tether.config.length_m)
    active = (
        (not tether.ruptured)
        # A cord whose two stages both lie on the ground carries no load.
        and not (low_body.landed and up_body.landed)
        and (tether.is_taut if force_taut is None else force_taut)
    )
    tension = 0.0
    if active and dist > tether.config.length_m:
        m_low = (
            None
            if low_body.landed
            else low_body.effective_inertia_mass(time_s, float(u_low[2]))
        )
        m_up = (
            None
            if up_body.landed
            else up_body.effective_inertia_mass(time_s, float(u_up[2]))
        )
        if m_low is None:
            reduced_mass = m_up
        elif m_up is None:
            reduced_mass = m_low
        else:
            reduced_mass = (m_low * m_up) / (m_low + m_up)
        damping = (
            2.0
            * tether.config.damping_ratio
            * sqrt(tether.config.stiffness_n_m * reduced_mass)
        )
        tension = max(
            0.0,
            tether.config.stiffness_n_m * (dist - tether.config.length_m)
            + damping * ext_rate,
        )
    return (
        tension,
        dist,
        elongation,
        ext_rate,
        unit,
        low_idx,
        up_idx,
        rot_low,
        rho_low,
        rot_up,
        rho_up,
    )


def _tilt_deg_from_quat(q: np.ndarray) -> float:
    e0, e1, e2, e3 = q
    n2 = float(e0 * e0 + e1 * e1 + e2 * e2 + e3 * e3)
    if n2 <= 1e-15:
        return 0.0
    cos_theta = max(-1.0, min(1.0, 1.0 - 2.0 * float(e1 * e1 + e2 * e2) / n2))
    return degrees(acos(cos_theta))


def _ground_gap(u: np.ndarray, env: Environment, ground: GroundSurface | None) -> float:
    if ground is not None:
        return float(u[2]) - ground.at(float(u[0]), float(u[1]))
    return float(u[2]) - float(env.elevation)


def _build_environment_for_run(
    config: SimulationConfig, draw: MonteCarloDraw | None
) -> Environment:
    environment = build_environment(config.environment)
    if draw is not None and draw.upper_wind_offset_m_s is not None:
        settings = config.flight.monte_carlo
        if settings is None or not settings.wind_transition_m:
            raise ValueError("Layered wind needs a transition height.")
        _wind_layers(
            environment,
            (draw.wind_east_offset_m_s, draw.wind_north_offset_m_s),
            draw.upper_wind_offset_m_s,
            settings.wind_transition_m,
        )
    elif draw is not None and (draw.wind_east_offset_m_s or draw.wind_north_offset_m_s):
        environment.add_wind_gust(draw.wind_east_offset_m_s, draw.wind_north_offset_m_s)
    return environment


def _scaled_rocket_body(
    body: RocketConfig, draw: MonteCarloDraw | None
) -> RocketConfig:
    result = body
    if draw is not None and draw.mass_factor != 1:
        result = RocketConfig.model_validate(
            {
                **result.model_dump(),
                "mass": result.mass * draw.mass_factor,
                "inertia": tuple(value * draw.mass_factor for value in result.inertia),
            }
        )
    return result


def _make_helper(
    rocket: Rocket, environment: Environment, config: SimulationConfig
) -> _BodyDynamics:
    if version("rocketpy") != "1.13.0":
        raise RuntimeError(
            "Multi-stage coupled integration is verified only with RocketPy 1.13.0."
        )
    dynamics: type[_BodyDynamics] = _BodyDynamics
    if hasattr(environment, "uarc_pad_trend"):
        dynamics, environment = _recovery_wind(dynamics, environment)
    return dynamics(
        rocket=rocket,
        environment=environment,
        rail_length=config.flight.rail_length,
        inclination=config.flight.inclination,
        heading=config.flight.heading,
        max_time=config.flight.max_time,
        rtol=config.flight.rtol,
        atol=config.flight.atol,
        time_overshoot=config.flight.time_overshoot,
        verbose=False,
        name=config.flight.name,
        equations_of_motion=config.flight.equations_of_motion,
        ode_solver=config.flight.ode_solver,
        simulation_mode=config.flight.simulation_mode,
    )


def _compute_primary_instruments(
    solution: np.ndarray,
    derivatives: np.ndarray,
    mass_series: np.ndarray,
    cg_series: np.ndarray,
    canopy_open_time_s: float | None,
    environment: Environment,
) -> np.ndarray:
    """Compute INSTRUMENT_COLUMNS on the exact primary time grid."""
    times = solution[:, 0]
    ground = getattr(environment, "uarc_ground", None)
    clearance = solution[:, 3] - float(environment.elevation)
    if ground is not None:
        clearance = np.array(
            [z - ground.at(float(x), float(y)) for x, y, z in solution[:, 1:4]],
            dtype=float,
        )
    acc = np.linalg.norm(derivatives[:, 0:3], axis=1)
    wind_x = np.array(
        [
            float(environment.wind_velocity_x.get_value_opt(float(z)))
            for z in solution[:, 3]
        ],
        dtype=float,
    )
    wind_y = np.array(
        [
            float(environment.wind_velocity_y.get_value_opt(float(z)))
            for z in solution[:, 3]
        ],
        dtype=float,
    )
    trend = getattr(environment, "uarc_pad_trend", None)
    if trend is not None and canopy_open_time_s is not None:
        weight = np.clip((times - canopy_open_time_s) / trend.change_duration_s, 0, 1)
        weight *= np.clip(
            1 - (solution[:, 3] - float(environment.elevation)) / trend.blend_height_m,
            0,
            1,
        )
        wind_x = wind_x + weight * trend.change_east_m_s
        wind_y = wind_y + weight * trend.change_north_m_s
    rel_x = wind_x - solution[:, 4]
    rel_y = wind_y - solution[:, 5]
    rel_z = -solution[:, 6]
    airspeed = np.sqrt(rel_x * rel_x + rel_y * rel_y + rel_z * rel_z)
    sound = np.array(
        [
            float(environment.speed_of_sound.get_value_opt(float(z)))
            for z in solution[:, 3]
        ],
        dtype=float,
    )
    rho = np.array(
        [float(environment.density.get_value_opt(float(z))) for z in solution[:, 3]],
        dtype=float,
    )
    mach = airspeed / sound
    q_dyn = 0.5 * rho * airspeed * airspeed
    aoa = np.zeros(len(times), dtype=float)
    for i in range(len(times)):
        spd = float(airspeed[i])
        if spd <= 1e-9:
            continue
        rot = _quat_to_matrix(solution[i, 7:11])
        # Body +Z unit vector in ENU is column 2 of rot; relative wind is (rel_x, rel_y, rel_z).
        # At zero angle of attack, nose (+Z_body) points opposite to free-stream wind (-rel / spd).
        body_z = rot[:, 2]
        cos_alpha = max(
            -1.0,
            min(
                1.0,
                -(body_z[0] * rel_x[i] + body_z[1] * rel_y[i] + body_z[2] * rel_z[i])
                / spd,
            ),
        )
        aoa[i] = degrees(acos(cos_alpha))
    values = np.column_stack(
        (acc, airspeed, mach, q_dyn, aoa, mass_series, cg_series, clearance)
    )
    if not np.isfinite(values).all():
        raise RuntimeError("Non-finite multi-stage flight instrument history.")
    return values


def _check_weather_bounds(solution: np.ndarray, environment: Environment) -> float:
    bounds = getattr(environment, "uarc_weather_bounds", None)
    if bounds is None:
        return 0.0
    ground = getattr(environment, "uarc_ground", None)
    # The uppermost stage starts at the pad height, so the stages joined below it start
    # lower by their distance along the rocket. That is not a flight below the profile.
    start = min(float(solution[0, 3]), float(environment.elevation))
    lowest = float(np.min(solution[:, 3]))
    if lowest >= start:
        lowest = max(lowest, float(environment.elevation))
    extended = max(0.0, float(bounds[0]) - lowest)
    if ground is not None and extended > WEATHER_EXTENSION_M + 1e-3:
        raise RuntimeError(
            f"로켓이 기상 자료의 가장 낮은 고도 ({bounds[0]:.0f} m)보다 {extended:.0f} m 아래까지 내려갔습니다. "
            f"{WEATHER_EXTENSION_M:.0f} m 아래까지만 추정합니다. 더 낮은 고도부터 시작하는 기상 파일을 사용하세요."
        )
    if (ground is None and extended > 1e-3) or float(np.max(solution[:, 3])) > float(
        bounds[1]
    ) + 1e-3:
        raise RuntimeError(
            f"비행이 기상 자료의 고도 범위 ({bounds[0]:.0f}~{bounds[1]:.0f} m)를 벗어났습니다. "
            "범위 밖으로 외삽한 결과는 저장하지 않습니다."
        )
    return extended


def _axial_loads(
    body: _ActiveBody, time_s: float, u: np.ndarray
) -> tuple[float, float, float]:
    """Thrust, axial drag and the drag of a flat base, in N along the body axis."""
    env, rocket = body.helper.env, body.rocket
    z = float(u[2])
    rho = float(env.density.get_value_opt(z))
    wind = [
        float(f.get_value_opt(z)) for f in (env.wind_velocity_x, env.wind_velocity_y)
    ]
    air = u[3:6] - np.array([*wind, 0.0])
    speed = float(np.linalg.norm(air))
    side, lift, axial = _quat_to_matrix(u[6:10]).T @ air
    mach = speed / float(env.speed_of_sound.get_value_opt(z))
    tau, motor = body.motor_clock(time_s), rocket.motor
    burning = motor.burn_start_time < tau < motor.burn_out_time
    thrust = 0.0
    if burning:
        pressure = float(env.pressure.get_value_opt(z))
        thrust = float(motor.thrust.get_value_opt(tau))
        thrust = max(0.0, thrust + float(motor.pressure_thrust(pressure)))
    drag = rocket.power_on_drag_7d if burning else rocket.power_off_drag_7d
    reynolds = rho * speed * 2 * rocket.radius
    reynolds /= float(env.dynamic_viscosity.get_value_opt(z))
    alpha, beta = atan2(lift, axial), atan2(side, axial)
    force = 0.5 * rho * speed**2 * rocket.area
    cd = float(drag(alpha, beta, mach, reynolds, *map(float, u[10:13])))
    # Fleeman's blunt base, as in compressible_drag.pressure_drag.
    base = 0.12 + 0.13 * mach**2 if mach <= 1 else 0.25 / mach
    return thrust, force * cd, force * base


def _joint_pull(
    parent: _ActiveBody,
    low: _ActiveBody,
    up: _ActiveBody,
    time_s: float,
) -> float:
    """Force pulling a still closed joint open, N. Negative while it is pushed shut.

    The stages' own drag coefficients describe them apart, with the front of the lower
    stage and the base of the upper one in the airstream. Both are covered here, so the
    upper stage keeps its drag without a base and the lower one the rest of the whole.
    """
    thrust, whole, _ = _axial_loads(parent, time_s, parent.state)
    _, alone, base = _axial_loads(up, time_s, up.state)
    if whole >= 0:
        upper = min(max(alone - base, 0.0), whole)
    else:  # Tail first, the drag points to the nose.
        upper = max(min(alone + base, 0.0), whole)
    lower = whole - upper
    m_low, m_up = low.mass_at(time_s), up.mass_at(time_s)
    centers = [
        _body_point_from_cdm(
            parent.rocket,
            float(body.rocket.center_of_mass.get_value_opt(body.motor_clock(time_s))),
        )[2]
        for body in (low, up)
    ]
    spin = float(parent.state[10]) ** 2 + float(parent.state[11]) ** 2
    reduced = m_low * m_up / (m_low + m_up)
    apart = -upper / m_up - (thrust - lower) / m_low
    return float(reduced * (apart + spin * (centers[1] - centers[0])))


def run_multistage_simulation(
    config: SimulationConfig,
    *,
    draw: MonteCarloDraw | None = None,
) -> MultiStageResult:
    """Simulate a multi-stage rocket with optional 3D viscoelastic tether connections."""
    n_stages = len(config.stages)
    if n_stages < 2:
        raise ValueError("run_multistage_simulation requires at least 2 stages.")

    drag_factor, thrust_factor = config.fitted_factors
    if draw is not None:
        drag_factor *= draw.drag_factor
        thrust_factor *= draw.thrust_factor

    environment = _build_environment_for_run(config, draw)
    ground: GroundSurface | None = getattr(environment, "uarc_ground", None)

    # 1. Build per-stage motors.
    stage_motors: list[Motor | None] = []
    for idx, stage in enumerate(config.stages):
        m_cfg = config.motor if idx == 0 else stage.motor
        t_cfg = config.tanks if idx == 0 else stage.tanks
        if m_cfg is not None and thrust_factor != 1.0:
            m_cfg = _scale_thrust(m_cfg, thrust_factor)
        motor = (
            build_motor(m_cfg, tanks=build_tanks(t_cfg)) if m_cfg is not None else None
        )
        stage_motors.append(motor)

    # Draws and ignition failures count parachutes over the whole rocket, so they are
    # resolved once here and shared by every body that carries the parachute.
    canopies: dict[int, ParachuteConfig] = (
        dict(enumerate(config.rocket.parachutes))
        if draw is None
        else sampled_canopies(config.rocket.parachutes, draw)
    )
    canopy_stage = {
        i: k for k, stage in enumerate(config.stages) for i in stage.parachute_indices
    }

    # 2. Build Rocket instances for full stack, individual stages, and intermediate stacks.
    def assemble(
        r_cfg: RocketConfig,
        surfaces_cfg: list,
        lead: int,
        stop: int,
    ) -> Rocket:
        """Rocket made of stages lead..stop-1 with only the lead motor active."""
        carried = [i for i in sorted(canopies) if lead <= canopy_stage[i] < stop]
        scaled = _scaled_rocket_body(r_cfg, draw).model_copy(
            update={"parachutes": [canopies[i] for i in carried]}
        )
        upper_loaded = [
            (stage_motors[j], config.stages[j].rocket.motor_position)
            for j in range(lead + 1, stop)
            if stage_motors[j] is not None
        ]
        combined = combine_loaded_motors(scaled, upper_loaded)
        surfaces = [(build_surface(s), s.position) for s in surfaces_cfg]
        rocket = build_rocket(stage_motors[lead], combined, surfaces=surfaces)
        for i, chute in zip(carried, rocket.parachutes, strict=True):
            chute.uarc_index = i
        if drag_factor != 1.0:
            rocket.power_off_drag_7d *= drag_factor
            rocket.power_on_drag_7d *= drag_factor
        return rocket

    full_rocket = assemble(config.rocket, config.surfaces, 0, n_stages)
    single_rockets = [
        assemble(stage.rocket, stage.surfaces, i, i + 1)
        for i, stage in enumerate(config.stages)
    ]
    stack_map = {s.from_stage_index: s for s in config.upper_stacks}
    upper_stack_rockets: dict[int, Rocket] = {}
    for k in range(1, n_stages - 1):
        st = stack_map[k]
        upper_stack_rockets[k] = assemble(st.rocket, st.surfaces, k, n_stages)

    def rocket_for_indices(indices: tuple[int, ...]) -> Rocket:
        if len(indices) == n_stages and indices[0] == 0:
            return full_rocket
        if len(indices) == 1:
            return single_rockets[indices[0]]
        return upper_stack_rockets[indices[0]]

    # 3. Phase A: RocketPy flies the rail and ascent of the full stack. It stops at the
    # apogee, or earlier when the first separation has a known earlier time. Everything
    # later (recovery of the joined stack included) is integrated in phase B.
    sep0 = config.stages[0].separation
    assert sep0 is not None
    known_sep0_time: float | None = None
    if sep0.trigger == "burnout":
        assert stage_motors[0] is not None
        known_sep0_time = float(stage_motors[0].burn_out_time) + sep0.delay_s
    elif sep0.trigger == "time":
        known_sep0_time = float(sep0.trigger_value) + sep0.delay_s

    start = config.flight.initial_solution
    t_start = float(start[0]) if start is not None else 0.0
    starts_descending = start is not None and float(start[6]) < 0
    t_stop = float(config.flight.max_time)
    if known_sep0_time is not None:
        t_stop = min(t_stop, known_sep0_time)
    if starts_descending or t_stop <= t_start:
        t_stop = t_start + 1e-3
    pre_flight = run_simulation(
        full_rocket,
        environment,
        config.flight.model_copy(
            update={"max_time": t_stop, "terminate_on_apogee": True}
        ),
    )
    pre_sol = np.asarray(pre_flight.solution_array, dtype=float)
    # Shift the origin so the uppermost stage starts at (0, 0, elevation) and its track
    # stays continuous when the stages separate.
    rot0 = _quat_to_matrix(pre_sol[0, 7:11])
    top_rocket = single_rockets[-1]
    c0_shift = -(rot0 @ _cdm_offset_between(full_rocket, top_rocket))

    rail_exit_time_s: float | None = None
    rail_exit_speed_m_s: float | None = None
    if len(pre_flight.out_of_rail_state) > 1 and float(
        pre_flight.out_of_rail_time
    ) > float(pre_flight.t_initial):
        rail_exit_time_s = float(pre_flight.out_of_rail_time)
        rail_exit_speed_m_s = float(np.linalg.norm(pre_flight.out_of_rail_state[3:6]))

    # Record per-stage history buffers: list of (t, u13_shifted, u_dot6, mass, cg).
    stage_histories: list[list[tuple[float, np.ndarray, np.ndarray, float, float]]] = [
        [] for _ in range(n_stages)
    ]
    pre_signals = (
        pre_flight.ax,
        pre_flight.ay,
        pre_flight.az,
        pre_flight.alpha1,
        pre_flight.alpha2,
        pre_flight.alpha3,
    )
    pre_times = pre_sol[:, 0]
    pre_acc_alpha = np.column_stack(
        [
            np.asarray(sig.source, dtype=float)[:, 1]
            if np.array_equal(np.asarray(sig.source, dtype=float)[:, 0], pre_times)
            else np.interp(
                pre_times,
                np.asarray(sig.source, dtype=float)[:, 0],
                np.asarray(sig.source, dtype=float)[:, 1],
            )
            for sig in pre_signals
        ]
    )
    for row_idx, row in enumerate(pre_sol):
        t_row = float(row[0])
        u_stack = _normalized_state(row[1:14])
        a_stack = pre_acc_alpha[row_idx, 0:3]
        alpha_row = pre_acc_alpha[row_idx, 3:6]
        stack_mass = float(full_rocket.total_mass.get_value_opt(t_row))
        stack_cg = float(full_rocket.center_of_mass.get_value_opt(t_row))
        for k in range(n_stages):
            u_k = _shift_state_to_rocket(u_stack, full_rocket, single_rockets[k])
            u_k[0:3] += c0_shift
            # Tangential + centripetal acceleration shift to stage k CDM:
            rot_row = _quat_to_matrix(u_stack[6:10])
            delta_k = _cdm_offset_between(full_rocket, single_rockets[k])
            w_row = u_stack[10:13]
            a_k = a_stack + rot_row @ (
                _cross3(alpha_row, delta_k) + _cross3(w_row, _cross3(w_row, delta_k))
            )
            udot6_k = np.array([*a_k, *alpha_row], dtype=float)
            m_k = (
                stack_mass
                if k == n_stages - 1
                else float(
                    single_rockets[k].total_mass.get_value_opt(0.0 if k > 0 else t_row)
                )
            )
            cg_k = (
                stack_cg
                if k == n_stages - 1
                else float(
                    single_rockets[k].center_of_mass.get_value_opt(
                        0.0 if k > 0 else t_row
                    )
                )
            )
            stage_histories[k].append((t_row, u_k, udot6_k, m_k, cg_k))

    stage_sep_times: list[float | None] = [None] * n_stages
    stage_sep_agl: list[float | None] = [None] * n_stages
    stage_ign_times: list[float | None] = [
        float(stage_motors[0].burn_start_time) if stage_motors[0] is not None else None,
        *([None] * (n_stages - 1)),
    ]
    stage_ign_inhibited: list[bool] = [False] * n_stages
    separations: list[SeparationSummary] = []
    stage_burn_ends: list[float | None] = [
        float(stage_motors[0].burn_out_time) if stage_motors[0] is not None else None,
        *([None] * (n_stages - 1)),
    ]
    stage_chute_events: list[list[StageParachuteEvent]] = [[] for _ in range(n_stages)]
    crashed = len(pre_flight.impact_state) > 1
    stage_landed: list[bool] = [crashed] * n_stages
    primary_canopy_open_s: float | None = None
    active_tethers: list[_ActiveTether] = []

    # 4. Phase B: Coupled multi-body integration.
    t_now = float(pre_sol[-1, 0])
    u_stack = _normalized_state(pre_sol[-1, 1:14])
    u_stack[0:3] += c0_shift

    def schedule_parachute(body: _ActiveBody, chute: Any, time_s: float) -> None:
        t_open = time_s + float(chute.lag)
        body.scheduled_openings.append((t_open, chute))
        stage_chute_events[canopy_stage[chute.uarc_index]].append(
            StageParachuteEvent(
                name=chute.name, trigger_time_s=time_s, open_time_s=t_open
            )
        )

    def start_descent(body: _ActiveBody, time_s: float) -> None:
        """Fire every apogee trigger, and altitude triggers already passed on the way up."""
        height = float(body.state[2]) - float(environment.elevation)
        separation = body.separation
        if (
            separation is not None
            and body.scheduled_separation_s is None
            and (
                separation.trigger == "apogee"
                or (
                    separation.trigger == "altitude_descent"
                    and height <= float(separation.trigger_value)
                )
            )
        ):
            body.scheduled_separation_s = time_s + separation.delay_s
        waiting = []
        for chute in body.pending_parachutes:
            if chute.trigger == "apogee" or height <= float(chute.trigger):
                schedule_parachute(body, chute, time_s)
            else:
                waiting.append(chute)
        body.pending_parachutes = waiting

    def open_canopy(body: _ActiveBody, chute: Any, time_s: float) -> None:
        nonlocal primary_canopy_open_s
        body.activate_canopy(chute, time_s)
        if n_stages - 1 in body.stage_indices and primary_canopy_open_s is None:
            primary_canopy_open_s = time_s

    def make_body(
        indices: tuple[int, ...],
        u_state: np.ndarray,
        *,
        already_ignited: bool,
        ign_time: float | None,
        sep_time: float,
        parent: _ActiveBody | None,
    ) -> _ActiveBody:
        lead = indices[0]
        r_obj = rocket_for_indices(indices)
        has_motor = stage_motors[lead] is not None
        sched_ign: float | None = None
        burn_end: float | None = None
        ignited = False
        inhibited = False
        actual_ign: float | None = None
        max_tilt = config.stages[lead].max_ignition_tilt_deg
        if has_motor:
            if already_ignited:
                ignited = True
                actual_ign = ign_time if ign_time is not None else 0.0
                burn_end = actual_ign + float(stage_motors[lead].burn_out_time)
            else:
                delay = config.stages[lead].ignition_delay_s
                if delay <= 1e-12:
                    tilt = _tilt_deg_from_quat(u_state[6:10])
                    if max_tilt is not None and tilt > max_tilt:
                        inhibited = True
                        stage_ign_inhibited[lead] = True
                    else:
                        ignited = True
                        actual_ign = sep_time
                        burn_end = sep_time + float(stage_motors[lead].burn_out_time)
                        stage_ign_times[lead] = actual_ign
                        stage_burn_ends[lead] = burn_end
                else:
                    sched_ign = sep_time + delay
        sep_cfg = config.stages[lead].separation if len(indices) >= 2 else None
        sched_sep: float | None = None
        if sep_cfg is not None:
            if sep_cfg.trigger == "time":
                sched_sep = max(
                    sep_time, float(sep_cfg.trigger_value) + sep_cfg.delay_s
                )
            elif sep_cfg.trigger == "burnout" and burn_end is not None:
                sched_sep = burn_end + sep_cfg.delay_s
        body = _ActiveBody(
            stage_indices=indices,
            rocket=r_obj,
            helper=_make_helper(r_obj, environment, config),
            state=u_state,
            has_active_motor=has_motor,
            motor_ignited=ignited,
            motor_ignition_time_s=actual_ign,
            scheduled_ignition_s=sched_ign,
            max_ignition_tilt_deg=max_tilt,
            ignition_inhibited=inhibited,
            burn_end_time_s=burn_end,
            separation=sep_cfg,
            scheduled_separation_s=sched_sep,
            pending_parachutes=list(r_obj.parachutes),
        )
        if parent is None:
            return body
        # Canopies follow their own stage: open ones stay open, triggered ones keep
        # their opening time and the rest keep waiting for their trigger.
        own = {chute.uarc_index: chute for chute in r_obj.parachutes}
        waiting = {chute.uarc_index for chute in parent.pending_parachutes}
        body.pending_parachutes = [c for k, c in own.items() if k in waiting]
        body.scheduled_openings = [
            (t_open, own[chute.uarc_index])
            for t_open, chute in parent.scheduled_openings
            if chute.uarc_index in own
        ]
        for t_open, chute in parent.opened_canopies:
            if chute.uarc_index in own:
                body.activate_canopy(own[chute.uarc_index], t_open)
        body.apogee_time_s = parent.apogee_time_s
        if body.apogee_time_s is not None:
            start_descent(body, sep_time)
        return body

    def split_parent_into_children(
        parent: _ActiveBody, sep_time: float
    ) -> tuple[_ActiveBody, _ActiveBody] | None:
        """Open the lowest joint of a body, or return None if its charge is too weak."""
        parent_rocket, indices = parent.rocket, parent.stage_indices
        sep_cfg = parent.separation
        assert sep_cfg is not None
        u_parent = parent.state.copy()
        low_idx = indices[0]
        up_indices = indices[1:]
        low_rocket = rocket_for_indices((low_idx,))
        up_rocket = rocket_for_indices(up_indices)
        u_low = _shift_state_to_rocket(u_parent, parent_rocket, low_rocket)
        u_up = _shift_state_to_rocket(u_parent, parent_rocket, up_rocket)
        # A joint that stays shut must leave no trace of the separated stages.
        events = [list(items) for items in stage_chute_events]
        low_body = make_body(
            (low_idx,),
            u_low,
            already_ignited=parent.motor_ignited,
            ign_time=parent.motor_ignition_time_s,
            sep_time=sep_time,
            parent=parent,
        )
        up_body = make_body(
            up_indices,
            u_up,
            already_ignited=False,
            ign_time=None,
            sep_time=sep_time,
            parent=parent,
        )
        axis_enu = _quat_to_matrix(u_parent[6:10])[:, 2]
        height = float(u_parent[2])
        m_low = low_body.effective_inertia_mass(sep_time, height)
        m_up = up_body.effective_inertia_mass(sep_time, height)
        reduced = m_low * m_up / (m_low + m_up)
        if parent.active_canopy is None and parent.helper.simulation_mode != "3 DOF":
            pull = _joint_pull(parent, low_body, up_body, sep_time)
        else:
            pull = reduced * float(
                (
                    up_body.free_derivative(sep_time, up_body.state)[3:6]
                    - low_body.free_derivative(sep_time, low_body.state)[3:6]
                )
                @ axis_enu
            )
        factor = (
            draw.separation_factors[low_idx]
            if draw is not None and draw.separation_factors
            else 1.0
        )
        report = {
            "lower_stage_id": config.stages[low_idx].id,
            "upper_stage_id": config.stages[up_indices[0]].id,
            "name": f"{config.stages[low_idx].name} ↔ {config.stages[up_indices[0]].name}",
            "time_s": sep_time,
            "pull_n": pull,
        }
        if sep_cfg.charge is None:
            impulse = sep_cfg.impulse_n_s * factor
            report |= {"method": "impulse", "separated": True}
        else:
            outcome = fire_charge(
                sep_cfg.charge,
                ambient_pa=float(environment.pressure.get_value_opt(height)),
                ambient_k=float(environment.temperature.get_value_opt(height)),
                reduced_mass_kg=reduced,
                pull_n=pull,
                strength=factor,
            )
            impulse = reduced * outcome.relative_speed_m_s
            report |= {
                "method": "charge",
                "separated": outcome.separated,
                "peak_pressure_pa": outcome.peak_pressure_pa,
                "margin": outcome.margin if isfinite(outcome.margin) else None,
                "stroke_time_s": outcome.stroke_time_s,
            }
        separations.append(
            SeparationSummary(
                **report,
                impulse_n_s=impulse,
                relative_speed_m_s=impulse / reduced,
            )
        )
        if not separations[-1].separated:
            # The upper motor is ignited by the separation, so it stays unlit.
            stage_ign_times[up_indices[0]] = None
            stage_burn_ends[up_indices[0]] = None
            stage_ign_inhibited[up_indices[0]] = False
            stage_chute_events[:] = events
            return None
        if impulse > 0:
            # Equal and opposite pushes along one line, possibly beside the body axis.
            station = float(up_rocket.center_of_dry_mass_position)
            for body, sign in ((low_body, -1.0), (up_body, 1.0)):
                rotation = _quat_to_matrix(body.state[6:10])
                point = _body_point_from_cdm(body.rocket, station)
                point[0] += sep_cfg.push_offset_m
                change = np.zeros(13)
                _apply_external_force(
                    body,
                    sep_time,
                    body.state,
                    change,
                    sign * impulse * axis_enu,
                    rotation,
                    point,
                )
                body.state = _normalized_state(body.state + change)
        stage_sep_times[low_idx] = sep_time
        stage_sep_agl[low_idx] = float(u_low[2]) - float(environment.elevation)
        if sep_cfg.tether is not None:
            t_cfg = sep_cfg.tether
            t_name = (
                f"{config.stages[low_idx].name} ↔ {config.stages[up_indices[0]].name}"
            )
            # Seed pre-separation tether history with zero tension at assembled distance.
            init_dist = abs(t_cfg.upper_attachment_m - t_cfg.lower_attachment_m)
            seed_samples = [
                (t_hist, 0.0, init_dist, 0.0, 0.0)
                for t_hist, *_ in stage_histories[low_idx][:-1]
            ]
            tether = _ActiveTether(
                index=len(active_tethers),
                lower_stage_index=low_idx,
                upper_stage_index=up_indices[0],
                name=t_name,
                config=t_cfg,
                max_distance_m=init_dist,
                samples=seed_samples,
            )
            active_tethers.append(tether)
        return low_body, up_body

    stack = make_body(
        tuple(range(n_stages)),
        u_stack,
        already_ignited=stage_motors[0] is not None,
        ign_time=0.0,
        sep_time=t_now,
        parent=None,
    )
    if stack.burn_end_time_s is not None and stack.burn_end_time_s <= t_now:
        stack.burn_end_time_s = None
    if crashed:
        stack.landed = True
        stack.landed_time_s = t_now
    elif starts_descending or len(pre_flight.apogee_state) > 1:
        stack.apogee_time_s = t_now
        start_descent(stack, t_now)
    bodies: list[_ActiveBody] = [stack]

    def coupled_rhs(
        time_s: float, flat_u: np.ndarray
    ) -> tuple[np.ndarray, list[tuple[float, float, float, float]]]:
        n_b = len(bodies)
        states = [_normalized_state(flat_u[13 * i : 13 * (i + 1)]) for i in range(n_b)]
        derivs = [bodies[i].free_derivative(time_s, states[i]) for i in range(n_b)]
        tether_readings: list[tuple[float, float, float, float]] = []
        for tether in active_tethers:
            (
                tension,
                dist,
                elong,
                ext_rate,
                unit,
                l_idx,
                u_idx,
                rot_low,
                rho_low,
                rot_up,
                rho_up,
            ) = _tether_state(tether, bodies, states, time_s)
            tether_readings.append((tension, dist, elong, ext_rate))
            if tension > 0.0:
                f_on_low = tension * unit
                _apply_external_force(
                    bodies[l_idx],
                    time_s,
                    states[l_idx],
                    derivs[l_idx],
                    f_on_low,
                    rot_low,
                    rho_low,
                )
                _apply_external_force(
                    bodies[u_idx],
                    time_s,
                    states[u_idx],
                    derivs[u_idx],
                    -f_on_low,
                    rot_up,
                    rho_up,
                )
        return np.concatenate(derivs), tether_readings

    def catch_cord(tether: _ActiveTether, time_s: float, speed: float) -> None:
        """Start a loaded phase. Damping makes the tension jump, so mark the zero before it."""
        tether.is_taut = True
        if tether.first_taut_time_s is None:
            tether.first_taut_time_s = time_s
        tether.taut_event_count += 1
        tether.last_transient_s = time_s
        tether.max_snatch_speed_m_s = max(tether.max_snatch_speed_m_s, speed, 0.0)
        before = time_s - 1e-9
        if tether.samples and tether.samples[-1][0] < before:
            tether.samples.append((before, 0.0, tether.config.length_m, 0.0, speed))

    def record_snapshot(time_s: float) -> None:
        flat = np.concatenate([b.state for b in bodies])
        flat_dot, tether_readings = coupled_rhs(time_s, flat)
        for b_idx, body in enumerate(bodies):
            u_b = _normalized_state(body.state)
            udot_b = flat_dot[13 * b_idx : 13 * (b_idx + 1)]
            tau = body.motor_clock(time_s)
            b_mass = body.mass_at(time_s)
            b_cg = float(body.rocket.center_of_mass.get_value_opt(tau))
            for k in body.stage_indices:
                if (
                    body.landed
                    and stage_histories[k]
                    and stage_histories[k][-1][0]
                    >= (body.landed_time_s or time_s) - 1e-12
                ):
                    continue
                if len(body.stage_indices) == 1:
                    u_k = u_b.copy()
                    udot6_k = np.array([*udot_b[3:6], *udot_b[10:13]], dtype=float)
                    m_k, cg_k = b_mass, b_cg
                else:
                    u_k = _shift_state_to_rocket(u_b, body.rocket, single_rockets[k])
                    rot_b = _quat_to_matrix(u_b[6:10])
                    delta_k = _cdm_offset_between(body.rocket, single_rockets[k])
                    w_b = u_b[10:13]
                    alpha_b = udot_b[10:13]
                    a_k = udot_b[3:6] + rot_b @ (
                        _cross3(alpha_b, delta_k) + _cross3(w_b, _cross3(w_b, delta_k))
                    )
                    udot6_k = np.array([*a_k, *alpha_b], dtype=float)
                    tau_k = tau if k == body.stage_indices[0] else 0.0
                    m_k = (
                        b_mass
                        if k == n_stages - 1
                        else float(single_rockets[k].total_mass.get_value_opt(tau_k))
                    )
                    cg_k = (
                        b_cg
                        if k == n_stages - 1
                        else float(
                            single_rockets[k].center_of_mass.get_value_opt(tau_k)
                        )
                    )
                if (
                    stage_histories[k]
                    and abs(stage_histories[k][-1][0] - time_s) <= 1e-12
                ):
                    stage_histories[k][-1] = (time_s, u_k, udot6_k, m_k, cg_k)
                else:
                    stage_histories[k].append((time_s, u_k, udot6_k, m_k, cg_k))
        for tether, (tension, dist, elong, ext_rate) in zip(
            active_tethers, tether_readings, strict=True
        ):
            if tether.ruptured:
                elong = 0.0  # A severed cord no longer stretches with the distance.
            else:
                tether.max_distance_m = max(tether.max_distance_m, dist)
            if elong > tether.max_elongation_m:
                tether.max_elongation_m = elong
            if tension > tether.max_tension_n:
                tether.max_tension_n = tension
                tether.max_tension_time_s = time_s
            if tether.samples and abs(tether.samples[-1][0] - time_s) <= 1e-12:
                # Preserve the higher tension at an impulse/rupture instant.
                prev_t = tether.samples[-1][1]
                if tension >= prev_t:
                    tether.samples[-1] = (time_s, tension, dist, elong, ext_rate)
            elif not tether.samples or tether.samples[-1][0] < time_s:
                tether.samples.append((time_s, tension, dist, elong, ext_rate))

    if not crashed:
        record_snapshot(t_now)

    solver_cls = _SOLVERS[config.flight.ode_solver]
    base_max_step = (
        config.flight.max_time_step
        if config.flight.max_time_step is not None
        else float("inf")
    )
    if ground is not None:
        base_max_step = min(base_max_step, 0.05)

    def body_atol_vector(n_b: int) -> np.ndarray | float:
        if config.flight.atol is None:
            one = np.array([1e-3] * 6 + [1e-6] * 4 + [1e-3] * 3, dtype=float)
            return np.tile(one, n_b)
        if isinstance(config.flight.atol, tuple):
            return np.tile(np.array(config.flight.atol, dtype=float), n_b)
        return float(config.flight.atol)

    def body_rtol_vector(n_b: int) -> np.ndarray | float:
        if isinstance(config.flight.rtol, tuple):
            return np.tile(np.array(config.flight.rtol, dtype=float), n_b)
        return float(config.flight.rtol)

    # Piecewise-smooth event integration loop.
    max_time = float(config.flight.max_time)
    phase_guard = 0
    # LSODA can stall for thousands of microsecond steps where a tumbling stage crosses
    # a kink in the aerodynamic model; an explicit solver then carries on past it. The
    # short steps of a snatch also suit the explicit solver better.
    explicit_until_s = -1.0
    while t_now < max_time - 1e-11 and not all(b.landed for b in bodies):
        phase_guard += 1
        if phase_guard > 20_000:
            raise RuntimeError(
                "다단·연결줄 이벤트 전환 횟수가 한도를 초과했습니다. 강성·감쇠 설정을 확인하세요."
            )
        # 4a. Process any scheduled discrete events due right at t_now.
        discrete_changed = False
        for body in list(bodies):
            if body.landed:
                continue
            if (
                body.scheduled_ignition_s is not None
                and t_now >= body.scheduled_ignition_s - 1e-11
            ):
                lead = body.stage_indices[0]
                body.scheduled_ignition_s = None
                tilt = _tilt_deg_from_quat(body.state[6:10])
                if (
                    body.max_ignition_tilt_deg is not None
                    and tilt > body.max_ignition_tilt_deg
                ):
                    body.ignition_inhibited = True
                    stage_ign_inhibited[lead] = True
                else:
                    body.motor_ignited = True
                    body.motor_ignition_time_s = t_now
                    body.burn_end_time_s = t_now + float(
                        stage_motors[lead].burn_out_time
                    )
                    stage_ign_times[lead] = t_now
                    stage_burn_ends[lead] = body.burn_end_time_s
                    if (
                        body.separation is not None
                        and body.separation.trigger == "burnout"
                    ):
                        body.scheduled_separation_s = (
                            body.burn_end_time_s + body.separation.delay_s
                        )
                discrete_changed = True
            if (
                body.burn_end_time_s is not None
                and t_now >= body.burn_end_time_s - 1e-11
            ):
                body.burn_end_time_s = None
                discrete_changed = True
            due_openings = [
                item for item in body.scheduled_openings if item[0] <= t_now + 1e-11
            ]
            if due_openings:
                body.scheduled_openings = [
                    item for item in body.scheduled_openings if item[0] > t_now + 1e-11
                ]
                for _, ch in sorted(due_openings, key=lambda x: x[0]):
                    open_canopy(body, ch, t_now)
                for tether in active_tethers:
                    if (
                        tether.lower_stage_index in body.stage_indices
                        or tether.upper_stage_index in body.stage_indices
                    ):
                        tether.last_transient_s = t_now
                discrete_changed = True

        # Check scheduled stage separations due at t_now.
        sep_idx = next(
            (
                i
                for i, b in enumerate(bodies)
                if not b.landed
                and b.scheduled_separation_s is not None
                and t_now >= b.scheduled_separation_s - 1e-11
            ),
            None,
        )
        if sep_idx is not None:
            parent_b = bodies[sep_idx]
            children = split_parent_into_children(parent_b, t_now)
            if children is None:
                parent_b.separation = None
                parent_b.scheduled_separation_s = None
                # A parachute can share its height with the separation that just failed.
                if parent_b.apogee_time_s is not None:
                    start_descent(parent_b, t_now)
                continue
            bodies[sep_idx : sep_idx + 1] = children
            # A cord as long as the joined stages is taut from the first instant.
            for tether in active_tethers:
                if tether.is_taut or tether.ruptured:
                    continue
                _, dist0, _, rate0, *_ = _tether_state(
                    tether, bodies, [b.state for b in bodies], t_now, force_taut=True
                )
                if dist0 > tether.config.length_m + 1e-9:
                    catch_cord(tether, t_now, rate0)
            record_snapshot(t_now)
            continue

        if discrete_changed:
            record_snapshot(t_now)

        _, primary_body = _find_body_for_stage(bodies, n_stages - 1)
        if (
            config.flight.terminate_on_apogee
            and primary_body.apogee_time_s is not None
            and not primary_body.scheduled_ignition_s
        ):
            break

        # 4b. Determine next scheduled time bound t_bound.
        t_bound = max_time
        for body in bodies:
            if body.landed:
                continue
            for candidate in (
                body.scheduled_ignition_s,
                body.burn_end_time_s,
                body.scheduled_separation_s,
                *(t_open for t_open, _ in body.scheduled_openings),
            ):
                if candidate is not None and candidate > t_now + 1e-11:
                    t_bound = min(t_bound, candidate)

        # 4c. Determine phase max_step (resolving dynamic tether snatch transients).
        phase_max_step = base_max_step
        snatching = False
        states_now = [b.state for b in bodies]
        for tether in active_tethers:
            if tether.ruptured:
                continue
            _, dist_now, _, rate_now, _, l_i, u_i, *_ = _tether_state(
                tether, bodies, states_now, t_now
            )
            m_l = bodies[l_i].effective_inertia_mass(t_now, float(states_now[l_i][2]))
            m_u = bodies[u_i].effective_inertia_mass(t_now, float(states_now[u_i][2]))
            mu = (
                m_u
                if bodies[l_i].landed
                else m_l
                if bodies[u_i].landed
                else (m_l * m_u) / (m_l + m_u)
            )
            period = 2.0 * pi * sqrt(max(1e-6, mu) / tether.config.stiffness_n_m)
            if tether.is_taut:
                in_transient = (t_now - tether.last_transient_s) <= max(
                    0.5, 12.0 * period
                ) or abs(rate_now) > 0.1
                if in_transient:
                    snatching = True
                    phase_max_step = min(phase_max_step, max(2e-4, period / 24.0))
                    # Choose the step again once this snatch has had time to decay.
                    t_bound = min(t_bound, t_now + max(0.5, 12.0 * period))
                else:
                    phase_max_step = min(phase_max_step, 0.05)
            elif rate_now > 1e-3 and dist_now < tether.config.length_m:
                # Avoid stepping wildly across an imminent taut crossing.
                eta = (tether.config.length_m - dist_now) / rate_now
                if eta < 0.25:
                    phase_max_step = min(phase_max_step, max(1e-3, eta / 2.0, 0.02))

        y0 = np.concatenate([_normalized_state(b.state) for b in bodies])
        n_b = len(bodies)
        lsoda = solver_cls is LSODA and not snatching and t_now >= explicit_until_s
        if explicit_until_s > t_now:
            t_bound = min(t_bound, explicit_until_s)
        window_start, phase_steps = t_now, 0
        solver = (solver_cls if lsoda or solver_cls is not LSODA else RK45)(
            lambda t_eval, y_eval: coupled_rhs(t_eval, y_eval)[0],
            t0=t_now,
            y0=y0,
            t_bound=t_bound,
            rtol=body_rtol_vector(n_b),
            atol=body_atol_vector(n_b),
            max_step=phase_max_step,
            **({"min_step": config.flight.min_time_step} if lsoda else {}),
        )

        while solver.status == "running":
            y_prev = solver.y.copy()
            solver.step()
            t_old, t_step = float(solver.t_old), float(solver.t)
            phase_steps += 1

            event = _detect_earliest_step_event(
                t_old=t_old,
                t_step=t_step,
                y_old=y_prev,
                y_step=solver.y,
                make_interp=solver.dense_output,
                bodies=bodies,
                tethers=active_tethers,
                environment=environment,
                ground=ground,
            )
            if event is not None:
                interp = solver.dense_output()
                ev_time, ev_kind, ev_idx, ev_payload = event
                y_ev = interp(ev_time)
                for i, b in enumerate(bodies):
                    if not b.landed:
                        b.state = _normalized_state(y_ev[13 * i : 13 * (i + 1)])
                t_now = ev_time

                if ev_kind == "ground":
                    landed_body = bodies[ev_idx]
                    record_snapshot(t_now)
                    landed_body.landed = True
                    landed_body.landed_time_s = t_now
                    landed_body.state[3:6] = 0.0
                    landed_body.state[10:13] = 0.0
                    for k in landed_body.stage_indices:
                        stage_landed[k] = True
                elif ev_kind == "apogee":
                    ap_body = bodies[ev_idx]
                    ap_body.apogee_time_s = t_now
                    start_descent(ap_body, t_now)
                    record_snapshot(t_now)
                elif ev_kind == "sep_altitude":
                    s_body = bodies[ev_idx]
                    assert s_body.separation is not None
                    s_body.scheduled_separation_s = t_now + s_body.separation.delay_s
                    record_snapshot(t_now)
                elif ev_kind == "chute_altitude":
                    c_body = bodies[ev_idx]
                    ch = ev_payload
                    c_body.pending_parachutes = [
                        item for item in c_body.pending_parachutes if item is not ch
                    ]
                    schedule_parachute(c_body, ch, t_now)
                    record_snapshot(t_now)
                elif ev_kind == "taut":
                    tether = active_tethers[ev_idx]
                    _, _, _, snatch_rate, *_ = _tether_state(
                        tether,
                        bodies,
                        [b.state for b in bodies],
                        t_now,
                        force_taut=True,
                    )
                    catch_cord(tether, t_now, snatch_rate)
                    record_snapshot(t_now)
                elif ev_kind == "slack":
                    tether = active_tethers[ev_idx]
                    tether.is_taut = False
                    record_snapshot(t_now)
                elif ev_kind == "rupture":
                    tether = active_tethers[ev_idx]
                    # Record peak breaking tension right before severing, then drop immediately to 0.
                    record_snapshot(t_now)
                    if tether.config.breaking_tension_n is not None:
                        tether.max_tension_n = max(
                            tether.max_tension_n,
                            float(tether.config.breaking_tension_n),
                        )
                        tether.max_tension_time_s = t_now
                    last_dist = (
                        tether.samples[-1][2]
                        if tether.samples
                        else tether.config.length_m
                    )
                    last_elong = tether.samples[-1][3] if tether.samples else 0.0
                    last_rate = tether.samples[-1][4] if tether.samples else 0.0
                    tether.ruptured = True
                    tether.is_taut = False
                    tether.rupture_time_s = t_now
                    tether.samples.append(
                        (t_now + 1e-9, 0.0, last_dist, last_elong, last_rate)
                    )
                    record_snapshot(t_now)
                break

            # Ordinary smooth step without state-event crossings.
            for i, b in enumerate(bodies):
                if not b.landed:
                    b.state = _normalized_state(solver.y[13 * i : 13 * (i + 1)])
            t_now = t_step
            passed_peak = any(
                t.is_taut
                and t.samples[-1][4] > 0.0
                and _tether_state(t, bodies, [b.state for b in bodies], t_step)[3] <= 0
                for t in active_tethers
            )
            # Sample intermediate points inside long steps and around each load peak
            # during active snatch transients so extrema are never missed.
            if any(
                t.is_taut and not t.ruptured and (t_step - t.last_transient_s) <= 1.0
                for t in active_tethers
            ) and ((t_step - t_old) > 0.005 or passed_peak):
                interp = solver.dense_output()
                for t_sub in np.linspace(t_old, t_step, 5)[1:-1]:
                    y_sub = interp(float(t_sub))
                    saved = [b.state.copy() for b in bodies]
                    for i, b in enumerate(bodies):
                        if not b.landed:
                            b.state = _normalized_state(y_sub[13 * i : 13 * (i + 1)])
                    record_snapshot(float(t_sub))
                    for i, b in enumerate(bodies):
                        b.state = saved[i]
            record_snapshot(t_now)
            if lsoda and phase_steps % 50 == 0:
                if t_now - window_start < 50 * min(5e-4, 0.3 * phase_max_step):
                    explicit_until_s = t_now + 0.5
                    break
                window_start = t_now

    # A cord whose stages never separated still appears in the results, unloaded.
    connected = {tether.lower_stage_index for tether in active_tethers}
    for idx, stage in enumerate(config.stages[:-1]):
        if idx in connected or stage.separation.tether is None:
            continue
        cord = stage.separation.tether
        distance = abs(cord.upper_attachment_m - cord.lower_attachment_m)
        active_tethers.append(
            _ActiveTether(
                index=len(active_tethers),
                lower_stage_index=idx,
                upper_stage_index=idx + 1,
                name=f"{stage.name} ↔ {config.stages[idx + 1].name}",
                config=cord,
                max_distance_m=distance,
                samples=[
                    (row[0], 0.0, distance, 0.0, 0.0) for row in stage_histories[idx]
                ],
            )
        )
    active_tethers.sort(key=lambda tether: tether.lower_stage_index)

    return _finalize_multistage_result(
        config=config,
        environment=environment,
        primary_rocket=top_rocket,
        stage_histories=stage_histories,
        stage_sep_times=stage_sep_times,
        stage_sep_agl=stage_sep_agl,
        stage_ign_times=stage_ign_times,
        stage_ign_inhibited=stage_ign_inhibited,
        stage_burn_ends=stage_burn_ends,
        stage_chute_events=stage_chute_events,
        stage_landed=stage_landed,
        tethers=active_tethers,
        separations=separations,
        offsets=[
            float(np.linalg.norm(_cdm_offset_between(low, up)))
            for low, up in pairwise(single_rockets)
        ],
        rail_exit_speed_m_s=rail_exit_speed_m_s,
        rail_exit_time_s=rail_exit_time_s,
        primary_canopy_open_s=primary_canopy_open_s,
    )


def _detect_earliest_step_event(
    *,
    t_old: float,
    t_step: float,
    y_old: np.ndarray,
    y_step: np.ndarray,
    make_interp,
    bodies: list[_ActiveBody],
    tethers: list[_ActiveTether],
    environment: Environment,
    ground: GroundSurface | None,
) -> tuple[float, str, int, Any] | None:
    """Scan dense output on [t_old, t_step] only when an event is near crossing."""
    dt = t_step - t_old
    if dt <= 1e-13:
        return None
    n_b = len(bodies)
    elev = float(environment.elevation)

    # Fast endpoint pre-check to skip dense_output() on routine interior steps.
    needs_dense = ground is not None and dt > 0.02
    if not needs_dense:
        for i, body in enumerate(bodies):
            if body.landed:
                continue
            u0 = y_old[13 * i : 13 * (i + 1)]
            u1 = y_step[13 * i : 13 * (i + 1)]
            g0 = _ground_gap(u0, environment, ground)
            g1 = _ground_gap(u1, environment, ground)
            margin_z = max(2.0, (abs(float(u0[5])) + abs(float(u1[5])) + 20.0) * dt)
            if min(g0, g1) <= margin_z:
                needs_dense = True
                break
            if body.apogee_time_s is None and (
                (float(u0[5]) >= 0.0 and float(u1[5]) <= 0.0)
                or min(abs(float(u0[5])), abs(float(u1[5]))) <= 20.0 * dt + 0.5
            ):
                needs_dense = True
                break
            if (
                body.separation is not None
                and body.separation.trigger == "altitude_descent"
                and body.scheduled_separation_s is None
                and body.apogee_time_s is not None
            ):
                tz = elev + float(body.separation.trigger_value)
                if min(abs(float(u0[2]) - tz), abs(float(u1[2]) - tz)) <= margin_z or (
                    (float(u0[2]) - tz) * (float(u1[2]) - tz) <= 0.0
                ):
                    needs_dense = True
                    break
            if body.apogee_time_s is not None:
                for ch in body.pending_parachutes:
                    if isinstance(ch.trigger, (int, float)):
                        tz = elev + float(ch.trigger)
                        if min(
                            abs(float(u0[2]) - tz), abs(float(u1[2]) - tz)
                        ) <= margin_z or (
                            (float(u0[2]) - tz) * (float(u1[2]) - tz) <= 0.0
                        ):
                            needs_dense = True
                            break
                if needs_dense:
                    break
    if not needs_dense and any(not t.ruptured for t in tethers):
        st0 = [_normalized_state(y_old[13 * i : 13 * (i + 1)]) for i in range(n_b)]
        st1 = [_normalized_state(y_step[13 * i : 13 * (i + 1)]) for i in range(n_b)]
        for tet in tethers:
            if tet.ruptured:
                continue
            f0, d0, _, r0, *_ = _tether_state(
                tet, bodies, st0, t_old, force_taut=tet.is_taut
            )
            f1, d1, _, r1, *_ = _tether_state(
                tet, bodies, st1, t_step, force_taut=tet.is_taut
            )
            span_d = (abs(r0) + abs(r1)) * dt + 40.0 * dt * dt + 1e-5
            if not tet.is_taut and d1 > tet.config.length_m:
                needs_dense = True
                break
            if (d0 - tet.config.length_m) * (d1 - tet.config.length_m) <= 0.0 or min(
                abs(d0 - tet.config.length_m), abs(d1 - tet.config.length_m)
            ) <= span_d:
                needs_dense = True
                break
            if (
                tet.is_taut
                and tet.config.breaking_tension_n is not None
                and max(f0, f1) + abs(f1 - f0) * 2.0 + 50.0
                >= float(tet.config.breaking_tension_n)
            ):
                needs_dense = True
                break

    if not needs_dense:
        return None

    interp = make_interp()
    sub_times = np.linspace(t_old, t_step, 9)
    sub_states = [
        [_normalized_state(y_col[13 * i : 13 * (i + 1)]) for i in range(n_b)]
        for y_col in (interp(float(ts)) for ts in sub_times)
    ]

    candidates: list[tuple[float, str, int, Any]] = []

    # 1. Body events: ground contact, apogee, altitude separation, altitude parachute.
    for b_idx, body in enumerate(bodies):
        if body.landed:
            continue
        # Ground contact. A climbing stage can also run into a slope.
        prev_t = float(sub_times[0])
        prev_gap = _ground_gap(sub_states[0][b_idx], environment, ground)
        for s_i in range(1, len(sub_times)):
            cur_t = float(sub_times[s_i])
            cur_u = sub_states[s_i][b_idx]
            cur_gap = _ground_gap(cur_u, environment, ground)
            if prev_gap >= 0.0 and cur_gap < 0.0:
                root = float(
                    brentq(
                        lambda tau, bi=b_idx: _ground_gap(
                            interp(tau)[13 * bi : 13 * (bi + 1)], environment, ground
                        ),
                        prev_t,
                        cur_t,
                        xtol=1e-9,
                    )
                )
                candidates.append((root, "ground", b_idx, None))
                break
            prev_t, prev_gap = cur_t, cur_gap

        # Apogee crossing (vz: >= 0 -> < 0).
        if body.apogee_time_s is None:
            prev_t = float(sub_times[0])
            prev_vz = float(sub_states[0][b_idx][5])
            for s_i in range(1, len(sub_times)):
                cur_t = float(sub_times[s_i])
                cur_vz = float(sub_states[s_i][b_idx][5])
                if prev_vz >= 0.0 and cur_vz < -1e-12:
                    root = float(
                        brentq(
                            lambda tau, bi=b_idx: float(interp(tau)[13 * bi + 5]),
                            prev_t,
                            cur_t,
                            xtol=1e-9,
                        )
                    )
                    candidates.append((root, "apogee", b_idx, None))
                    break
                prev_t, prev_vz = cur_t, cur_vz

        # Descending-altitude separation trigger.
        if (
            body.separation is not None
            and body.separation.trigger == "altitude_descent"
            and body.scheduled_separation_s is None
            and body.apogee_time_s is not None
        ):
            target_z = float(environment.elevation) + float(
                body.separation.trigger_value
            )
            prev_t = float(sub_times[0])
            prev_g = float(sub_states[0][b_idx][2]) - target_z
            for s_i in range(1, len(sub_times)):
                cur_t = float(sub_times[s_i])
                cur_g = float(sub_states[s_i][b_idx][2]) - target_z
                if prev_g >= 0.0 and cur_g < 0.0:
                    root = float(
                        brentq(
                            lambda tau, bi=b_idx, tz=target_z: (
                                float(interp(tau)[13 * bi + 2]) - tz
                            ),
                            prev_t,
                            cur_t,
                            xtol=1e-9,
                        )
                    )
                    candidates.append((root, "sep_altitude", b_idx, None))
                    break
                prev_t, prev_g = cur_t, cur_g

        # Descending-altitude parachute triggers.
        if body.apogee_time_s is not None:
            for ch in body.pending_parachutes:
                if not isinstance(ch.trigger, (int, float)):
                    continue
                target_z = float(environment.elevation) + float(ch.trigger)
                prev_t = float(sub_times[0])
                prev_g = float(sub_states[0][b_idx][2]) - target_z
                for s_i in range(1, len(sub_times)):
                    cur_t = float(sub_times[s_i])
                    cur_g = float(sub_states[s_i][b_idx][2]) - target_z
                    if prev_g >= 0.0 and cur_g < 0.0:
                        root = float(
                            brentq(
                                lambda tau, bi=b_idx, tz=target_z: (
                                    float(interp(tau)[13 * bi + 2]) - tz
                                ),
                                prev_t,
                                cur_t,
                                xtol=1e-9,
                            )
                        )
                        candidates.append((root, "chute_altitude", b_idx, ch))
                        break
                    prev_t, prev_g = cur_t, cur_g

    # 2. Tether events: slack -> taut, taut -> slack, and breaking_tension rupture.
    for t_idx, tether in enumerate(tethers):
        if tether.ruptured:
            continue
        length = float(tether.config.length_m)
        # An event at the very start of the step still counts, a moment later so that
        # time always advances; skipping it would delay it to the next sample.
        earliest = min(t_step, t_old + 1e-9)

        def eval_dist_and_tension(tau: float, ti: int = t_idx, taut_flag: bool = True):
            y_tau = interp(tau)
            st = [_normalized_state(y_tau[13 * i : 13 * (i + 1)]) for i in range(n_b)]
            tens, dist_val, _, rate_val, *_ = _tether_state(
                tethers[ti], bodies, st, tau, force_taut=taut_flag
            )
            return dist_val, tens, rate_val

        if not tether.is_taut:
            prev_t = float(sub_times[0])
            prev_d = (
                _tether_state(tether, bodies, sub_states[0], prev_t, force_taut=False)[
                    1
                ]
                - length
            )
            for s_i in range(1, len(sub_times)):
                cur_t = float(sub_times[s_i])
                _, cur_dist, _, cur_rate, *_ = _tether_state(
                    tether, bodies, sub_states[s_i], cur_t, force_taut=False
                )
                cur_d = cur_dist - length
                # A step may also start just past the free length, right after a slack
                # event; the cord must still catch as soon as the bodies move apart.
                if cur_d > 1e-9 and cur_rate > 0.0:
                    if prev_d >= 0.0:
                        root = min(cur_t, prev_t + 1e-9)
                    else:
                        root = float(
                            brentq(
                                lambda tau, len_m=length: (
                                    eval_dist_and_tension(tau, taut_flag=False)[0]
                                    - len_m
                                ),
                                prev_t,
                                cur_t,
                                xtol=1e-10,
                            )
                        )
                    candidates.append((max(root, earliest), "taut", t_idx, None))
                    break
                prev_t, prev_d = cur_t, cur_d
        else:
            sub_eval = [
                _tether_state(
                    tether,
                    bodies,
                    sub_states[s_i],
                    float(sub_times[s_i]),
                    force_taut=True,
                )
                for s_i in range(len(sub_times))
            ]
            # Check rupture BEFORE slack in case a violent snatch peaks inside the step.
            limit = tether.config.breaking_tension_n
            if (
                limit is not None
                and tether.config.rupture_on_exceed
                and max(ev[0] for ev in sub_eval) >= float(limit)
            ):
                prev_t = float(sub_times[0])
                prev_f = sub_eval[0][0] - float(limit)
                for s_i in range(1, len(sub_times)):
                    cur_t = float(sub_times[s_i])
                    cur_f = sub_eval[s_i][0] - float(limit)
                    if prev_f >= 0.0 or cur_f >= 0.0:
                        if prev_f >= 0.0:  # Damping alone can exceed the limit at once.
                            root = min(cur_t, prev_t + 1e-9)
                        else:
                            root = float(
                                brentq(
                                    lambda tau, lim=float(limit): (
                                        eval_dist_and_tension(tau, taut_flag=True)[1]
                                        - lim
                                    ),
                                    prev_t,
                                    cur_t,
                                    xtol=1e-10,
                                )
                            )
                        candidates.append((max(root, earliest), "rupture", t_idx, None))
                        break
                    prev_t, prev_f = cur_t, cur_f

            # Check taut -> slack crossing.
            prev_t = float(sub_times[0])
            prev_d = sub_eval[0][1] - length
            for s_i in range(1, len(sub_times)):
                cur_t = float(sub_times[s_i])
                _, cur_dist, _, cur_rate, *_ = sub_eval[s_i]
                cur_d = cur_dist - length
                if prev_d >= -1e-9 and cur_d < -1e-8 and cur_rate < 0.0:
                    if prev_d <= 0.0:
                        root = min(cur_t, prev_t + 1e-9)
                    else:
                        root = float(
                            brentq(
                                lambda tau, len_m=length: (
                                    eval_dist_and_tension(tau, taut_flag=True)[0]
                                    - len_m
                                ),
                                prev_t,
                                cur_t,
                                xtol=1e-10,
                            )
                        )
                    candidates.append((max(root, earliest), "slack", t_idx, None))
                    break
                prev_t, prev_d = cur_t, cur_d

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0]


def _recontact_time(
    lower: np.ndarray, upper: np.ndarray, start: float, joined: float
) -> float | None:
    """First time two parted stages are closer than when joined, or None.

    Compares the distance of their tracked points, so side-by-side tumbling stages
    also count: the result means the stages may touch, not that they collide.
    """
    end = min(lower[-1, 0], upper[-1, 0])
    times = upper[(upper[:, 0] > start) & (upper[:, 0] < end), 0]
    if not len(times):
        return None
    gap = np.linalg.norm(
        [
            np.interp(times, lower[:, 0], lower[:, i])
            - np.interp(times, upper[:, 0], upper[:, i])
            for i in (1, 2, 3)
        ],
        axis=0,
    )
    close = np.flatnonzero(gap < joined - 0.02)
    return float(times[close[0]]) if len(close) else None


def _finalize_multistage_result(
    *,
    config: SimulationConfig,
    environment: Environment,
    primary_rocket: Rocket,
    stage_histories: list[list[tuple[float, np.ndarray, np.ndarray, float, float]]],
    stage_sep_times: list[float | None],
    stage_sep_agl: list[float | None],
    stage_ign_times: list[float | None],
    stage_ign_inhibited: list[bool],
    stage_burn_ends: list[float | None],
    stage_chute_events: list[list[StageParachuteEvent]],
    stage_landed: list[bool],
    tethers: list[_ActiveTether],
    separations: list[SeparationSummary],
    offsets: list[float],
    rail_exit_speed_m_s: float | None,
    rail_exit_time_s: float | None,
    primary_canopy_open_s: float | None,
) -> MultiStageResult:
    n_stages = len(config.stages)
    elevation = float(environment.elevation)
    pad_pressure = float(environment.pressure(elevation))

    primary_hist = stage_histories[-1]
    if not primary_hist:
        raise RuntimeError("Multi-stage solver produced an empty primary trajectory.")

    primary_sol = np.array([[t, *u] for t, u, _, _, _ in primary_hist], dtype=float)
    primary_derivs = np.array([d for _, _, d, _, _ in primary_hist], dtype=float)
    primary_mass = np.array([m for _, _, _, m, _ in primary_hist], dtype=float)
    primary_cg = np.array([cg for _, _, _, _, cg in primary_hist], dtype=float)
    if (
        primary_sol.ndim != 2
        or primary_sol.shape[1] != 14
        or not np.isfinite(primary_sol).all()
        or np.any(np.diff(primary_sol[:, 0]) < -1e-12)
    ):
        raise RuntimeError("Multi-stage solver produced an invalid flight solution.")
    # Ensure strictly non-decreasing timestamps.
    primary_sol[:, 0] = np.maximum.accumulate(primary_sol[:, 0])

    all_chutes = [ev for k in range(n_stages) for ev in stage_chute_events[k]]
    all_chutes.sort(key=lambda ev: ev.trigger_time_s)
    primary_chutes = sorted(stage_chute_events[-1], key=lambda ev: ev.trigger_time_s)
    instruments = _compute_primary_instruments(
        primary_sol,
        primary_derivs,
        primary_mass,
        primary_cg,
        primary_canopy_open_s,
        environment,
    )

    extended = _check_weather_bounds(primary_sol, environment)
    stage_tracks: list[tuple[CompiledStageConfig, int, np.ndarray]] = []
    stage_summaries: list[StageFlightSummary] = []

    for idx, stage in enumerate(config.stages):
        hist = stage_histories[idx]
        sol_k = np.array([[t, *u] for t, u, _, _, _ in hist], dtype=float)
        sol_k[:, 0] = np.maximum.accumulate(sol_k[:, 0])
        deriv_k = np.array([d for _, _, d, _, _ in hist], dtype=float)
        mass_k = np.array([m for _, _, _, m, _ in hist], dtype=float)
        _check_weather_bounds(sol_k, environment)
        stage_tracks.append((stage, idx + 1, sol_k[:, :7].copy()))

        speeds_k = np.linalg.norm(sol_k[:, 4:7], axis=1)
        i_spd = int(np.argmax(speeds_k))
        i_top = int(np.argmax(sol_k[:, 3]))
        apogee_reached_k = i_top > 0 and (
            i_top < len(sol_k) - 1 or float(sol_k[-1, 6]) <= 0.0
        )
        apogee_agl_k = float(sol_k[i_top, 3]) - elevation if apogee_reached_k else None
        apogee_t_k = float(sol_k[i_top, 0]) if apogee_reached_k else None

        # Ascent acceleration up to apogee or first parachute trigger of this stage.
        ascent_end_k = min(
            [
                *([apogee_t_k] if apogee_t_k is not None else []),
                *(ev.trigger_time_s for ev in stage_chute_events[idx]),
            ],
            default=float("inf"),
        )
        ascent_mask_k = sol_k[:, 0] <= ascent_end_k
        acc_mag_k = np.linalg.norm(deriv_k[:, 0:3], axis=1)
        max_acc_k = (
            float(np.max(acc_mag_k[ascent_mask_k])) if np.any(ascent_mask_k) else None
        )

        landed_k = stage_landed[idx]
        imp_x = float(sol_k[-1, 1]) if landed_k else None
        imp_y = float(sol_k[-1, 2]) if landed_k else None
        imp_z = float(sol_k[-1, 3]) if landed_k else None
        # Impact speed uses last pre-zeroed velocity when landed.
        if landed_k and len(sol_k) >= 2 and np.linalg.norm(sol_k[-1, 4:7]) == 0.0:
            imp_spd = float(np.linalg.norm(sol_k[-2, 4:7]))
        elif landed_k:
            imp_spd = float(np.linalg.norm(sol_k[-1, 4:7]))
        else:
            imp_spd = None
        imp_lat = imp_lon = None
        if (
            landed_k
            and imp_x is not None
            and imp_y is not None
            and hypot(imp_x, imp_y) <= 10_000
        ):
            imp_lat, imp_lon = coordinates(
                environment.latitude, environment.longitude, imp_x, imp_y
            )
        separated_k = (
            stage_sep_times[idx] is not None
            if idx < n_stages - 1
            else stage_sep_times[idx - 1] is not None
        )
        sep_t_k = (
            stage_sep_times[idx] if idx < n_stages - 1 else stage_sep_times[idx - 1]
        )
        sep_agl_k = stage_sep_agl[idx] if idx < n_stages - 1 else stage_sep_agl[idx - 1]
        stage_summaries.append(
            StageFlightSummary(
                stage_id=stage.id,
                name=stage.name,
                order=idx + 1,
                initial_mass_kg=float(stage_histories[idx][0][3])
                if idx < n_stages - 1
                else float(primary_mass[0]),
                final_mass_kg=float(mass_k[-1]),
                separated=bool(separated_k),
                separation_time_s=sep_t_k,
                separation_altitude_agl_m=sep_agl_k,
                ignition_time_s=stage_ign_times[idx],
                ignition_inhibited=stage_ign_inhibited[idx],
                burn_end_time_s=stage_burn_ends[idx],
                apogee_agl_m=apogee_agl_k,
                apogee_time_s=apogee_t_k,
                max_speed_m_s=float(speeds_k[i_spd]),
                max_speed_time_s=float(sol_k[i_spd, 0]),
                max_acceleration_m_s2=max_acc_k,
                landed=landed_k,
                end_time_s=float(sol_k[-1, 0]),
                impact_x_m=imp_x,
                impact_y_m=imp_y,
                impact_speed_m_s=imp_spd,
                impact_latitude=imp_lat,
                impact_longitude=imp_lon,
                impact_elevation_m=imp_z,
                parachute_events=sorted(
                    stage_chute_events[idx], key=lambda ev: ev.trigger_time_s
                ),
            )
        )

    orders = {stage.id: index for index, stage in enumerate(config.stages)}
    for joint in separations:
        if joint.separated:
            low = orders[joint.lower_stage_id]
            joint.recontact_time_s = _recontact_time(
                stage_tracks[low][2],
                stage_tracks[low + 1][2],
                joint.time_s,
                offsets[low],
            )

    tether_tracks: list[tuple[str, str, str, float, np.ndarray]] = []
    tether_summaries: list[TetherSummary] = []
    for tether in tethers:
        low_id = config.stages[tether.lower_stage_index].id
        up_id = config.stages[tether.upper_stage_index].id
        arr = (
            np.array(tether.samples, dtype=float)
            if tether.samples
            else np.zeros((1, 5), dtype=float)
        )
        arr[:, 0] = np.maximum.accumulate(arr[:, 0])
        tether_tracks.append(
            (low_id, up_id, tether.name, float(tether.config.length_m), arr)
        )
        impulse = float(np.trapezoid(arr[:, 1], arr[:, 0])) if len(arr) >= 2 else 0.0
        strain_pct = 100.0 * tether.max_elongation_m / float(tether.config.length_m)
        safety: float | None = None
        if tether.config.breaking_tension_n is not None and tether.max_tension_n > 1e-9:
            safety = float(tether.config.breaking_tension_n) / tether.max_tension_n
        tether_summaries.append(
            TetherSummary(
                lower_stage_id=low_id,
                upper_stage_id=up_id,
                name=tether.name,
                length_m=tether.config.length_m,
                stiffness_n_m=tether.config.stiffness_n_m,
                damping_ratio=tether.config.damping_ratio,
                first_taut_time_s=tether.first_taut_time_s,
                taut_event_count=tether.taut_event_count,
                max_tension_n=tether.max_tension_n,
                max_tension_time_s=tether.max_tension_time_s,
                max_distance_m=tether.max_distance_m,
                max_elongation_m=tether.max_elongation_m,
                max_strain_pct=strain_pct,
                max_snatch_speed_m_s=tether.max_snatch_speed_m_s,
                total_impulse_n_s=max(0.0, impulse),
                breaking_tension_n=tether.config.breaking_tension_n,
                safety_factor=safety,
                ruptured=tether.ruptured,
                rupture_time_s=tether.rupture_time_s,
            )
        )

    # Primary flight summary (representing full stack -> uppermost stage).
    top_summary = stage_summaries[-1]
    landed_p = top_summary.landed
    apogee_reached_p = top_summary.apogee_agl_m is not None
    t_initial_p = float(primary_sol[0, 0])
    t_final_p = float(primary_sol[-1, 0])
    if landed_p:
        reason = "impact"
    elif apogee_reached_p and config.flight.terminate_on_apogee:
        reason = "apogee"
    elif abs(t_final_p - float(config.flight.max_time)) <= 1e-5:
        reason = "time_limit"
    else:
        reason = "stopped"

    max_alt_asl = float(np.max(primary_sol[:, 3]))
    apogee_asl = (
        elevation + float(top_summary.apogee_agl_m)
        if top_summary.apogee_agl_m is not None
        else None
    )
    apogee_baro = (
        altimeter_height(float(environment.pressure(apogee_asl)), pad_pressure)
        if apogee_asl is not None
        else None
    )
    q_col = instruments[:, 3]
    i_max_q = int(np.argmax(q_col))
    active_burns_start = [t for t in stage_ign_times if t is not None]
    active_burns_end = [t for t in stage_burn_ends if t is not None]

    # Ascent acceleration of primary vehicle.
    ascent_end_p = min(
        [
            *(
                [top_summary.apogee_time_s]
                if top_summary.apogee_time_s is not None
                else []
            ),
            *(ev.trigger_time_s for ev in primary_chutes),
        ],
        default=float("inf"),
    )
    ascent_rows = np.flatnonzero(primary_sol[:, 0] <= ascent_end_p)
    max_acc_p = max_acc_t_p = None
    if len(ascent_rows):
        acc_col = instruments[ascent_rows, 0]
        idx_acc = int(ascent_rows[int(np.argmax(acc_col))])
        max_acc_p = float(instruments[idx_acc, 0])
        max_acc_t_p = float(primary_sol[idx_acc, 0])

    summary_payload: dict[str, Any] = {
        "name": config.flight.name,
        "initial_mass_kg": float(primary_mass[0]),
        "final_mass_kg": float(primary_mass[-1]),
        "initial_center_of_mass_m": float(primary_cg[0]),
        "final_center_of_mass_m": float(primary_cg[-1]),
        "termination_reason": reason,
        "apogee_reached": apogee_reached_p,
        "landed": landed_p,
        "start_time_s": t_initial_p,
        "end_time_s": t_final_p,
        "duration_s": max(0.0, t_final_p - t_initial_p),
        "apogee_asl_m": apogee_asl,
        "apogee_agl_m": top_summary.apogee_agl_m,
        "apogee_barometric_agl_m": apogee_baro,
        "apogee_time_s": top_summary.apogee_time_s,
        "max_altitude_asl_m": max_alt_asl,
        "max_altitude_agl_m": max_alt_asl - elevation,
        "max_speed_m_s": top_summary.max_speed_m_s,
        "max_speed_time_s": top_summary.max_speed_time_s,
        "burn_start_time_s": min(active_burns_start) if active_burns_start else None,
        "burn_end_time_s": max(active_burns_end) if active_burns_end else None,
        "max_q_pa": float(q_col[i_max_q]),
        "max_q_time_s": float(primary_sol[i_max_q, 0]),
        "rail_exit_speed_m_s": rail_exit_speed_m_s,
        "rail_exit_time_s": rail_exit_time_s,
        "max_acceleration_m_s2": max_acc_p,
        "max_acceleration_time_s": max_acc_t_p,
        "impact_x_m": top_summary.impact_x_m,
        "impact_y_m": top_summary.impact_y_m,
        "impact_speed_m_s": top_summary.impact_speed_m_s,
        "ground_model": (
            "terrain"
            if getattr(environment, "uarc_ground", None) is not None
            else "flat"
        ),
        "impact_latitude": top_summary.impact_latitude,
        "impact_longitude": top_summary.impact_longitude,
        "impact_elevation_m": top_summary.impact_elevation_m,
        "weather_extended_below_m": extended if extended > 1e-3 else None,
        "parachute_events": [
            {
                "name": ev.name,
                "trigger_time_s": ev.trigger_time_s,
                "open_time_s": ev.open_time_s,
            }
            for ev in primary_chutes
        ],
        "stages": [s.model_dump(mode="json") for s in stage_summaries],
        "tethers": [t.model_dump(mode="json") for t in tether_summaries],
        "separations": [s.model_dump(mode="json") for s in separations],
    }
    for val in (
        summary_payload["max_altitude_asl_m"],
        summary_payload["max_speed_m_s"],
    ):
        if not isfinite(val):
            raise RuntimeError("Multi-stage solver returned a non-finite summary.")

    validated_summary = FlightSummary.model_validate(summary_payload).model_dump(
        mode="json"
    )
    return MultiStageResult(
        solution=primary_sol,
        derivatives=primary_derivs,
        instruments=instruments,
        summary=validated_summary,
        stage_tracks=stage_tracks,
        tether_tracks=tether_tracks,
        environment=environment,
        primary_rocket=primary_rocket,
    )
