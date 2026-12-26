"""Mass integrals of closed, consistently wound triangular solids."""

import numpy as np

from app.schemas.design import CadPartDesign, CadSolid


def _closed_shell(solid: CadSolid):
    # Every directed half-edge must have exactly one oppositely wound twin.
    owner = {}
    for i, (a, b, c) in enumerate(solid.faces):
        for edge in ((a, b), (b, c), (c, a)):
            if edge in owner or edge[0] == edge[1]:
                raise ValueError(
                    "STL에 중복 모서리가 있거나 면 방향이 일치하지 않습니다."
                )
            owner[edge] = i
    neighbors = [[] for _ in solid.faces]
    for (a, b), i in owner.items():
        if (b, a) not in owner:
            raise ValueError("열린 STL입니다. 모든 면이 닫힌 솔리드를 선택하세요.")
        neighbors[i].append(owner[b, a])
    seen, todo = set(), [0]
    while todo:
        i = todo.pop()
        if i not in seen:
            seen.add(i)
            todo.extend(neighbors[i])
    if len(seen) != len(neighbors):
        raise ValueError("연결된 단일 STL 솔리드만 지원합니다.")
    if len({a for a, _ in owner}) != len(solid.vertices_m):
        raise ValueError("Unused STL vertex.")


def _rotation(angles):
    # Fixed rocket axes, X followed by Y followed by Z.
    a = np.deg2rad(angles)
    x, y, z = np.sin(a)
    u, v, w = np.cos(a)
    return (
        np.array([[w, -z, 0], [z, w, 0], [0, 0, 1]])
        @ np.array([[v, 0, y], [0, 1, 0], [-y, 0, v]])
        @ np.array([[1, 0, 0], [0, u, -x], [0, x, u]])
    )


def _moments(solid: CadSolid):
    _closed_shell(solid)
    points = np.asarray(solid.vertices_m)
    scale = np.ptp(points, axis=0).max()
    if scale <= 0 or len(np.unique(points, axis=0)) != len(points):
        raise ValueError("STL에 중복 좌표가 있습니다.")
    # Integrate near the bounding box to avoid cancellation for offset CAD origins.
    origin = (points.max(axis=0) + points.min(axis=0)) / 2
    local = points - origin
    triangles = local[np.asarray(solid.faces)]
    a, b, c = triangles.transpose(1, 0, 2)
    normal = np.cross(b - a, c - a)
    if np.any(np.linalg.norm(normal, axis=1) <= 1e-15 * scale**2):
        raise ValueError("STL에 면적이 0인 삼각형이 있습니다.")
    # Each face spans a signed tetrahedron with the local origin. Normalizing
    # by signed volume also handles a uniformly reversed shell.
    volumes = np.einsum("ij,ij->i", a, normal) / 6
    signed = float(volumes.sum())
    if abs(signed) <= 1e-13 * scale**3:
        raise ValueError("STL의 유효 부피가 너무 작습니다.")
    weights = volumes / signed
    sums = a + b + c
    centroid = weights @ sums / 4
    second = (
        sums.T @ (weights[:, None] * sums)
        + np.einsum("i,ijk,ijl->kl", weights, triangles, triangles)
    ) / 20
    covariance = second - np.outer(centroid, centroid)
    if not np.isfinite(covariance).all() or np.linalg.eigvalsh(covariance)[0] <= 0:
        raise ValueError("STL 질량 분포가 유효하지 않습니다.")
    return abs(signed), origin + centroid, covariance


def volume_centroid(moments):
    """Mounting reference of a rigid group: independent of the chosen materials."""
    volume = sum(v for v, _, _ in moments)
    return volume, sum((v / volume) * c for v, c, _ in moments)


def solid_properties(part: CadPartDesign, densities: list[float]):
    """Rocket-frame mass properties; densities follow [solid, *other_solids]."""
    solids = [part.solid, *part.other_solids]
    moments = [_moments(solid) for solid in solids]
    volume, origin = volume_centroid(moments)
    masses = [d * v for d, (v, _, _) in zip(densities, moments, strict=True)]
    mass = sum(masses)
    centroid = sum((m / mass) * c for m, (_, c, _) in zip(masses, moments, strict=True))
    # Parallel-axis terms preserve the actual offsets within a rigid STEP group.
    covariance = sum(
        (m / mass) * (cov + np.outer(c - centroid, c - centroid))
        for m, (_, c, cov) in zip(masses, moments, strict=True)
    )
    rotation = _rotation(part.rotation_deg)
    covariance = rotation @ covariance @ rotation.T
    tensor = mass * (np.trace(covariance) * np.eye(3) - covariance)
    inertia = tensor[[0, 1, 2, 0, 0, 1], [0, 1, 2, 1, 2, 2]]
    mount = np.array([*part.offset_m, part.position])
    center = mount + rotation @ (centroid - origin)
    points = np.concatenate([s.vertices_m for s in solids])
    mounted = (points - origin) @ rotation.T + mount
    z = mounted[:, 2]
    # Envelope about the body axis, including the lateral mounting offset.
    radius = float(np.hypot(mounted[:, 0], mounted[:, 1]).max())
    profile = [[float(z.min()), radius], [float(z.max()), radius]]
    return mass, center, inertia, profile, tuple(map(float, origin)), volume
