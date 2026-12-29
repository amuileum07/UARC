"""Recovery diagnostics and held-out replay of an airborne position update.

Never feed the measured endpoint, retrospective stage estimates or the fitted
climb into a forecast. The update sees a prefix of the track and the nominal
simulation. The independent scorer may query any *later* height on that path.
"""

from dataclasses import dataclass
from math import ceil, floor, hypot

import numpy as np

from app.schemas.recovery import (
    RecoveryBand,
    RecoveryRecord,
    RecoveryReport,
    RecoveryStage,
    RecoveryUpdate,
)
from app.simulation.engine import altimeter_height

# Fixed before replay. Both the elapsed-time and vertical scales limit how far
# a local ground-track velocity residual can be carried into unobserved air.
UPDATE_GATES_M = (1000.0, 500.0)
MEMORY_S = 60.0
MEMORY_M = 300.0
MAX_GAP_S = 3.0


def _at(rows: np.ndarray, x: float) -> np.ndarray | None:
    """Interpolate columns after the first. No extrapolation."""
    if not len(rows) or x < rows[0, 0] or x > rows[-1, 0]:
        return None
    return np.array([np.interp(x, rows[:, 0], col) for col in rows.T[1:]])


def _monotone(rows: np.ndarray) -> np.ndarray:
    """Time, height, ... to height, time, ... on the first descending pass."""
    falling = rows[np.argmax(rows[:, 1]) :]
    keep = np.r_[True, np.diff(np.minimum.accumulate(falling[:, 1])) < 0]
    result = falling[keep][::-1].copy()
    result[:, [0, 1]] = result[:, [1, 0]]
    return result


@dataclass(frozen=True)
class Stage:
    name: str
    signal: float
    opened: float
    area: float


@dataclass(frozen=True)
class Descent:
    # Increasing height, descending time, east, north.
    path: np.ndarray
    stages: tuple[Stage, ...]
    mass: float
    landed: bool
    terrain: bool = False

    def stage(self, time: float) -> int:
        return sum(event.opened <= time for event in self.stages) - 1


def simulated_descent(flight, reference: str) -> Descent | None:
    if len(flight.apogee_state) <= 1:
        return None
    env = flight.env
    values = np.asarray(flight.solution_array)[:, :4]
    z = values[:, 3] - env.elevation
    if reference == "barometric":
        pad = float(env.pressure(env.elevation))
        z = np.array(
            [altimeter_height(float(env.pressure(h)), pad) for h in values[:, 3]]
        )
    path = _monotone(np.column_stack([values[:, 0], z, values[:, 1:3]]))
    if len(path) < 2 or path[-1, 0] - path[0, 0] < 10:
        return None
    events = tuple(
        sorted(
            (
                Stage(
                    chute.name,
                    float(signal),
                    float(signal + chute.lag),
                    float(chute.cd_s),
                )
                for signal, chute in flight.parachute_events
            ),
            key=lambda item: item.opened,
        )
    )
    return Descent(
        path,
        events,
        float(flight.rocket.dry_mass),
        len(flight.impact_state) > 1,
        hasattr(flight, "ground"),
    )


def _clean(record: RecoveryRecord, peak: float) -> tuple[np.ndarray, int, int]:
    """Return (time, height, east, north), without holding a stale position."""
    heights = np.asarray(record.heights)
    accepted = []
    rejected = gaps = 0
    last_move = None
    for t, x, y in record.fixes:
        # Only an altitude already available at this timestamp can be used.
        i = np.searchsorted(heights[:, 0], t, side="right") - 1
        if i < 0 or t - heights[i, 0] > 1:
            rejected += 1
            continue
        h = heights[i, 1]
        if accepted:
            old, _, e, n = accepted[-1]
            dt = t - old
            move = hypot(x - e, y - n)
            if move > max(25, dt * (120 if t > peak + 5 else 600)):
                rejected += 1
                continue
            if move > 0.05:
                last_move = t
            elif last_move is not None and t - last_move > 4 and h > 25:
                rejected += 1
                continue
            if dt > MAX_GAP_S:
                gaps += 1
        else:
            last_move = t
        accepted.append((t, h, x, y))
    return np.asarray(accepted).reshape(-1, 4), gaps, rejected


def _position(fixes: np.ndarray, time: float) -> np.ndarray | None:
    if not len(fixes) or time < fixes[0, 0] or time > fixes[-1, 0]:
        return None
    i = np.searchsorted(fixes[:, 0], time)
    if fixes[i, 0] != time and fixes[i, 0] - fixes[i - 1, 0] > MAX_GAP_S:
        return None
    return _at(fixes, time)[1:]


def observed_ground(flight, record: RecoveryRecord) -> float | None:
    """Express surveyed terrain at the last fix in the logger's height frame."""
    if not hasattr(flight, "ground"):
        return 0.0
    if not record.fixes:
        return None
    env = flight.env
    try:
        ground = flight.ground.at(*record.fixes[-1][1:])
    except ValueError:
        # A log can extend beyond the terrain grid even when the model fits.
        return None
    if record.reference == "geometric":
        return ground - env.elevation
    return altimeter_height(
        float(env.pressure(ground)), float(env.pressure(env.elevation))
    )


def _contact(fixes: np.ndarray, peak: float, ground_m: float) -> np.ndarray | None:
    """Conservative terminal-window inference, never a surveyed location."""
    if len(fixes) < 4 or fixes[-1, 0] - peak < 3:
        return None
    recent = fixes[fixes[:, 0] >= fixes[-1, 0] - 2]
    if len(recent) < 4 or recent[-1, 0] - recent[0, 0] < 1.5:
        return None
    t, h, x, y = recent.T
    center = np.array([np.median(x), np.median(y)])
    if (
        abs(np.median(h) - ground_m) > 25
        or abs(np.polyfit(t - t[0], h, 1)[0]) > 1.5
        or np.ptp(h) > 9
        or np.max(np.hypot(x - center[0], y - center[1])) > 4
        or np.max(fixes[:, 1]) - ground_m < 40
        or not np.any(np.hypot(np.diff(x), np.diff(y)) > 0.01)
        or not np.any(np.hypot(fixes[:, 2] - x[-1], fixes[:, 3] - y[-1]) > 3)
    ):
        return None
    return center


def compare_bands(
    obs: np.ndarray, fixes: np.ndarray, model: Descent
) -> list[RecoveryBand]:
    top = min(obs[-1, 0], model.path[-1, 0])
    bottom = max(0.0, obs[0, 0], model.path[0, 0])
    bands = []
    for upper in range(floor(top / 100) * 100, ceil(bottom / 100) * 100, -100):
        lower = upper - 100
        t1, t2 = (_at(obs, h)[0] for h in (upper, lower))
        s1, s2 = (_at(model.path, h) for h in (upper, lower))
        if t2 <= t1 or s2[0] <= s1[0]:
            continue
        # Never interpolate an altimeter outage across a whole band.
        segment = obs[
            max(0, np.searchsorted(obs[:, 0], lower) - 1) : np.searchsorted(
                obs[:, 0], upper
            )
            + 1,
            1,
        ]
        if np.any(-np.diff(segment) > MAX_GAP_S):
            continue
        p1, p2 = (_position(fixes, t) for t in (t1, t2))
        residual = None
        if p1 is not None and p2 is not None:
            residual = tuple(
                (p2 - p1) / (t2 - t1) - (s2[1:] - s1[1:]) / (s2[0] - s1[0])
            )
        bands.append(
            RecoveryBand(
                upper_m=upper,
                lower_m=lower,
                observed_s=t2 - t1,
                predicted_s=s2[0] - s1[0],
                position_error_m=hypot(*(p2 - s2[1:])) if p2 is not None else None,
                drift_residual_m_s=residual,
            )
        )
    return bands


def compare_stages(
    record: RecoveryRecord, obs: np.ndarray, model: Descent, bands: list[RecoveryBand]
) -> list[RecoveryStage]:
    """Estimate effective Cd*S from ratios of settled sink speeds in like air."""
    stages = []
    for i, stage in enumerate(model.stages):
        usable = []
        for band in bands:
            t = _at(model.path, band.upper_m)[0]
            end = t + band.predicted_s
            if t < stage.opened + 5 or model.stage(end) != i or band.lower_m < 50:
                continue
            if i + 1 < len(model.stages) and end >= model.stages[i + 1].signal:
                continue
            t_obs = _at(obs, band.upper_m)[0]
            if t_obs < record.openings.get(stage.name, -np.inf) + 5:
                continue
            if i + 1 < len(model.stages):
                after = model.stages[i + 1].name
                if t_obs + band.observed_s >= min(
                    record.triggers.get(after, np.inf),
                    record.openings.get(after, np.inf),
                ):
                    continue
            usable.append(band)
        sink = nominal = estimate = None
        if len(usable) >= 2:
            sink = 100 / float(np.median([b.observed_s for b in usable]))
            nominal = 100 / float(np.median([b.predicted_s for b in usable]))
            ratio = float(np.median([b.observed_s / b.predicted_s for b in usable]))
            estimate = (
                stage.area
                * ratio**2
                * (record.descent_mass_kg or model.mass)
                / model.mass
            )
        baseline = scaled = None
        if len(usable) > 2:
            early = float(np.median([b.observed_s / b.predicted_s for b in usable[:2]]))
            held = usable[2:]
            baseline = float(np.mean([abs(b.observed_s - b.predicted_s) for b in held]))
            scaled = float(
                np.mean([abs(b.observed_s - early * b.predicted_s) for b in held])
            )
        stages.append(
            RecoveryStage(
                name=stage.name,
                signal_s=stage.signal,
                open_s=stage.opened,
                measured_signal_s=record.triggers.get(stage.name),
                measured_open_s=record.openings.get(stage.name),
                assumed_cd_s_m2=stage.area,
                estimated_cd_s_m2=estimate,
                observed_sink_m_s=sink,
                predicted_sink_m_s=nominal,
                bands=len(usable),
                validation_bands=max(0, len(usable) - 2),
                nominal_mae_s=baseline,
                scaled_mae_s=scaled,
            )
        )
    return stages


@dataclass(frozen=True)
class Prediction:
    # From current location down to the simulated ground, in increasing height.
    path: np.ndarray
    time_factor: float
    residual: tuple[float, float]


def update_descent(model: Descent, prefix: np.ndarray) -> Prediction | None:
    """Re-anchor, then update the current stage using only the last 15 s.

    Input columns are time, pad-relative altitude, east, north. No observation
    after the update is passed to this function. A shifted path cannot be used
    for terrain intersection, so terrain runs retain only the nominal score.
    """
    if not len(prefix) or model.terrain:
        return None
    now, height, x, y = prefix[-1]
    start = _at(model.path, height)
    if start is None or height <= model.path[0, 0]:
        return None
    stage = model.stage(start[0])
    factor = 1.0
    residual = np.zeros(2)
    if stage >= 0:
        recent = prefix[prefix[:, 0] >= now - 15]
        cuts = np.flatnonzero(np.diff(recent[:, 0]) > MAX_GAP_S)
        if len(cuts):
            recent = recent[cuts[-1] + 1 :]
        # Exclude opening transients and other parachutes from the fit.
        for t, h, e, n in recent:
            old = _at(model.path, h)
            if old is None or old[0] < model.stages[stage].opened + 5:
                continue
            if now - t >= 5 and h - height >= 15 and start[0] > old[0]:
                factor = float(np.clip((now - t) / (start[0] - old[0]), 0.5, 2.0))
                residual = np.array([x - e, y - n]) / (now - t) - (
                    start[1:] - old[1:]
                ) / (start[0] - old[0])
            break
    # Subdivide long solver steps and insert the next event boundary exactly.
    low = model.path[0, 0]
    levels = np.arange(height, low, -20.0).tolist() + [low]
    limit = model.stages[stage + 1].opened if stage + 1 < len(model.stages) else np.inf
    if start[0] < limit < model.path[0, 1]:
        levels.append(float(np.interp(limit, model.path[::-1, 1], model.path[::-1, 0])))
    levels = np.array(sorted(set(levels), reverse=True))
    states = np.column_stack(
        [np.interp(levels, model.path[:, 0], col) for col in model.path.T[1:]]
    )
    elapsed = np.diff(states[:, 0])
    active = (stage >= 0) & (states[:-1, 0] < limit - 1e-6)
    scales = np.where(active, factor, 1.0)
    dt = elapsed * scales
    mid_t = np.cumsum(dt) - dt / 2
    mid_drop = height - (levels[1:] + levels[:-1]) / 2
    decay = np.exp(-mid_t / MEMORY_S - mid_drop / MEMORY_M)
    increments = (
        np.diff(states[:, 1:], axis=0) * scales[:, None]
        + (active * dt * decay)[:, None] * residual
    )
    pos = np.vstack([[x, y], [x, y] + np.cumsum(increments, axis=0)])
    return Prediction(np.column_stack([levels, pos])[::-1], factor, tuple(residual))


def score_updates(
    model: Descent, fixes: np.ndarray, peak: float, target: np.ndarray, height: float
) -> list[RecoveryUpdate]:
    result = []
    base = _at(model.path, height)
    if base is None:
        return result
    for gate in UPDATE_GATES_M:
        passed = np.flatnonzero((fixes[:, 0] > peak) & (fixes[:, 1] <= gate))
        if not len(passed):
            continue
        i = passed[0]
        time, h, x, y = fixes[i]
        if h < gate * 0.85 or height >= h or fixes[-1, 0] - time < 5:
            continue
        prediction = update_descent(model, fixes[: i + 1])
        if prediction is None:
            continue
        start = _at(model.path, h)
        forecast = _at(prediction.path, height)
        result.append(
            RecoveryUpdate(
                gate_m=gate,
                observed_height_m=h,
                observation_s=time,
                observed_xy_m=(x, y),
                predicted_xy_m=tuple(forecast),
                sink_time_factor=prediction.time_factor,
                drift_residual_m_s=prediction.residual,
                target_height_m=height,
                lead_s=fixes[-1, 0] - time,
                baseline_error_m=hypot(*(target - base[1:])),
                position_only_error_m=hypot(*(target - base[1:] - [x, y] + start[1:])),
                updated_error_m=hypot(*(target - forecast)),
            )
        )
    return result


def assess_recovery(
    record: RecoveryRecord, model: Descent, *, ground_m: float | None = 0.0
) -> RecoveryReport:
    obs = _monotone(np.asarray(record.heights))
    peak = obs[-1, 1]
    fixes, gaps, rejected = _clean(record, peak)
    peak_xy = _position(fixes, peak)
    bands = compare_bands(obs, fixes, model)
    stages = compare_stages(record, obs, model, bands)
    status = "no_fix"
    last = height = prediction = target = landing = matched = latest = None
    updates = []
    if len(fixes) and fixes[-1, 0] > peak:
        last, height = fixes[-1, :2]
        contact = _contact(fixes, peak, ground_m) if ground_m is not None else None
        status = "touchdown_inferred" if contact is not None else "partial"
        if contact is None and model.landed and height > 25:
            live = update_descent(model, fixes)
            if live is not None:
                latest = tuple(live.path[0, 1:])
        target = contact if contact is not None else fixes[-1, 2:]
        z = model.path[0, 0] if contact is not None else height
        state = _at(model.path, z)
        if state is not None and (contact is None or model.landed):
            prediction = state[1:]
            if contact is not None:
                landing = hypot(*(prediction - target))
            else:
                matched = hypot(*(prediction - target))
            updates = score_updates(model, fixes, peak, target, z)
    return RecoveryReport(
        reference=record.reference,
        status=status,
        last_fix_s=last,
        last_height_m=height,
        target_xy_m=None if target is None else tuple(target),
        predicted_xy_m=None if prediction is None else tuple(prediction),
        landing_error_m=landing,
        same_height_error_m=matched,
        latest_landing_xy_m=latest,
        apogee_error_xy_m=None
        if peak_xy is None
        else hypot(*(peak_xy - model.path[-1, 2:])),
        gaps=gaps,
        rejected_fixes=rejected,
        bands=bands,
        stages=stages,
        updates=updates,
    )
