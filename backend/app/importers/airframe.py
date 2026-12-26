"""Recognize an axisymmetric, radially finned STEP airframe in SI coordinates."""

from collections.abc import Callable
from dataclasses import dataclass
from math import atan2, pi

import numpy as np

from app.schemas.aerodynamics import DesignFinSection
from app.schemas.design import CadSolid, FinProfile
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
    radius: float
    wall: float


@dataclass
class Frustum:
    """Conical transition or boattail between two body stations."""

    solid: int
    start: float
    end: float
    aft_radius: float
    fore_radius: float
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
    section: DesignFinSection = "square"
    profile: FinProfile | None = None


@dataclass
class Airframe:
    origin: np.ndarray
    axis: np.ndarray
    tubes: list[Tube]
    frusta: list[Frustum]
    nose: Surface
    nose_error: float
    fins: list[Surface]
    excluded: list[int]


def _axis(cylinders):
    """Anchor, unit axis and coaxial (start, end, solid, radius) along that axis."""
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
    # The largest lateral area belongs to the body, inside or outside.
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
            sections.add((float(lo), float(hi), number, r))
    if not sections:
        raise ValueError("동체 길이를 판정하지 못했습니다.")
    return anchor, axis, sorted(sections)


def _frame(axis):
    u = np.cross(np.eye(3)[np.argmin(abs(axis))], axis)
    u /= np.linalg.norm(u)
    return np.column_stack((u, np.cross(axis, u), axis))


def _outline(triangles, z, directions=72):
    """Body radius at one station, or None where the outer ring is open.

    Fins only enlarge a few directions, so the body is the smallest outermost
    radius. Segment ends lie on the exact surface; their chords sag inside it.
    """
    a = triangles
    b = np.roll(triangles, -1, axis=1)
    cut = (a[:, :, 2] <= z) != (b[:, :, 2] <= z)
    rows = cut.any(axis=1)
    if not rows.any():
        return None
    start, step = a[cut], b[cut] - a[cut]
    points = start + step * ((z - start[:, 2]) / step[:, 2])[:, None]
    segments = points[:, :2].reshape(-1, 2, 2)
    theta = (np.arange(directions) + 0.37) * 2 * pi / directions
    u = np.column_stack((np.cos(theta), np.sin(theta)))
    side = np.column_stack((-u[:, 1], u[:, 0])) @ segments.transpose(0, 2, 1)
    along = u @ segments.transpose(0, 2, 1)
    # Axes after the products: segment, direction, end.
    crossed = (side[..., 0] <= 0) != (side[..., 1] <= 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = side[..., 0] / (side[..., 0] - side[..., 1])
        hit = along[..., 0] + t * (along[..., 1] - along[..., 0])
    hit = np.where(crossed & (hit > 0), hit, -np.inf)
    index = hit.argmax(axis=0)
    outermost = hit[index, np.arange(directions)]
    if not np.isfinite(outermost).all():
        return None
    ends = np.linalg.norm(segments, axis=2).max(axis=1)[index]
    return float(np.median(ends[outermost <= 1.01 * outermost.min()]))


def _wall(meshes, z, outer):
    """(solid, radial wall) of the body shell at a station; zero wall is solid."""
    for mesh in meshes:
        if not mesh.points[:, 2].min() < z < mesh.points[:, 2].max():
            continue
        triangles = mesh.points[mesh.faces]
        radius = _outline(triangles, z)
        if radius is None or abs(radius - outer) > 0.005 * outer:
            continue
        ring = next(_sections(triangles, 2, [z]))
        radii = np.sort(np.linalg.norm(ring[:, :2], axis=1))
        radii = radii[radii <= 1.002 * outer]
        gap = np.diff(radii)
        if gap.size and gap.max() > 0.002 * outer:
            return mesh.solid, outer - radii[gap.argmax()]
        return mesh.solid, 0.0
    raise ValueError("동체 외피가 되는 솔리드를 찾지 못했습니다.")


def _between(meshes, triangles, lo, hi, aft, fore):
    """Measure the body between two cylinders, or aft of the first one."""
    f = np.linspace(0.03, 0.97, 9)
    radii = [_outline(triangles, lo + q * (hi - lo)) for q in f]
    if None in radii:
        raise ValueError(
            "동체 원통 사이에 간격 또는 겹침이 있거나 후단에 돌출부가 있습니다."
        )
    radii = np.array(radii)
    slope, first = np.polyfit(f, radii, 1)
    size = radii.max()
    if abs(radii - first - slope * f).max() > 0.01 * size:
        raise ValueError(
            "직경 변화 구간이 원뿔형이 아닙니다. 곡면·계단형 트랜지션은 지원하지 않습니다."
        )
    last = first + slope
    if (aft is not None and abs(first - aft) > 0.01 * size) or abs(
        last - fore
    ) > 0.01 * size:
        raise ValueError(
            "동체에 직경 단차가 있습니다. 원뿔형 트랜지션으로 이어진 동체만 지원합니다."
        )
    aft = float(first) if aft is None else aft
    if aft < 0.02 * size:
        raise ValueError("동체 후단이 뾰족합니다. 후단 반경을 확인하세요.")
    walls = [
        _wall(meshes, lo + q * (hi - lo), r) for q, r in zip(f, radii, strict=True)
    ]
    solids = {number for number, _ in walls}
    if len(solids) != 1:
        raise ValueError("직경 변화 구간 하나는 솔리드 하나로 구성해야 합니다.")
    wall = float(np.median([w for _, w in walls]))
    if abs(aft - fore) <= 0.002 * size:
        return Tube(solids.pop(), lo, hi, fore, wall or fore)
    return Frustum(solids.pop(), lo, hi, aft, fore, wall or max(aft, fore))


def _body(meshes, sections):
    """Chain cylinders and cones from the base (minimum z) to the nose joint."""
    triangles = np.concatenate([m.points[m.faces] for m in meshes])
    bottom, top = triangles[:, :, 2].min(), triangles[:, :, 2].max()
    outer = []
    for lo, hi, number, r in sections:
        tol = max(5e-6, r * 0.002)
        radii = [_outline(triangles, lo + q * (hi - lo)) for q in (0.08, 0.5, 0.92)]
        if None in radii:
            if all(x is None or x <= r + 1.5 * tol for x in radii):
                raise ValueError("동체 원통 사이에 간격 또는 겹침이 있습니다.")
            continue
        if max(abs(x - r) for x in radii) <= 1.5 * tol:
            outer.append((lo, hi, number, r))
    if not outer:
        raise ValueError("동체 바깥 원통면을 판정하지 못했습니다.")
    pieces = []
    end, radius = float(bottom), None
    for lo, hi, number, r in outer:
        tol = max(5e-6, r * 0.002)
        if pieces and pieces[-1].solid == number and hi <= end + tol:
            continue  # cylinders split along the seam
        if lo < end - tol:
            raise ValueError("동체 원통 사이에 간격 또는 겹침이 있습니다.")
        if lo - end > tol:
            pieces.append(_between(meshes, triangles, end, lo, radius, r))
        elif radius is not None and abs(r - radius) > tol:
            raise ValueError(
                "동체에 직경 단차가 있습니다. 원뿔형 트랜지션으로 이어진 동체만 지원합니다."
            )
        else:
            lo = end
            # Treat manufacturing-level differences as one outside diameter.
            r = r if radius is None else radius
        inner = max(
            (
                x
                for a, b, n, x in sections
                if n == number and a <= lo + tol and b >= hi - tol and x < r - tol
            ),
            default=0.0,
        )
        pieces.append(Tube(number, lo, hi, float(r), float(r - inner)))
        end, radius = hi, r
    if top - end < radius:
        raise ValueError("동체에 이어진 노즈콘을 찾지 못했습니다.")
    for piece in pieces:
        piece.start -= bottom
        piece.end -= bottom
    return float(bottom), pieces


def _profile(pieces) -> Callable[[np.ndarray], np.ndarray]:
    z, r = [], []
    for piece in pieces:
        ends = (
            (piece.radius, piece.radius)
            if isinstance(piece, Tube)
            else (piece.aft_radius, piece.fore_radius)
        )
        z += [piece.start, piece.end]
        r += ends
    return lambda station: np.interp(station, z, r)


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


def _projections(mesh, body):
    """Group vertices outside the body by edge connectivity, even on a fused STEP."""
    outside = np.linalg.norm(mesh.points[:, :2], axis=1) > 1.015 * body(
        mesh.points[:, 2]
    )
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
    radius: float
    section: DesignFinSection
    # half-thickness distribution on SECTION_X, tip / root thickness
    shape: np.ndarray
    tip_ratio: float


SECTION_X = np.linspace(0, 1, 41)


def _fin_section(cuts, lower, upper, curved) -> tuple[DesignFinSection, np.ndarray]:
    """Classify the symmetric thickness distribution measured between the fin ends."""
    shapes = []
    for p, lo, hi in zip(cuts[2:-2], lower[2:-2], upper[2:-2], strict=True):
        chord, t = hi[2] - lo[2], hi[1] - lo[1]
        if chord <= 0 or t <= 0:
            continue
        xi = (hi[2] - p[:, 2]) / chord
        y = (p[:, 1] - 0.5 * (hi[1] + lo[1])) / t
        sides = []
        for sign in (1, -1):
            on_side = sign * y >= -1e-6
            x, h = xi[on_side], sign * y[on_side]
            order = np.lexsort((-h, x.round(6)))
            x, h = x[order], h[order]
            _, first = np.unique(x.round(6), return_index=True)
            sides.append(np.interp(SECTION_X, x[first], h[first]))
        shapes.append(sides)
    if not shapes:
        raise ValueError("핀 단면 두께 분포를 판정할 수 없습니다.")
    top, bottom = np.median(np.array(shapes), axis=0)
    if abs(top - bottom).max() > 0.12:
        raise ValueError(
            "핀 단면이 비대칭입니다. 캠버 또는 한쪽 베벨 핀은 지원하지 않습니다."
        )
    shape = (top + bottom) / (top + bottom).max()
    full = SECTION_X[shape >= 0.90]
    ends = shape[(SECTION_X <= 0.03) | (SECTION_X >= 0.97)].max()
    if full[0] < 0.05 and full[-1] > 0.95 and ends > 0.75:
        return "square", np.ones_like(shape)
    if curved:
        return "airfoil", shape
    ridge = SECTION_X[shape >= 0.98]
    a, b = ridge[0], ridge[-1]
    # Straight bevels with sharp edges are fully described by the two ridges.
    if max(shape[0], shape[-1]) < 0.1 and 0 < a <= b < 1:
        model = np.interp(SECTION_X, [0, a, b, 1], [0, 1, 1, 0])
        if abs(model - shape).max() <= 0.06:
            if b - a < 0.1 and 0.35 <= 0.5 * (a + b) <= 0.65:
                return "double_wedge", shape
            if b - a >= 0.1 and abs(a + b - 1) <= 0.06:
                return "hexagonal", shape
    return "beveled", shape


def _fin_profile(shape, tip_ratio) -> FinProfile | None:
    if np.all(shape == 1) and tip_ratio == 1:
        return None
    # Drop stations a straight segment reproduces within 0.2% of the thickness.
    keep, todo = {0, len(shape) - 1}, [(0, len(shape) - 1)]
    while todo:
        a, b = todo.pop()
        line = np.interp(SECTION_X[a : b + 1], SECTION_X[[a, b]], shape[[a, b]])
        error = abs(line - shape[a : b + 1])
        if error.max() > 0.002:
            k = a + int(error.argmax())
            keep.add(k)
            todo += [(a, k), (k, b)]
    stations = [
        (round(float(SECTION_X[k]), 6), round(max(0.0, float(shape[k])), 6))
        for k in sorted(keep)
    ]
    return FinProfile(stations=stations, tip_ratio=round(float(tip_ratio), 6))


def _blade(triangles, number, body, curved):
    points = triangles.reshape(-1, 3)
    rho = np.linalg.norm(points[:, :2], axis=1)
    # The innermost edge is the root; its station selects the local body radius.
    r = float(body(points[rho <= 1.01 * rho.min(), 2].mean()))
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
    if len(curved):
        turned = curved @ np.array([[u, -v, 0], [v, u, 0], [0, 0, 1]])
        low, high = local.min(axis=(0, 1)), local.max(axis=(0, 1))
        low[0], margin = 1.02 * r, 1e-6
        curved = turned[np.all((turned > low - margin) & (turned < high + margin), 1)]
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
    if abs((upper + lower)[:, 1]).max() > 0.08 * wall:
        raise ValueError(
            "핀이 기울었거나 단면에 캠버가 있습니다. 대칭 단면의 방사형 핀만 지원합니다."
        )
    section, shape = _fin_section(cuts, lower, upper, len(curved) > 0)
    tip_ratio = 1.0
    if np.ptp(thickness) > 0.06 * wall:
        slope, root = np.polyfit(f, thickness, 1)
        if abs(thickness - root - slope * f).max() > 0.05 * wall or root <= 0:
            raise ValueError(
                "핀 두께가 스팬 방향으로 불규칙합니다. 일정하거나 직선으로 변하는 두께만 지원합니다."
            )
        tip_ratio = max(0.0, (root + slope) / root)
        wall = float(root + slope / 2)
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
        if section != "square" or tip_ratio != 1:
            raise ValueError(
                "쐐기·육각·에어포일 단면과 두께 테이퍼는 사다리꼴 또는 삼각 핀에서만 지원합니다."
            )
        dims = [center + chord / 2, chord, 0, 0, span, wall]
    else:
        if tip_chord < -0.002 * root_chord or root_chord <= 0:
            raise ValueError("핀 끝단의 시위 길이를 확인하세요.")
        dims = [root[1], root_chord, max(0, tip_chord), -slope[1], span, wall]
    return Blade(
        number, atan2(v, u), ellipse, np.array(dims), r, section, shape, tip_ratio
    )


def _fins(meshes, body, length, curved):
    blades = sorted(
        (
            _blade(t, m.solid, body, curved[curved[:, 0] == m.solid, 1:])
            for m in meshes
            for t in _projections(m, body)
        ),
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
        r = group[0].radius
        shapes = np.array([b.shape for b in group])
        tapers = [b.tip_ratio for b in group]
        if (
            len({b.ellipse for b in group}) > 1
            or np.ptp([b.radius for b in group]) > 0.002 * r
            or np.ptp(shapes, axis=0).max() > 0.08
            or np.ptp(tapers) > 0.08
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
        if np.ptp(body(np.linspace(pos - root, pos, 33))) > 0.003 * r:
            raise ValueError(
                "핀 루트가 직경 변화 구간에 걸쳐 있습니다. 원통 구간에 장착된 핀만 지원합니다."
            )
        kwargs = dict(position=pos, root_chord=root, span=span, n=n, rocket_radius=r)
        if group[0].ellipse:
            config = EllipticalFinsConfig(**kwargs)
        else:
            config = TrapezoidalFinsConfig(**kwargs, tip_chord=tip, sweep_length=sweep)
        result.append(
            Surface(
                sorted({b.solid for b in group}),
                config,
                wall,
                group[0].section,
                _fin_profile(shapes.mean(axis=0), float(np.mean(tapers))),
            )
        )
    return result


def _pointed(points, sign):
    """Whether the body closes to a point at one end of the axis."""
    z = sign * points[:, 2]
    radii = np.linalg.norm(points[:, :2], axis=1)
    return radii[z >= z.max() - 1e-4 * np.ptp(z)].max() <= 0.2 * np.median(radii)


def recognize(solids: list[CadSolid], cylinders: list, curved: list) -> Airframe:
    points = [np.asarray(s.vertices_m) for s in solids]
    anchor, axis, sections = _axis(cylinders)
    local = (np.concatenate(points) - anchor) @ _frame(axis)
    ends = _pointed(local, 1), _pointed(local, -1)
    if ends[0] == ends[1]:
        raise ValueError(
            "노즈콘을 찾지 못했습니다. 한쪽 끝만 뾰족한 전체 기체를 선택하세요."
        )
    if ends[1]:
        axis = -axis
        sections = sorted((-hi, -lo, n, r) for lo, hi, n, r in sections)
    frame = _frame(axis)
    meshes = [
        Mesh(s.step_index, (p - anchor) @ frame, np.asarray(s.faces))
        for s, p in zip(solids, points, strict=True)
    ]
    bottom, pieces = _body(meshes, sections)
    origin = anchor + bottom * axis
    for mesh in meshes:
        mesh.points[:, 2] -= bottom
    body = _profile(pieces)
    length = pieces[-1].end
    nose, error = _nose(meshes, length, pieces[-1].radius)
    bends = np.array(curved, dtype=float).reshape(-1, 4)
    bends[:, 1:] = (bends[:, 1:] - origin) @ frame
    fins = _fins(meshes, body, length, bends)
    used = {p.solid for p in pieces} | {n for s in [nose, *fins] for n in s.solids}
    excluded = []
    for mesh in meshes:
        if mesh.solid in used:
            continue
        radii = np.linalg.norm(mesh.points[:, :2], axis=1)
        if np.any(radii > 1.002 * body(mesh.points[:, 2])):
            raise ValueError(
                f"외부 돌출 솔리드 #{mesh.solid}의 종류를 판정하지 못했습니다."
            )
        excluded.append(mesh.solid)
    excluded.sort()
    return Airframe(
        origin=origin,
        axis=axis,
        tubes=[p for p in pieces if isinstance(p, Tube)],
        frusta=[p for p in pieces if isinstance(p, Frustum)],
        nose=nose,
        nose_error=error,
        fins=fins,
        excluded=excluded,
    )
