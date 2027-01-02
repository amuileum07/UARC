"""Local Gmsh / SU2 jobs for the editable exterior of an imported STEP rocket."""

import csv
import json
import math
import os
import re
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from statistics import mean
from threading import Event
from time import monotonic
from typing import get_args

from pydantic import ValidationError

from app.aerodynamics import outer_tubes
from app.avionics.toolchain import external_programs, tool_environment
from app.design import compile_design, resolve_joints
from app.python_tools import MESHER, worker_command
from app.schemas.aerodynamics import (
    AutomaticDrag,
    BodySolution,
    DragSurface,
    FinSection,
    Su2Drag,
    Su2Options,
    Su2Sample,
)
from app.schemas.design import (
    BodyTubeDesign,
    DesignReport,
    RocketDesign,
    StepRocketImport,
    SurfaceDesign,
)
from app.schemas.rocket import EllipticalFinsConfig
from app.storage import MAX_PAYLOAD_BYTES
from app.su2_body import read_body_surface, write_body_mesh
from app.su2_drag import PRESSURE, TEMPERATURE, friction_drag, geometry_hash
from app.su2_install import install, installed

WINDOW = 60


def _roughness(component: BodyTubeDesign | SurfaceDesign, length_m: float) -> float:
    finish = component.surface_finish
    if (
        finish is not None
        and finish.roughness_type == "equivalent_sand_grain"
        and 0 < finish.roughness_m < length_m / 100
    ):
        return finish.roughness_m
    return 0.0


def _bevel(blade: SurfaceDesign, section: str) -> float:
    """Length of each hexagonal edge bevel over the chord. CAD import measures it."""
    profile = blade.fin_profile
    if section != "hexagonal" or blade.fin_section != section or profile is None:
        return 0.25
    flat = [x for x, height in profile.stations if height >= 0.98]
    return min(0.45, max(0.05, (flat[0] + 1 - flat[-1]) / 2))


def exterior(design: RocketDesign, fin_section: FinSection | None = None):
    if not design.step_airframe:
        raise ValueError("먼저 전체 로켓 STEP을 가져오세요.")
    design, _ = resolve_joints(design)
    # Validate a copy and use the exact longitudinal profiles shown by the editor.
    # Strip internal propulsion and non-ks surface finishes that do not affect the
    # smooth closed-base CFD moldline.
    cleaned_components = [
        c.model_copy(update={"surface_finish": None})
        if isinstance(c, (BodyTubeDesign, SurfaceDesign))
        else c
        for c in design.components
    ]
    check = design.model_copy(
        update={
            "components": cleaned_components,
            "motor": None,
            "tanks": [],
            "su2_drag": None,
            "automatic_drag": AutomaticDrag(),
            "component_drag": [],
        }
    )
    cfg, report = compile_design(check)
    profiles = {p["id"]: p for p in report["components"]}
    surfaces = [p for p in design.components if isinstance(p, SurfaceDesign)]
    fins = [p for p in surfaces if p.surface.surface_type.endswith("_fins")]
    if len(fins) != 1 or not 3 <= fins[0].surface.n <= 16:
        raise ValueError(
            "회전 대칭 해석은 동일한 방사형 핀 3~16개로 구성된 한 세트를 지원합니다."
        )
    nose = next(p for p in surfaces if p.surface.surface_type == "nose")
    blade = fins[0]
    section = fin_section or blade.fin_section or "square"
    if section not in get_args(FinSection):
        raise ValueError(
            "SU2 격자는 에어포일·복합 베벨 단면을 그대로 만들지 않습니다. "
            "평판·대칭 이중 쐐기·대칭 육각 베벨 중 근사 단면을 직접 선택하세요."
        )
    if section != "square" and isinstance(blade.surface, EllipticalFinsConfig):
        raise ValueError("쐐기·육각 핀 단면은 사다리꼴 또는 삼각 핀에서만 지원합니다.")
    radius = cfg.rocket.radius
    tip = nose.surface.position
    # Fore-to-aft body stations: (component, start, end, start and end radius).
    # Compiling the automatic drag above already rejected gaps, overlaps and steps.
    chain = sorted(
        [
            *(
                (
                    p,
                    tip - p.position - p.length,
                    tip - p.position,
                    p.outer_radius,
                    p.outer_radius,
                )
                for p in outer_tubes(design.components)
            ),
            *(
                (
                    p,
                    tip - p.surface.position,
                    tip - p.surface.position + p.surface.length,
                    p.surface.top_radius,
                    p.surface.bottom_radius,
                )
                for p in surfaces
                if p.surface.surface_type == "tail"
            ),
        ],
        key=lambda piece: piece[1],
    )
    length = chain[-1][2]
    body = [[round(chain[0][1], 12), round(chain[0][3], 12)]]
    for _, _, end, r0, r1 in chain:
        # CAD radii may differ by rounding; that is one cylinder, not a cone.
        front = body[-1][1]
        r0, r1 = (
            front if math.isclose(r, front, rel_tol=1e-6) else r for r in (r0, r1)
        )
        if r0 == r1 and len(body) > 1 and body[-1][1] == body[-2][1]:
            body.pop()
        body.append([round(end, 12), round(r1, 12)])
    fin_radius = blade.surface.rocket_radius
    # Reverse the aft-to-tip design axis for a +x freestream. Root points
    # must frame the outer leading and trailing edges for the closed prism.
    meridian = profiles[nose.id]["outline_z_radius_m"]
    step = len(meridian) - 1 if nose.surface.kind == "conical" else 4
    contour = profiles[blade.id]["outline_z_radius_m"]
    if len(contour) == 4:
        contour = [contour[i] for i in (0, 3, 2, 1)]
    if len(contour) > 33:
        contour = contour[::2]

    def coords(profile):
        pts = []
        for z, r in profile:
            pt = [round(tip - z, 12), round(r, 12)]
            if not pts or pt != pts[-1]:
                pts.append(pt)
        return pts

    max_thickness = min(
        fin_radius, 1.6 * fin_radius * math.tan(math.pi / blade.surface.n)
    )
    if (
        not 0.01 <= length <= 100
        or length / radius > 250
        or blade.thickness >= max_thickness
        or blade.surface.span > 30 * radius
    ):
        raise ValueError(
            "격자 생성 범위를 벗어났습니다. 기체 길이, 반경 및 핀 치수를 확인하세요."
        )
    # Build wetted-surface patches for compressible turbulent skin friction.
    nose_area = sum(
        math.pi * (r0 + r1) * math.hypot(z1 - z0, r1 - r0)
        for (z0, r0), (z1, r1) in zip(meridian, meridian[1:], strict=False)
    )
    drag_surfaces = [
        DragSurface(
            component_id=nose.id,
            kind="body",
            length_m=length,
            wetted_area_m2=nose_area,
            form_factor=1.0,
            roughness_m=_roughness(nose, length),
        ),
        *(
            DragSurface(
                component_id=part.id,
                kind="body",
                length_m=length,
                wetted_area_m2=math.pi * (r0 + r1) * math.hypot(end - start, r1 - r0),
                form_factor=1.0,
                roughness_m=_roughness(part, length),
            )
            for part, start, end, r0, r1 in reversed(chain)
        ),
    ]
    fin_cfg = blade.surface
    if isinstance(fin_cfg, EllipticalFinsConfig):
        planform = math.pi * fin_cfg.root_chord * fin_cfg.span / 4
        chord = 8 * fin_cfg.root_chord / (3 * math.pi)
    else:
        planform = (fin_cfg.root_chord + fin_cfg.tip_chord) * fin_cfg.span / 2
        chord = (
            2
            / 3
            * (
                fin_cfg.root_chord**2
                + fin_cfg.root_chord * fin_cfg.tip_chord
                + fin_cfg.tip_chord**2
            )
            / (fin_cfg.root_chord + fin_cfg.tip_chord)
        )
    drag_surfaces.append(
        DragSurface(
            component_id=blade.id,
            kind="fin",
            length_m=chord,
            wetted_area_m2=2 * fin_cfg.n * planform,
            form_factor=1.0,
            roughness_m=_roughness(blade, chord),
        )
    )
    return dict(
        length=length,
        radius=radius,
        count=blade.surface.n,
        nose=coords(meridian[::step]),
        body=body,
        fin=coords(contour),
        fin_radius=fin_radius,
        span_radius=fin_radius + blade.surface.span,
        thickness=blade.thickness,
        fin_section=section,
        bevel=_bevel(blade, section),
        surfaces=[s.model_dump(mode="json") for s in drag_surfaces],
    )


def case_config(
    shape, mach, iterations, cautious=False, *, split_walls=False, axis_model=None
):
    diameter = 2 * shape["radius"]
    sector_area = math.pi * shape["radius"] ** 2 / (2 * shape["count"])
    density = PRESSURE / (287.058 * TEMPERATURE)
    viscosity = (
        1.716e-5
        * (TEMPERATURE / 273.15) ** 1.5
        * (273.15 + 110.4)
        / (TEMPERATURE + 110.4)
    )
    reynolds = (
        density * mach * math.sqrt(1.4 * 287.058 * TEMPERATURE) * diameter / viscosity
    )
    section = shape.get("fin_section", "square")
    if mach < 0.5 and section == "square":
        cfl_block = "CFL_NUMBER= 6\nCFL_ADAPT= NO"
        venkat = 0.05
        cauchy_eps = "5E-4"
        limiter_iter = 999999
    elif mach < 0.5:
        cfl_block = (
            "CFL_NUMBER= 6\nCFL_ADAPT= YES\nCFL_ADAPT_PARAM= ( 0.5, 1.15, 1.0, 10.0 )"
        )
        venkat = 0.08
        cauchy_eps = "3E-4"
        limiter_iter = min(iterations - 65, 450)
    else:
        cfl0 = 6.0 if mach < 0.7 else 3.5
        cfl_block = (
            f"CFL_NUMBER= {cfl0:g}\n"
            "CFL_ADAPT= YES\n"
            "CFL_ADAPT_PARAM= ( 0.5, 1.2, 1.0, 20.0 )"
        )
        venkat = 0.08
        cauchy_eps = "3E-5"
        limiter_iter = min(iterations - 50, 250)
    if cautious:
        # Same equations and stopping rules; smaller pseudo-time steps only.
        cfl_block = "CFL_NUMBER= 3\nCFL_ADAPT= NO"
    start_iter = 700 if mach < 0.2 else (450 if mach < 0.5 else 550)
    walls = "rocket, fins, base" if split_walls else "rocket"
    heatflux = ", ".join(f"{name}, 0.0" for name in walls.split(", "))
    symmetry = "sym0, sym1"
    gradient, preconditioner = "WEIGHTED_LEAST_SQUARES", "LU_SGS"
    outputs = "SURFACE_CSV"
    flow_scheme = "ROE"
    turbulence = "KIND_TURB_MODEL= SA"
    residuals = "RMS_NU_TILDE"
    if axis_model:
        if split_walls or axis_model not in ("SA", "SST"):
            raise ValueError("Invalid axisymmetric body model.")
        sector_area = math.pi * shape["radius"] ** 2
        symmetry = "axis"
        turbulence = f"KIND_TURB_MODEL= {axis_model}\nAXISYMMETRIC= YES"
        if axis_model == "SST":
            residuals = "RMS_TKE, RMS_DISSIPATION"
        gradient, preconditioner = "GREEN_GAUSS", "ILU"
        venkat = 0.01
        # At low Mach the raw wall shear can still drift when the 3D
        # low-speed Cauchy tolerance is satisfied on the layered grid.
        cauchy_eps = "3E-5"
        # The body has no fins. An unfrozen limiter, as for square fins, lets the
        # drag pass the Cauchy check while it is still falling.
        if mach < 0.5:
            limiter_iter = min(iterations - 65, 450)
        if mach < 0.2:
            flow_scheme = "LMROE"
        outputs = "SURFACE_PARAVIEW_ASCII, SURFACE_CSV"
        if not cautious:
            cfl_block = (
                "CFL_NUMBER= 3.5\nCFL_ADAPT= YES\n"
                "CFL_ADAPT_PARAM= ( 0.5, 1.2, 1.0, 40.0 )"
            )
    return (
        reynolds,
        f"""SOLVER= RANS
{turbulence}
MATH_PROBLEM= DIRECT
RESTART_SOL= NO
MACH_NUMBER= {mach:.12g}
AOA= 0
SIDESLIP_ANGLE= 0
FREESTREAM_TEMPERATURE= {TEMPERATURE}
FREESTREAM_PRESSURE= {PRESSURE}
INIT_OPTION= REYNOLDS
REYNOLDS_NUMBER= {reynolds:.12g}
REYNOLDS_LENGTH= {diameter:.12g}
REF_LENGTH= {shape["length"]:.12g}
REF_AREA= {sector_area:.15g}
MARKER_HEATFLUX= ( {heatflux} )
MARKER_FAR= ( farfield )
MARKER_SYM= ( {symmetry} )
MARKER_MONITORING= ( {walls} )
MARKER_PLOTTING= ( {walls} )
NUM_METHOD_GRAD= {gradient}
{cfl_block}
LIMITER_ITER= {limiter_iter}
ITER= {iterations}
LINEAR_SOLVER= FGMRES
LINEAR_SOLVER_PREC= {preconditioner}
LINEAR_SOLVER_ERROR= 1E-3
LINEAR_SOLVER_ITER= 8
MGLEVEL= 0
CONV_NUM_METHOD_FLOW= {flow_scheme}
ENTROPY_FIX_COEFF= 0.05
MUSCL_FLOW= YES
SLOPE_LIMITER_FLOW= VENKATAKRISHNAN
VENKAT_LIMITER_COEFF= {venkat:g}
TIME_DISCRE_FLOW= EULER_IMPLICIT
CONV_NUM_METHOD_TURB= SCALAR_UPWIND
MUSCL_TURB= NO
TIME_DISCRE_TURB= EULER_IMPLICIT
CONV_FIELD= ( RMS_DENSITY, DRAG )
CONV_CAUCHY_ELEMS= 60
CONV_CAUCHY_EPS= {cauchy_eps}
CONV_RESIDUAL_MINVAL= -5.0
CONV_STARTITER= {min(iterations - 2, start_iter)}
MESH_FILENAME= ../flow.su2
MESH_FORMAT= SU2
TABULAR_FORMAT= CSV
CONV_FILENAME= history
HISTORY_OUTPUT= (ITER, RMS_RES, AERO_COEFF)
HISTORY_WRT_FREQ_INNER= 1
SCREEN_OUTPUT= (INNER_ITER, RMS_DENSITY, {residuals}, DRAG)
SCREEN_WRT_FREQ_INNER= 25
VOLUME_OUTPUT= ( COORDINATES, SOLUTION, PRIMITIVE )
OUTPUT_FILES= ( {outputs} )
SURFACE_FILENAME= surface
OUTPUT_WRT_FREQ= 10000
WRT_FORCES_BREAKDOWN= YES
""",
    )


def read_breakdown(path: Path, marker: str | None = None) -> tuple[float, float]:
    """Extract final (pressure_cd, viscous_cd) from SU2 forces_breakdown.dat."""
    if not path.is_file():
        raise ValueError("SU2 forces_breakdown.dat 파일이 없습니다.")
    current = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("Surface name:"):
            current = line.split(":", 1)[1].strip()
        if current == marker and re.match(r"^Total CD\s*[:(]", line.strip()):
            parts = line.split("|")
            if len(parts) < 3:
                break
            cd_pressure = float(parts[1].split(":", 1)[1].strip())
            cd_viscous = float(parts[2].split(":", 1)[1].strip())
            if not (math.isfinite(cd_pressure) and math.isfinite(cd_viscous)):
                raise ValueError("SU2 항력 분해 파일에 비정상 수치가 있습니다.")
            return cd_pressure, cd_viscous
    raise ValueError("SU2 forces_breakdown.dat에서 Total CD 항목을 찾지 못했습니다.")


def read_history(
    path: Path,
    mach: float,
    reynolds: float,
    *,
    breakdown_path: Path | None = None,
    skin_friction: float | None = None,
    axis_model: str | None = None,
) -> Su2Sample:
    # Do not trust exit status alone. SU2 can exit normally on ITER exhaustion.
    with path.open(encoding="utf-8-sig", newline="") as file:
        # SU2 pads its quoted header cells on both sides of the quotes.
        labels = [
            c.strip()
            for c in next(csv.reader([file.readline()], skipinitialspace=True), [])
        ]
        reader = csv.reader(file, skipinitialspace=True, strict=True)
        columns = [
            "Inner_Iter",
            "CD",
            "rms[Rho]",
            "rms[RhoU]",
            "rms[RhoV]",
            *([] if axis_model else ["rms[RhoW]"]),
            "rms[RhoE]",
            *(["rms[k]", "rms[w]"] if axis_model == "SST" else ["rms[nu]"]),
        ]
        if any(labels.count(c) != 1 for c in columns):
            raise ValueError("SU2 history.csv에 반복 수, CD 또는 잔차 열이 없습니다.")
        indices = [labels.index(c) for c in columns]
        residuals = []
        coefficients = []
        for i, row in enumerate(reader):
            if i >= 10000 or len(row) != len(labels):
                raise ValueError("잘못된 SU2 이력 행입니다.")
            values = [float(row[j]) for j in indices]
            if not all(map(math.isfinite, values)) or values[0] != i:
                raise ValueError("SU2 이력에 비정상 수치 또는 누락된 반복이 있습니다.")
            coefficients.append(values[1])
            residuals.append(values[2])
    if len(residuals) < 300:
        raise ValueError("SU2 반복 이력이 너무 짧습니다.")
    tail = coefficients[-WINDOW:]
    residual = max(residuals[-WINDOW:])
    raw_cd = mean(tail)
    cd_pressure = None
    if breakdown_path is not None or skin_friction is not None:
        if breakdown_path is None or skin_friction is None:
            raise ValueError("압력 항력 분해 파일과 난류 마찰 항력이 모두 필요합니다.")
        _, raw_viscous = read_breakdown(breakdown_path)
        cd_pressure = max(0.0, raw_cd - raw_viscous)
        total_cd = cd_pressure + skin_friction
    else:
        total_cd = raw_cd
    return Su2Sample(
        mach=mach,
        reynolds_diameter=reynolds,
        cd=total_cd,
        cd_pressure=cd_pressure,
        skin_friction=skin_friction,
        iterations=len(residuals),
        cd_range=max(tail) - min(tail),
        log_rms_density=residual,
        residual_drop=max(residuals[:WINDOW]) - residual,
    )


def combine_body_pressure(shape, baseline, sector_dir, body, body_dir):
    """Use only 3D fin pressure, axisymmetric body pressure and one friction term."""
    if (
        baseline.skin_friction is None
        or baseline.mach != body.mach
        or (baseline.reynolds_diameter != body.reynolds_diameter)
    ):
        raise ValueError("SU2 동체와 핀의 유동 조건 또는 항력 분해값을 확인하세요.")
    sector = sector_dir / "forces_breakdown.dat"
    original, _ = read_breakdown(sector)
    if (
        baseline.cd_pressure is None
        or abs(original - baseline.cd_pressure) > baseline.cd_range + 5e-6
    ):
        raise ValueError("SU2 3차원 압력 항력과 수렴 이력이 일치하지 않습니다.")
    rocket, fins, base = (
        read_breakdown(sector, name)[0] for name in ("rocket", "fins", "base")
    )
    if not math.isclose(original, rocket + fins + base, abs_tol=5e-6):
        raise ValueError("SU2 3차원 동체·핀·바닥의 압력 항력 합이 일치하지 않습니다.")
    pressure, viscous = read_breakdown(body_dir / "forces_breakdown.dat")
    if abs(pressure + viscous - body.cd) > body.cd_range + 5e-6:
        raise ValueError("SU2 동체 압력·마찰 항력과 수렴 이력이 일치하지 않습니다.")
    base_cd, y_plus = read_body_surface(body_dir / "surface.vtk", shape, pressure)
    record = BodySolution(
        iterations=body.iterations,
        log_rms_density=body.log_rms_density,
        residual_drop=body.residual_drop,
        cd_range=body.cd_range,
        raw_cd=body.cd,
        max_y_plus=y_plus,
        pressure_cd=pressure,
        base_cd=base_cd,
        original_base_cd=base,
        original_pressure_cd=original,
        fin_pressure_cd=fins,
    )
    return Su2Sample.model_validate(
        {
            **baseline.model_dump(),
            "cd": pressure + fins + baseline.skin_friction,
            "cd_pressure": pressure + fins,
            "body_solution": record,
        }
    )


def executable(tools: Path | None = None) -> str | None:
    """Explicit SU2_RUN, then PATH, then the solver UARC installed itself."""
    name = "SU2_CFD.exe" if sys.platform == "win32" else "SU2_CFD"
    folder = os.environ.get("SU2_RUN")
    resolved = shutil.which(str(Path(folder) / name) if folder else name)
    if resolved:
        return str(Path(resolved).resolve())
    if folder:
        raise ValueError(
            "SU2_CFD를 찾지 못했습니다. SU2_RUN을 SU2의 bin 폴더로 설정하거나, "
            "자동 설치를 쓰려면 SU2_RUN을 지우세요."
        )
    managed = installed(tools)
    return str(managed) if managed else None


class UnconvergedError(ValueError):
    """The flow ran but missed the drag or residual criteria."""


class Su2Job:
    def __init__(self, folder: Path, tools: Path | None = None):
        self.folder = folder
        self.tools = tools
        self.cancel = Event()
        self.status = "준비 중"

    def _check(self):
        if self.cancel.is_set():
            raise ValueError("SU2 해석을 취소했습니다.")

    def _progress(self, status: str):
        self._check()
        self.status = status

    def _run(self, command, log, seconds):
        self._check()
        deadline = monotonic() + seconds
        with log.open("xb") as output:
            with external_programs():
                process = subprocess.Popen(
                    command,
                    cwd=log.parent,
                    env=tool_environment(),
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            try:
                while process.poll() is None:
                    if monotonic() > deadline:
                        raise ValueError(
                            f"{self.status} 제한 시간 {seconds}초가 지났습니다."
                        )
                    self.cancel.wait(0.2)
                    self._check()
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait()
        self._check()
        if process.returncode:
            with log.open("rb") as f:
                f.seek(max(0, log.stat().st_size - 640))
                tail = f.read().decode("utf-8", errors="replace")
            if "cannot open shared object file" in tail:
                raise ValueError(
                    "Gmsh에 필요한 Linux 라이브러리가 없습니다. Ubuntu에서는 다음 명령으로 "
                    "설치하세요: sudo apt install libglu1-mesa libxft2 libxinerama1 "
                    f"libxcursor1 libgomp1\n{tail}"
                )
            raise ValueError(f"{self.status} 실패 ({log.name})\n{tail}")

    def _solve_mach(
        self, solver, case, shape, mach, options, surfaces, cautious, *, axis_model=None
    ):
        case.mkdir()
        reynolds, config = case_config(
            shape,
            mach,
            options.iterations,
            cautious,
            split_walls=not axis_model and options.body_layers != "off",
            axis_model=axis_model,
        )
        (case / "run.cfg").write_text(config, encoding="ascii")
        log = case / "solver.log"
        threads = "1" if axis_model else str(max(1, min(4, os.cpu_count() or 2)))
        self._run([solver, "-t", threads, "run.cfg"], log, 900)
        text = log.read_text(encoding="utf-8", errors="replace")
        version = re.search(r"Release\s+(8\.\d+\.\d+)", text)
        if not version:
            raise ValueError("SU2 8.x 실행 로그를 확인하세요.")
        if (
            "All convergence criteria satisfied" not in text
            or "Exit Success" not in text
        ):
            raise UnconvergedError(
                f"{self.status}에서 항력이 수렴하지 않았습니다. 반복 한도나 격자를 변경하세요."
            )
        breakdown = case / "forces_breakdown.dat"
        extra = {}
        if breakdown.is_file() and not axis_model:
            area = math.pi * shape["radius"] ** 2
            extra = {
                "breakdown_path": breakdown,
                "skin_friction": friction_drag(surfaces, area, mach, reynolds),
            }
        try:
            sample = read_history(
                case / "history.csv", mach, reynolds, axis_model=axis_model, **extra
            )
        except ValidationError as error:
            raise UnconvergedError(
                f"{self.status}에서 SU2 수렴 기준에 미달했습니다. "
                "격자나 반복 한도를 조정하세요."
            ) from error
        return sample, version[1]

    def mesher(self) -> list[str]:
        script = Path(__file__).resolve().with_name("su2_mesh.py")
        return worker_command(MESHER, script, "--su2-mesh", self.tools, self._progress)

    def mesh(self, shape: dict, options: Su2Options) -> tuple[dict, str]:
        command = self.mesher()
        self.folder.mkdir(parents=True, exist_ok=False)
        self.status = "Gmsh · 3차원 외부 유동 격자 생성"
        (self.folder / "geometry.json").write_text(
            json.dumps(dict(shape=shape, **options.model_dump())), encoding="utf-8"
        )
        self._run(command, self.folder / "mesh.log", 120)
        info = json.loads((self.folder / "mesh.json").read_bytes())
        if options.body_layers != "off":
            body = self.folder / "body"
            body.mkdir()
            path = body / "flow.su2"
            info["body_cells"] = write_body_mesh(path, shape, options)
            info["body_mesh_sha256"] = sha256(path.read_bytes()).hexdigest()
            (self.folder / "mesh.json").write_text(json.dumps(info), encoding="utf-8")
        return info, sha256((self.folder / "flow.su2").read_bytes()).hexdigest()

    def _converged_case(
        self, solver, case, shape, mach, options, surfaces, axis_model=None
    ):
        run = (solver, case, shape, mach, options, surfaces)
        try:
            return self._solve_mach(*run, cautious=False, axis_model=axis_model)
        except UnconvergedError:
            # Retry only the failed domain. The stopping rules are unchanged.
            self.status += " · 작은 시간 간격으로 재시도"
            case.rename(case.with_name(f"{case.name}-first"))
            return self._solve_mach(*run, cautious=True, axis_model=axis_model)

    def sweep(self, solver, shape, surfaces, options) -> tuple[list[Su2Sample], str]:
        samples = []
        for i, mach in enumerate(options.mach, 1):
            self._check()
            self.status = f"SU2 · Mach {mach:g} ({i}/{len(options.mach)})"
            case = self.folder / f"case-{i:02d}"
            sample, version = self._converged_case(
                solver, case, shape, mach, options, surfaces
            )
            if options.body_layers != "off":
                self._progress(
                    f"SU2 · 동체 벽면 격자 {options.body_layers} · Mach {mach:g} ({i}/{len(options.mach)})"
                )
                body_dir = self.folder / "body" / case.name
                body, body_version = self._converged_case(
                    solver,
                    body_dir,
                    shape,
                    mach,
                    options,
                    surfaces,
                    options.body_layers,
                )
                if body_version != version:
                    raise ValueError("동체와 핀의 SU2 버전이 다릅니다.")
                sample = combine_body_pressure(shape, sample, case, body, body_dir)
            samples.append(sample)
        return samples, version

    def solve(self, design: RocketDesign, options: Su2Options) -> StepRocketImport:
        self._check()
        solver = executable(self.tools)
        target_design = design
        if options.fin_section is not None:
            updated_components = []
            for comp in design.components:
                if isinstance(
                    comp, SurfaceDesign
                ) and comp.surface.surface_type.endswith("_fins"):
                    new_sec = (
                        None
                        if options.fin_section == "square" and comp.fin_section is None
                        else options.fin_section
                    )
                    updated_components.append(
                        comp.model_copy(update={"fin_section": new_sec})
                    )
                else:
                    updated_components.append(comp)
            target_design = design.model_copy(update={"components": updated_components})
        shape = exterior(target_design, fin_section=options.fin_section)
        surfaces = [DragSurface.model_validate(s) for s in shape["surfaces"]]
        reference_area = math.pi * shape["radius"] ** 2
        # Reject unsupported shapes before downloading anything.
        if solver is None:
            solver = str(install(self.tools, self._progress))
            self._check()
        info, mesh_hash = self.mesh(shape, options)
        samples, version = self.sweep(solver, shape, surfaces, options)
        self._check()
        use_surfaces = surfaces if samples[0].cd_pressure is not None else []
        table = Su2Drag(
            model="su2_rans_body_v1"
            if options.body_layers != "off"
            else "su2_rans_sa_v1",
            body_layers=options.body_layers,
            body_mesh_sha256=info.get("body_mesh_sha256"),
            body_cells=info.get("body_cells"),
            step_sha256=target_design.step_airframe.sha256,
            geometry_sha256=geometry_hash(target_design),
            mesh_sha256=mesh_hash,
            solver_version=version,
            gmsh_version=info["gmsh"],
            level=options.level,
            fin_section=shape["fin_section"],
            reference_area_m2=reference_area,
            sectors=2 * shape["count"],
            nodes=info["nodes"],
            cells=info["cells"],
            min_sicn=info["min_sicn"],
            surfaces=use_surfaces,
            samples=samples,
        )
        updated = target_design.model_copy(
            update={"su2_drag": table, "automatic_drag": None, "component_drag": []}
        )
        payload = updated.model_dump_json()
        if len(payload.encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise ValueError("해석 결과가 포함된 설계가 저장 한도 2 MiB를 초과합니다.")
        result = RocketDesign.model_validate_json(payload)
        _, report = compile_design(result)
        self._check()
        (self.folder / "drag.json").write_text(
            table.model_dump_json(indent=2), encoding="utf-8"
        )
        return StepRocketImport(
            design=result,
            mass_properties=DesignReport.model_validate_json(json.dumps(report)),
        )
