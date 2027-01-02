"""Fit one drag and one thrust multiplier to a recorded climb.

Matching the apogee alone would push every thrust, mass and timing error into drag. The
coast after burnout separates them: thrust sets how fast the coast starts, drag sets how
quickly it slows down. Both start from the recommended Monte Carlo spread as a prior, so
a coarse record moves them little. Checks on published flights: docs/VALIDATION.md.
"""

from collections.abc import Callable

import numpy as np
from rocketpy import Flight

from app.schemas import (
    FlightCalibration,
    FlightFit,
    MonteCarloDraw,
    SimulationConfig,
)
from app.simulation.engine import altimeter_height, build_simulation, run_simulation

# Logarithmic standard deviations of drag and thrust, then liftoff timing in seconds.
PRIOR = np.array([0.15, 0.05, 0.3])
POINTS = 40
# Barometer errors last for seconds: the points are worth about this many.
INDEPENDENT = 8
FLOOR = 0.003  # Smallest altitude error assumed, as a fraction of the apogee.
LIFTOFF = 0.01  # Both climbs start when they pass this fraction of the apogee.


def liftoff_time(times: np.ndarray, heights: np.ndarray, apogee: float) -> float:
    """Last upward crossing of the liftoff height."""
    level = LIFTOFF * apogee
    below = np.flatnonzero(heights[: int(np.argmax(heights))] <= level)
    if not len(below):
        return float(times[0])
    i = below[-1]
    rise = heights[i + 1] - heights[i]
    return float(times[i] + (times[i + 1] - times[i]) * (level - heights[i]) / rise)


class Climb:
    """Altimeter reading of a simulated flight, timed from the same height as a record."""

    def __init__(self, flight: Flight):
        environment = flight.env
        if len(flight.apogee_state) <= 1:
            raise ValueError("비행이 최고점에 도달하지 않아 기록과 비교할 수 없습니다.")
        solution = np.asarray(flight.solution_array, dtype=float)
        pad = float(environment.pressure(environment.elevation))
        heights = np.array(
            [
                altimeter_height(float(environment.pressure(z)), pad)
                for z in solution[:, 3]
            ]
        )
        self.apogee = float(heights.max())
        start = liftoff_time(solution[:, 0], heights, self.apogee)
        self.times = solution[:, 0] - start
        self.heights = heights
        self.apogee_time = float(flight.apogee_time) - start
        self.burnout = float(flight.rocket.motor.burn_out_time) - start

    def at(self, times) -> np.ndarray:
        # The run stops at apogee. A slower record still reads points after that time,
        # where the rocket has begun to fall.
        late = np.maximum(np.asarray(times) - self.apogee_time, 0)
        return np.interp(times, self.times, self.heights) - 9.80665 * late**2 / 2


def fly(config: SimulationConfig, drag: float, thrust: float) -> Climb:
    draw = MonteCarloDraw(
        trial=1,
        recovery_seed=0,
        wind_east_offset_m_s=0.0,
        wind_north_offset_m_s=0.0,
        mass_factor=1.0,
        drag_factor=drag,
        thrust_factor=thrust,
    )
    rocket, environment = build_simulation(config, draw=draw)
    return Climb(run_simulation(rocket, environment, config.flight))


def fit_flight(
    config: SimulationConfig,
    *,
    progress: Callable[[int], None] = lambda _: None,
    until: float = 1.0,
) -> FlightFit:
    """``until`` limits the fit to that share of the climb time, for validation."""
    record = config.flight.record
    if record is None:
        raise ValueError("Missing flight record.")
    if config.motor is None:
        raise ValueError("비행 기록과 비교하려면 모터가 필요합니다.")
    base = config.model_copy(
        update={
            "calibration": None,
            "flight": config.flight.model_copy(
                update={
                    "sensors": None,
                    "monte_carlo": None,
                    "record": None,
                    "terminate_on_apogee": True,
                }
            ),
        }
    )
    runs = 0

    def climb(values) -> Climb:
        nonlocal runs
        runs += 1
        progress(runs)
        return fly(base, float(np.exp(values[0])), float(np.exp(values[1])))

    times, heights = (np.array(column) for column in zip(*record.climb, strict=True))
    top = record.apogee_m
    now = np.zeros(3)
    flown = climb(now)
    before = flown
    if config.fitted_factors != (1, 1):
        before = climb(np.log(config.fitted_factors))
    # Compare the coast only, where the motor no longer hides the drag.
    begin = max(flown.burnout, 0.15 * record.apogee_time_s)
    if begin > min(0.7, 0.9 * until) * record.apogee_time_s:
        raise ValueError("연소가 끝난 뒤의 상승 구간이 짧아 항력을 구할 수 없습니다.")
    grid = np.linspace(begin, until * record.apogee_time_s, POINTS)
    measured = np.interp(grid, times, heights)
    prior = PRIOR.copy()
    prior[2] = max(prior[2], record.interval_s)

    def misfit(flight: Climb, shift: float) -> np.ndarray:
        return (flight.at(grid + shift) - measured) / top

    def weighting(error: np.ndarray) -> np.ndarray:
        scale = max(FLOOR, 1.4826 * float(np.median(np.abs(error))))
        # Huber weights keep short pressure spikes near Mach 1 from steering the fit.
        weight = np.minimum(1, 1.5 * scale / np.maximum(np.abs(error), 1e-12))
        return weight * INDEPENDENT / POINTS / scale**2

    def information(weight: np.ndarray) -> np.ndarray:
        return slopes.T @ (weight[:, None] * slopes) + np.diag(prior**-2)

    slopes = np.zeros((POINTS, 3))
    for iteration in range(6):
        error = misfit(flown, now[2])
        if iteration in (0, 2):
            for column, step in ((0, 0.05), (1, 0.02)):
                moved = now.copy()
                moved[column] -= step * (1 if now[column] >= 0 else -1)
                slopes[:, column] = (misfit(climb(moved), now[2]) - error) / (
                    moved[column] - now[column]
                )
        slopes[:, 2] = (misfit(flown, now[2] + 0.05) - error) / 0.05
        weight = weighting(error)
        normal = information(weight)
        change = -np.linalg.solve(normal, slopes.T @ (weight * error) + now / prior**2)
        change = np.clip(change, [-0.3, -0.1, -1], [0.3, 0.1, 1])
        for _ in range(4):
            try:
                flown = climb(now + change)
                break
            except ValueError:
                # The faster trial left the drag model's Mach range.
                change = change / 2
        else:
            raise ValueError("기록에 맞는 비행이 항력 모델의 속도 범위를 벗어납니다.")
        now = now + change
        if np.all(np.abs(change[:2]) < 0.003):
            break
    error = misfit(flown, now[2])
    # The spread belongs to the accepted flight, not to the step that led to it.
    deviation = np.sqrt(np.diag(np.linalg.inv(information(weighting(error)))))
    spread = float(np.sqrt(np.mean(error**2)))
    drag, thrust = (float(np.exp(value)) for value in now[:2])
    notes = []
    if spread > 0.015:
        notes.append(
            "보정한 뒤에도 기록과 차이가 큽니다. 기록의 시각과 고도 단위, 발사 조건을 확인하세요."
        )
    if not 0.75 <= drag <= 1.35 or not 0.9 <= thrust <= 1.1:
        notes.append(
            "보정값이 보통의 오차보다 큽니다. 질량, 추력 곡선, 핀 단면, 날씨 입력을 먼저 확인하세요."
        )
    if deviation[0] > 0.1:
        notes.append(
            "비행이 짧거나 느려 항력을 거의 구하지 못했습니다. 항력 배율은 시작값 1에 가깝게 남습니다."
        )
    return FlightFit(
        calibration=FlightCalibration(
            drag_factor=drag,
            thrust_factor=thrust,
            drag_std_pct=100 * float(deviation[0]),
            thrust_std_pct=100 * float(deviation[1]),
            drag_method=config.drag_method,
            thrust_key=config.thrust_key,
            filename=record.filename,
            sha256=record.sha256,
        ),
        measured_apogee_m=top,
        before_apogee_m=before.apogee,
        after_apogee_m=flown.apogee,
        measured_apogee_time_s=record.apogee_time_s,
        before_apogee_time_s=before.apogee_time,
        after_apogee_time_s=flown.apogee_time - float(now[2]),
        rms_error_m=spread * top,
        climb=[
            [
                float(t),
                float(np.interp(t, times, heights)),
                float(before.at(t)),
                float(flown.at(t + now[2])),
            ]
            for t in np.linspace(0, record.apogee_time_s, 60)
        ],
        notes=notes,
    )
