"""Slender-body transonic increments for the detailed drag model, Mach 0-1.2.

Every term comes from theory or from data other than the team flights used for
validation. Equations, sources and errors: docs/AERODYNAMICS.md, transonic_v1.
"""

from math import atan, cos, pi, sqrt

import numpy as np

from app.compressible_drag import _TRANSONIC_CONE
from app.schemas.aerodynamics import DragGeometry, TransonicGeometry

MAX_MACH = 1.2
# These profiles start with a zero cross-section slope and meet the tube smoothly,
# so the slender-body integral converges. Other shapes have no finite value.
SMOOTH_NOSES = ("ogive", "parabolic", "lvhaack", "vonkarman", "haack")
_PEAK = max(cd for _, cd in _TRANSONIC_CONE)
_RISE = ((0.7, 0.0), *((mach, cd / _PEAK) for mach, cd in _TRANSONIC_CONE))


def smooth(start: float, end: float, value: float) -> float:
    t = min(1.0, max(0.0, (value - start) / (end - start)))
    return t * t * (3 - 2 * t)


def wave_factor(profile: list[tuple[float, float]]) -> float:
    """Von Karman slender-body wave drag as Cd x (length / base diameter)^2.

    The minimum-drag von Karman nose gives exactly 1. With x = (1 - cos θ)/2 and
    dS/dx = Σ b_k sin kθ on unit length and base area, the factor is π²/16 Σ k b_k².
    """
    x, radius = np.asarray(profile, dtype=float).T
    order = np.argsort(x)
    x, radius = x[order], radius[order]
    # Zero radius at the tip, whichever end the profile starts from.
    if radius[0] > radius[-1]:
        x, radius = -x[::-1], radius[::-1]
    x = (x - x[0]) / (x[-1] - x[0])
    count = 200
    angle = (np.arange(count) + 0.5) * pi / count
    edges = (1 - np.cos(np.arange(count + 1) * pi / count)) / 2
    area = (np.interp(edges, x, radius) / radius[-1]) ** 2
    slope = np.diff(area) / np.diff(edges)
    order = np.arange(1, 16)
    terms = 2 / count * (np.sin(order[:, None] * angle) @ slope)
    return float(pi**2 / 16 * np.sum(order * terms**2))


def nose_wave_cd(kind, profile, length, radius, reference) -> float:
    """Wave Cd on the reference area at Mach 1.05, where the measured rise peaks."""
    if kind == "conical":
        # A cone has no finite slender-body value: use NACA RM L53K17, L/D = 3.
        factor = _PEAK * 3**2
    elif kind in SMOOTH_NOSES:
        factor = wave_factor(profile)
    else:
        raise ValueError(
            "Mach 0–1.2 automatic Cd0 supports conical, ogive, parabolic and Haack "
            "noses. Use subsonic_v2 or a measured curve for this nose."
        )
    return factor * (2 * radius / length) ** 2 * (radius / reference) ** 2


def fin_wave_cd(count, root, tip, span, thickness, sweep, reference) -> float:
    """Sonic thickness drag, Barrowman (1967) Eq. 4-35, with cos² midchord sweep."""
    area = (root + tip) * span / 2
    ratio = thickness * span / area
    parameter = span**2 / area * ratio ** (1 / 3)
    sonic = 1.15 * ratio ** (5 / 3)
    sonic *= 1.61 + parameter - sqrt((parameter - 1.43) ** 2 + 0.578)
    midchord = atan((sweep + (tip - root) / 2) / span)
    return max(0.0, count * sonic * area / (pi * reference**2) * cos(midchord) ** 2)


def boattail_wave_cd(half_angle: float, front: float, aft: float, reference) -> float:
    """Mean pressure coefficient -θ on the projected area of an attached boattail."""
    return half_angle * (front**2 - aft**2) / reference**2


def pressure_terms(geometry: DragGeometry, mach: float, subsonic_base: float):
    """Return nose, fin and boattail wave Cd, and closed base Cd."""
    shape: TransonicGeometry = geometry.transonic
    rise = float(np.interp(mach, *zip(*_RISE, strict=True)))
    base_ratio = (geometry.base_radius_m or geometry.reference_radius_m) ** 2
    base_ratio /= geometry.reference_radius_m**2
    # Blunt base: the subsonic relation up to Mach 0.9, Fleeman's 0.25/M from 1.05.
    weight = smooth(0.9, 1.05, mach)
    supersonic = 0.25 / max(mach, 1.0) * base_ratio**1.5
    return (
        shape.nose_wave_cd * rise,
        shape.fin_wave_cd * smooth(0.85, 1.0, mach),
        shape.boattail_wave_cd * smooth(0.85, 1.05, mach),
        subsonic_base * (1 - weight) + supersonic * weight,
    )
