"""Flight-only axial drag correction for RocketPy's two body-plane angles."""

from math import atan, cos, hypot, isfinite, pi, radians, tan

from app.schemas.aerodynamics import IncidenceModel

PEAK_ANGLE = radians(17)
BROADSIDE = pi / 2
# Drag without an incidence correction keeps its size up to this far from broadside.
REVERSAL_COS = cos(radians(80))


def _smoothstep(t: float) -> float:
    return t * t * (3 - 2 * t)


def axial_flow_direction(alpha: float, beta: float) -> float:
    """1 for nose-first and -1 for tail-first flow, passing 0 smoothly at broadside.

    RocketPy always pushes drag toward the tail, which would speed up a rocket that
    falls tail first. The value is exactly 1 up to 80 degrees of total incidence.
    """
    if alpha == beta == 0:
        return 1.0
    largest = max(abs(alpha), abs(beta))
    if not isfinite(alpha) or not isfinite(beta) or largest > pi:
        raise ValueError("Body-plane angles must be finite radians in [-π, π].")
    if abs(alpha) == BROADSIDE or abs(beta) == BROADSIDE:
        return 0.0
    size = min(1.0, 1 / hypot(1, tan(alpha), tan(beta)) / REVERSAL_COS)
    return -size if largest > BROADSIDE else size


def axial_drag_factor(alpha: float, beta: float) -> float:
    """Signed CA/Cd0 from Niskanen §3.4.7, mirrored for tail-first flow.

    RocketPy supplies atan2(vy, vz) and atan2(vx, vz) in radians for the
    air-relative body velocity. Both denominators are the same axial speed.
    RocketPy separately applies surface normal forces, so their projection
    onto the velocity must not be added to the axial coefficient again.
    """
    if alpha == beta == 0:
        return 1.0
    largest = max(abs(alpha), abs(beta))
    if not isfinite(alpha) or not isfinite(beta) or largest > pi:
        raise ValueError("Body-plane angles must be finite radians in [-π, π].")
    if abs(alpha) == BROADSIDE or abs(beta) == BROADSIDE:
        return 0.0
    angle = atan(hypot(tan(alpha), tan(beta)))
    if angle <= PEAK_ANGLE:
        scale = 1 + 0.3 * _smoothstep(angle / PEAK_ANGLE)
    else:
        scale = 1.3 * _smoothstep((BROADSIDE - angle) / (BROADSIDE - PEAK_ANGLE))
    # The flight integrator applies -q A CA along body z. Reverse its sign
    # when vz < 0 so axial drag still removes energy from relative motion.
    return -scale if largest > BROADSIDE else scale


def incidence_note(model: IncidenceModel) -> str:
    if model == "off":
        return (
            "The flight uses the supplied drag without an angle-of-attack correction. "
            "Its direction reverses when the rocket moves tail first."
        )
    return (
        "The reference Cd0 is for zero incidence. During flight, the Niskanen "
        "estimate scales axial drag with total incidence (1.30 at 17°) in both "
        "thrust phases. Component increments only follow the flow direction. Large angles, "
        "reverse flow and high-speed corrections are unvalidated."
    )
