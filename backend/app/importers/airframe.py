"""Recognize a straight, axisymmetric STEP airframe in its own SI coordinate system."""

from dataclasses import dataclass
from math import atan2, pi

import numpy as np

from app.schemas.aerodynamics import FinSection
from app.schemas.design import CadSolid
from app.schemas.rocket import (
    EllipticalFinsConfig,
    NoseConeConfig,
    TrapezoidalFinsConfig,
)
from app.simulation.engine import build_surface


@dataclass
class Tube:
    solid: int
    start: float
    end: float
    wall: float


@dataclass
class Mesh:
    solid: int
    points: np.ndarray
    faces: np.ndarray


@dataclass
class Surface:
    solids: list[int]
    config: NoseConeConfig | EllipticalFinsConfig | TrapezoidalFinsConfig
    wall: float
    section: FinSection = "square"


@dataclass
class Airframe:
    origin: np.ndarray
    axis: np.ndarray
    radius: float
    tubes: list[Tube]
    nose: Surface
    nose_error: float
    fins: list[Surface]
    excluded: list[int]


def _body(points, cylinders):
    # Use the largest cylindrical lateral area. A through bore can be longer
    # than a single section of a multi-piece tube, so expand to its coaxial OD.
    candidates = []
    for number, a, b, r, angle in cylinders:
        a, b = np.array(a), np.array(b)
        length = np.linalg.norm(b - a)
        if angle >= pi / 2 - 1e-6 and length > 0 and r > 0:
            candidates.append((r * angle * length, number, a, b, r))
    if not candidates:
        raise ValueError(
            "동체의 원통면을 찾지 못했습니다. 원통면이 보존된 STEP을 사용하세요."
        )
    _, _, anchor, other, radius = max(candidates, key=lambda x: x[0])
    axis = (other - anchor) / np.linalg.norm(other - anchor)
    tol = max(5e-6, radius * 0.002)
    sections = set()
    for _, number, a, b, r in candidates:
        ends = np.array([a, b]) - anchor
        if np.linalg.norm(np.cross(ends, axis), axis=1).max() > tol:
            continue
        lo, hi = sorted(ends @ axis)
        if hi - lo > tol:
            sections.add((lo, hi, number, r))
    if not sections:
        raise ValueError("동체 길이를 판정하지 못했습니다.")
    radius = max(s[3] for s in sections)
    outer = sorted(s for s in sections if radius - s[3] <= tol)
    aft, front = outer[0][0], max(s[1] for s in outer)
    z = (points - anchor) @ axis
    if aft - z.min() > z.max() - front:
        axis = -axis
        aft, front = -front, -aft
        outer = sorted((-hi, -lo, n, r) for lo, hi, n, r in outer)
        sections = {(-hi, -lo, n, r) for lo, hi, n, r in sections}
        z = -z
    if abs(z.min() - aft) > tol:
        raise ValueError(
            "동체 후단 돌출 또는 단차가 있습니다. 일정 지름의 동체만 지원합니다."
        )
    if z.max() - front < radius:
        raise ValueError("동체에 이어진 노즈콘을 찾지 못했습니다.")
    tubes = []
    end = aft
    for lo, hi, number, _ in outer:
        if tubes and tubes[-1].solid == number and abs(hi - end) <= tol:
            continue  # cylinders split along the seam
        if abs(lo - end) > tol:
            raise ValueError("동체 원통 사이에 간격 또는 겹침이 있습니다.")
        inner = max(
            (
                r
                for a, b, n, r in sections
                if n == number and a <= lo + tol and b >= hi - tol and r < radius - tol
            ),
            default=0.0,
        )
        tubes.append(
            Tube(number, float(end - aft), float(hi - aft), float(radius - inner))
        )
        end = hi
    return anchor + aft * axis, axis, radius, tubes


def _sections(triangles, dim, stations):
    """Intersect triangle edges with parallel planes, independent of mesh density."""
    a = triangles.reshape(-1, 3)
    b = np.roll(triangles, -1, axis=1).reshape(-1, 3)
    for q in stations:
        cut = (a[:, dim] <= q) != (b[:, dim] <= q)
        if not np.any(cut):
            raise ValueError("STEP 단면이 끊어져 형상을 판정할 수 없습니다.")
        start = a[cut]
        step = b[cut] - start
        yield start + step * ((q - start[:, dim]) / step[:, dim])[:, None]


def _nose(meshes, base, r):
    candidates = [m for m in meshes if m.points[:, 2].max() > base + 0.002 * r]
    tip = max(m.points[:, 2].max() for m in candidates)
    length = float(tip - base)
    # Ignore separate payloads inside the nose. Require a continuous external shell.
    shells = [
        m
        for m in candidates
        if m.points[:, 2].max() >= tip - 0.002 * r
        and m.points[:, 2].min() <= base + 0.002 * r
    ]
    if len(shells) != 1:
        raise ValueError("동체와 맞닿은 단일 노즈콘 외피를 확인하세요.")
    mesh = shells[0]
    points = mesh.points
    if (
        np.linalg.norm(points[points[:, 2] >= tip - 0.002 * r, :2], axis=1).max()
        > 0.06 * r
    ):
        raise ValueError("노즈콘 끝이 중심축에서 벗어나거나 뭉툭합니다.")
    x = np.linspace(0.05, 0.99, 20) * length
    outer, walls = [], []
    for ring in _sections(points[mesh.faces], 2, tip - x):
        radii = np.linalg.norm(ring[:, :2], axis=1)
        radius = radii.max()
        rim = ring[radii >= 0.98 * radius]
        angles = np.sort(np.arctan2(rim[:, 1], rim[:, 0]))
        if np.diff(angles, append=angles[0] + 2 * pi).max() > 1.1 or radius > 1.01 * r:
            raise ValueError("노즈콘 단면이 축대칭이 아닙니다.")
        outer.append(radius)
        if radius > 0.65 * r:
            # The outer and inner rings are both polygons. Compare the two
            # circumradii rather than counting facet sag as wall thickness.
            ordered = np.sort(radii)
            gap = np.diff(ordered)
            if gap.size and gap.max() > 0.002 * r:
                walls.append(radius - ordered[gap.argmax()])
            else:
                walls.append(0.0)
    if outer[-1] < 0.96 * r:
        raise ValueError("노즈콘과 동체의 연결 지름이 일치하지 않습니다.")
    fits = []
    for kind in ("conical", "ogive", "elliptical", "parabolic", "lvhaack", "vonkarman"):
        config = NoseConeConfig(
            position=float(tip),
            length=length,
            kind=kind,
            base_radius=r,
            rocket_radius=r,
        )
        profile = build_surface(config).y_nosecone
        predicted = np.array([profile(float(d)) for d in x])
        error = float(np.sqrt(np.mean((predicted - outer) ** 2)) / r)
        fits.append((error, config))
    error, config = min(fits, key=lambda fit: fit[0])
    if not np.isfinite(error) or error > 0.025:
        raise ValueError("노즈콘 반경의 표준 형상 근사 오차가 2.5%를 초과합니다.")
    for other in candidates:
        if other is mesh:
            continue
        p = other.points[other.points[:, 2] > base]
        envelope = np.interp(tip - p[:, 2], np.r_[0, x, length], np.r_[0, outer, r])
        if np.any(np.linalg.norm(p[:, :2], axis=1) > envelope + 0.01 * r):
            raise ValueError("노즈콘 외부에 별도 돌출 부품이 있습니다.")
    wall = float(np.median(walls))
    return Surface([mesh.solid], config, wall or r), error


def _projections(mesh, r):
    """Group vertices outside the body by edge connectivity, even on a fused STEP."""
    outside = np.linalg.norm(mesh.points[:, :2], axis=1) > 1.015 * r
    faces = mesh.faces[outside[mesh.faces].any(axis=1)]
    adjacent = {}
    for i, face in enumerate(faces):
        for v in face:
            if outside[v]:
                adjacent.setdefault(v, []).append(i)
    while adjacent:
        todo = [next(iter(adjacent))]
        group = set()
        while todo:
            for i in adjacent.pop(todo.pop(), ()):
                if i not in group:
                    group.add(i)
                    todo.extend(faces[i])
        yield mesh.points[faces[list(group)]]


@dataclass
class Blade:
    solid: int
    angle: float
    ellipse: bool
    # root leading edge, root chord, tip chord, sweep, span, thickness
    dims: np.ndarray
    section: FinSection = "square"


def _fin_section(cuts, lower, upper) -> FinSection:
    spans = []
    edges = []
    for p, lo, hi in zip(cuts[2:-2], lower[2:-2], upper[2:-2], strict=False):
        chord = hi[2] - lo[2]
        half_t = 0.5 * (hi[1] - lo[1])
        if chord <= 0 or half_t <= 0:
            continue
        xi = (p[:, 2] - lo[2]) / chord
        eta = np.abs(p[:, 1] - 0.5 * (hi[1] + lo[1])) / half_t
        full = xi[eta >= 0.90]
        if full.size == 0:
            continue
        spans.append((float(full.min()), float(full.max())))
        ends = eta[(xi <= 0.03) | (xi >= 0.97)]
        if ends.size:
            edges.append(float(ends.max()))
    if not spans:
        raise ValueError("핀 단면 두께 분포를 판정할 수 없습니다.")
    p_min = float(np.median([a for a, _ in spans]))
    p_max = float(np.median([b for _, b in spans]))
    e_max = float(np.median(edges)) if edges else 1.0
    width = p_max - p_min
    if p_min < 0.05 and p_max > 0.95 and e_max > 0.75:
        return "square"
    if e_max < 0.25 and width < 0.16 and 0.35 <= 0.5 * (p_min + p_max) <= 0.65:
        return "double_wedge"
    if e_max < 0.25 and width >= 0.16 and p_min >= 0.04 and p_max <= 0.96:
        return "hexagonal"
    raise ValueError(
        "핀 단면을 평판·대칭 이중 쐐기·대칭 육각 베벨로 분류할 수 없습니다."
    )


def _blade(triangles, number, r):
    xy = np.unique(triangles[:, :, :2].reshape(-1, 2), axis=0)
    radii = np.linalg.norm(xy, axis=1)
    unit = xy[radii > radii.max() - 0.0005 * r].mean(axis=0)
    if np.linalg.norm(unit) < r:
        raise ValueError("동체 둘레의 돌출부를 핀으로 분류할 수 없습니다.")
    u, v = unit / np.linalg.norm(unit)
    local = triangles @ np.array([[u, -v, 0], [v, u, 0], [0, 0, 1]])
    span = local[:, :, 0].max() - r
    if span <= 0.02 * r or local[:, :, 0].min() > 1.01 * r:
        raise ValueError("동체에 연결되지 않은 돌출부가 있습니다.")
    f = np.linspace(0.025, 0.95, 15)
    cuts = list(_sections(local, 0, r + span * f))
    lower = np.array([p.min(axis=0) for p in cuts])
    upper = np.array([p.max(axis=0) for p in cuts])
    thickness = (upper - lower)[:, 1]
    chords = (upper - lower)[:, 2]
    wall = float(np.median(thickness))
    if wall <= 0 or np.any(chords <= 0):
        raise ValueError(
            "핀의 기울기 또는 두께 변화가 큽니다. 방사형 평판·쐐기·베벨 핀만 지원합니다."
        )
    section = _fin_section(cuts, lower, upper)
    tc = thickness / chords
    uniform_t = np.ptp(thickness) <= 0.06 * wall
    uniform_tc = section != "square" and np.ptp(tc) <= 0.08 * float(np.median(tc))
    if (not uniform_t and not uniform_tc) or abs(
        (upper + lower)[:, 1]
    ).max() > 0.08 * wall:
        raise ValueError(
            "핀의 기울기 또는 두께 변화가 큽니다. 방사형 평판·쐐기·베벨 핀만 지원합니다."
        )
    if not uniform_t:
        wall = float(thickness.mean())
    edges = np.column_stack((lower[:, 2], upper[:, 2]))
    slope, root = np.polyfit(f, edges, 1)
    root_chord = root[1] - root[0]
    tip_chord = root_chord + slope[1] - slope[0]
    linear_error = abs(edges - root - f[:, None] * slope).max()
    center = edges.mean()
    k = np.sqrt(1 - f**2)
    chord = k @ (edges[:, 1] - edges[:, 0]) / (k @ k)
    ellipse_error = abs(
        edges - center - k[:, None] * np.array([-0.5, 0.5]) * chord
    ).max()
    ellipse = ellipse_error < linear_error
    if min(ellipse_error, linear_error) > 0.015 * chord or chord <= 0:
        raise ValueError("핀 평면형을 사다리꼴 또는 타원으로 근사할 수 없습니다.")
    if ellipse:
        if section != "square":
            raise ValueError(
                "쐐기·육각 핀 단면은 사다리꼴 또는 삼각 핀에서만 지원합니다."
            )
        dims = [center + chord / 2, chord, 0, 0, span, wall]
    else:
        if tip_chord < -0.002 * root_chord or root_chord <= 0:
            raise ValueError("핀 끝단의 시위 길이를 확인하세요.")
        dims = [root[1], root_chord, max(0, tip_chord), -slope[1], span, wall]
    return Blade(number, atan2(v, u), ellipse, np.array(dims), section)


def _fins(meshes, r, length):
    blades = sorted(
        (_blade(t, m.solid, r) for m in meshes for t in _projections(m, r)),
        key=lambda b: b.dims[0],
    )
    if not blades:
        raise ValueError("핀을 찾지 못했습니다. 핀이 포함된 전체 기체를 선택하세요.")
    sets = []
    for blade in blades:
        if not sets or blade.dims[0] - sets[-1][0].dims[0] > 0.01 * blade.dims[1]:
            sets.append([])
        sets[-1].append(blade)
    result = []
    for group in sets:
        angles = np.sort([b.angle for b in group])
        n = len(group)
        gaps = np.diff(angles, append=angles[0] + 2 * pi)
        if n < 3 or abs(gaps - 2 * pi / n).max() > pi / 90:
            raise ValueError("같은 위치에 등간격으로 배치된 핀이 3개 이상 필요합니다.")
        dims = np.array([b.dims for b in group])
        pos, root, tip, sweep, span, wall = dims.mean(axis=0).tolist()
        if (
            len({b.ellipse for b in group}) > 1
            or len({b.section for b in group}) > 1
            or np.any(
                np.ptp(dims, axis=0)
                > 0.015 * np.array([root, root, root, root, span, wall])
            )
        ):
            raise ValueError("같은 핀 세트 안에서 형상 또는 치수가 일치하지 않습니다.")
        if abs(pos - root) < 0.002 * r:
            pos = root
        if abs(pos - length) < 0.002 * r:
            pos = length
        kwargs = dict(position=pos, root_chord=root, span=span, n=n, rocket_radius=r)
        if group[0].ellipse:
            config = EllipticalFinsConfig(**kwargs)
        else:
            config = TrapezoidalFinsConfig(**kwargs, tip_chord=tip, sweep_length=sweep)
        result.append(
            Surface(sorted({b.solid for b in group}), config, wall, group[0].section)
        )
    return result


def recognize(solids: list[CadSolid], cylinders: list) -> Airframe:
    points = np.concatenate([np.asarray(s.vertices_m) for s in solids])
    origin, axis, r, tubes = _body(points, cylinders)
    u = np.cross(np.eye(3)[np.argmin(abs(axis))], axis)
    u /= np.linalg.norm(u)
    frame = np.column_stack((u, np.cross(axis, u), axis))
    meshes = [
        Mesh(
            s.step_index,
            (np.asarray(s.vertices_m) - origin) @ frame,
            np.asarray(s.faces),
        )
        for s in solids
    ]
    length = tubes[-1].end
    nose, error = _nose(meshes, length, r)
    fins = _fins(meshes, r, length)
    used = {t.solid for t in tubes} | {n for s in [nose, *fins] for n in s.solids}
    excluded = []
    for mesh in meshes:
        if mesh.solid in used:
            continue
        if np.linalg.norm(mesh.points[:, :2], axis=1).max() > 1.002 * r:
            raise ValueError(
                f"외부 돌출 솔리드 #{mesh.solid}의 종류를 판정하지 못했습니다."
            )
        excluded.append(mesh.solid)
    excluded.sort()
    return Airframe(origin, axis, r, tubes, nose, error, fins, excluded)
