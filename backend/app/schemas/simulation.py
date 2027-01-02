"""Solver settings, assembled simulation inputs, execution records, and results."""

from hashlib import sha256
from math import isclose
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from .analysis import (
    FlightCalibration,
    FlightFit,
    FlightRecord,
    MonteCarloConfig,
    MonteCarloReport,
    SensorSuite,
    SensorSummary,
    TerminationReason,
)
from .common import EngineConfig, NonNegative, Number, Positive, Tolerance
from .environment import EnvironmentConfig
from .ignition import IgnitionConfig, IgnitionReport
from .propulsion import (
    HybridMotorConfig,
    LiquidMotorConfig,
    MassBasedTankConfig,
    MotorConfig,
)
from .recovery import RecoveryReport
from .rocket import RocketConfig, SurfaceConfig
from .staging import (
    CompiledStackConfig,
    CompiledStageConfig,
    SeparationSummary,
    StageFlightSummary,
    TetherSummary,
)


class FlightConfig(EngineConfig):
    rail_length: Positive
    inclination: Number
    heading: Number
    initial_solution: (
        Annotated[tuple[Number, ...], Field(min_length=14, max_length=14)] | None
    ) = None
    terminate_on_apogee: bool = False
    max_time: Positive = 600.0
    # None means no upper step limit; unlike infinity, it round-trips through JSON.
    max_time_step: Positive | None = None
    min_time_step: NonNegative = 0.0
    rtol: Tolerance = 1e-6
    atol: Tolerance | None = None
    time_overshoot: bool = True
    verbose: bool = False
    name: str = "Flight"
    equations_of_motion: Literal["standard"] = "standard"
    ode_solver: Literal["LSODA", "RK23", "RK45", "DOP853", "Radau", "BDF"] = "LSODA"
    simulation_mode: Literal["6 DOF", "3 DOF"] = "6 DOF"
    sensors: SensorSuite | None = Field(default=None, exclude_if=lambda v: v is None)
    monte_carlo: MonteCarloConfig | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    record: FlightRecord | None = Field(default=None, exclude_if=lambda v: v is None)
    ignition: IgnitionConfig | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @field_validator("equations_of_motion", mode="before")
    @classmethod
    def working_equations(cls, value):
        """RocketPy 1.13's solid-motor equations never turn the rocket. Older files
        that chose them fly with the standard ones."""
        return "standard" if value == "solid_propulsion" else value

    @model_validator(mode="after")
    def consistent_flight(self):
        self.heading %= 360
        start = 0.0
        if self.initial_solution is None:
            if not 0 < self.inclination <= 90:
                raise ValueError("Rail launch inclination must be in (0, 90] degrees.")
        else:
            state = self.initial_solution
            if not isclose(sum(v * v for v in state[7:11]), 1, rel_tol=0, abs_tol=1e-6):
                raise ValueError("initial_solution needs a unit attitude quaternion.")
            start = state[0]
        if self.max_time <= start:
            raise ValueError("max_time must be later than the initial simulation time.")
        if self.max_time_step is not None and self.min_time_step > self.max_time_step:
            raise ValueError("min_time_step must not exceed max_time_step.")
        if self.sensors is not None:
            suite = self.sensors
            if self.simulation_mode == "3 DOF" and (
                suite.accelerometer or suite.gyroscope
            ):
                raise ValueError("Body-axis sensors require 6 DOF flight.")
            sample_budget = sum(
                (self.max_time - start) * sensor.sampling_rate_hz + 1
                for sensor in (suite.barometer, suite.accelerometer, suite.gyroscope)
                if sensor is not None
            )
            if sample_budget > 250_000:
                raise ValueError(
                    "Reduce max_time or sensor rates to at most 250000 total samples."
                )
        return self


class SimulationConfig(EngineConfig):
    environment: EnvironmentConfig
    motor: MotorConfig | None
    rocket: RocketConfig
    flight: FlightConfig
    surfaces: list[SurfaceConfig] = Field(default_factory=list)
    tanks: list[MassBasedTankConfig] = Field(default_factory=list)
    stages: Annotated[list[CompiledStageConfig], Field(max_length=4)] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    upper_stacks: Annotated[list[CompiledStackConfig], Field(max_length=2)] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    calibration: FlightCalibration | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @property
    def drag_method(self) -> str:
        """The drag method a fitted drag multiplier belongs to."""
        if self.rocket.su2_drag is not None:
            return "su2"
        if self.rocket.automatic_drag is not None:
            return self.rocket.automatic_drag.model
        return "curve"

    @property
    def thrust_key(self) -> str:
        """Identify the thrust input a fitted thrust multiplier belongs to.

        Runs rename their copy of a thrust file, so only its use is recorded.
        """
        if self.motor is None:
            return sha256(b"").hexdigest()
        source = self.motor.thrust_source
        settings = self.motor.model_copy(
            update={"thrust_source": "file" if isinstance(source, str) else source}
        ).model_dump_json(
            include={
                "motor_type",
                "thrust_source",
                "burn_time",
                "reshape_thrust_curve",
            }
        )
        return sha256(settings.encode()).hexdigest()

    @property
    def fitted_factors(self) -> tuple[float, float]:
        """Drag and thrust multipliers that still match the configured inputs."""
        fitted = self.calibration
        if fitted is None:
            return 1.0, 1.0
        return (
            fitted.drag_factor if fitted.drag_method == self.drag_method else 1.0,
            fitted.thrust_factor if fitted.thrust_key == self.thrust_key else 1.0,
        )

    @model_validator(mode="after")
    def compatible_inputs(self):
        if self.flight.record is not None and (
            self.motor is None
            or self.flight.initial_solution is not None
            or self.environment.atmosphere_type in {"forecast", "ensemble"}
        ):
            raise ValueError(
                "A flight record needs a motor, a rail launch and the weather of that day."
            )
        if (
            self.flight.monte_carlo is not None
            and self.environment.atmosphere_type
            not in {"standard_atmosphere", "custom_atmosphere"}
        ):
            raise ValueError(
                "Monte Carlo requires a local atmosphere or a frozen weather profile."
            )
        needs_tanks = isinstance(self.motor, (LiquidMotorConfig, HybridMotorConfig))
        if needs_tanks and not self.tanks:
            raise ValueError("Liquid and hybrid motors require configured tanks.")
        if not needs_tanks and self.tanks:
            raise ValueError("Tanks are supported only for liquid and hybrid motors.")
        if self.stages:
            if len(self.stages) < 2:
                raise ValueError("Multi-stage simulations require at least two stages.")
            if self.flight.record is not None:
                raise ValueError(
                    "Flight record calibration supports single-stage rockets only."
                )
            if self.stages[0].motor is not None or self.stages[0].tanks:
                raise ValueError(
                    "Stage 1 uses the top-level SimulationConfig motor and tanks."
                )
            for index, stage in enumerate(self.stages[:-1]):
                if stage.separation is None:
                    raise ValueError(
                        "Every non-final stage requires separation settings."
                    )
                active_motor = self.motor if index == 0 else stage.motor
                if stage.separation.trigger == "burnout" and active_motor is None:
                    raise ValueError(
                        "Burnout separation trigger requires an active stage motor."
                    )
            if self.stages[-1].separation is not None:
                raise ValueError("The uppermost stage cannot specify separation.")
            owned = sorted(i for s in self.stages for i in s.parachute_indices)
            if owned != list(range(len(self.rocket.parachutes))) or any(
                len(s.parachute_indices) != len(s.rocket.parachutes)
                for s in self.stages
            ):
                raise ValueError("Every parachute must belong to exactly one stage.")
            expected = list(range(1, len(self.stages) - 1))
            if [s.from_stage_index for s in self.upper_stacks] != expected:
                raise ValueError(
                    "upper_stacks must match intermediate stages 1..N-2 in order."
                )
        elif self.upper_stacks:
            raise ValueError("upper_stacks requires multi-stage configuration.")
        return self


TELEMETRY_COLUMNS = (
    "time_s",
    "x_m",
    "y_m",
    "z_asl_m",
    "vx_m_s",
    "vy_m_s",
    "vz_m_s",
    "e0",
    "e1",
    "e2",
    "e3",
    "w1_rad_s",
    "w2_rad_s",
    "w3_rad_s",
)


# Optional replay channels stored beside the original 14-column solution.
INSTRUMENT_COLUMNS = (
    "acceleration_m_s2",
    "airspeed_m_s",
    "mach",
    "dynamic_pressure_pa",
    "angle_of_attack_deg",
    "mass_kg",
    "center_of_mass_m",
    "ground_clearance_m",
)


class TelemetryQuery(EngineConfig):
    instruments: bool = False
    columns: Annotated[list[str], Field(min_length=1, max_length=14)] = Field(
        default_factory=lambda: ["time_s", "x_m", "y_m", "z_asl_m"]
    )
    start_time: Number | None = None
    end_time: Number | None = None
    max_points: Annotated[int, Field(ge=32, le=10_000)] = 2000

    @field_validator("columns")
    @classmethod
    def known_columns(cls, value):
        if len(set(value)) != len(value) or any(
            v not in TELEMETRY_COLUMNS for v in value
        ):
            raise ValueError("Telemetry columns must be unique known column names.")
        return value

    @model_validator(mode="after")
    def ordered_interval(self):
        if (
            self.start_time is not None
            and self.end_time is not None
            and self.start_time > self.end_time
        ):
            raise ValueError("start_time must not exceed end_time.")
        return self


RunState = Literal[
    "queued",
    "running",
    "cancelling",
    "succeeded",
    "failed",
    "cancelled",
    "timed_out",
    "interrupted",
]


class RunRecord(EngineConfig):
    run_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    state: RunState
    stage: str
    created_at: str
    started_at: str | None
    finished_at: str | None
    worker_pid: Annotated[int, Field(gt=0)] | None
    peak_rss_bytes: Annotated[int, Field(ge=0)]
    error: str | None


class ParachuteEvent(EngineConfig):
    name: str
    trigger_time_s: Number
    open_time_s: Number | None = Field(default=None, exclude_if=lambda v: v is None)


class FlightSummary(EngineConfig):
    name: str
    initial_mass_kg: Positive
    final_mass_kg: Positive
    initial_center_of_mass_m: Number
    final_center_of_mass_m: Number
    termination_reason: TerminationReason
    apogee_reached: bool
    landed: bool
    start_time_s: Number
    end_time_s: Number
    duration_s: NonNegative
    apogee_asl_m: Number | None
    apogee_agl_m: Number | None
    # What a barometric altimeter zeroed on the pad shows: it assumes the standard
    # atmosphere, so it reads low on a warm day. Older results do not have it.
    apogee_barometric_agl_m: Number | None = None
    apogee_time_s: Number | None
    max_altitude_asl_m: Number
    max_altitude_agl_m: Number
    max_speed_m_s: NonNegative
    max_speed_time_s: Number
    burn_start_time_s: Number | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    burn_end_time_s: Number | None = Field(default=None, exclude_if=lambda v: v is None)
    max_q_pa: NonNegative | None = Field(default=None, exclude_if=lambda v: v is None)
    max_q_time_s: Number | None = Field(default=None, exclude_if=lambda v: v is None)
    # None when the flight never left a rail, and in runs saved before this field.
    rail_exit_speed_m_s: NonNegative | None = None
    rail_exit_time_s: Number | None = None
    # Ascent only: parachute opening shock is not modelled.
    max_acceleration_m_s2: NonNegative | None = None
    max_acceleration_time_s: Number | None = None
    impact_x_m: Number | None
    impact_y_m: Number | None
    impact_speed_m_s: NonNegative | None
    ground_model: Literal["flat", "terrain"] = "flat"
    impact_latitude: Number | None = None
    impact_longitude: Number | None = None
    impact_elevation_m: Number | None = None
    # Depth below the lowest weather level, where the air was estimated from it.
    weather_extended_below_m: NonNegative | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    parachute_events: list[ParachuteEvent]
    sensor_samples: list[SensorSummary] = Field(
        default_factory=list, max_length=3, exclude_if=lambda v: not v
    )
    monte_carlo: MonteCarloReport | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    flight_fit: FlightFit | None = Field(default=None, exclude_if=lambda v: v is None)
    ignition: IgnitionReport | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    recovery: RecoveryReport | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    stages: list[StageFlightSummary] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    tethers: list[TetherSummary] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    separations: list[SeparationSummary] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )


class TelemetryResult(EngineConfig):
    columns: list[str]
    data: list[list[Number]]
    total_rows: Annotated[int, Field(ge=0)]
    matched_rows: Annotated[int, Field(ge=0)]
    returned_rows: Annotated[int, Field(ge=0)]
    decimated: bool

    @model_validator(mode="after")
    def consistent_rows(self):
        if not self.returned_rows <= self.matched_rows <= self.total_rows:
            raise ValueError("Invalid telemetry row counts.")
        if len(self.data) != self.returned_rows or any(
            len(row) != len(self.columns) for row in self.data
        ):
            raise ValueError("Telemetry rows must match the declared dimensions.")
        return self
