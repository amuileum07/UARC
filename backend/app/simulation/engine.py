"""Assemble validated RocketPy inputs and compute flights without HTTP or storage."""

from collections.abc import Sequence
from copy import copy, deepcopy
from math import (
    atan2,
    ceil,
    cos,
    degrees,
    exp,
    floor,
    hypot,
    isclose,
    isfinite,
    radians,
    sin,
    sqrt,
)
from typing import TYPE_CHECKING, Any

import numpy as np
from rocketpy import (
    Accelerometer,
    AeroSurface,
    Barometer,
    CylindricalTank,
    EllipticalFins,
    Environment,
    Flight,
    Fluid,
    Function,
    GenericMotor,
    Gyroscope,
    HybridMotor,
    LiquidMotor,
    MassBasedTank,
    Motor,
    NoseCone,
    Rocket,
    SolidMotor,
    Tail,
    Tank,
    TrapezoidalFins,
)
from rocketpy.mathutils.vector_matrix import Matrix, Vector

from app.schemas import (
    EnvironmentConfig,
    FlightConfig,
    FlightSummary,
    MassBasedTankConfig,
    MonteCarloDraw,
    MotorConfig,
    NoseConeConfig,
    ParachuteConfig,
    RocketConfig,
    SensorConfig,
    SensorKind,
    SensorSuite,
    SimulationConfig,
    SurfaceConfig,
    TailConfig,
    WeatherLevel,
)
from app.simulation.flight_dynamics import CenteredFlight
from app.terrain import GroundSurface, coordinates

if TYPE_CHECKING:
    from app.avionics.flight import ControlLoop

MOTOR_TYPES = {
    "solid": SolidMotor,
    "liquid": LiquidMotor,
    "hybrid": HybridMotor,
    "generic": GenericMotor,
}


class _BodyAccelerometer(Accelerometer):
    """RocketPy 1.13 adds the rotation terms, which are in the body frame, to the
    inertial acceleration and then turns the sum into the body frame again."""

    def measure(self, time, **kwargs):
        u, u_dot, relative_position = (
            kwargs[key] for key in ("u", "u_dot", "relative_position")
        )
        omega, omega_dot = Vector(u[10:13]), Vector(u_dot[10:13])
        arm = (omega_dot ^ relative_position) + (omega ^ (omega ^ relative_position))
        turned = np.array(u_dot, dtype=float)
        turned[3:6] += [*(Matrix.transformation(u[6:10]) @ arm)]
        kwargs |= {"u_dot": turned, "relative_position": Vector([0, 0, 0])}
        super().measure(time, **kwargs)


SENSOR_TYPES = {
    "barometer": Barometer,
    "accelerometer": _BodyAccelerometer,
    "gyroscope": Gyroscope,
}


class _HaackNoseCone(NoseCone):
    """Continuous sharp Haack profile with a volume-based small-angle CP."""

    def __init__(self, config: NoseConeConfig):
        super().__init__(
            length=config.length,
            kind="vonkarman",
            base_radius=config.base_radius,
            rocket_radius=config.rocket_radius,
        )
        length, radius, coefficient = self.length, self.base_radius, config.haack_c

        def profile(x):
            theta = np.arccos(1 - 2 * np.clip(np.asarray(x) / length, 0, 1))
            squared = (
                theta - np.sin(2 * theta) / 2 + coefficient * np.sin(theta) ** 3
            ) / np.pi
            return radius * np.sqrt(np.maximum(squared, 0))

        self._kind = "haack"
        self.haack_c = coefficient
        self.y_nosecone = Function(profile)
        # Barrowman body-of-revolution CP: L - volume / base_area.
        # The Haack volume is base_area * L * (1/2 + 3*C/16).
        self.k = 0.5 - 3 * coefficient / 16
        self.evaluate_center_of_pressure()
        self.evaluate_nose_shape()


def _limit_reverse_lift(surface: AeroSurface) -> AeroSurface:
    """Measure incidence from the nearer end, so flow along the axis gives no lift.

    RocketPy extends the small-angle slope to 180 degrees, where it would push a
    rocket falling straight tail first sideways with its largest force.
    """
    lift = surface.cl

    def folded(alpha, mach):
        return lift.get_value_opt(min(alpha, np.pi - alpha), mach)

    surface.cl = Function(folded, inputs=lift.get_inputs(), outputs=lift.get_outputs())
    return surface


def build_surface(config: SurfaceConfig) -> AeroSurface:
    if isinstance(config, NoseConeConfig) and config.base_radius is None:
        # RocketPy leaves the profile of such a nose undefined.
        config = config.model_copy(update={"base_radius": config.rocket_radius})
    if isinstance(config, TailConfig) and config.top_radius == config.bottom_radius:
        raise ValueError(
            "트랜지션의 양쪽 반지름이 같습니다. 반지름을 다르게 하거나 원통 동체를 사용하세요."
        )
    if isinstance(config, NoseConeConfig) and config.kind == "haack":
        return _limit_reverse_lift(_HaackNoseCone(config))
    surface_types = {
        "nose": NoseCone,
        "trapezoidal_fins": TrapezoidalFins,
        "elliptical_fins": EllipticalFins,
        "tail": Tail,
    }
    return _limit_reverse_lift(
        surface_types[config.surface_type](
            **config.model_dump(exclude={"surface_type", "position", "haack_c"})
        )
    )


# How far below its lowest level a weather profile may be continued. Forecast
# profiles start at the pad's ground, while the terrain around it can be lower.
# Assuming constant temperature costs under 1% of air density over this depth;
# the wind is the larger unknown, so deeper valleys need a profile that covers them.
WEATHER_EXTENSION_M = 100.0


def _level_below(level: WeatherLevel, environment: Environment) -> WeatherLevel:
    """Continue a profile downwards: hydrostatic pressure, same temperature and wind."""
    altitude = level.altitude_m - WEATHER_EXTENSION_M
    gravity = float(environment.gravity(level.altitude_m - WEATHER_EXTENSION_M / 2))
    scale_height = environment.air_gas_constant * level.temperature_k / gravity
    return level.model_copy(
        update={
            "altitude_m": altitude,
            "pressure_pa": level.pressure_pa * exp(WEATHER_EXTENSION_M / scale_height),
        }
    )


def _wind_layers(
    env: Environment, low: tuple[float, float], high: tuple[float, float], height: float
) -> None:
    """Blend offsets relative to launch altitude. RocketPy passes ASL metres."""

    def component(bottom: float, top: float):
        def offset(z):
            fraction = min(1.0, max(0.0, (z - env.elevation) / height))
            return bottom + fraction * (top - bottom)

        return offset

    env.add_wind_gust(component(low[0], high[0]), component(low[1], high[1]))


def build_environment(config: EnvironmentConfig) -> Environment:
    """Create the selected atmosphere; weather/file errors propagate to the caller."""
    if config.elevation_mode == "terrain":
        if config.terrain is None or config.terrain.reference == "unknown":
            raise ValueError(
                "Automatic launch elevation requires terrain with a known height reference."
            )
        if config.elevation_reference != config.terrain.reference:
            raise ValueError(
                "Automatic launch elevation must use the terrain height reference."
            )
        expected = GroundSurface(config).at(0, 0) + config.pad_height_m
        if not isclose(config.elevation, expected, rel_tol=0, abs_tol=1e-5):
            raise ValueError(
                "Automatic launch elevation must match terrain plus pad height before running."
            )
    env = Environment(
        **config.model_dump(
            include={
                "latitude",
                "longitude",
                "elevation",
                "date",
                "timezone",
                "gravity",
                "datum",
                "max_expected_height",
            }
        )
    )
    if config.weather_profile is not None:
        levels = config.weather_profile.levels
        env.uarc_weather_bounds = (levels[0].altitude_m, levels[-1].altitude_m)
        if config.terrain_mode == "terrain":
            # Interpolation is linear, so the values inside the data do not change.
            levels = [_level_below(levels[0], env), *levels]
        env.set_atmospheric_model(
            type="custom_atmosphere",
            pressure=[[level.altitude_m, level.pressure_pa] for level in levels],
            temperature=[[level.altitude_m, level.temperature_k] for level in levels],
            wind_u=[[level.altitude_m, level.wind_u_m_s] for level in levels],
            wind_v=[[level.altitude_m, level.wind_v_m_s] for level in levels],
        )
    elif config.atmosphere_type != "standard_atmosphere":
        env.set_atmospheric_model(
            type=config.atmosphere_type,
            file=config.atmosphere_file,
            dictionary=config.atmosphere_dictionary,
            pressure=config.pressure,
            temperature=config.temperature,
            wind_u=config.wind_u,
            wind_v=config.wind_v,
            pressure_conversion_factor=config.pressure_conversion_factor,
        )
    if config.atmosphere_type == "ensemble":
        env.select_ensemble_member(config.ensemble_member)
    if local := config.pad_wind:
        correction = (
            local.east_m_s - float(env.wind_velocity_x(env.elevation)),
            local.north_m_s - float(env.wind_velocity_y(env.elevation)),
        )
        _wind_layers(env, correction, (0.0, 0.0), local.blend_height_m)
        if local.change_east_m_s or local.change_north_m_s:
            env.uarc_pad_trend = local
    env.uarc_ground = (
        GroundSurface(config) if config.terrain_mode == "terrain" else None
    )
    return env


def build_tanks(tanks: Sequence[MassBasedTankConfig]) -> list[tuple[Tank, float]]:
    return [
        (
            MassBasedTank(
                name=tank.name,
                geometry=CylindricalTank(
                    radius_function=tank.radius,
                    height=tank.height,
                    spherical_caps=tank.spherical_caps,
                ),
                flux_time=tank.flux_time,
                liquid=Fluid(**tank.liquid.model_dump()),
                gas=Fluid(**tank.gas.model_dump()),
                liquid_mass=tank.liquid_mass,
                gas_mass=tank.gas_mass,
                discretize=tank.discretize,
            ),
            tank.position,
        )
        for tank in tanks
    ]


def build_motor(
    config: MotorConfig, *, tanks: Sequence[tuple[Tank, float]] = ()
) -> Motor:
    """Create caller-defined hardware, including tanks for liquid/hybrid motors."""
    motor = MOTOR_TYPES[config.motor_type](**config.model_dump(exclude={"motor_type"}))
    if isinstance(motor, (LiquidMotor, HybridMotor)):
        if not tanks:
            raise ValueError("Liquid and hybrid motors require configured tanks.")
        for tank, position in tanks:
            motor.add_tank(deepcopy(tank), position)
    elif tanks:
        raise ValueError("Tanks are supported only for liquid and hybrid motors.")
    return motor


def combine_loaded_motors(
    config: RocketConfig,
    loaded_motors: Sequence[tuple[Motor, float]],
) -> RocketConfig:
    """Fold rigid unignited upper motors (dry hardware + t=0 propellant) into a RocketConfig."""
    if not loaded_motors:
        return config
    rocket_csys = 1 if config.coordinate_system_orientation == "tail_to_nose" else -1
    bodies: list[tuple[float, float, float, float, np.ndarray]] = [
        (
            float(config.mass),
            float(config.center_of_mass_lateral_m[0]),
            float(config.center_of_mass_lateral_m[1]),
            float(config.center_of_mass_without_motor),
            np.array((*config.inertia, 0.0, 0.0, 0.0)[:6], dtype=float),
        )
    ]
    for motor, motor_position in loaded_motors:
        factor = rocket_csys * motor._csys
        dry_mass = float(motor.dry_mass)
        if dry_mass > 0:
            z_dry = float(motor.center_of_dry_mass_position) * factor + motor_position
            bodies.append(
                (
                    dry_mass,
                    0.0,
                    0.0,
                    z_dry,
                    np.array(
                        [
                            float(motor.dry_I_11),
                            float(motor.dry_I_22),
                            float(motor.dry_I_33),
                            float(motor.dry_I_12),
                            float(motor.dry_I_13),
                            float(motor.dry_I_23),
                        ],
                        dtype=float,
                    ),
                )
            )
        prop_mass = float(motor.propellant_mass(0))
        if prop_mass > 0:
            z_prop = float(motor.center_of_propellant_mass(0)) * factor + motor_position
            bodies.append(
                (
                    prop_mass,
                    0.0,
                    0.0,
                    z_prop,
                    np.array(
                        [
                            float(motor.propellant_I_11(0)),
                            float(motor.propellant_I_22(0)),
                            float(motor.propellant_I_33(0)),
                            float(motor.propellant_I_12(0)),
                            float(motor.propellant_I_13(0)),
                            float(motor.propellant_I_23(0)),
                        ],
                        dtype=float,
                    ),
                )
            )
    total_mass = sum(item[0] for item in bodies)
    cx = sum(m * x for m, x, _, _, _ in bodies) / total_mass
    cy = sum(m * y for m, _, y, _, _ in bodies) / total_mass
    cz = sum(m * z for m, _, _, z, _ in bodies) / total_mass
    if abs(cx) <= 1e-12:
        cx = 0.0
    if abs(cy) <= 1e-12:
        cy = 0.0
    inertia = np.zeros(6, dtype=float)
    for m, x, y, z, tensor in bodies:
        dx, dy, dz = x - cx, y - cy, z - cz
        inertia += tensor
        inertia += m * np.array(
            [
                dy * dy + dz * dz,
                dx * dx + dz * dz,
                dx * dx + dy * dy,
                -dx * dy,
                -dx * dz,
                -dy * dz,
            ],
            dtype=float,
        )
    return config.model_copy(
        update={
            "mass": float(total_mass),
            "center_of_mass_without_motor": float(cz),
            "center_of_mass_lateral_m": (cx, cy),
            "inertia": tuple(float(v) for v in inertia),
        }
    )


def _offset_dry_mass(rocket: Rocket, lateral: tuple[float, float]) -> None:
    """Shift the dry CG sideways for an off-axis airframe and an axial motor.

    RocketPy combines airframe and motor inertia along z only, so the lateral
    parallel-axis terms are added here. Propellant remains on the body axis.
    """
    motor_mass = rocket.motor.dry_mass
    share = rocket.mass / rocket.dry_mass
    x, y = lateral
    reduced = motor_mass * share
    dz = 0.0
    if motor_mass:
        dz = (
            rocket.center_of_mass_without_motor
            - rocket.motor_center_of_dry_mass_position
        )
    rocket.dry_I_11 += reduced * y * y
    rocket.dry_I_22 += reduced * x * x
    rocket.dry_I_33 += reduced * (x * x + y * y)
    rocket.dry_I_12 -= reduced * x * y
    rocket.dry_I_13 -= reduced * x * dz
    rocket.dry_I_23 -= reduced * y * dz
    rocket.evaluate_inertias()
    rocket.add_cm_eccentricity(x * share, y * share)


def build_rocket(
    motor: Motor | None,
    config: RocketConfig,
    *,
    surfaces: Sequence[tuple[AeroSurface, float | tuple[float, float, float]]] = (),
) -> Rocket:
    """Assemble the body, positioned surfaces, recovery system, and rail buttons.

    Body mass/inertia exclude the entire motor. Surface positions use the rocket
    frame; motor_position locates the motor frame origin. Additional native
    sensors/controllers/air brakes can be attached to the returned Rocket.
    """
    options = config.model_dump(
        exclude={
            "center_of_mass_lateral_m",
            "motor_position",
            "parachutes",
            "rail_buttons",
            "automatic_drag",
            "su2_drag",
            "angle_of_attack_drag",
            "component_drag",
        }
    )
    correct_incidence = config.angle_of_attack_drag == "niskanen_v1"
    if config.su2_drag is not None:
        from app.su2_drag import Su2Function

        options["power_off_drag"] = options["power_on_drag"] = Su2Function(
            config.su2_drag, correct_incidence=correct_incidence
        )
    elif config.automatic_drag is not None:
        from app.aerodynamics import DragFunction

        options["power_off_drag"] = DragFunction(
            config.automatic_drag, powered=False, correct_incidence=correct_incidence
        )
        options["power_on_drag"] = DragFunction(
            config.automatic_drag, powered=True, correct_incidence=correct_incidence
        )
    rocket = Rocket(**options)
    if correct_incidence and config.automatic_drag is None and config.su2_drag is None:
        # Manual opt-in treats each input as a zero-incidence reference. Sample
        # even a multidimensional CSV at zero angles to avoid double counting.
        rocket.power_off_drag_7d = _manual_cd0_drag(rocket.power_off_drag_7d)
        rocket.power_on_drag_7d = _manual_cd0_drag(rocket.power_on_drag_7d)
    elif not correct_incidence:
        rocket.power_off_drag_7d = _flow_directed_drag(rocket.power_off_drag_7d)
        rocket.power_on_drag_7d = _flow_directed_drag(rocket.power_on_drag_7d)
    if config.component_drag:
        from app.component_drag import IncrementModel

        for powered, key in ((False, "power_off_drag_7d"), (True, "power_on_drag_7d")):
            model = IncrementModel(config.component_drag, config.radius, powered)
            if model.curves:
                base = getattr(rocket, key)
                extra = Function(
                    model, inputs=base.get_inputs(), outputs=base.get_outputs()
                )
                setattr(rocket, key, base + extra)
    if motor is not None:
        rocket.add_motor(deepcopy(motor), position=config.motor_position)
    if any(config.center_of_mass_lateral_m):
        # Before surfaces: RocketPy fixes their CP arms when they are added.
        _offset_dry_mass(rocket, config.center_of_mass_lateral_m)
    for surface, position in surfaces:
        rocket.add_surfaces(deepcopy(surface), position)
    for parachute in config.parachutes:
        rocket.add_parachute(**parachute.model_dump())
    if config.rail_buttons is not None:
        rocket.set_rail_buttons(**config.rail_buttons.model_dump())
    return rocket


def _flow_directed_drag(base: Function) -> Function:
    from app.incidence_drag import axial_flow_direction

    def directed(alpha, beta, mach, reynolds, pitch_rate, yaw_rate, roll_rate):
        cd = base(alpha, beta, mach, reynolds, pitch_rate, yaw_rate, roll_rate)
        direction = axial_flow_direction(alpha, beta)
        # A table over angles can already hold negative values for reversed flow.
        return (abs(cd) if direction < 0 else cd) * direction

    return Function(directed, inputs=base.get_inputs(), outputs=base.get_outputs())


def _manual_cd0_drag(base: Function) -> Function:
    from app.incidence_drag import axial_drag_factor

    def corrected(alpha, beta, mach, reynolds, pitch_rate, yaw_rate, roll_rate):
        cd0 = base(0, 0, mach, reynolds, pitch_rate, yaw_rate, roll_rate)
        return cd0 * axial_drag_factor(alpha, beta)

    return Function(corrected, inputs=base.get_inputs(), outputs=base.get_outputs())


def _sample_solution_states(solution: np.ndarray, times: np.ndarray) -> np.ndarray:
    """Interpolate a 14-column solver output and renormalize the attitude quaternion."""
    aligned = solution[:, 1:].copy()
    quaternions = aligned[:, 6:10]
    for index in range(1, len(quaternions)):
        if float(np.dot(quaternions[index - 1], quaternions[index])) < 0:
            quaternions[index] *= -1
    states = np.column_stack(
        [np.interp(times, solution[:, 0], column) for column in aligned.T]
    )
    quaternion = states[:, 6:10]
    norm = np.linalg.norm(quaternion, axis=1, keepdims=True)
    if np.any(norm < 1e-10):
        raise RuntimeError("Sensor attitude is undefined. Reduce the solver step.")
    quaternion /= norm
    return states


def _sample_states(flight: Flight, times: np.ndarray) -> np.ndarray:
    """Interpolate the full solver output and renormalize the attitude quaternion."""
    return _sample_solution_states(flight.solution_array, times)


def _rocketpy_noise(settings: SensorConfig) -> float | tuple[float, ...]:
    """RocketPy multiplies density by sqrt(rate) for independent white samples."""
    rate = settings.sampling_rate_hz
    if settings.noise_rms is not None:
        return settings.noise_rms / sqrt(rate)
    density = settings.noise_density
    if settings.noise_bandwidth_hz is None:
        return density  # Preserve the native convention in existing designs.
    factor = sqrt(settings.noise_bandwidth_hz / rate)
    if isinstance(density, tuple):
        return tuple(axis * factor for axis in density)
    return density * factor


def sensor_readings_from_arrays(
    solution: np.ndarray,
    accel_alpha: np.ndarray,
    rocket: Rocket,
    environment: Environment,
    suite: SensorSuite,
) -> dict[SensorKind, np.ndarray]:
    """Replay a solved 14-column trajectory and 6-column acceleration history through passive sensors."""
    direction = 1 if rocket.coordinate_system_orientation == "tail_to_nose" else -1
    t_initial, t_final = float(solution[0, 0]), float(solution[-1, 0])
    readings = {}
    for kind, settings, sensor in configured_sensors(suite):
        rate = settings.sampling_rate_hz
        station = direction * (settings.position_m - rocket.center_of_dry_mass_position)
        position = Vector(
            [-rocket.cm_eccentricity_x, -rocket.cm_eccentricity_y, station]
        )
        ticks = np.arange(floor(t_initial * rate), ceil(t_final * rate) + 1)
        times = ticks / rate
        times = times[(times >= t_initial) & (times <= t_final)]
        states = _sample_solution_states(solution, times)
        derivatives = np.zeros_like(states)
        if kind == "accelerometer":
            for idx_col, dest in enumerate((3, 4, 5, 10, 11, 12)):
                derivatives[:, dest] = np.interp(
                    times, solution[:, 0], accel_alpha[:, idx_col]
                )
        for time, state, derivative in zip(times, states, derivatives, strict=True):
            sensor.measure(
                time,
                u=state,
                u_dot=derivative,
                relative_position=position,
                environment=environment,
            )
        width = 2 if kind == "barometer" else 4
        values = np.asarray(sensor.measured_data, dtype=float).reshape((-1, width))
        if not np.isfinite(values).all() or not np.array_equal(values[:, 0], times):
            raise RuntimeError(f"RocketPy returned invalid {kind} measurements.")
        readings[kind] = values
    return readings


def configured_sensors(suite: SensorSuite):
    """Build independent seeded instruments for passive replay or live sampling."""
    for index, (kind, sensor_type) in enumerate(SENSOR_TYPES.items()):
        settings = getattr(suite, kind)
        if settings is None:
            continue
        sensor = sensor_type(
            name=kind,
            sampling_rate=settings.sampling_rate_hz,
            constant_bias=settings.constant_bias,
            noise_density=_rocketpy_noise(settings),
            seed=int(np.random.SeedSequence([suite.seed, index]).generate_state(1)[0]),
        )
        yield kind, settings, sensor


def sensor_readings(flight: Flight, suite: SensorSuite) -> dict[SensorKind, np.ndarray]:
    """Replay the solved nominal trajectory through passive RocketPy sensors.

    Sensor nodes inside RocketPy 1.13 can be skipped or repeated across phases.
    Independent clocks here also leave recovery sampling and solver steps intact.
    """
    rocket = flight.rocket
    direction = 1 if rocket.coordinate_system_orientation == "tail_to_nose" else -1
    readings = {}
    for kind, settings, sensor in configured_sensors(suite):
        rate = settings.sampling_rate_hz
        station = direction * (settings.position_m - rocket.center_of_dry_mass_position)
        # Sensors sit on the body axis; RocketPy measures from the dry CG.
        position = Vector(
            [-rocket.cm_eccentricity_x, -rocket.cm_eccentricity_y, station]
        )
        # Filter after division so ticks such as 0.07 * 100 = 7.000...001 survive.
        ticks = np.arange(
            floor(flight.t_initial * rate), ceil(flight.t_final * rate) + 1
        )
        times = ticks / rate
        times = times[(times >= flight.t_initial) & (times <= flight.t_final)]
        states = _sample_states(flight, times)
        # Only the accelerometer consumes these derivative components. Interpolate
        # RocketPy's evaluated accelerations instead of differencing telemetry.
        derivatives = np.zeros_like(states)
        if kind == "accelerometer":
            signals = (
                flight.ax,
                flight.ay,
                flight.az,
                flight.alpha1,
                flight.alpha2,
                flight.alpha3,
            )
            for column, signal in zip((3, 4, 5, 10, 11, 12), signals, strict=True):
                derivatives[:, column] = np.interp(
                    times, signal.x_array, signal.y_array
                )
        for time, state, derivative in zip(times, states, derivatives, strict=True):
            sensor.measure(
                time,
                u=state,
                u_dot=derivative,
                relative_position=position,
                environment=flight.env,
            )
        width = 2 if kind == "barometer" else 4
        values = np.asarray(sensor.measured_data, dtype=float).reshape((-1, width))
        if not np.isfinite(values).all() or not np.array_equal(values[:, 0], times):
            raise RuntimeError(f"RocketPy returned invalid {kind} measurements.")
        readings[kind] = values
    return readings


def _recovery_wind(
    base: type[Flight], env: Environment
) -> tuple[type[Flight], Environment]:
    """Evaluate the optional low-level trend at the solver's actual time.

    RocketPy 1.13 wind functions receive ASL height only. The scoped fraction
    is local to one flight, including solver retries and post-processing.
    """
    trend = env.uarc_pad_trend
    air = copy(env)
    fraction = 0.0

    def offset(change: float):
        def value(z):
            weight = min(1.0, max(0.0, 1 - (z - air.elevation) / trend.blend_height_m))
            return weight * change * fraction

        return value

    air.add_wind_gust(offset(trend.change_east_m_s), offset(trend.change_north_m_s))

    class RecoveryWindFlight(base):
        def u_dot_parachute(self, t, u, post_processing=False):
            nonlocal fraction
            signal, chute = self.parachute_events[0]
            fraction = min(
                1.0, max(0.0, (t - signal - chute.lag) / trend.change_duration_s)
            )
            try:
                return super().u_dot_parachute(t, u, post_processing)
            finally:
                fraction = 0.0

    return RecoveryWindFlight, air


def run_simulation(
    rocket: Rocket,
    environment: Environment,
    config: FlightConfig,
    *,
    bench: "ControlLoop | None" = None,
) -> Flight:
    """Compute a complete Flight object using validated launch/solver settings.

    A rocket copy isolates parachute/sensor histories across runs. Stateful user
    callbacks remain the caller's responsibility; do not mutate a shared
    environment during/after a run. max_time is simulated time, not a timeout.
    """
    options = config.model_dump(
        exclude={"max_time_step", "sensors", "monte_carlo", "record", "ignition"}
    )
    ground = getattr(environment, "uarc_ground", None)
    flight_type = CenteredFlight
    extra = {}
    if ground is not None:
        from app.simulation.terrain_flight import TerrainFlight

        flight_type = TerrainFlight
        extra["ground"] = ground
    if hasattr(environment, "uarc_pad_trend"):
        flight_type, environment = _recovery_wind(flight_type, environment)
    if bench is not None:
        from app.avionics.nodes import bench_flight

        flight_type = bench_flight(flight_type, config, bench)
    step = config.max_time_step if config.max_time_step is not None else float("inf")
    flight = flight_type(
        rocket=deepcopy(rocket),
        environment=environment,
        max_time_step=min(step, 0.05) if ground is not None else step,
        **options,
        **extra,
    )
    solution = np.asarray(flight.solution_array, dtype=float)
    if (
        solution.ndim != 2
        or solution.shape[1] != 14
        or len(solution) == 0
        or not np.isfinite(solution).all()
        or np.any(np.diff(solution[:, 0]) < 0)
    ):
        raise RuntimeError("RocketPy returned an invalid flight solution.")
    bounds = getattr(environment, "uarc_weather_bounds", None)
    extended = _weather_extension(flight)
    if ground is not None and extended > WEATHER_EXTENSION_M + 1e-3:
        raise RuntimeError(
            f"로켓이 기상 자료의 가장 낮은 고도 ({bounds[0]:.0f} m)보다 {extended:.0f} m 아래까지 내려갔습니다. "
            f"{WEATHER_EXTENSION_M:.0f} m 아래까지만 추정합니다. 더 낮은 고도부터 시작하는 기상 파일을 사용하세요."
        )
    if bounds is not None and (
        (ground is None and extended > 1e-3)
        or np.max(solution[:, 3]) > bounds[1] + 1e-3
    ):
        raise RuntimeError(
            f"비행이 기상 자료의 고도 범위 ({bounds[0]:.0f}~{bounds[1]:.0f} m)를 벗어났습니다. "
            "범위 밖으로 외삽한 결과는 저장하지 않습니다."
        )
    return flight


def _weather_extension(flight: Flight) -> float:
    """Deepest point of the flight below the applied weather data, m; 0 if covered."""
    bounds = getattr(flight.env, "uarc_weather_bounds", None)
    if bounds is None:
        return 0.0
    return max(0.0, bounds[0] - float(np.min(flight.solution_array[:, 3])))


def _result_number(value: Any) -> float:
    number = float(value)
    if not isfinite(number):
        raise RuntimeError("RocketPy returned a non-finite result.")
    return number


def _rail_exit(flight: Flight) -> dict[str, float]:
    """Ground speed when the upper rail button leaves the rail.

    A flight resumed from a given state has no rail phase, although RocketPy
    records its start as the exit.
    """
    left_rail = len(flight.out_of_rail_state) > 1
    if not left_rail or flight.out_of_rail_time <= flight.t_initial:
        return {}
    return {
        "rail_exit_speed_m_s": _result_number(
            np.linalg.norm(flight.out_of_rail_state[3:6])
        ),
        "rail_exit_time_s": _result_number(flight.out_of_rail_time),
    }


def _ascent_acceleration(flight: Flight) -> dict[str, float]:
    """Largest inertial acceleration up to apogee or the first parachute."""
    ends = [float(time) for time, _ in flight.parachute_events]
    if len(flight.apogee_state) > 1:
        ends.append(float(flight.apogee_time))
    history = np.asarray(flight.acceleration.source, dtype=float)
    ascent = history[history[:, 0] <= min(ends, default=np.inf)]
    if not len(ascent):
        return {}
    time, peak = ascent[np.argmax(ascent[:, 1])]
    return {
        "max_acceleration_m_s2": _result_number(peak),
        "max_acceleration_time_s": _result_number(time),
    }


def flight_instruments(flight: Flight) -> np.ndarray:
    """Nominal replay channels in INSTRUMENT_COLUMNS order on the raw time grid."""
    rows = flight.solution_array
    times = rows[:, 0]
    ground = getattr(flight.env, "uarc_ground", None)
    clearance = rows[:, 3] - flight.env.elevation
    if ground is not None:
        clearance = np.array([z - ground.at(x, y) for x, y, z in rows[:, 1:4]])

    def history(signal: Function) -> np.ndarray:
        source = np.asarray(signal.source)
        if np.array_equal(source[:, 0], times):
            return source[:, 1]
        return np.interp(times, source[:, 0], source[:, 1])

    airspeed = history(flight.free_stream_speed)
    trend = getattr(flight.env, "uarc_pad_trend", None)
    if trend is not None and flight.parachute_events:
        # RocketPy samples the static wind outside u_dot_parachute. Restore
        # the same height/time blend used during recovery for the readouts.
        signal, chute = flight.parachute_events[0]
        weight = np.clip((times - signal - chute.lag) / trend.change_duration_s, 0, 1)
        weight *= np.clip(
            1 - (rows[:, 3] - flight.env.elevation) / trend.blend_height_m, 0, 1
        )
        airspeed = np.sqrt(
            (history(flight.stream_velocity_x) + weight * trend.change_east_m_s) ** 2
            + (history(flight.stream_velocity_y) + weight * trend.change_north_m_s) ** 2
            + rows[:, 6] ** 2
        )

    # Mass functions can be constant, tabulated, or callables on scalar times.
    rocket = flight.rocket
    values = np.column_stack(
        (
            history(flight.acceleration),
            airspeed,
            airspeed / history(flight.speed_of_sound),
            0.5 * history(flight.density) * airspeed**2,
            history(flight.angle_of_attack),
            [rocket.total_mass(t) for t in times],
            [rocket.center_of_mass(t) for t in times],
            clearance,
        )
    )
    if not np.isfinite(values).all():
        raise RuntimeError("Non-finite flight instrument history.")
    return values


def altimeter_height(pressure: float, pad_pressure: float) -> float:
    """Height shown by an altimeter that assumes ISA and is zeroed on the pad, m."""

    def standard(value: float) -> float:
        if value >= 22632.06:
            return 44330.77 * (1 - (value / 101325) ** 0.190263)
        return 11000 + 6341.62 * float(np.log(22632.06 / value))

    return standard(pressure) - standard(pad_pressure)


def summarize_flight(flight: Flight, *, loads: bool = True) -> dict[str, Any]:
    """Extract JSON-compatible metrics for the simulated interval only.

    Missing apogee/impact events are None, not RocketPy's zero sentinels. ASL
    refers to sea level; AGL is relative to the environment's launch elevation.
    ``loads=False`` skips acceleration, which evaluates the whole flight again.
    """
    apogee_reached = len(flight.apogee_state) > 1
    landed = len(flight.impact_state) > 1
    if landed:
        reason = "impact"
    elif apogee_reached and flight.terminate_on_apogee:
        reason = "apogee"
    elif np.isclose(flight.t_final, flight.max_time, rtol=0, atol=1e-6):
        reason = "time_limit"
    else:
        reason = "stopped"
    solution = np.asarray(flight.solution_array, dtype=float)
    maximum_altitude = _result_number(np.max(solution[:, 3]))
    extended = _weather_extension(flight)
    summary = {
        "name": flight.name,
        "initial_mass_kg": _result_number(flight.rocket.total_mass(flight.t_initial)),
        "final_mass_kg": _result_number(flight.rocket.total_mass(flight.t_final)),
        "initial_center_of_mass_m": _result_number(
            flight.rocket.center_of_mass(flight.t_initial)
        ),
        "final_center_of_mass_m": _result_number(
            flight.rocket.center_of_mass(flight.t_final)
        ),
        "termination_reason": reason,
        "apogee_reached": apogee_reached,
        "landed": landed,
        "start_time_s": _result_number(flight.t_initial),
        "end_time_s": _result_number(flight.t_final),
        "duration_s": _result_number(flight.t_final - flight.t_initial),
        "apogee_asl_m": _result_number(flight.apogee) if apogee_reached else None,
        "apogee_agl_m": _result_number(flight.apogee - flight.env.elevation)
        if apogee_reached
        else None,
        "apogee_barometric_agl_m": _result_number(
            altimeter_height(
                float(flight.env.pressure(flight.apogee)),
                float(flight.env.pressure(flight.env.elevation)),
            )
        )
        if apogee_reached
        else None,
        "apogee_time_s": _result_number(flight.apogee_time) if apogee_reached else None,
        "max_altitude_asl_m": maximum_altitude,
        "max_altitude_agl_m": _result_number(maximum_altitude - flight.env.elevation),
        "max_speed_m_s": _result_number(flight.max_speed),
        "max_speed_time_s": _result_number(flight.max_speed_time),
        **_rail_exit(flight),
        **(_ascent_acceleration(flight) if loads else {}),
        "impact_x_m": _result_number(flight.x_impact) if landed else None,
        "impact_y_m": _result_number(flight.y_impact) if landed else None,
        "impact_speed_m_s": _result_number(np.linalg.norm(flight.impact_state[3:6]))
        if landed
        else None,
        "ground_model": "terrain"
        if getattr(flight.env, "uarc_ground", None)
        else "flat",
        "impact_elevation_m": _result_number(flight.impact_state[2])
        if landed
        else None,
        "weather_extended_below_m": extended if extended > 1e-3 else None,
        "parachute_events": [
            {
                "name": parachute.name,
                "trigger_time_s": _result_number(time),
                "open_time_s": _result_number(time + parachute.lag),
            }
            for time, parachute in flight.parachute_events
        ],
    }
    if landed and np.hypot(flight.x_impact, flight.y_impact) <= 10_000:
        latitude, longitude = coordinates(
            flight.env.latitude,
            flight.env.longitude,
            flight.x_impact,
            flight.y_impact,
        )
        summary.update(impact_latitude=latitude, impact_longitude=longitude)
    return FlightSummary.model_validate(summary).model_dump(mode="json")


def sample_flight(flight: FlightConfig, draw: MonteCarloDraw) -> FlightConfig:
    """Point the rail along a sampled direction near the configured one.

    The two offsets rotate the rail within its vertical plane and sideways, so a
    vertical rail tilts equally in every direction. Changing inclination and
    heading separately would tilt it along one line only.
    """
    tilt, side = radians(draw.rail_tilt_offset_deg), radians(draw.rail_side_offset_deg)
    angle = hypot(tilt, side)
    if not angle or flight.initial_solution is not None:
        return flight
    inclination, heading = radians(flight.inclination), radians(flight.heading)
    up, level = sin(inclination), cos(inclination)
    forward = cos(angle) * level - sin(angle) * tilt / angle * up
    vertical = cos(angle) * up + sin(angle) * tilt / angle * level
    right = sin(angle) * side / angle
    return FlightConfig.model_validate(
        {
            **flight.model_dump(),
            "inclination": degrees(atan2(vertical, hypot(forward, right))),
            "heading": degrees(heading + atan2(right, forward)),
        }
    )


def _scale_thrust(config: MotorConfig, factor: float) -> MotorConfig:
    """Scale the thrust curve as used, after file loading, reshaping and clipping."""
    nominal = MOTOR_TYPES[config.motor_type](
        **config.model_dump(exclude={"motor_type"})
    )
    curve = [(float(t), float(f) * factor) for t, f in nominal.thrust.source]
    return type(config).model_validate(
        {
            **config.model_dump(),
            "thrust_source": curve,
            "burn_time": (curve[0][0], curve[-1][0]),
            "reshape_thrust_curve": False,
        }
    )


def sampled_canopies(
    parachutes: Sequence[ParachuteConfig], draw: MonteCarloDraw
) -> dict[int, ParachuteConfig]:
    """Opening canopies by design index; independent draws follow the design order."""
    canopies = {}
    for i, chute in enumerate(parachutes):
        if i + 1 in draw.unopened_parachutes:
            continue
        factor, delay = draw.parachute_drag_factor, draw.parachute_delay_offset_s
        if i and draw.extra_parachutes:
            factor, delay = draw.extra_parachutes[i - 1]
        canopies[i] = chute.model_copy(
            update={"cd_s": chute.cd_s * factor, "lag": max(0.0, chute.lag + delay)}
        )
    return canopies


def sample_parachutes(body: RocketConfig, draw: MonteCarloDraw) -> RocketConfig:
    """Shared by default. Independent draws follow the original design order."""
    return body.model_copy(
        update={"parachutes": list(sampled_canopies(body.parachutes, draw).values())}
    )


def build_simulation(
    config: SimulationConfig, *, draw: MonteCarloDraw | None = None
) -> tuple[Rocket, Environment]:
    """Build all runtime objects locally; only the config crosses processes."""
    surfaces = [
        (build_surface(surface), surface.position) for surface in config.surfaces
    ]
    motor_config = config.motor
    drag_factor, thrust_factor = config.fitted_factors
    if draw is not None:
        drag_factor *= draw.drag_factor
        thrust_factor *= draw.thrust_factor
    if motor_config is not None and thrust_factor != 1:
        motor_config = _scale_thrust(motor_config, thrust_factor)
    motor = (
        build_motor(motor_config, tanks=build_tanks(config.tanks))
        if motor_config is not None
        else None
    )
    body = config.rocket
    if draw is not None and draw.mass_factor != 1:
        # Preserve the airframe mass distribution. Motor and propellant stay fixed.
        body = RocketConfig.model_validate(
            {
                **body.model_dump(),
                "mass": body.mass * draw.mass_factor,
                "inertia": tuple(value * draw.mass_factor for value in body.inertia),
            }
        )
    if draw is not None:
        body = sample_parachutes(body, draw)
    rocket = build_rocket(motor, body, surfaces=surfaces)
    if drag_factor != 1:
        # Apply to the fully resolved functions, including CSV and automatic Cd.
        rocket.power_off_drag_7d *= drag_factor
        rocket.power_on_drag_7d *= drag_factor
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
    return rocket, environment
