"""Recovery observations and comparable positions, all relative to the launch pad."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .common import EngineConfig, NonNegative, Number, Positive

# 40 minutes at the importer's 5 Hz.
MAX_SAMPLES = 12000

Position = Annotated[tuple[Number, Number], Field(strict=False)]


class RecoveryRecord(EngineConfig):
    """Synchronized clocks in seconds. Missing coordinates do not erase altimetry."""

    reference: Literal["barometric", "geometric"] = "barometric"
    heights: Annotated[
        list[tuple[Number, Number]], Field(min_length=2, max_length=MAX_SAMPLES)
    ]
    fixes: Annotated[list[tuple[Number, Number, Number]], Field(max_length=MAX_SAMPLES)]
    triggers: dict[str, Number] = Field(default_factory=dict, max_length=32)
    openings: dict[str, Number] = Field(default_factory=dict, max_length=32)
    descent_mass_kg: Positive | None = None

    @model_validator(mode="after")
    def consistent(self):
        for samples in (self.heights, self.fixes):
            if any(a[0] >= b[0] for a, b in zip(samples, samples[1:], strict=False)):
                raise ValueError("Recovery times must increase.")
        for name, time in (self.triggers | self.openings).items():
            if not name.strip() or len(name) > 128:
                raise ValueError("Invalid parachute name.")
            if time < self.triggers.get(name, time):
                raise ValueError("Opening precedes the parachute signal.")
        return self


class RecoveryBand(EngineConfig):
    upper_m: Number
    lower_m: Number
    observed_s: Positive
    predicted_s: Positive
    position_error_m: NonNegative | None
    # Ground-track velocity difference, not a direct anemometer reading.
    drift_residual_m_s: Position | None


class RecoveryStage(EngineConfig):
    name: str
    signal_s: Number
    open_s: Number
    measured_signal_s: Number | None
    measured_open_s: Number | None
    assumed_cd_s_m2: Positive
    estimated_cd_s_m2: Positive | None
    observed_sink_m_s: Positive | None
    predicted_sink_m_s: Positive | None
    bands: int
    # First two eligible bands train a time ratio. These MAEs use later bands only.
    validation_bands: int
    nominal_mae_s: NonNegative | None
    scaled_mae_s: NonNegative | None


class RecoveryUpdate(EngineConfig):
    gate_m: Positive
    observed_height_m: Number
    observation_s: Number
    observed_xy_m: Position
    predicted_xy_m: Position
    sink_time_factor: Positive
    drift_residual_m_s: Position
    # Only scored after an independent later observation is available.
    target_height_m: Number
    lead_s: Positive
    baseline_error_m: NonNegative
    position_only_error_m: NonNegative
    # Present only if GPS drift changed the forecast after a canopy opened.
    stage_reset_error_m: NonNegative | None = None
    updated_error_m: NonNegative


class RecoveryReport(EngineConfig):
    reference: Literal["barometric", "geometric"]
    status: Literal["touchdown_inferred", "partial", "no_fix"]
    last_fix_s: Number | None
    last_height_m: Number | None
    target_xy_m: Position | None
    predicted_xy_m: Position | None
    landing_error_m: NonNegative | None
    same_height_error_m: NonNegative | None
    latest_landing_xy_m: Position | None
    latest_uses_post_open_drift: bool = False
    # A forecast left the terrain data, so at least one update is missing.
    outside_terrain: bool = False
    apogee_error_xy_m: NonNegative | None
    gaps: int
    rejected_fixes: int
    bands: list[RecoveryBand]
    stages: list[RecoveryStage]
    updates: list[RecoveryUpdate]


class LandingRegion(EngineConfig):
    """A joint 2-D empirical probability disk around the median landing point."""

    center_m: Position
    count: Annotated[int, Field(ge=2)]
    radius50_m: NonNegative
    radius90_m: NonNegative
    radius95_m: NonNegative
