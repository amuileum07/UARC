"""Convert a whole STEP into editable UARC components and a flight preview."""

import json
from pathlib import Path

from app.design import compile_design
from app.importers.airframe import Airframe, recognize
from app.importers.step import read_step
from app.schemas.aerodynamics import AutomaticDrag
from app.schemas.design import (
    BodyTubeDesign,
    CadPartDesign,
    DesignReport,
    MassOverrides,
    RocketDesign,
    StepAirframe,
    StepRocketImport,
    SurfaceDesign,
)
from app.schemas.rocket import NoseConeConfig, TailConfig
from app.storage import MAX_PAYLOAD_BYTES


def _convert(
    template: RocketDesign, airframe: Airframe, filename: str, digest: str
) -> RocketDesign:
    design = template.model_copy(deep=True)
    design.name = Path(filename).stem[:128]
    design.components = [
        c
        for c in design.components
        if not isinstance(c, (BodyTubeDesign, SurfaceDesign, CadPartDesign))
    ]
    kept = {c.id for c in design.components}
    design.joints = [j for j in design.joints if {j.component_id, j.target_id} <= kept]
    design.component_drag = []
    design.calibration = None
    design.su2_drag = None
    design.overrides = MassOverrides()
    design.automatic_drag = AutomaticDrag()
    notes = [
        "외형·벽 두께는 단면 근사값입니다. 재질은 기존 설계에서 가져왔습니다. 각 부품의 밀도와 두께를 확인하세요.",
        "기존 동체·공력면·CAD 부품, 질량 보정값과 추가 항력표를 교체합니다. 탑재물·회수계·회로·발사 조건은 기존 값을 유지합니다.",
    ]
    if airframe.excluded:
        notes.append(
            "미분류 내부 솔리드는 질량 계산에서 제외했습니다. 탑재물과 모터의 질량 및 위치를 확인하세요."
        )
    if design.motor is not None:
        motor = design.motor
        sign = (
            1
            if motor.coordinate_system_orientation == "nozzle_to_combustion_chamber"
            else -1
        )
        design.motor_position = -sign * motor.nozzle_position
        notes.append(
            "기존 모터의 노즐 출구를 동체 후단에 맞췄습니다. 추력 곡선과 장착 위치를 확인하세요."
        )
    else:
        notes.append("기존 설계에 모터가 없습니다. 비행 전에 모터를 선택하세요.")
    stock = {}
    for part in template.components:
        if isinstance(part, BodyTubeDesign):
            stock.setdefault("body", part.material)
        if isinstance(part, SurfaceDesign):
            if isinstance(part.surface, NoseConeConfig):
                stock.setdefault("nose", part.material)
            elif part.surface.surface_type.endswith("_fins"):
                stock.setdefault("fins", part.material)
    default = next(
        (m for m, item in design.materials.items() if item.density_type == "bulk"),
        None,
    )
    if default is None:
        raise ValueError(
            "STEP을 변환하려면 설계에 체적 밀도 재질이 필요합니다. 재질을 먼저 추가하세요."
        )
    fallback = stock.get("body", default)
    ids = {c.id for c in design.components}
    mapping = {}

    def assign(key, solids):
        name = key
        i = 1
        while name in ids:
            i += 1
            name = f"{key}-{i}"
        ids.add(name)
        mapping[name] = solids
        return name

    for i, tube in enumerate(airframe.tubes, 1):
        design.components.append(
            BodyTubeDesign(
                id=assign(f"body-{i}", [tube.solid]),
                name=f"동체 {i}",
                material=fallback,
                position=tube.start,
                length=tube.end - tube.start,
                outer_radius=tube.radius,
                thickness=tube.wall,
            )
        )
    i = 0
    for cone in airframe.frusta:
        boattail = cone.start == 0 and cone.aft_radius < cone.fore_radius
        i += not boattail
        design.components.append(
            SurfaceDesign(
                id=assign("boattail" if boattail else f"transition-{i}", [cone.solid]),
                name="보트테일" if boattail else f"트랜지션 {i}",
                material=fallback,
                thickness=cone.wall,
                surface=TailConfig(
                    position=cone.end,
                    length=cone.end - cone.start,
                    top_radius=cone.fore_radius,
                    bottom_radius=cone.aft_radius,
                    rocket_radius=max(cone.fore_radius, cone.aft_radius),
                ),
            )
        )
    if airframe.frusta:
        notes.append(
            "직경 변화 구간을 원뿔대로 변환했습니다. 압력 항력은 간이 추정이며 풍동·CFD로 검증하지 않았습니다."
        )
    nose = airframe.nose
    design.components.append(
        SurfaceDesign(
            id=assign("nose", nose.solids),
            name="노즈콘",
            material=stock.get("nose", fallback),
            thickness=nose.wall,
            surface=nose.config,
        )
    )
    if (
        nose.wall == nose.config.base_radius
        or any(t.wall == t.radius for t in airframe.tubes)
        or any(c.wall == max(c.aft_radius, c.fore_radius) for c in airframe.frusta)
    ):
        notes.append(
            "내벽을 찾지 못한 노즈콘 또는 동체는 속이 찬 부품으로 계산했습니다."
        )
    for i, fin in enumerate(airframe.fins, 1):
        design.components.append(
            SurfaceDesign(
                id=assign(f"fins-{i}", fin.solids),
                name=f"핀 세트 {i}",
                material=stock.get("fins", fallback),
                thickness=fin.wall,
                fin_section=None if fin.section == "square" else fin.section,
                fin_profile=fin.profile,
                surface=fin.config,
            )
        )
        if fin.section != "square":
            label = {
                "double_wedge": "대칭 이중 쐐기",
                "hexagonal": "대칭 육각 베벨",
                "airfoil": "대칭 에어포일·곡면",
                "beveled": "복합 베벨",
            }[fin.section]
            notes.append(
                f"핀 세트 {i}의 STEP 단면을 {label}({fin.section}) 형상으로 인식했습니다. 질량은 측정한 단면 두께 분포로 계산합니다."
            )
        if fin.profile is not None and fin.profile.tip_ratio != 1:
            notes.append(
                f"핀 세트 {i}의 끝단 두께는 뿌리의 {fin.profile.tip_ratio:.0%}입니다. 표시한 두께는 스팬 중앙값입니다."
            )
    design.step_airframe = StepAirframe(
        filename=filename,
        sha256=digest,
        origin_m=tuple(airframe.origin.tolist()),
        axis=tuple(airframe.axis.tolist()),
        component_solids=mapping,
        excluded_solids=airframe.excluded,
        nose_error_fraction=airframe.nose_error,
        notes=notes,
    )
    return RocketDesign.model_validate_json(design.model_dump_json())


def import_step_rocket(
    template: RocketDesign, path: Path, **options
) -> StepRocketImport:
    solids, faces = read_step(path, airframe=True, **options)
    frame = recognize(solids, faces["cylinders"], faces["curved"])
    design = _convert(template, frame, path.name, solids[0].sha256)
    # Let the existing aerodynamic model enforce its full validity envelope.
    # Never revert to the template's unrelated manual curves on import failure.
    design.automatic_drag = AutomaticDrag(model="compressible_v1")
    try:
        _, report = compile_design(design)
    except ValueError as high_speed_error:
        design.automatic_drag = AutomaticDrag(model="transonic_v1")
        note = f"Mach 1.2까지의 항력 모델을 적용했습니다. {high_speed_error}"
        try:
            _, report = compile_design(design)
        except ValueError:
            design.automatic_drag = AutomaticDrag(model="subsonic_v2")
            _, report = compile_design(design)
            note = f"아음속 항력 모델만 적용했습니다. Mach 0.7을 초과하면 중단됩니다. {high_speed_error}"
        design.step_airframe.notes.append(note)
    else:
        design.step_airframe.notes.append(
            "압축성 모델은 핀 단면을 대칭 이중 쐐기로 근사합니다. 적용 범위는 Mach 0~3입니다."
        )
    # Count each STEP solid once, including fused airframes. Compare only
    # the recognized components, excluding template payloads and internals.
    source = design.step_airframe
    recognized = {i for group in source.component_solids.values() for i in group}
    original = sum(s.step_volume_m3 for s in solids if s.step_index in recognized)
    masses = {part["id"]: part["mass_kg"] for part in report["components"]}
    fitted = sum(
        masses[c.id] / design.materials[c.material].density
        for c in design.components
        if c.id in source.component_solids
    )
    difference = (fitted - original) / original
    delta = f"{difference:+.2%}" if abs(difference) >= 0.0001 else "0.01% 미만"
    source.notes.append(
        f"인식한 STEP 솔리드와 변환한 부품의 재료 부피 차이는 {delta}입니다."
    )
    if abs(difference) > 0.05:
        source.notes.append(
            "부피 차이가 5%를 넘습니다. 내부 구조, 벽 두께와 부품별 실측 질량을 확인하세요."
        )
    if len(design.model_dump_json().encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise ValueError("변환된 설계가 저장 한도 2 MiB를 초과합니다.")
    return StepRocketImport(
        design=design,
        mass_properties=DesignReport.model_validate_json(json.dumps(report)),
    )
