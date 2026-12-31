"""Multi-stage separation, tether connection, and coupled flight result schemas."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .common import EngineConfig, NonNegative, NonNegativeCurve, Number, Positive
from .propulsion import (
    HybridMotorConfig,
    LiquidMotorConfig,
    MassBasedTankConfig,
    MotorConfig,
)
from .rocket import ParachuteConfig, RocketConfig, SurfaceConfig

StageId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
SeparationTrigger = Literal["burnout", "time", "apogee", "altitude_descent"]

STAGE_TRACK_COLUMNS = (
    "time_s",
    "x_m",
    "y_m",
    "z_asl_m",
    "vx_m_s",
    "vy_m_s",
    "vz_m_s",
)

TETHER_TRACK_COLUMNS = (
    "time_s",
    "tension_n",
    "distance_m",
    "elongation_m",
    "extension_rate_m_s",
)


class StageTetherConfig(EngineConfig):
    """Unilateral viscoelastic cord linking two separated bodies."""

    length_m: Positive = Field(
        description="Unstretched slack cord length between attachment points, m."
    )
    stiffness_n_m: Positive = Field(description="Axial cord stiffness in tension, N/m.")
    damping_ratio: Annotated[Number, Field(ge=0, le=2)] = Field(
        default=0.15,
        description="Dimensionless axial damping ratio relative to critical damping.",
    )
    lower_attachment_m: Number = Field(
        description="Axial attachment station on the lower separated body, m."
    )
    upper_attachment_m: Number = Field(
        description="Axial attachment station on the upper separated body, m."
    )
    breaking_tension_n: Positive | None = Field(
        default=None,
        exclude_if=lambda v: v is None,
        description="Optional minimum breaking strength of the cord, N.",
    )
    rupture_on_exceed: bool = Field(
        default=True,
        description="Sever the tether when tension reaches breaking_tension_n.",
    )

    @model_validator(mode="after")
    def valid_initial_slack(self):
        span = abs(self.upper_attachment_m - self.lower_attachment_m)
        if span > self.length_m + 1e-9:
            raise ValueError(
                "연결줄 자연 길이는 조립 상태의 두 부착점 사이 거리 이상이어야 합니다."
            )
        return self


class EjectionChargeConfig(EngineConfig):
    """Powder charge that shears the pins of a joint and pushes the stages apart."""

    charge_mass_g: Annotated[Positive, Field(le=1000)] = Field(
        default=0.5, description="Powder mass, g."
    )
    bay_diameter_m: Positive = Field(
        description="Inside diameter of the closed bay, m."
    )
    bay_length_m: Positive = Field(
        description="Free length of the bay the gas can fill, m."
    )
    stroke_m: Positive = Field(
        description="Coupler length that must slide out before the gas escapes, m."
    )
    shear_pins: Annotated[int, Field(ge=0, le=64)] = 3
    pin_strength_n: NonNegative = Field(
        default=100.0, description="Single-shear strength of one pin, N."
    )
    friction_n: NonNegative = Field(
        default=20.0, description="Sliding friction of the coupler, N."
    )
    vent_area_mm2: NonNegative = Field(
        default=0.0, description="Total area of holes and gaps the gas leaks from, mm²."
    )
    burn_time_s: Annotated[Number, Field(ge=1e-4, le=1)] = Field(
        default=0.005, description="Time the powder takes to burn, s."
    )
    gas_energy_j_kg: Annotated[Number, Field(ge=1e4, le=2e6)] = Field(
        default=219000.0,
        description="Gas constant times flame temperature of the powder, J/kg.",
    )


class SeparationConfig(EngineConfig):
    """Condition and impulse separating a lower stage from the upper stack."""

    trigger: SeparationTrigger = "burnout"
    trigger_value: NonNegative = Field(
        default=0.0,
        description="Trigger time (s) for 'time' or AGL altitude (m) for 'altitude_descent'.",
    )
    delay_s: NonNegative = Field(
        default=0.0,
        description="Delay between trigger detection and physical separation, s.",
    )
    impulse_n_s: NonNegative = Field(
        default=0.0,
        description="Axial separation impulse applied equally and oppositely, N·s.",
    )
    charge: EjectionChargeConfig | None = Field(
        default=None,
        exclude_if=lambda v: v is None,
        description="Ejection charge that replaces impulse_n_s when present.",
    )
    push_offset_m: NonNegative = Field(
        default=0.0,
        exclude_if=lambda v: not v,
        description="Distance of the separation push from the body axis, m.",
    )
    tether: StageTetherConfig | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def valid_trigger_value(self):
        if self.trigger == "altitude_descent" and self.trigger_value <= 0:
            raise ValueError("하강 고도 분리 조건에는 0보다 큰 AGL 고도를 지정하세요.")
        return self


class StageDesign(EngineConfig):
    """One axial stage ordered from launch booster (1st) to uppermost stage."""

    id: StageId
    name: Annotated[str, Field(min_length=1, max_length=128)]
    separation: SeparationConfig | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    motor: MotorConfig | None = Field(default=None, exclude_if=lambda v: v is None)
    motor_position: Number = 0.0
    tanks: list[MassBasedTankConfig] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    ignition_delay_s: NonNegative = Field(
        default=0.0,
        description="Delay after separation of the stage below before motor ignition, s.",
    )
    max_ignition_tilt_deg: Annotated[Number, Field(gt=0, le=180)] | None = Field(
        default=None,
        exclude_if=lambda v: v is None,
        description="Optional tilt safety gate from vertical inhibiting upper motor ignition, deg.",
    )
    power_off_drag: NonNegativeCurve | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    power_on_drag: NonNegativeCurve | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def valid_stage_tanks(self):
        needs_tanks = isinstance(self.motor, (LiquidMotorConfig, HybridMotorConfig))
        if needs_tanks != bool(self.tanks):
            raise ValueError(
                f"{self.name}: 액체·하이브리드 모터만 탱크 설정이 필요합니다."
            )
        return self


class CompiledStageConfig(EngineConfig):
    """Compiled solver input for one separated stage."""

    id: StageId
    name: Annotated[str, Field(min_length=1, max_length=128)]
    rocket: RocketConfig
    surfaces: list[SurfaceConfig] = Field(default_factory=list)
    motor: MotorConfig | None = None
    tanks: list[MassBasedTankConfig] = Field(default_factory=list)
    separation: SeparationConfig | None = None
    ignition_delay_s: NonNegative = 0.0
    max_ignition_tilt_deg: Annotated[Number, Field(gt=0, le=180)] | None = None
    parachute_indices: list[Annotated[int, Field(ge=0)]] = Field(
        default_factory=list,
        description="Position of each stage parachute in the full rocket's list.",
    )

    @model_validator(mode="after")
    def valid_compiled_tanks(self):
        needs_tanks = isinstance(self.motor, (LiquidMotorConfig, HybridMotorConfig))
        if needs_tanks != bool(self.tanks):
            raise ValueError("Liquid and hybrid stage motors require configured tanks.")
        return self


class CompiledStackConfig(EngineConfig):
    """Compiled intermediate upper sub-stack for 3+ stage vehicles."""

    from_stage_index: Annotated[int, Field(ge=1, le=3)]
    rocket: RocketConfig
    surfaces: list[SurfaceConfig] = Field(default_factory=list)


class StageParachuteEvent(EngineConfig):
    name: str
    trigger_time_s: Number
    open_time_s: Number | None = Field(default=None, exclude_if=lambda v: v is None)


class StageFlightSummary(EngineConfig):
    """Flight metrics for an individual stage across its full trajectory."""

    stage_id: StageId
    name: str
    order: Annotated[int, Field(ge=1)]
    initial_mass_kg: Positive
    final_mass_kg: Positive
    separated: bool
    separation_time_s: Number | None = None
    separation_altitude_agl_m: Number | None = None
    ignition_time_s: Number | None = None
    ignition_inhibited: bool = False
    burn_end_time_s: Number | None = None
    apogee_agl_m: Number | None = None
    apogee_time_s: Number | None = None
    max_speed_m_s: NonNegative
    max_speed_time_s: Number
    max_acceleration_m_s2: NonNegative | None = None
    landed: bool
    end_time_s: Number
    impact_x_m: Number | None = None
    impact_y_m: Number | None = None
    impact_speed_m_s: NonNegative | None = None
    impact_latitude: Number | None = None
    impact_longitude: Number | None = None
    impact_elevation_m: Number | None = None
    parachute_events: list[StageParachuteEvent] = Field(default_factory=list)


class SeparationSummary(EngineConfig):
    """What happened when one joint was commanded to open."""

    lower_stage_id: StageId
    upper_stage_id: StageId
    name: str
    method: Literal["impulse", "charge"]
    separated: bool
    time_s: Number
    impulse_n_s: NonNegative
    relative_speed_m_s: NonNegative
    # Force already opening (+) or closing (-) the joint: air drag, thrust and spin.
    pull_n: Number
    peak_pressure_pa: NonNegative | None = None
    margin: NonNegative | None = Field(
        default=None,
        description="Largest gas force on the closed joint over pins plus friction.",
    )
    stroke_time_s: NonNegative | None = None
    # First time the stages are closer together again than when they were joined.
    recontact_time_s: Number | None = None


class TetherSummary(EngineConfig):
    """Peak loads, stretch, impulse, and rupture summary for one tether."""

    lower_stage_id: StageId
    upper_stage_id: StageId
    name: str
    length_m: Positive
    stiffness_n_m: Positive
    damping_ratio: NonNegative
    first_taut_time_s: Number | None = None
    taut_event_count: Annotated[int, Field(ge=0)] = 0
    max_tension_n: NonNegative = 0.0
    max_tension_time_s: Number | None = None
    max_distance_m: NonNegative = 0.0
    max_elongation_m: NonNegative = 0.0
    max_strain_pct: NonNegative = 0.0
    max_snatch_speed_m_s: NonNegative = 0.0
    total_impulse_n_s: NonNegative = 0.0
    breaking_tension_n: Positive | None = None
    safety_factor: Positive | None = None
    ruptured: bool = False
    rupture_time_s: Number | None = None


class StageTrack(EngineConfig):
    stage_id: StageId
    name: str
    order: Annotated[int, Field(ge=1)]
    columns: list[str]
    data: list[list[Number]]


class TetherTrack(EngineConfig):
    lower_stage_id: StageId
    upper_stage_id: StageId
    name: str
    length_m: Positive
    columns: list[str]
    data: list[list[Number]]


class MultiStageTelemetry(EngineConfig):
    stages: list[StageTrack] = Field(default_factory=list)
    tethers: list[TetherTrack] = Field(default_factory=list)


__all__ = [
    "CompiledStackConfig",
    "EjectionChargeConfig",
    "SeparationSummary",
    "CompiledStageConfig",
    "MultiStageTelemetry",
    "ParachuteConfig",
    "STAGE_TRACK_COLUMNS",
    "SeparationConfig",
    "SeparationTrigger",
    "StageDesign",
    "StageFlightSummary",
    "StageId",
    "StageParachuteEvent",
    "StageTetherConfig",
    "StageTrack",
    "TETHER_TRACK_COLUMNS",
    "TetherSummary",
    "TetherTrack",
]
