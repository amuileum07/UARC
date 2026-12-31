"""Optional, reproducible flight analyses and their bounded result metadata."""

from typing import Annotated, Literal

from pydantic import Field, ValidationInfo, field_validator, model_validator

from .common import EngineConfig, NonNegative, Number, Positive
from .recovery import LandingRegion, RecoveryRecord

Seed = Annotated[int, Field(ge=0, le=2**32 - 1)]
SampleCount = Annotated[int, Field(ge=2, le=500)]
SensorKind = Literal["barometer", "accelerometer", "gyroscope"]
SensorRate = Annotated[int, Field(ge=1, le=1000)]
TerminationReason = Literal["impact", "apogee", "time_limit", "stopped"]
CsvSource = Literal["telemetry", "sensors", "monte_carlo", "tethers", "stages"]


class SensorConfig(EngineConfig):
    """Resolved SI settings. The preset identifies the source, not a live binding."""

    preset_id: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    sampling_rate_hz: SensorRate
    position_m: Number = 0.0
    noise_density: NonNegative | tuple[NonNegative, NonNegative, NonNegative] = 0.0
    noise_bandwidth_hz: Positive | None = None
    noise_rms: NonNegative | None = None
    constant_bias: Number | tuple[Number, Number, Number] = 0.0

    @model_validator(mode="after")
    def independent_noise_inputs(self):
        if self.noise_rms is not None and (
            self.noise_density != 0 or self.noise_bandwidth_hz is not None
        ):
            raise ValueError("Specify either RMS noise or density and bandwidth.")
        return self


class SensorPreset(EngineConfig):
    kind: SensorKind
    manufacturer: str
    model: str
    reference: str
    conditions: str
    url: str
    settings: SensorConfig


class SensorSuite(EngineConfig):
    seed: Seed = 0
    barometer: SensorConfig | None = None
    accelerometer: SensorConfig | None = None
    gyroscope: SensorConfig | None = None

    @field_validator("barometer", "accelerometer", "gyroscope", mode="before")
    @classmethod
    def resolve_preset(cls, value, info: ValidationInfo):
        """Expand shorthand once. Explicit values, including nulls and zeros, win."""
        if isinstance(value, SensorConfig):
            value = value.model_dump()
        if not isinstance(value, dict):
            return value
        settings = dict(value)
        if settings.get("preset_id") is not None:
            from app.sensor_presets import sensor_preset

            preset = sensor_preset(info.field_name, settings["preset_id"])
            defaults = preset.settings.model_dump()
            if "noise_density" in settings and "noise_rms" not in settings:
                defaults["noise_rms"] = None
            settings = defaults | settings
        # A before validator materializes JSON arrays as Python lists. Restore
        # just the two tuple fields without relaxing strict numeric validation.
        if info.mode == "json":
            for key in ("noise_density", "constant_bias"):
                if isinstance(settings.get(key), list):
                    settings[key] = tuple(settings[key])
        return settings

    @model_validator(mode="after")
    def active_sensors(self):
        if not (self.barometer or self.accelerometer or self.gyroscope):
            raise ValueError("Select at least one sensor or disable sensor recording.")
        if self.barometer and (
            isinstance(self.barometer.noise_density, tuple)
            or isinstance(self.barometer.constant_bias, tuple)
        ):
            raise ValueError("Barometer noise and bias must be scalar.")
        for device in (self.accelerometer, self.gyroscope):
            if device and device.noise_rms is not None:
                raise ValueError("Use noise density for the three-axis sensors.")
        return self


class SensorSummary(EngineConfig):
    kind: SensorKind
    sampling_rate_hz: SensorRate
    rows: Annotated[int, Field(ge=0)]


class Dispersion(EngineConfig):
    wind_east_std_m_s: NonNegative = 0.0
    wind_north_std_m_s: NonNegative = 0.0
    mass_std_pct: Annotated[NonNegative, Field(le=100)] = 0.0
    drag_std_pct: Annotated[NonNegative, Field(le=100)] = 0.0


class MeasurementEstimate(EngineConfig):
    filename: Annotated[str, Field(min_length=1, max_length=255)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    observations: Annotated[int, Field(ge=2, le=10000)]
    dispersion: Dispersion


Factor = Annotated[Positive, Field(ge=0.1, le=10)]


class FlightRecord(EngineConfig):
    """The climb of one flight, as read by a barometric altimeter zeroed on the pad."""

    filename: Annotated[str, Field(min_length=1, max_length=255)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    observations: Annotated[int, Field(ge=8)]
    # Seconds from the first metres of climb, then metres; the last row is the apogee.
    climb: Annotated[list[tuple[NonNegative, Number]], Field(min_length=8)] = Field(
        max_length=400
    )
    interval_s: Positive
    recovery: RecoveryRecord | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def rising_time(self):
        times = [t for t, _ in self.climb]
        if any(b <= a for a, b in zip(times, times[1:], strict=False)):
            raise ValueError("Flight record times must increase.")
        if self.climb[-1][1] < 20 or self.climb[-1][1] < max(h for _, h in self.climb):
            raise ValueError("A flight record must end at its apogee, above 20 m.")
        return self

    @property
    def apogee_m(self) -> float:
        return self.climb[-1][1]

    @property
    def apogee_time_s(self) -> float:
        return self.climb[-1][0]


class FlightCalibration(EngineConfig):
    """Multipliers fitted to one record, tied to the inputs they were fitted with."""

    drag_factor: Factor
    thrust_factor: Factor
    drag_std_pct: NonNegative
    thrust_std_pct: NonNegative
    drag_method: Annotated[str, Field(max_length=64)]
    thrust_key: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    filename: Annotated[str, Field(min_length=1, max_length=255)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class FlightFit(EngineConfig):
    """A recorded climb against the flight before and after the fitted multipliers."""

    calibration: FlightCalibration
    measured_apogee_m: Positive
    before_apogee_m: Positive
    after_apogee_m: Positive
    measured_apogee_time_s: Positive
    before_apogee_time_s: Positive
    after_apogee_time_s: Positive
    rms_error_m: NonNegative
    # Time, then altimeter height: recorded, before and after.
    climb: Annotated[
        list[Annotated[list[Number], Field(min_length=4, max_length=4)]],
        Field(max_length=100),
    ]
    notes: list[str]


class MonteCarloConfig(Dispersion):
    """Independent wind offsets and relative standard deviations in percent."""

    samples: SampleCount
    seed: Seed = 0
    thrust_std_pct: Annotated[NonNegative, Field(le=100)] = 0.0
    # Pointing error about each of two perpendicular axes of the rail.
    rail_angle_std_deg: Annotated[NonNegative, Field(le=15)] = 0.0
    parachute_drag_std_pct: Annotated[NonNegative, Field(le=100)] = 0.0
    parachute_delay_std_s: Annotated[NonNegative, Field(le=60)] = 0.0
    independent_parachutes: bool = False
    wind_transition_m: Annotated[NonNegative, Field(le=80000)] = 0.0
    upper_wind_std_m_s: Annotated[NonNegative, Field(le=100)] = 0.0
    # Spread of the separation impulse, or of the gas energy of an ejection charge.
    separation_std_pct: Annotated[NonNegative, Field(le=100)] = Field(
        default=0.0, exclude_if=lambda v: not v
    )
    measurements: MeasurementEstimate | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class MonteCarloDraw(EngineConfig):
    trial: Annotated[int, Field(ge=1)]
    recovery_seed: Seed
    wind_east_offset_m_s: Number
    wind_north_offset_m_s: Number
    mass_factor: Positive
    drag_factor: Positive
    # Defaults keep reports saved before these inputs readable.
    thrust_factor: Positive = 1.0
    rail_tilt_offset_deg: Number = 0.0
    rail_side_offset_deg: Number = 0.0
    parachute_drag_factor: Positive = 1.0
    parachute_delay_offset_s: Number = 0.0
    # Positions in design order, from 1, whose igniter circuit had too little current.
    unopened_parachutes: list[Annotated[int, Field(ge=1)]] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    upper_wind_offset_m_s: (
        Annotated[tuple[Number, Number], Field(strict=False)] | None
    ) = Field(default=None, exclude_if=lambda v: v is None)
    # Subsequent canopies in design order. The first uses the two original fields.
    extra_parachutes: list[Annotated[tuple[Positive, Number], Field(strict=False)]] = (
        Field(default_factory=list, exclude_if=lambda v: not v)
    )
    # One multiplier per joint, from the lowest one.
    separation_factors: list[Positive] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )


class MonteCarloTrial(MonteCarloDraw):
    termination_reason: TerminationReason
    apogee_agl_m: Number | None
    impact_x_m: Number | None
    impact_y_m: Number | None
    weather_extended_below_m: NonNegative | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    # Landing point of every stage in launch order, or null while it is still flying.
    stage_impacts_m: list[
        Annotated[tuple[Number, Number], Field(strict=False)] | None
    ] = Field(default_factory=list, exclude_if=lambda v: not v)
    # Launch order, from 1, of stages whose joint above them failed to open.
    failed_separations: list[Annotated[int, Field(ge=1)]] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )


class Distribution(EngineConfig):
    count: Annotated[int, Field(gt=0)]
    mean: Number
    std: NonNegative
    p05: Number
    p50: Number
    p95: Number


class StageDispersion(EngineConfig):
    """Landing spread of one stage over the same trials as the whole report."""

    stage_id: str
    name: str
    order: Annotated[int, Field(ge=1)]
    # Positions in design order, from 1, of the parachutes this stage carries.
    parachutes: list[Annotated[int, Field(ge=1)]] = Field(default_factory=list)
    impact_x_m: Distribution | None
    impact_y_m: Distribution | None
    impact_distance_m: Distribution | None
    landing_region: LandingRegion | None = None


class MonteCarloReport(EngineConfig):
    settings: MonteCarloConfig
    trials: Annotated[list[MonteCarloTrial], Field(min_length=2, max_length=500)]
    apogee_agl_m: Distribution | None
    impact_x_m: Distribution | None
    impact_y_m: Distribution | None
    impact_distance_m: Distribution | None
    landing_region: LandingRegion | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    stages: list[StageDispersion] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
