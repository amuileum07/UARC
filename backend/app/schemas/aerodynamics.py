"""Serializable inputs and diagnostics for independent preliminary Cd0 models."""

from itertools import pairwise
from math import isclose
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .common import EngineConfig, NonNegative, Number, Positive


class ComponentDrag(EngineConfig):
    """Fixed-configuration incremental drag on the CFD reference area."""

    filename: Annotated[str, Field(min_length=1, max_length=255)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    reference_area_m2: Positive
    phase: Literal["both", "power_off"] = "both"
    mach_delta_cd: Annotated[
        list[tuple[NonNegative, NonNegative]], Field(min_length=2, max_length=256)
    ]

    @model_validator(mode="after")
    def ordered_mach(self):
        if any(a[0] >= b[0] for a, b in pairwise(self.mach_delta_cd)):
            raise ValueError("Component drag Mach values must strictly increase.")
        return self


DragIncrements = Annotated[list[ComponentDrag], Field(max_length=8)]
IncidenceModel = Literal["off", "niskanen_v1"]


DragModel = Literal["subsonic_v1", "subsonic_v2", "transonic_v1", "compressible_v1"]
# Models that add fin edges, fin-body interference and launch guides.
DETAILED_MODELS = ("subsonic_v2", "transonic_v1")


class LaunchGuide(EngineConfig):
    """Identical external launch guides, each in undisturbed flow."""

    kind: Literal["rail_button", "launch_lug"] = "rail_button"
    count: Annotated[int, Field(ge=1, le=8)] = 2
    diameter_m: Positive = Field(description="Button or outer lug diameter, m.")
    height_m: Positive | None = Field(
        default=None,
        exclude_if=lambda v: v is None,
        description="Rail button height above the body, m.",
    )

    @model_validator(mode="after")
    def button_height(self):
        if (self.kind == "rail_button") != (self.height_m is not None):
            raise ValueError(
                "Rail buttons need a height above the body; launch lugs have none."
            )
        return self


class AutomaticDrag(EngineConfig):
    model: DragModel = "subsonic_v1"
    launch_guide: LaunchGuide | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def supported_guide(self):
        if self.launch_guide is not None and self.model not in DETAILED_MODELS:
            raise ValueError("Launch guide drag requires subsonic_v2 or transonic_v1.")
        return self


MeshLevel = Literal["preview", "standard", "fine"]
BodyLayers = Literal["off", "SA", "SST"]
FinSection = Literal["square", "double_wedge", "hexagonal"]
# Recognized shapes. "airfoil" has curved faces; "beveled" is any other symmetric
# faceted section. The SU2 mesher needs one of the three FinSection shapes.
DesignFinSection = Literal[
    "square", "rounded", "double_wedge", "hexagonal", "airfoil", "beveled"
]
MachPoint = Annotated[Number, Field(ge=0.05, le=3)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class DragSurface(EngineConfig):
    component_id: str
    kind: Literal["body", "fin"]
    length_m: Positive
    wetted_area_m2: Positive
    form_factor: Annotated[Number, Field(ge=1)]
    roughness_m: NonNegative = 0.0
    edge_cd: NonNegative = Field(
        default=0.0,
        exclude_if=lambda v: v == 0,
        description="Blunt fin edge pressure Cd on the reference area at Mach 0.",
    )
    covered_ratio: NonNegative = Field(
        default=0.0,
        exclude_if=lambda v: v == 0,
        description="Fin planform area inside the body / exposed area.",
    )

    @model_validator(mode="after")
    def small_roughness(self):
        if self.roughness_m >= self.length_m / 100:
            raise ValueError("Equivalent sand-grain roughness must be below L/100.")
        return self


class Su2Options(EngineConfig):
    mach: Annotated[list[MachPoint], Field(min_length=2, max_length=16)] = Field(
        default_factory=lambda: [0.05, 0.1, 0.3, 0.5]
    )
    level: MeshLevel = "standard"
    iterations: Annotated[int, Field(ge=400, le=10000)] = 1500
    fin_section: FinSection | None = Field(default=None, exclude_if=lambda v: v is None)
    body_layers: BodyLayers = Field(default="off", exclude_if=lambda v: v == "off")

    @model_validator(mode="after")
    def valid_points(self):
        if any(a >= b for a, b in pairwise(self.mach)):
            raise ValueError("마하수는 중복 없이 오름차순으로 입력하세요.")
        return self


class BodySolution(EngineConfig):
    """Separate body convergence record and signed contributions on πR²."""

    iterations: Annotated[int, Field(ge=300, le=10000)]
    log_rms_density: Annotated[Number, Field(le=-4.5)]
    residual_drop: Annotated[Number, Field(ge=1.5)]
    cd_range: NonNegative
    raw_cd: Positive
    max_y_plus: Annotated[Positive, Field(lt=5)]
    pressure_cd: Number
    base_cd: Number
    original_base_cd: Number
    original_pressure_cd: Number
    fin_pressure_cd: Number

    @model_validator(mode="after")
    def stable(self):
        if self.cd_range > 0.005 * self.raw_cd:
            raise ValueError("SU2 축대칭 동체 항력이 수렴하지 않았습니다.")
        return self


class Su2Sample(EngineConfig):
    mach: MachPoint
    reynolds_diameter: Positive
    cd: Positive
    cd_pressure: NonNegative | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    skin_friction: NonNegative | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    iterations: Annotated[int, Field(ge=300, le=10000)]
    cd_range: NonNegative
    log_rms_density: Number
    residual_drop: Number
    body_solution: BodySolution | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def stable(self):
        body = self.body_solution
        if body and (
            self.cd_pressure is None
            or not isclose(
                self.cd_pressure, body.pressure_cd + body.fin_pressure_cd, abs_tol=1e-6
            )
        ):
            raise ValueError("SU2 동체와 핀의 압력 항력 합이 일치하지 않습니다.")
        if (self.cd_pressure is None) != (self.skin_friction is None) or (
            self.cd_pressure is not None
            and not isclose(
                self.cd,
                self.cd_pressure + self.skin_friction,
                rel_tol=1e-6,
                abs_tol=1e-6,
            )
        ):
            raise ValueError(
                f"Mach {self.mach:g}에서 SU2 압력·마찰 항력 합이 전체 Cd와 일치하지 않습니다."
            )
        if (
            self.log_rms_density > -4.5
            or self.residual_drop < 1.5
            or self.cd_range > 0.005 * self.cd
        ):
            raise ValueError(
                f"Mach {self.mach:g}에서 SU2 수렴 기준 미달입니다. 격자나 반복 한도를 조정하세요."
            )
        return self


class Su2Drag(EngineConfig):
    """Absolute zero-incidence drag, common to both thrust phases (no jet)."""

    model: Literal["su2_rans_sa_v1", "su2_rans_body_v1"] = "su2_rans_sa_v1"
    body_layers: BodyLayers = Field(default="off", exclude_if=lambda v: v == "off")
    body_mesh_sha256: Digest | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    body_cells: Annotated[int, Field(gt=0)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    step_sha256: Digest
    geometry_sha256: Digest
    mesh_sha256: Digest
    solver_version: Annotated[str, Field(min_length=1, max_length=64)]
    gmsh_version: Annotated[str, Field(min_length=1, max_length=64)]
    min_sicn: Positive
    level: MeshLevel
    fin_section: FinSection = Field(
        default="square", exclude_if=lambda v: v == "square"
    )
    reference_area_m2: Positive
    sectors: Annotated[int, Field(ge=6, le=32)]
    nodes: Annotated[int, Field(gt=0)]
    cells: Annotated[int, Field(gt=0)]
    surfaces: Annotated[list[DragSurface], Field(max_length=64)] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    samples: Annotated[list[Su2Sample], Field(min_length=2, max_length=16)]

    @model_validator(mode="after")
    def valid_points(self):
        layered = self.body_layers != "off"
        if (
            (self.model == "su2_rans_body_v1") != layered
            or (self.body_mesh_sha256 is not None) != layered
            or (self.body_cells is not None) != layered
            or (layered and not self.surfaces)
            or any((s.body_solution is not None) != layered for s in self.samples)
        ):
            raise ValueError(
                "SU2 벽면 격자·난류 모델과 동체 수렴 기록이 일치하지 않습니다."
            )
        if any(a.mach >= b.mach for a, b in pairwise(self.samples)):
            raise ValueError("SU2 마하수 표가 올바르지 않습니다.")
        if self.surfaces and any(s.cd_pressure is None for s in self.samples):
            raise ValueError("SU2 표면 마찰 보정에는 압력 항력 분해값이 필요합니다.")
        return self


class DragFin(EngineConfig):
    """Sharp symmetric double wedge, maximum thickness at half chord, SI units."""

    count: Annotated[int, Field(ge=3, le=4)]
    root_chord_m: Positive
    tip_chord_m: Positive
    span_m: Positive
    thickness_m: Positive
    midchord_sweep_deg: Annotated[Number, Field(ge=-10, le=10)]

    @model_validator(mode="after")
    def thin_section(self):
        if self.thickness_m / min(self.root_chord_m, self.tip_chord_m) > 0.05:
            raise ValueError(
                "Compressible Cd0 requires fin thickness/chord ≤ 0.05 everywhere."
            )
        area = (self.root_chord_m + self.tip_chord_m) * self.span_m / 2
        # The same similarity parameter as app.compressible_drag.sonic_parameter.
        ratio = self.thickness_m * self.span_m / area
        parameter = 2 * self.span_m**2 / area * ratio ** (1 / 3)
        # Eq. 4-35's fitted sonic coefficient becomes negative below this value;
        # reject the fit's nonphysical tail rather than silently clipping drag.
        if parameter <= 0.0308 / 6.08:
            raise ValueError(
                "Fin aspect ratio is outside the positive sonic-thickness correlation; use a measured drag curve."
            )
        return self


class SupersonicPressure(EngineConfig):
    mach: Annotated[Number, Field(ge=1.2, le=3)]
    nose: NonNegative
    fins: NonNegative


class CompressibleGeometry(EngineConfig):
    nose_length_m: Positive
    fins: Annotated[list[DragFin], Field(max_length=63)]
    pressure: Annotated[list[SupersonicPressure], Field(min_length=2, max_length=128)]

    @model_validator(mode="after")
    def ordered_pressure(self):
        machs = [row.mach for row in self.pressure]
        if (
            machs[0] != 1.2
            or machs[-1] != 3
            or any(b <= a for a, b in zip(machs, machs[1:], strict=False))
        ):
            raise ValueError(
                "Supersonic pressure samples must increase from Mach 1.2 to 3."
            )
        return self


class TransonicGeometry(EngineConfig):
    """Wave-drag Cd on the reference area; see app/transonic_drag.py."""

    nose_wave_cd: NonNegative = Field(description="At the Mach 1.05 peak.")
    fin_wave_cd: NonNegative = Field(description="At Mach 1 and above.")
    boattail_wave_cd: NonNegative = Field(description="At Mach 1.05 and above.")


class DragGeometry(EngineConfig):
    model: DragModel = "subsonic_v1"
    reference_radius_m: Positive
    body_length_m: Positive
    nozzle_radius_m: NonNegative = 0.0
    base_radius_m: Positive | None = Field(
        default=None,
        exclude_if=lambda v: v is None,
        description="Equivalent base radius when it differs from the reference, m.",
    )
    shoulder_cd: NonNegative = Field(
        default=0.0,
        exclude_if=lambda v: v == 0,
        description="Pressure Cd of forward-facing diameter increases.",
    )
    launch_guide_cd: NonNegative = Field(
        default=0.0,
        exclude_if=lambda v: v == 0,
        description="Launch guide Cd on the reference area at Mach 0.",
    )
    surfaces: Annotated[list[DragSurface], Field(min_length=1, max_length=64)]
    compressible: CompressibleGeometry | None = None
    transonic: TransonicGeometry | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def valid_base(self):
        base = self.base_radius_m or self.reference_radius_m
        if base > self.reference_radius_m * (1 + 1e-9):
            raise ValueError("The body base cannot exceed the reference radius.")
        if self.nozzle_radius_m >= base:
            raise ValueError("The nozzle exit must be smaller than the body base.")
        if not any(surface.kind == "body" for surface in self.surfaces):
            raise ValueError("Automatic drag requires a body surface.")
        if self.model not in DETAILED_MODELS and (
            self.launch_guide_cd
            or any(s.edge_cd or s.covered_ratio for s in self.surfaces)
        ):
            raise ValueError(
                "Fin edge and launch guide terms require subsonic_v2 or transonic_v1."
            )
        if (self.model == "transonic_v1") != (self.transonic is not None):
            raise ValueError("Transonic terms are required only for transonic_v1.")
        if self.model == "compressible_v1" and (
            self.base_radius_m is not None or self.shoulder_cd
        ):
            raise ValueError("compressible_v1 requires a constant body diameter.")
        if (self.model == "compressible_v1") != (self.compressible is not None):
            raise ValueError(
                "Compressible geometry is required only for compressible_v1."
            )
        if self.compressible is not None:
            fineness = self.compressible.nose_length_m / (2 * self.reference_radius_m)
            if (
                not 3 - 1e-9 <= fineness <= 10 + 1e-9
                or self.compressible.nose_length_m >= self.body_length_m
            ):
                raise ValueError(
                    "Compressible Cd0 needs conical nose length/diameter 3–10 and a tube."
                )
        return self


class DragSample(EngineConfig):
    mach: NonNegative
    cp_m: Number | None = Field(default=None, exclude_if=lambda v: v is None)
    lift_slope_per_rad: Number | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    reynolds_diameter: NonNegative
    skin_friction: NonNegative | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    form: NonNegative | None = Field(default=None, exclude_if=lambda v: v is None)
    boattail_pressure: NonNegative = Field(default=0.0, exclude_if=lambda v: v == 0)
    base_off: NonNegative | None = Field(default=None, exclude_if=lambda v: v is None)
    base_on: NonNegative | None = Field(default=None, exclude_if=lambda v: v is None)
    total_off: NonNegative
    total_on: NonNegative
    nose_pressure: NonNegative = 0.0
    fin_pressure: NonNegative = 0.0
    interference: NonNegative = Field(default=0.0, exclude_if=lambda v: v == 0)
    launch_guide: NonNegative = Field(default=0.0, exclude_if=lambda v: v == 0)
    component_off: NonNegative = Field(default=0.0, exclude_if=lambda v: v == 0)
    component_on: NonNegative = Field(default=0.0, exclude_if=lambda v: v == 0)


class DragReport(EngineConfig):
    model: Literal[
        "subsonic_v1",
        "subsonic_v2",
        "transonic_v1",
        "compressible_v1",
        "su2_rans_sa_v1",
        "su2_rans_body_v1",
    ] = "subsonic_v1"
    reference_area_m2: Positive
    reference_temperature_k: Positive
    reference_pressure_pa: Positive
    max_mach: Positive
    samples: list[DragSample]
    notes: list[str]
