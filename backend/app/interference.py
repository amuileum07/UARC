"""On-demand overlap check between modelled solids in rocket coordinates (m).

Lines parallel to the body axis sample the shared x-y bounds of every pair. Each
solid contributes signed entry/exit crossings, so nested shells, bores and
reversed STL windings need no special cases. Tubes, noses and packed cylinders
use exact revolved profiles; CAD solids and fins use their triangles.
"""

from dataclasses import dataclass
from itertools import combinations
from math import cos, isfinite, pi, radians, sin

import numpy as np

from app.cad import _moments, _rotation, volume_centroid
from app.design import compile_design, parts_report, resolve_joints
from app.schemas.design import (
    AssemblyBody,
    AssemblyCheck,
    BodyTubeDesign,
    CadPartDesign,
    Interference,
    MassComponentDesign,
    RocketDesign,
    SurfaceDesign,
)
from app.schemas.propulsion import GenericMotorConfig

# Pairs sharing less than about 1/8000 of their common projection can be missed.
SAMPLES = 8192
_CHUNK = 2_000_000


@dataclass
class Revolved:
    """Closed (radius, z) polygon revolved about a line parallel to the body axis."""

    axis: tuple[float, float]
    polygon: np.ndarray

    def bounds(self):
        r = self.polygon[:, 0].max()
        x, y = self.axis
        z = self.polygon[:, 1]
        return np.array([x - r, y - r, z.min()]), np.array([x + r, y + r, z.max()])

    def shrink(self, distance):
        points = self.polygon
        edges = np.roll(points, -1, axis=0) - points
        length = np.linalg.norm(edges, axis=1)
        area = np.sum(points[:, 0] * edges[:, 1] - points[:, 1] * edges[:, 0])
        normals = np.column_stack((edges[:, 1], -edges[:, 0])) * np.sign(area)
        # The axis itself is not a surface.
        on_axis = (points[:, 0] <= 0) & (np.roll(points[:, 0], -1) <= 0)
        normals = np.where(
            ((length > 0) & ~on_axis)[:, None],
            normals / np.maximum(length, 1e-300)[:, None],
            0,
        )
        k = np.arange(len(points))
        pairs = np.column_stack((k, np.roll(k, 1)))
        moved = points + _inward(normals, pairs.ravel(), np.repeat(k, 2), distance)
        moved[:, 0] = np.maximum(moved[:, 0], 0)
        return Revolved(self.axis, moved)

    def crossings(self, xy):
        rho = np.hypot(xy[:, 0] - self.axis[0], xy[:, 1] - self.axis[1])
        a, b = self.polygon, np.roll(self.polygon, -1, axis=0)
        area = np.sum(a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1])
        edge, line = np.nonzero((a[:, :1] <= rho) != (b[:, :1] <= rho))
        dr = b[edge, 0] - a[edge, 0]
        t = (rho[line] - a[edge, 0]) / dr
        z = a[edge, 1] + t * (b[edge, 1] - a[edge, 1])
        return line, z, (np.sign(dr) * np.sign(area)).astype(int)


@dataclass
class Mesh:
    vertices: np.ndarray
    faces: np.ndarray

    def bounds(self):
        return self.vertices.min(axis=0), self.vertices.max(axis=0)

    def _normals(self):
        a, b, c = self.vertices[self.faces].transpose(1, 0, 2)
        return np.cross(b - a, c - a)

    def shrink(self, distance):
        normals = self._normals()
        length = np.linalg.norm(normals, axis=1, keepdims=True)
        normals = np.where(length > 0, normals / np.maximum(length, 1e-300), 0)
        faces = np.repeat(np.arange(len(self.faces)), 3)
        shift = _inward(
            normals, faces, self.faces.ravel(), distance, len(self.vertices)
        )
        return Mesh(self.vertices + shift, self.faces)

    def crossings(self, xy):
        order = np.argsort(xy[:, 0])
        x = xy[order, 0]
        corners = self.vertices[self.faces]
        double_area = self._normals()[:, 2]
        low, high = corners.min(axis=1), corners.max(axis=1)
        first = np.searchsorted(x, low[:, 0])
        count = np.searchsorted(x, high[:, 0], side="right") - first
        flat = abs(double_area) <= 1e-18
        outside = (high[:, 1] < xy[:, 1].min()) | (low[:, 1] > xy[:, 1].max())
        count[flat | outside] = 0
        ends = np.cumsum(count)
        found = [(np.zeros(0, int), np.zeros(0), np.zeros(0, int))]
        begin = 0
        while begin < len(count):
            base = ends[begin - 1] if begin else 0
            stop = max(begin + 1, int(np.searchsorted(ends, base + _CHUNK)))
            n = count[begin:stop]
            tri = np.repeat(np.arange(begin, begin + len(n)), n)
            inner = np.arange(len(tri)) - np.repeat(np.cumsum(n) - n, n)
            line = order[first[tri] + inner]
            y = xy[line, 1]
            near = (y >= low[tri, 1]) & (y <= high[tri, 1])
            tri, line = tri[near], line[near]
            a, b, c = corners[tri].transpose(1, 0, 2)
            p = xy[line]
            wa = _cross(b[:, :2] - p, c[:, :2] - p) / double_area[tri]
            wb = _cross(c[:, :2] - p, a[:, :2] - p) / double_area[tri]
            wc = 1 - wa - wb
            hit = (wa > 0) & (wb > 0) & (wc > 0)
            z = wa * a[:, 2] + wb * b[:, 2] + wc * c[:, 2]
            # An outward normal facing the tail marks the entry along +z.
            sign = -np.sign(double_area[tri]).astype(int)
            found.append((line[hit], z[hit], sign[hit]))
            begin = stop
        return tuple(np.concatenate(part) for part in zip(*found, strict=True))


def _cross(a, b):
    return a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]


def _inward(normals, faces, vertices, distance, count=None):
    """Vertex shifts that move every adjoining face inward by one distance."""
    count = len(normals) if count is None else count
    dim = normals.shape[1]
    n = normals[faces]
    matrix, target = np.zeros((count, dim, dim)), np.zeros((count, dim))
    np.add.at(matrix, vertices, n[:, :, None] * n[:, None, :])
    np.add.at(target, vertices, -distance * n)
    inverse = np.linalg.pinv(matrix, rcond=0.02, hermitian=True)
    return np.einsum("ijk,ik->ij", inverse, target)


def _outward(vertices, faces):
    points = vertices - vertices.mean(axis=0)
    a, b, c = points[faces].transpose(1, 0, 2)
    signed = np.einsum("ij,ij->", a, np.cross(b, c))
    return Mesh(vertices, faces if signed > 0 else faces[:, ::-1])


def _shell(profile, thickness):
    points = np.array([(r, z) for z, r in profile])
    inner = points[::-1] - [thickness, 0]
    inner[:, 0] = np.maximum(inner[:, 0], 0)
    ring = np.concatenate((points, inner))
    return ring[np.any(ring != np.roll(ring, 1, axis=0), axis=1)]


def _cylinder(offset, center, radius, length):
    low, high = center - length / 2, center + length / 2
    return Revolved(
        tuple(offset), np.array([(0, low), (radius, low), (radius, high), (0, high)])
    )


def _fins(component, outline):
    """Plate envelope of the whole set; bevels and airfoils are thinner."""
    surface = component.surface
    points = np.array(outline)
    points = points[np.any(points != np.roll(points, 1, axis=0), axis=1)]
    n, half = len(points), component.thickness / 2
    if component.fin_profile is not None:
        half *= max(1, component.fin_profile.tip_ratio) * 2
        half /= 1 + component.fin_profile.tip_ratio
    cant = radians(surface.cant_angle)
    plate = np.concatenate(
        [
            np.column_stack((points[:, 0], np.full(n, side), points[:, 1]))
            for side in (-half, half)
        ]
    )
    x = surface.rocket_radius + plate[:, 0]
    y = plate[:, 1] * cos(cant) + plate[:, 2] * sin(cant)
    z = surface.position + plate[:, 2] * cos(cant) - plate[:, 1] * sin(cant)
    k = np.arange(1, n - 1)
    cap = np.column_stack((np.zeros_like(k), k, k + 1))
    i = np.arange(n)
    j = (i + 1) % n
    faces = np.concatenate(
        (
            cap,
            cap[:, ::-1] + n,
            np.column_stack((i, i + n, j)),
            np.column_stack((j, i + n, j + n)),
        )
    )
    blade = _outward(np.column_stack((x, y, z)), faces)
    vertices, triangles = [], []
    for copy in range(surface.n):
        angle = 2 * pi * copy / surface.n
        c, s = cos(angle), sin(angle)
        turn = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        vertices.append(blade.vertices @ turn.T)
        triangles.append(blade.faces + copy * 2 * n)
    return Mesh(np.concatenate(vertices), np.concatenate(triangles))


def _bodies(design, reports):
    """Yield (identity, solid, smallest modelled thickness)."""
    for component in design.components:
        report = reports[component.id]
        name = AssemblyBody(component_id=component.id)
        profile = report["outline_z_radius_m"]
        if isinstance(component, CadPartDesign):
            solids = [component.solid, *component.other_solids]
            _, origin = volume_centroid([_moments(s) for s in solids])
            rotation = _rotation(component.rotation_deg)
            mount = np.array([*component.offset_m, component.position])
            for solid in solids:
                points = (np.array(solid.vertices_m) - origin) @ rotation.T + mount
                yield (
                    AssemblyBody(
                        component_id=component.id, step_index=solid.step_index
                    ),
                    _outward(points, np.array(solid.faces)),
                    float(np.ptp(np.array(solid.vertices_m), axis=0).min()),
                )
        elif isinstance(component, SurfaceDesign) and report["fin_outline_m"]:
            solid = _fins(component, report["fin_outline_m"])
            yield name, solid, component.thickness
        elif isinstance(component, (BodyTubeDesign, SurfaceDesign)):
            solid = Revolved((0, 0), _shell(profile, component.thickness))
            yield name, solid, component.thickness
        else:
            if isinstance(component, MassComponentDesign):
                radius, length = component.radius, component.length
            else:
                radius, length = component.packed_radius, component.packed_length
            if radius > 0 and length > 0:
                solid = _cylinder(
                    component.offset_m, component.position, radius, length
                )
                yield name, solid, min(radius, length)
    motor = design.motor
    if isinstance(motor, GenericMotorConfig):
        forward = motor.coordinate_system_orientation == "nozzle_to_combustion_chamber"
        center = design.motor_position + (1 if forward else -1) * motor.chamber_position
        solid = _cylinder((0, 0), center, motor.chamber_radius, motor.chamber_height)
        yield AssemblyBody(component_id="motor"), solid, motor.chamber_radius


def _overlap(first, second):
    """Estimated shared volume and its axial range, or None."""
    (low_a, high_a), (low_b, high_b) = first.bounds(), second.bounds()
    low, high = np.maximum(low_a, low_b), np.minimum(high_a, high_b)
    if np.any(high <= low):
        return None
    # The R2 low-discrepancy sequence has no rows aligned with flat CAD walls.
    k = np.arange(1, SAMPLES + 1)[:, None]
    unit = (0.5 + k * np.array([0.7548776662466927, 0.5698402909980532])) % 1
    xy = low[:2] + unit * (high - low)[:2]
    line_a, z_a, sign_a = first.crossings(xy)
    line_b, z_b, sign_b = second.crossings(xy)
    # A line grazing an edge has unbalanced crossings and is left out.
    closed = (np.bincount(line_a, sign_a, SAMPLES) == 0) & (
        np.bincount(line_b, sign_b, SAMPLES) == 0
    )
    line = np.concatenate((line_a, line_b))
    z = np.concatenate((z_a, z_b))
    in_a = np.concatenate((sign_a, np.zeros_like(sign_b)))
    in_b = np.concatenate((np.zeros_like(sign_a), sign_b))
    order = np.lexsort((z, line))
    order = order[closed[line[order]]]
    z = z[order]
    shared = (np.cumsum(in_a[order]) > 0) & (np.cumsum(in_b[order]) > 0)
    shared = np.flatnonzero(shared[:-1]) if len(shared) else shared
    length = z[shared + 1] - z[shared] if len(shared) else np.zeros(0)
    solid = length > 1e-12
    if not solid.any():
        return None
    area = float(np.prod((high - low)[:2])) / max(1, int(closed.sum()))
    return (
        float(length.sum() * area),
        (float(z[shared][solid].min()), float(z[shared + 1][solid].max())),
    )


def check_assembly(design: RocketDesign, *, tolerance_m: float = 1e-4) -> AssemblyCheck:
    """Find overlaps deeper than the tolerance; touching faces are not reported.

    Each solid shrinks by half the tolerance, limited to a quarter of thin walls.
    Point masses and motors without an outer chamber size have no volume.
    """
    if not isfinite(tolerance_m) or not 0 < tolerance_m <= 0.01:
        raise ValueError("간섭 허용값은 0보다 크고 10 mm 이하여야 합니다.")
    design, _ = resolve_joints(design)
    report = compile_design(design)[1] if design.has_airframe else parts_report(design)
    bodies = [
        (name, solid.shrink(min(tolerance_m / 2, thickness / 4)))
        for name, solid, thickness in _bodies(
            design, {c["id"]: c for c in report["components"]}
        )
    ]
    found = []
    for (first, a), (second, b) in combinations(bodies, 2):
        if overlap := _overlap(a, b):
            volume, span = overlap
            found.append(
                Interference(
                    first=first, second=second, volume_m3=volume, axial_range_m=span
                )
            )
    found.sort(key=lambda item: -item.volume_m3)
    modelled = {name.component_id for name, _ in bodies}
    skipped = [c.id for c in design.components if c.id not in modelled]
    if design.motor is not None and "motor" not in modelled:
        skipped.append("motor")
    return AssemblyCheck(
        tolerance_m=tolerance_m,
        bodies=len(bodies),
        pairs_checked=len(bodies) * (len(bodies) - 1) // 2,
        skipped_components=skipped,
        interferences=found,
    )
