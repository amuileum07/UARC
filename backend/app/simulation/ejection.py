"""Black-powder ejection charge: gas pressure, shear pins and the coupler stroke.

The gas follows the ideal-gas sizing used in rocketry, p = m R T / V, extended to a bay
that grows while the stages slide apart. The product R T is the powder's gas energy per
kilogram. 22.16 ft-lbf/(lbm R) and 3307 R, the values of common sizing calculators, give
2.19e5 J/kg; thermochemical estimates are up to 40 % higher (R. Nakka, "Sizing the
Ejection Charge", 2024). Heat lost to the walls is not modeled.
"""

from dataclasses import dataclass
from math import pi, sqrt

import numpy as np
from scipy.integrate import solve_ivp

from app.schemas import EjectionChargeConfig

GAMMA = 1.2
AIR_GAS_CONSTANT = 287.05
DISCHARGE = 0.6
SLIDE_LIMIT_S = 2.0


@dataclass(frozen=True)
class EjectionOutcome:
    separated: bool
    relative_speed_m_s: float
    peak_pressure_pa: float  # Above the air outside.
    margin: float  # Largest force on the closed bay over pins plus friction.
    stroke_time_s: float | None


def _leak_rate(pressure: float, ambient: float, energy: float, area: float) -> float:
    """Mass flow through a hole for gas with specific energy R T, kg/s."""
    if area <= 0 or pressure <= ambient:
        return 0.0
    ratio = max(ambient / pressure, (2 / (GAMMA + 1)) ** (GAMMA / (GAMMA - 1)))
    flow = 2 * GAMMA / (GAMMA - 1) * (ratio ** (2 / GAMMA) - ratio ** (1 + 1 / GAMMA))
    return DISCHARGE * area * pressure * sqrt(flow / energy)


def fire_charge(
    charge: EjectionChargeConfig,
    *,
    ambient_pa: float,
    ambient_k: float,
    reduced_mass_kg: float,
    pull_n: float = 0.0,
    strength: float = 1.0,
) -> EjectionOutcome:
    """Slide two stages apart along their axis.

    ``pull_n`` is the force already pulling the joint open (negative while it is
    pushed shut) and ``strength`` scales the gas energy for dispersion.
    """
    area = pi * charge.bay_diameter_m**2 / 4
    vent = charge.vent_area_mm2 * 1e-6
    powder = charge.charge_mass_g * 1e-3
    burn, energy = charge.burn_time_s, charge.gas_energy_j_kg * strength
    held = charge.shear_pins * charge.pin_strength_n + charge.friction_n
    volume = area * charge.bay_length_m

    def pressure(x: float, heat: float) -> float:
        return (GAMMA - 1) * heat / (volume + area * max(x, 0.0))

    def force(state) -> float:
        return (pressure(state[0], state[2]) - ambient_pa) * area + pull_n

    def rates(t, state, moving: bool):
        x, v, heat, mass = state
        p = pressure(x, heat)
        specific = p * (volume + area * max(x, 0.0)) / mass
        leak = _leak_rate(p, ambient_pa, specific, vent)
        fed = powder / burn if t < burn else 0.0
        push = (force(state) - charge.friction_n) / reduced_mass_kg if moving else 0.0
        return [
            v,
            push,
            fed * energy / (GAMMA - 1)
            - leak * specific * GAMMA / (GAMMA - 1)
            - p * area * v,
            fed - leak,
        ]

    def run(start, state, stop, moving, events=()):
        return solve_ivp(
            lambda t, y: rates(t, y, moving),
            (start, stop),
            state,
            rtol=1e-8,
            atol=[1e-9, 1e-9, 1e-6, 1e-12],
            max_step=burn / 20 if start < burn else np.inf,
            events=events,
        )

    def breaks(_, state):
        return force(state) - held

    breaks.direction = 1
    air = [0.0, 0.0, ambient_pa * volume / (GAMMA - 1)]
    state = [*air, ambient_pa * volume / (AIR_GAS_CONSTANT * ambient_k)]
    closed = run(0.0, state, burn, False, breaks)
    forces = [force(y) for y in closed.y.T]
    margin = max(forces) / held if held > 0 else float("inf")
    margin = max(margin, 0.0)
    gauge = [pressure(0.0, y[2]) - ambient_pa for y in closed.y.T]
    if forces[0] >= held:
        start, state = 0.0, list(closed.y[:, 0])
    elif closed.t_events[0].size:
        start, state = float(closed.t_events[0][0]), list(closed.y_events[0][0])
    else:
        return EjectionOutcome(False, 0.0, max(0.0, *gauge), margin, None)

    def leaves(_, y):
        return y[0] - charge.stroke_m

    def stops(_, y):
        return y[1] + 1e-9

    leaves.terminal = stops.terminal = True
    leaves.direction, stops.direction = 1, -1
    peak = pressure(0.0, state[2]) - ambient_pa
    for stop in (burn, SLIDE_LIMIT_S):  # The feed ends abruptly at the burn time.
        if start >= stop:
            continue
        slide = run(start, state, stop, True, (leaves, stops))
        peak = max(peak, *(pressure(y[0], y[2]) - ambient_pa for y in slide.y.T))
        if slide.t_events[0].size:
            exit_state = slide.y_events[0][0]
            return EjectionOutcome(
                True,
                float(exit_state[1]),
                max(0.0, float(peak)),
                margin,
                float(slide.t_events[0][0]),
            )
        if slide.t_events[1].size:
            break
        start, state = stop, list(slide.y[:, -1])
    return EjectionOutcome(False, 0.0, max(0.0, float(peak)), margin, None)
