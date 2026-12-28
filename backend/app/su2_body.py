"""Wall-layer mesh and pressure checks for the axisymmetric SU2 body solve.

x increases aft. A meridional outer block follows the nose and each conical
station. A second block fills the wake from the base to the downstream plane.
The blocks share their interface nodes. Neither block contains the fins.
"""

import math
from itertools import pairwise
from pathlib import Path

import numpy as np


def _spacing(end, first, ratio, cap):
    distances = [0.0]
    while distances[-1] + first < end:
        distances.append(distances[-1] + first)
        first = min(first * ratio, cap)
    if len(distances) > 1 and end - distances[-1] <= 0.45 * first:
        distances.pop()
    return np.array([*distances, end])


def _quads(ids):
    return np.stack(
        [ids[:-1, :-1], ids[1:, :-1], ids[1:, 1:], ids[:-1, 1:]], axis=-1
    ).reshape(-1, 4)


def _edges(row):
    return np.column_stack((row[:-1], row[1:]))


def body_grid(shape, level, max_mach, *, coarse_control=False):
    """Build in units of maximum radius, then return physical coordinates in m."""
    scale = shape["radius"]
    length = shape["length"] / scale
    nose = shape["nose"][-1][0] / scale
    base = shape["body"][-1][1] / scale
    far = 2 * length
    density = {"preview": 1.0, "standard": 1.35, "fine": 1.75}[level]
    # Cap the physical first spacing on larger/faster bodies. Verify actual
    # y+ in the converged solution since the wall shear is unknown here.
    first = min(6e-5, 1.2e-6 / scale * min(1, 1.2 / max_mach)) / density
    if not 0 < base <= 1.000001 or not 0 < nose < length:
        raise ValueError("축대칭 동체의 길이와 바닥 반지름을 확인하세요.")
    if (far / 5) * (far / 6) > 500_000:
        raise ValueError("축대칭 벽면 격자가 노드 한도를 초과했습니다.")
    upstream = -_spacing(far, 0.04 / density, 1.22, 5)[::-1]
    stations = [upstream, np.linspace(0, nose, int(42 * density) + 1)[1:]]
    for left, right in pairwise(shape["body"]):
        a, b = left[0] / scale, right[0] / scale
        steps = math.ceil((b - a) * density / 0.17)
        stations.append(np.linspace(a, b, steps + 1)[1:])
    x = np.concatenate(stations)
    x[-1] = length
    base_index = len(x) - 1
    profile = np.array([*shape["nose"], *shape["body"][1:]]).T / scale
    radius = np.interp(x, *profile, left=0)
    normal = _spacing(far, first, 1.27, 6)
    inner = base - _spacing(base, 0.008 / density, 1.18, 0.075 / density)[::-1]
    # Grade both the radial layers on the body and the axial layers on the
    # flat base. Keep a finer wake grid for the first four base radii.
    aft = _spacing(2 * far, 5 * first, 1.24, 0.15 / density)
    aft = aft[aft < 4 * base]
    aft = np.r_[
        aft[:-1], aft[-1] + _spacing(2 * far - aft[-1], 0.15 / density, 1.25, 6)
    ]
    if coarse_control:
        # Validation only. Remove the near-wall rows in both blocks without
        # changing the body stations, disk radii or far-field boundaries.
        normal = np.r_[0, normal[normal >= 0.04]]
        aft = np.r_[0, aft[aft >= 0.04]]
    x = np.r_[x, length + aft[1:]]
    radius = np.r_[radius, np.repeat(base, len(aft) - 1)]
    if len(x) * len(normal) + len(aft) * (len(inner) - 1) > 500000:
        raise ValueError("축대칭 벽면 격자가 노드 한도를 초과했습니다.")
    u, v = np.meshgrid(x, normal, indexing="ij")
    # Fan out the rows away from solid walls, keeping the far boundary fixed.
    spread = np.clip(np.maximum(-x, x - length) * 0.018, 0.0, 0.35)
    v += spread[:, None] * (1 - np.exp(-np.arange(len(normal)) / 12)) * (1 - v / far)
    v += radius[:, None] * (1 - v / far)
    if np.any(np.diff(x) <= 0) or np.any(np.diff(v, axis=1) <= 0):
        raise ValueError("축대칭 격자에 뒤집힌 셀이 있습니다.")
    outer = np.arange(u.size).reshape(u.shape)
    points = np.column_stack((u.ravel(), v.ravel()))
    u, v = np.meshgrid(length + aft, inner[:-1], indexing="ij")
    wake = np.column_stack(
        ((np.arange(u.size) + len(points)).reshape(u.shape), outer[base_index:, 0])
    )
    points = np.vstack((points, np.column_stack((u.ravel(), v.ravel())))) * scale
    tip = len(upstream) - 1
    boundaries = {
        "rocket": np.vstack(
            (_edges(outer[tip : base_index + 1, 0]), _edges(wake[0, ::-1]))
        ),
        "axis": np.vstack((_edges(outer[: tip + 1, 0]), _edges(wake[:, 0]))),
        "farfield": np.vstack(
            (
                _edges(outer[0, ::-1]),
                _edges(outer[::-1, -1]),
                _edges(outer[-1]),
                _edges(wake[-1]),
            )
        ),
    }
    return points, np.vstack((_quads(outer), _quads(wake))), boundaries


def write_body_mesh(path: Path, shape, options, *, coarse_control=False):
    points, cells, boundaries = body_grid(
        shape, options.level, options.mach[-1], coarse_control=coarse_control
    )
    with path.open("x", encoding="ascii") as file:
        file.write(f"NDIME= 2\nNELEM= {len(cells)}\n")
        np.savetxt(file, np.c_[cells, np.arange(len(cells))], fmt="9 %d %d %d %d %d")
        file.write(f"NPOIN= {len(points)}\n")
        np.savetxt(file, np.c_[points, np.arange(len(points))], fmt="%.16g %.16g %d")
        file.write(f"NMARK= {len(boundaries)}\n")
        for name, edges in boundaries.items():
            file.write(f"MARKER_TAG= {name}\nMARKER_ELEMS= {len(edges)}\n")
            np.savetxt(file, edges, fmt="3 %d %d")
    return len(cells)


def surface_fields(path: Path):
    """Read wall coordinates, Cp and y+ from SU2's ASCII legacy VTK output."""
    text = path.read_text(encoding="ascii")
    try:
        header, coordinates = text.split("POINTS ", 1)[1].split("\n", 1)
        count = int(header.split()[0])
        xyz = np.array(coordinates.split("CELLS", 1)[0].split(), dtype=float).reshape(
            count, 3
        )

        def scalar(name):
            block = text.split(f"SCALARS {name} ", 1)[1].split(
                "LOOKUP_TABLE default", 1
            )[1]
            data = block.split("SCALARS", 1)[0].split("VECTORS", 1)[0]
            return np.array(data.split(), dtype=float).reshape(count)

        cp = scalar("Pressure_Coefficient")
        y_plus = scalar("Y_Plus")
    except (ValueError, IndexError) as error:
        raise ValueError("SU2 축대칭 압력·y+ 출력 형식을 확인하세요.") from error
    if not all(np.isfinite(a).all() for a in (xyz, cp, y_plus)) or count < 4:
        raise ValueError("SU2 벽면 출력에 누락되거나 비정상인 수치가 있습니다.")
    return xyz, cp, y_plus


def read_body_surface(path: Path, shape, pressure_cd: float) -> tuple[float, float]:
    """Integrate Cp on rings and check it against the independent SU2 force sum."""
    xyz, cp, y_plus = surface_fields(path)
    if np.min(y_plus) < 0 or not 0 < np.max(y_plus) < 5:
        raise ValueError(
            f"벽면 격자 y+ 최댓값 {np.max(y_plus):.2f}. 5 미만이 필요합니다. 격자를 세분화하세요."
        )
    x, radius = xyz[:, :2].T
    base = np.flatnonzero(np.isclose(x, shape["length"], rtol=1e-6, atol=0))
    if len(base) < 3 or len(base) == len(x):
        raise ValueError("SU2 바닥면 압력 분포가 없습니다.")
    base = base[np.argsort(radius[base])]
    if (
        radius[base[0]] != 0
        or not math.isclose(radius[base[-1]], shape["body"][-1][1], rel_tol=1e-6)
        or np.any(np.diff(radius[base]) <= 0)
    ):
        raise ValueError("SU2 바닥면 압력이 중심에서 가장자리까지 이어지지 않습니다.")
    side = np.setdiff1d(np.arange(len(x)), base)
    side = np.r_[side[np.argsort(x[side])], base[-1]]

    def axial_force(indices):
        r = radius[indices] / shape["radius"]
        return float(2 * np.trapezoid(cp[indices] * r, r))

    # Surface orientation runs from the rim toward the axis on the disk.
    base_cd = -axial_force(base)
    if not math.isclose(axial_force(side) + base_cd, pressure_cd, abs_tol=5e-5):
        raise ValueError("SU2 벽면 압력 적분값이 동체 압력 항력과 일치하지 않습니다.")
    return base_cd, float(np.max(y_plus))
