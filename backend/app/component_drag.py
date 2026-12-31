"""Re-reference fixed, independently measured drag increments for RocketPy."""

from bisect import bisect_right
from math import isfinite, pi

from app.incidence_drag import axial_flow_direction
from app.schemas.aerodynamics import ComponentDrag


class IncrementModel:
    def __init__(self, entries: list[ComponentDrag], radius: float, powered: bool):
        area = pi * radius**2
        self.curves = []
        for item in entries:
            if powered and item.phase == "power_off":
                continue
            mach, values = zip(*item.mach_delta_cd, strict=True)
            scaled = [cd * item.reference_area_m2 / area for cd in values]
            if not all(isfinite(cd) for cd in scaled):
                raise ValueError("Component drag is outside the numerical range.")
            self.curves.append((mach, scaled))

    def at(self, mach: float) -> float:
        if not isfinite(mach) or mach < 0:
            raise ValueError("Invalid Mach number for component drag.")
        total = 0.0
        for xs, ys in self.curves:
            if mach > xs[-1]:
                raise ValueError(
                    f"Mach {mach:g} exceeds the component drag table limit {xs[-1]:g}."
                )
            if mach <= xs[0]:
                total += ys[0]
            else:
                i = min(bisect_right(xs, mach), len(xs) - 1)
                fraction = (mach - xs[i - 1]) / (xs[i] - xs[i - 1])
                total += ys[i - 1] + fraction * (ys[i] - ys[i - 1])
        return total

    def __call__(self, alpha, beta, mach, reynolds, pitch_rate, yaw_rate, roll_rate):
        return self.at(mach) * axial_flow_direction(alpha, beta)
