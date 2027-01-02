"""Sample the dense solver output in sensor, controller, recovery order."""

from importlib.metadata import version
from math import isclose
from typing import override

import numpy as np
from rocketpy import Flight

from app.avionics.flight import ControlLoop
from app.schemas import FlightConfig


def sensor_kinematics(state, derivative, *, fixed_attitude, interval=None):
    """Prepare a private IMU state without changing the integrator's solution."""
    sensed = state
    rates = list(derivative)
    if fixed_attitude:
        # RocketPy's 3-DOF parachute phase holds the quaternion constant.
        # Angular rates left in the 6-DOF vector belong to the previous phase.
        sensed = state.copy()
        sensed[10:13] = [0.0] * 3
    if interval is not None:
        # At a derivative discontinuity use the causal impulse over the last
        # accelerometer period. Never inspect future trajectory samples.
        dt, previous_velocity = interval
        if dt <= 0:
            raise ValueError("Non-increasing accelerometer clock.")
        rates[3:6] = [
            (v - prev) / dt
            for v, prev in zip(state[3:6], previous_velocity, strict=True)
        ]
    return sensed, rates


def bench_flight(
    base: type[Flight], settings: FlightConfig, loop: ControlLoop
) -> type[Flight]:
    if version("rocketpy") != "1.13.0" or not settings.time_overshoot:
        raise RuntimeError("Bench control requires RocketPy 1.13.0 dense output.")

    class SynchronousFlight(base):
        _last_sample = -1.0
        _previous_accel = None

        @override
        def _Flight__check_simulation_events(self, phase, phase_index, node_index):
            ended = super()._Flight__check_simulation_events(
                phase, phase_index, node_index
            )
            if ended:
                # RocketPy skips its ordinary sampling pass at rail and ground
                # crossings. Fill through the detected root, never beyond it.
                self._sample_interval(phase, phase_index, node_index, terminal=True)
            return ended

        @override
        def _Flight__process_overshootable_nodes(self, phase, phase_index, node_index):
            return self._sample_interval(phase, phase_index, node_index, terminal=False)

        def _sample_interval(self, phase, phase_index, node_index, *, terminal):
            start = max(0, phase.solver.t_old - 1e-10)
            nodes = self.TimeNodes()
            nodes.add_sensors(self.rocket.sensors, start, self.t + 1e-10)
            nodes.add_controllers([loop], start, self.t + 1e-10)
            if not nodes:
                return False
            nodes.sort()
            nodes.merge()
            interpolate = phase.solver.dense_output()
            for index, node in enumerate(nodes):
                if node.t <= self._last_sample + 1e-10:
                    continue
                self._last_sample = node.t
                node.y_sol = interpolate(node.t)
                if node._component_sensors:
                    derivative = phase.derivative(node.t, node.y_sol)
                    fixed = phase.derivative == self.u_dot_parachute
                    interval = None
                    if any(
                        s.name == "accelerometer" for s, _ in node._component_sensors
                    ):
                        if fixed:
                            loop.fixed_attitude_samples += 1
                        elif self._previous_accel is not None and isclose(
                            node.t,
                            self.rocket.motor.burn_out_time,
                            rel_tol=0,
                            abs_tol=1e-10,
                        ):
                            last_time, last_velocity = self._previous_accel
                            interval = node.t - last_time, last_velocity
                        self._previous_accel = node.t, tuple(node.y_sol[3:6])
                    sensed, rates = sensor_kinematics(
                        node.y_sol, derivative, fixed_attitude=fixed, interval=interval
                    )
                    if interval is not None:
                        loop.burnout_sample = {
                            "time_s": float(node.t),
                            "interval_s": float(interval[0]),
                            "point_az_m_s2": float(derivative[5]),
                            "mean_az_m_s2": float(rates[5]),
                        }
                    self._Flight__measure_sensors(
                        node._component_sensors,
                        rates,
                        node.t,
                        sensed,
                    )
                    for device, _ in node._component_sensors:
                        if device.name == "accelerometer":
                            loop.on_acceleration(
                                device.measurement, node.y_sol, self.env
                            )
                if not node._controllers:
                    continue
                loop.on_tick(node.t, node.y_sol, self.sensors, self.env)
                if not self.parachutes:
                    continue
                if terminal and len(self.impact_state) > 1:
                    continue  # On the ground. No parachute can open any more.
                opened = len(self.rocket.parachutes) - len(self.parachutes)
                released = sum(map(loop.released, range(loop.parachutes)))
                if terminal and released > opened:
                    raise RuntimeError(
                        "Recovery and rail/ground crossing share a solver step. Reduce max_time_step."
                    )
                node.parachutes = self.parachutes[:]
                if self._Flight__check_overshootable_parachute_triggers(
                    node, nodes, index, phase, phase_index, node_index
                ):
                    # RocketPy rewinds to the command before applying lag and
                    # parachute drag. Discard a tentative peak beyond that time.
                    if len(self.apogee_state) > 1 and self.apogee_time > node.t:
                        if self.solution[-2][0] > node.t:
                            self.solution.pop(-2)
                        self.apogee_state = np.array([0])
                        self.apogee_time = 0
                        self.apogee = 0
                    return True
            return False

    return SynchronousFlight
