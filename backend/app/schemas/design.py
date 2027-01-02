"""Editable rocket designs, mass reports, and design import/export models."""

from itertools import pairwise
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from .aerodynamics import (
    AutomaticDrag,
    DesignFinSection,
    DragIncrements,
    DragReport,
    IncidenceModel,
    Su2Drag,
)
from .analysis import FlightCalibration
from .circuit import Circuit
from .common import (
    EngineConfig,
    Inertia,
    Lateral,
    NonNegative,
    NonNegativeCurve,
    Number,
    Positive,
    _inertia,
)
from .environment import EnvironmentConfig
from .ignition import IgnitionReport
from .propulsion import (
    HybridMotorConfig,
    LiquidMotorConfig,
    MassBasedTankConfig,
    MotorConfig,
)
from .rocket import (
    NoseConeConfig,
    ParachuteConfig,
    RailButtonsConfig,
    SurfaceConfig,
    TailConfig,
    TrapezoidalFinsConfig,
)
from .simulation import FlightConfig, SimulationConfig
from .staging import StageDesign, StageId


class MaterialConfig(EngineConfig):
    name: Annotated[str, Field(min_length=1, max_length=128)]
    density: Positive = Field(description="Bulk kg/m³, surface kg/m², or line kg/m.")
    density_type: Literal["bulk", "surface", "line"] = "bulk"
    catalog_id: Annotated[str, Field(max_length=128)] | None = None


class SurfaceFinishConfig(EngineConfig):
    name: Annotated[str, Field(min_length=1, max_length=128)]
    roughness_m: NonNegative
    roughness_type: Literal["openrocket", "equivalent_sand_grain", "ra"]
    catalog_id: Annotated[str, Field(max_length=128)] | None = None


class DesignComponent(EngineConfig):
    id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
    name: Annotated[str, Field(max_length=128)] = ""
    stage_id: StageId | None = Field(default=None, exclude_if=lambda v: v is None)


class MaterialComponent(DesignComponent):
    material: str
    mass_override: Positive | None = None


class BodyTubeDesign(MaterialComponent):
    component_type: Literal["body_tube"] = "body_tube"
    surface_finish: SurfaceFinishConfig | None = None
    position: Number = Field(
        description="Aft-end axial position; tube extends in +z, m."
    )
    length: Positive
    outer_radius: Positive
    thickness: Positive = Field(
        description="Radial wall thickness, m; radius gives a solid cylinder."
    )

    @model_validator(mode="after")
    def valid_wall(self):
        if self.thickness > self.outer_radius:
            raise ValueError("Tube thickness cannot exceed its outer radius.")
        return self


class FinProfile(EngineConfig):
    """Symmetric chordwise thickness distribution with linear spanwise taper."""

    stations: Annotated[
        list[tuple[Number, NonNegative]], Field(min_length=2, max_length=65)
    ] = Field(
        description="(x/chord from leading edge, thickness / local maximum thickness)."
    )
    tip_ratio: Annotated[Number, Field(ge=0, le=5)] = Field(
        default=1.0, description="Tip / root maximum thickness; varies linearly."
    )

    @model_validator(mode="after")
    def normalized(self):
        x = [s[0] for s in self.stations]
        if x[0] != 0 or x[-1] != 1 or any(a >= b for a, b in pairwise(x)):
            raise ValueError("Fin profile stations must increase from 0 to 1.")
        if abs(max(s[1] for s in self.stations) - 1) > 1e-3:
            raise ValueError("Fin profile thickness must be normalized to 1.")
        return self


class SurfaceDesign(MaterialComponent):
    component_type: Literal["surface"] = "surface"
    surface_finish: SurfaceFinishConfig | None = None
    surface: SurfaceConfig
    thickness: Positive = Field(
        description="Fin plate thickness or radial nose/tail wall thickness, m."
    )
    fin_section: DesignFinSection | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    fin_profile: FinProfile | None = Field(
        default=None,
        exclude_if=lambda v: v is None,
        description="Measured section for mass; thickness is its mid-span maximum.",
    )

    @model_validator(mode="after")
    def valid_geometry(self):
        if isinstance(self.surface.position, tuple):
            raise ValueError(
                "Parametric designs currently use axial surface positions."
            )
        if self.fin_section is not None:
            if not self.surface.surface_type.endswith("_fins"):
                raise ValueError("fin_section applies only to fin surfaces.")
            if self.fin_section not in ("square", "rounded") and not isinstance(
                self.surface, TrapezoidalFinsConfig
            ):
                raise ValueError(
                    "쐐기·육각·에어포일 핀 단면은 사다리꼴 또는 삼각 핀에서만 지원합니다."
                )
        if self.fin_profile is not None and not isinstance(
            self.surface, TrapezoidalFinsConfig
        ):
            raise ValueError("fin_profile applies only to trapezoidal fins.")
        if isinstance(self.surface, NoseConeConfig):
            radius = self.surface.base_radius or self.surface.rocket_radius
            if self.thickness > radius:
                raise ValueError("Nose thickness cannot exceed its base radius.")
        # Up to the larger radius: a solid transition has no bore at either end.
        if isinstance(self.surface, TailConfig) and self.thickness > max(
            self.surface.top_radius, self.surface.bottom_radius
        ):
            raise ValueError("Tail thickness cannot exceed its larger end radius.")
        return self


class MassComponentDesign(DesignComponent):
    """Payload/hardware; use measured intrinsic inertia when available."""

    component_type: Literal["mass"] = "mass"
    position: Number = Field(description="Component CG in rocket coordinates, m.")
    offset_m: Lateral = Field(
        default=(0, 0),
        exclude_if=lambda v: not any(v),
        description="Offset (x, y) of the position reference from the body axis, m.",
    )
    mass: Positive
    radius: NonNegative = 0.0
    length: NonNegative = 0.0
    inertia: Inertia | None = None

    @field_validator("inertia")
    @classmethod
    def physical_tensor(cls, value):
        return _inertia(value, allow_zero=True) if value is not None else None


class CadSolid(EngineConfig):
    filename: Annotated[str, Field(min_length=1, max_length=255)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    source_unit: Literal["mm", "cm", "m", "in"]
    material: str | None = Field(
        default=None,
        exclude_if=lambda v: v is None,
        description="Bulk material of this body; the part material when omitted.",
    )
    step_index: Annotated[int, Field(ge=1, le=128)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    step_volume_m3: Positive | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    vertices_m: Annotated[
        list[tuple[Number, Number, Number]], Field(min_length=4, max_length=10002)
    ]
    faces: Annotated[list[tuple[int, int, int]], Field(min_length=4, max_length=20000)]

    @model_validator(mode="after")
    def valid_indices(self):
        n = len(self.vertices_m)
        if any(i < 0 or i >= n for face in self.faces for i in face):
            raise ValueError("STL triangle references a missing vertex.")
        return self


class CadPartDesign(MaterialComponent):
    """Rigid group of closed solids, mounted by its volume centroid.

    Per-solid materials move the center of mass, never the geometry.
    """

    component_type: Literal["cad"] = "cad"
    solid: CadSolid
    other_solids: Annotated[list[CadSolid], Field(max_length=127)] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    position: Number
    offset_m: Lateral = Field(
        default=(0, 0),
        exclude_if=lambda v: not any(v),
        description="Offset (x, y) of the position reference from the body axis, m.",
    )
    rotation_deg: tuple[Number, Number, Number] = (0, 0, 0)

    @model_validator(mode="after")
    def validate_group(self):
        solids = [self.solid, *self.other_solids]
        if sum(len(s.faces) for s in solids) > 20000:
            raise ValueError("CAD 부품당 삼각형을 20,000개 이하로 줄이세요.")
        if self.other_solids and (
            any(s.sha256 != self.solid.sha256 or s.step_index is None for s in solids)
            or len({s.step_index for s in solids}) != len(solids)
        ):
            raise ValueError("A rigid group needs distinct bodies from one STEP file.")
        return self


class LineDesign(MaterialComponent):
    """Cord/webbing mass at its packed CG; no deployed cord aerodynamic model."""

    component_type: Literal["line"] = "line"
    position: Number
    offset_m: Lateral = Field(
        default=(0, 0),
        exclude_if=lambda v: not any(v),
        description="Offset (x, y) of the position reference from the body axis, m.",
    )
    line_length: Positive = Field(description="Total cord/webbing length, m.")
    packed_radius: NonNegative = 0.0
    packed_length: NonNegative = 0.0


class ParachuteDeployment(ParachuteConfig):
    radius: Positive
    cd_s: Positive | None = Field(
        default=None,
        description="Optional measured Cd*A override; default is Cd*pi*radius².",
    )


class ParachuteDesign(MaterialComponent):
    component_type: Literal["parachute"] = "parachute"
    position: Number = Field(description="Packed parachute CG, m.")
    offset_m: Lateral = Field(
        default=(0, 0),
        exclude_if=lambda v: not any(v),
        description="Offset (x, y) of the position reference from the body axis, m.",
    )
    attachment_position: Number = Field(
        description="Design attachment coordinate only; no attachment-point torque model."
    )
    canopy_area: Positive = Field(
        description="Actual fabric area, m²; independent of projected drag area."
    )
    thickness: Positive = Field(description="Fabric thickness, m.")
    line_mass: NonNegative = 0.0
    line_material: str | None = None
    line_length: NonNegative = Field(
        default=0.0,
        description="Total suspension line length; replaces line_mass when a line material is selected.",
    )
    packed_radius: Positive
    packed_length: Positive
    deployment: ParachuteDeployment


ComponentDesign = Annotated[
    BodyTubeDesign
    | SurfaceDesign
    | MassComponentDesign
    | ParachuteDesign
    | LineDesign
    | CadPartDesign,
    Field(discriminator="component_type"),
]


Anchor = Literal["aft", "center", "fore"]


class JointConfig(EngineConfig):
    """Drive one component pose from another; its own position is then ignored.

    station(component, anchor) = station(target, target_anchor) + gap_m, positive
    toward the nose. offset_m turns by angle_deg about the target's own axis.
    """

    component_id: str
    target_id: str
    joint_type: Literal["fixed", "slider", "revolute"] = "fixed"
    anchor: Anchor = "aft"
    target_anchor: Anchor = "fore"
    gap_m: Number = 0.0
    offset_m: Lateral = (0, 0)
    angle_deg: Number = 0.0
    gap_limits_m: tuple[Number, Number] | None = None
    angle_limits_deg: tuple[Number, Number] | None = None

    @model_validator(mode="after")
    def within_limits(self):
        name = f"{self.component_id} → {self.target_id}"
        for kind, value, limits in (
            ("slider", self.gap_m, self.gap_limits_m),
            ("revolute", self.angle_deg, self.angle_limits_deg),
        ):
            if (self.joint_type == kind) != (limits is not None):
                raise ValueError(
                    f"{name}: 이동 범위는 슬라이더에, 회전 범위는 회전 구속에만 지정하세요."
                )
            if limits is not None and not limits[0] <= value <= limits[1]:
                raise ValueError(
                    f"{name}: 구속 값 {value:g}이(가) 허용 범위 "
                    f"{limits[0]:g}~{limits[1]:g}을(를) 벗어났습니다."
                )
        return self


class MassOverrides(EngineConfig):
    mass: Positive | None = None
    center_of_mass: Number | None = None
    inertia: Inertia | None = None

    @field_validator("inertia")
    @classmethod
    def physical_tensor(cls, value):
        return _inertia(value) if value is not None else None


class StepAirframe(EngineConfig):
    """Import provenance. The editable component parameters drive future runs."""

    filename: Annotated[str, Field(min_length=1, max_length=255)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    axis: tuple[Number, Number, Number]
    origin_m: tuple[Number, Number, Number]
    component_solids: dict[str, list[int]]
    excluded_solids: list[int]
    nose_error_fraction: NonNegative
    notes: list[str]


class GroundStation(EngineConfig):
    """Where the ground station stands and what it is made of. No code path."""

    latitude: Annotated[Number, Field(ge=-90, le=90)]
    longitude: Annotated[Number, Field(ge=-180, le=180)]
    # None takes the elevation of the launch site.
    elevation_m: Annotated[Number, Field(ge=-500, le=9000)] | None = None
    antenna_height_m: Annotated[Number, Field(gt=0, le=100)] = 1.5
    antenna_gain_dbi: Annotated[Number, Field(ge=-20, le=40)] = 2.0
    # Antenna direction, polarization and body losses that nobody has measured.
    loss_db: Annotated[Number, Field(ge=0, le=60)] = 10.0
    circuit: Circuit | None = None


class RocketDesign(EngineConfig):
    """SI units; body stations increase tail to nose, lateral axes are x and y."""

    schema_version: Literal[1] = 1
    step_airframe: StepAirframe | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    circuit: Circuit | None = Field(default=None, exclude_if=lambda v: v is None)
    ground_station: GroundStation | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    name: Annotated[str, Field(min_length=1, max_length=128)]
    materials: Annotated[dict[str, MaterialConfig], Field(max_length=64)] = Field(
        default_factory=dict
    )
    components: Annotated[list[ComponentDesign], Field(max_length=64)] = Field(
        description="May lack an airframe while being edited; a flight needs one."
    )
    stages: Annotated[list[StageDesign], Field(max_length=4)] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    joints: Annotated[list[JointConfig], Field(max_length=64)] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    environment: EnvironmentConfig
    flight: FlightConfig
    motor: MotorConfig | None
    motor_position: Number = 0.0
    tanks: list[MassBasedTankConfig] = Field(default_factory=list)
    power_off_drag: NonNegativeCurve
    power_on_drag: NonNegativeCurve
    automatic_drag: AutomaticDrag | None = None
    su2_drag: Su2Drag | None = Field(default=None, exclude_if=lambda v: v is None)
    angle_of_attack_drag: Literal["auto"] | IncidenceModel = Field(
        default="auto",
        exclude_if=lambda v: v == "auto",
        description="Auto corrects geometry and SU2 baselines only. Manual curves may already include incidence.",
    )
    component_drag: DragIncrements = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    calibration: FlightCalibration | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    rail_buttons: RailButtonsConfig | None = None
    overrides: MassOverrides = Field(default_factory=MassOverrides)

    @property
    def has_airframe(self) -> bool:
        return any(
            isinstance(c, (BodyTubeDesign, SurfaceDesign)) for c in self.components
        )

    @property
    def incidence_model(self) -> IncidenceModel:
        if self.angle_of_attack_drag != "auto":
            return self.angle_of_attack_drag
        if self.automatic_drag is not None or self.su2_drag is not None:
            return "niskanen_v1"
        return "off"

    @model_validator(mode="after")
    def consistent_design(self):
        if self.su2_drag is not None and (
            self.automatic_drag or self.component_drag or not self.step_airframe
        ):
            raise ValueError("SU2 전체 항력은 STEP 설계에서 단독으로 사용하세요.")
        ids = [component.id for component in self.components]
        if len(set(ids)) != len(ids):
            raise ValueError("Component IDs must be unique.")
        for component in self.components:
            if (
                isinstance(component, MaterialComponent)
                and component.material not in self.materials
            ):
                raise ValueError(
                    f"Unknown material for component {component.id}: {component.material}"
                )
            if isinstance(component, MaterialComponent):
                kind = self.materials[component.material].density_type
                allowed = (
                    {"bulk", "surface"}
                    if isinstance(component, ParachuteDesign)
                    else {"line"}
                    if isinstance(component, LineDesign)
                    else {"bulk"}
                )
                if kind not in allowed:
                    raise ValueError(
                        f"Material density type {kind} cannot be used for {component.id}."
                    )
            if isinstance(component, CadPartDesign):
                for solid in (component.solid, *component.other_solids):
                    if solid.material is None:
                        continue
                    entry = self.materials.get(solid.material)
                    if entry is None or entry.density_type != "bulk":
                        raise ValueError(
                            f"{component.id}: 솔리드 재질 {solid.material}은(는) "
                            "설계에 있는 체적 밀도 재질이어야 합니다."
                        )
            if (
                isinstance(component, ParachuteDesign)
                and component.line_material is not None
            ):
                line = self.materials.get(component.line_material)
                if (
                    line is None
                    or line.density_type != "line"
                    or component.line_length <= 0
                ):
                    raise ValueError(
                        "Parachute lines need a line material and positive total length."
                    )
        self._check_joints()
        self._check_stages()
        needs_tanks = isinstance(self.motor, (LiquidMotorConfig, HybridMotorConfig))
        if needs_tanks != bool(self.tanks):
            raise ValueError("Only liquid/hybrid motors require and accept tanks.")
        return self

    def _check_joints(self):
        components = {c.id: c for c in self.components}
        parents = {}
        for joint in self.joints:
            child, target = joint.component_id, joint.target_id
            if child not in components or target not in components:
                raise ValueError(f"구속 {child} → {target}: 없는 부품입니다.")
            name = components[child].name or child
            if child in parents:
                raise ValueError(f"{name}: 부품마다 구속을 하나만 지정하세요.")
            parents[child] = target
            if isinstance(components[child], (BodyTubeDesign, SurfaceDesign)) and (
                any(joint.offset_m) or joint.angle_deg or joint.joint_type == "revolute"
            ):
                raise ValueError(
                    f"{name}: 동체와 공력면은 축 방향으로만 구속할 수 있습니다."
                )
        for child in parents:
            node, seen = child, set()
            while node in parents:
                if node in seen:
                    name = components[child].name or child
                    raise ValueError(f"{name}: 구속이 순환합니다.")
                seen.add(node)
                node = parents[node]

    def _check_stages(self):
        if not self.stages:
            if any(c.stage_id is not None for c in self.components):
                raise ValueError("단일 단 설계에서는 부품의 소속 단을 지정하지 마세요.")
            return
        if len(self.stages) < 2:
            raise ValueError("다단·분리 설계에는 최소 2개 이상의 단이 필요합니다.")
        if self.su2_drag is not None:
            raise ValueError("SU2 전체 항력은 단일 단 STEP 설계에서만 지원합니다.")
        if self.flight.record is not None:
            raise ValueError("비행 기록 자동 보정은 단일 단 로켓에서만 지원합니다.")
        stage_ids = [s.id for s in self.stages]
        if len(set(stage_ids)) != len(stage_ids):
            raise ValueError("단 ID는 중복될 수 없습니다.")
        if self.stages[0].motor is not None or self.stages[0].tanks:
            raise ValueError("1단 모터와 탱크는 기본 모터·추진제 설정에서 지정하세요.")
        for index, stage in enumerate(self.stages[:-1]):
            if stage.separation is None:
                raise ValueError(f"{stage.name}: 분리 조건을 지정하세요.")
            active_motor = self.motor if index == 0 else stage.motor
            if stage.separation.trigger == "burnout" and active_motor is None:
                raise ValueError(
                    f"{stage.name}: 모터가 없는 단은 연소 종료 분리 조건을 사용할 수 없습니다."
                )
        if self.stages[-1].separation is not None:
            raise ValueError(
                f"{self.stages[-1].name}: 최상단에는 추가 분리 조건을 지정할 수 없습니다."
            )
        known = set(stage_ids)
        for component in self.components:
            if component.stage_id not in known:
                name = component.name or component.id
                raise ValueError(
                    f"{name}: 다단 설계에서는 모든 부품의 소속 단을 지정하세요."
                )
        for stage in self.stages:
            if not any(
                c.stage_id == stage.id
                and isinstance(c, (BodyTubeDesign, SurfaceDesign))
                for c in self.components
            ):
                raise ValueError(
                    f"{stage.name}: 각 단에는 동체 또는 공력면 부품이 하나 이상 필요합니다."
                )


class MassProperties(EngineConfig):
    mass_kg: Positive
    center_of_mass_m: Number
    center_of_mass_lateral_m: Lateral = Field(
        default=(0, 0), exclude_if=lambda v: not any(v)
    )
    inertia_kg_m2: Annotated[list[Number], Field(min_length=6, max_length=6)]


class ComponentMassProperties(MassProperties):
    id: str
    name: str
    mass_source: Literal["computed", "measured", "provided"]
    outline_z_radius_m: list[Annotated[list[Number], Field(min_length=2, max_length=2)]]
    effective_length_m: Positive | None
    cad_centroid_m: tuple[Number, Number, Number] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    cad_volume_m3: Positive | None = Field(default=None, exclude_if=lambda v: v is None)
    fin_outline_m: (
        list[Annotated[list[Number], Field(min_length=2, max_length=2)]] | None
    ) = None


class MassPropertySources(EngineConfig):
    mass: Literal["computed", "measured"]
    center_of_mass: Literal["computed", "measured"]
    inertia: Literal["computed", "measured"]


class ResolvedPose(EngineConfig):
    """Component pose computed from a joint, in the fields the editor stores."""

    component_id: str
    position_m: Number
    offset_m: Lateral = (0, 0)
    rotation_deg: tuple[Number, Number, Number] | None = None


class StageMassReport(MassProperties):
    id: StageId
    name: str
    order: Annotated[int, Field(ge=1)]
    component_count: Annotated[int, Field(ge=1)]


class DesignReport(EngineConfig):
    schema_version: Literal[1] = 1
    scope: Literal["airframe_without_motor"]
    coordinate_system: Literal["tail_to_nose"]
    automatic: MassProperties
    effective: MassProperties
    sources: MassPropertySources
    components: list[ComponentMassProperties]
    stages: list[StageMassReport] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    joints: list[ResolvedPose] = Field(default_factory=list, exclude_if=lambda v: not v)
    notes: list[str]
    # Drag and thrust multipliers that flights of this design use.
    fitted_factors: list[Positive] = Field(
        default_factory=lambda: [1.0, 1.0], min_length=2, max_length=2
    )
    aerodynamics: DragReport | None = None


class StabilityPoint(EngineConfig):
    center_of_mass_m: Number
    margin_calibers: Number | None = Field(
        description="(CG - CP) / diameter; positive when the CP is behind the CG."
    )


class StageStabilityReport(EngineConfig):
    stage_id: StageId
    name: str
    order: Annotated[int, Field(ge=1)]
    reference_diameter_m: Positive
    includes_motor: bool
    center_of_pressure_m: Number | None
    lift_slope_per_rad: Number
    ignition: StabilityPoint
    burnout: StabilityPoint
    minimum_margin_calibers: Number | None
    status: Literal["stable", "marginal", "unstable", "undefined"]


class StabilityReport(EngineConfig):
    """Small-angle static margin; undefined without a positive net lift slope."""

    mach: NonNegative
    reference_diameter_m: Positive
    includes_motor: bool
    center_of_pressure_m: Number | None
    lift_slope_per_rad: Number
    ignition: StabilityPoint
    burnout: StabilityPoint
    minimum_margin_calibers: Number | None
    status: Literal["stable", "marginal", "unstable", "undefined"]
    stages: list[StageStabilityReport] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )


class DesignPreview(EngineConfig):
    simulation: SimulationConfig | None = Field(
        description="Flight input; null while the design has no airframe."
    )
    mass_properties: DesignReport
    stability: StabilityReport | None
    stability_error: str = Field(
        default="", description="Why the margin is missing; the preview stays usable."
    )
    ignition: IgnitionReport | None = None


class AssemblyBody(EngineConfig):
    component_id: str
    step_index: int | None = None


class Interference(EngineConfig):
    first: AssemblyBody
    second: AssemblyBody
    volume_m3: Positive = Field(description="Sampled estimate of the shared volume.")
    axial_range_m: tuple[Number, Number]


class AssemblyCheck(EngineConfig):
    tolerance_m: Positive
    bodies: Annotated[int, Field(ge=0)]
    pairs_checked: Annotated[int, Field(ge=0)]
    skipped_components: list[str]
    interferences: list[Interference]


class StepRocketImport(EngineConfig):
    design: RocketDesign
    mass_properties: DesignReport


class SavedDesignRecord(EngineConfig):
    design_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    name: str
    created_at: str


class ImportedFile(EngineConfig):
    path: str
    original_name: str
    size_bytes: Annotated[int, Field(ge=0)]


class OpenRocketOptions(EngineConfig):
    """Explicit UARC simulation settings, not inferred from an OpenRocket flight."""

    environment: EnvironmentConfig
    flight: FlightConfig
    power_off_drag: NonNegativeCurve
    power_on_drag: NonNegativeCurve
    motor: MotorConfig | None = None
    motor_position: Number = 0.0
    tanks: list[MassBasedTankConfig] = Field(default_factory=list)
    parachute_trigger: Literal["apogee"] | NonNegative | None = None


class OpenRocketImport(EngineConfig):
    design: RocketDesign
    warnings: list[str]
