"""Tether loads against closed-form solutions, conservation laws and a second solver."""

import math
import unittest
from unittest.mock import patch

import numpy as np
from scipy.integrate import solve_ivp
from test_design import compile_payload
from test_staging import two_stage_design_payload

from app.schemas import (
    CompiledStackConfig,
    CompiledStageConfig,
    EnvironmentConfig,
    FlightConfig,
    ParachuteConfig,
    RocketConfig,
    SeparationConfig,
    SimulationConfig,
    StageTetherConfig,
)
from app.simulation import multistage
from app.simulation.engine import (
    build_environment,
    build_motor,
    build_rocket,
    build_surface,
)

G = 9.81


def body(mass, center, *, inertia=None, parachutes=()):
    return RocketConfig(
        radius=0.03,
        mass=mass,
        inertia=inertia or (0.05 * mass, 0.05 * mass, 0.002 * mass),
        power_off_drag=0,
        power_on_drag=0,
        center_of_mass_without_motor=center,
        parachutes=list(parachutes),
    )


def join(parts):
    mass = sum(p.mass for p in parts)
    center = sum(p.mass * p.center_of_mass_without_motor for p in parts) / mass
    across = sum(
        p.inertia[0] + p.mass * (p.center_of_mass_without_motor - center) ** 2
        for p in parts
    )
    return body(
        mass,
        center,
        inertia=(across, across, sum(p.inertia[2] for p in parts)),
        parachutes=[c for p in parts for c in p.parachutes],
    )


def configure(parts, links, *, state, max_time, rtol=1e-9, atol=1e-9):
    stages, first = [], 0
    for i, part in enumerate(parts):
        count = len(part.parachutes)
        stages.append(
            CompiledStageConfig(
                id=f"s{i + 1}",
                name=f"s{i + 1}",
                rocket=part,
                separation=links[i] if i < len(links) else None,
                parachute_indices=list(range(first, first + count)),
            )
        )
        first += count
    return SimulationConfig(
        environment=EnvironmentConfig(latitude=90, longitude=0, elevation=0, gravity=G),
        motor=None,
        rocket=join(parts),
        flight=FlightConfig(
            rail_length=1.0,
            inclination=90,
            heading=0,
            max_time=max_time,
            rtol=rtol,
            atol=atol,
            initial_solution=(0, *state),
        ),
        stages=stages,
        upper_stacks=[
            CompiledStackConfig(from_stage_index=k, rocket=join(parts[k:]))
            for k in range(1, len(parts) - 1)
        ],
    )


def fly(config):
    """Run without the Coriolis term and keep the full state history of every stage."""
    captured = {}
    build, finalize = (
        multistage._build_environment_for_run,
        multistage._finalize_multistage_result,
    )

    def still_earth(*args):
        environment = build(*args)
        environment.earth_rotation_vector = [0.0, 0.0, 0.0]
        return environment

    def capture(**kwargs):
        captured.update(kwargs)
        return finalize(**kwargs)

    with (
        patch.object(multistage, "_build_environment_for_run", still_earth),
        patch.object(multistage, "_finalize_multistage_result", capture),
    ):
        result = multistage.run_multistage_simulation(config)
    return result, captured["stage_histories"]


def cord(length, stiffness, damping, lower=0.5, upper=0.5):
    return StageTetherConfig(
        length_m=length,
        stiffness_n_m=stiffness,
        damping_ratio=damping,
        lower_attachment_m=lower,
        upper_attachment_m=upper,
    )


def totals(parts, histories, tether, *, stiffness):
    """Momentum, spin about the common centre and energy at each shared time."""
    times = sorted(set.intersection(*({r[0] for r in h} for h in histories)))
    rows = []
    for time in times:
        states = [next(r[1] for r in h if r[0] == time) for h in histories]
        masses = np.array([p.mass for p in parts])
        x = np.array([u[0:3] for u in states])
        v = np.array([u[3:6] for u in states])
        centre, drift = masses @ x / masses.sum(), masses @ v / masses.sum()
        spin, energy = np.zeros(3), 0.0
        ends = []
        for part, u, xi, vi, station in zip(
            parts, states, x - centre, v - drift, (tether[0], tether[1]), strict=True
        ):
            rotation = multistage._quat_to_matrix(u[6:10])
            inertia = np.array(part.inertia[:3])
            spin += part.mass * np.cross(xi, vi) + rotation @ (inertia * u[10:13])
            energy += part.mass * (vi @ vi) / 2 + inertia @ (u[10:13] ** 2) / 2
            arm = station - part.center_of_mass_without_motor
            ends.append(u[0:3] + rotation[:, 2] * arm)
        stretch = max(0.0, np.linalg.norm(ends[1] - ends[0]) - tether[2])
        rows.append(
            [
                time,
                *(drift + [0, 0, G * time]),
                *spin,
                energy + stiffness * stretch**2 / 2,
            ]
        )
    return np.array(rows)


class TetherPhysicsTests(unittest.TestCase):
    def test_damped_snatch_peak_matches_the_closed_form(self):
        """A cord pulled at 7.2 m/s peaks at the maximum of kx + cv for a damped spring."""
        m1, m2, k, impulse = 2.0, 1.0, 9600.0, 4.8
        mu = m1 * m2 / (m1 + m2)
        omega, speed = math.sqrt(k / mu), impulse / mu
        for damping in (0.05, 0.2, 0.4, 0.8):
            config = configure(
                [body(m1, 0.3), body(m2, 0.7)],
                [
                    SeparationConfig(
                        trigger="time",
                        trigger_value=0.1,
                        impulse_n_s=impulse,
                        tether=cord(3.6, k, damping),
                    )
                ],
                state=(0, 0, 250, 0, 0, 25, 1, 0, 0, 0, 0, 0, 0),
                max_time=0.7,
            )
            result, _ = fly(config)
            damped = omega * math.sqrt(1 - damping**2)
            t = np.linspace(0, math.pi / damped, 200_001)
            decay = speed * np.exp(-damping * omega * t)
            stretch = decay * np.sin(damped * t) / damped
            rate = decay * np.cos(damped * t) - damping * omega * stretch
            force = k * stretch + 2 * damping * mu * omega * rate
            tether = result.summary["tethers"][0]
            with self.subTest(damping=damping):
                self.assertAlmostEqual(
                    tether["max_tension_n"], force.max(), delta=0.005 * force.max()
                )
                self.assertAlmostEqual(
                    tether["max_elongation_m"],
                    stretch.max(),
                    delta=0.005 * stretch.max(),
                )
                loaded = force > 0
                self.assertAlmostEqual(
                    tether["total_impulse_n_s"],
                    np.trapezoid(force[loaded], t[loaded]),
                    delta=0.02 * impulse,
                )

    def test_offset_cord_between_tumbling_stages_keeps_momentum_spin_and_energy(self):
        """An undamped cord is conservative; a damped one only ever removes energy."""
        parts = [body(2.0, 0.3), body(1.0, 0.8)]
        for damping in (0.0, 0.2):
            config = configure(
                parts,
                [
                    SeparationConfig(
                        trigger="time",
                        trigger_value=0.1,
                        impulse_n_s=4.0,
                        tether=cord(1.5, 3000.0, damping, 0.1, 1.1),
                    )
                ],
                state=(0, 0, 400, 3, -2, 20, 1, 0, 0, 0, 2.5, -1.0, 0.6),
                max_time=6.0,
            )
            result, histories = fly(config)
            tether = result.summary["tethers"][0]
            self.assertGreaterEqual(tether["taut_event_count"], 2)
            rows = totals(parts, histories, (0.1, 1.1, 1.5), stiffness=3000.0)
            rows = rows[rows[:, 0] > 0.1 + 1e-6]
            with self.subTest(damping=damping):
                np.testing.assert_allclose(
                    rows[:, 1:4], [[3, -2, 20]] * len(rows), atol=1e-5
                )
                spin = np.linalg.norm(rows[0, 4:7])
                self.assertGreater(spin, 0.5)
                np.testing.assert_allclose(
                    rows[:, 4:7], rows[:1, 4:7].repeat(len(rows), 0), atol=1e-4 * spin
                )
                energy = rows[:, 7]
                if damping:
                    self.assertLess(np.diff(energy).max(), 1e-5 * energy[0])
                    self.assertLess(energy[-1], 0.9 * energy[0])
                else:
                    np.testing.assert_allclose(energy, energy[0], rtol=1e-4)

    def test_chain_under_a_canopy_carries_the_weight_below_each_cord(self):
        """At terminal speed each cord holds exactly the weight hanging from it."""
        canopy = ParachuteConfig(
            name="main", cd_s=2.0, trigger="apogee", lag=0.0, radius=0.8, height=0.8
        )
        parts = [body(1.5, 0.2), body(0.8, 0.6), body(1.0, 1.0, parachutes=[canopy])]
        config = configure(
            parts,
            [
                SeparationConfig(
                    trigger="time",
                    trigger_value=0.05 + 0.05 * i,
                    impulse_n_s=1.0,
                    tether=cord(3.0, 4000.0, 0.3, 0.4 + 0.4 * i, 0.4 + 0.4 * i),
                )
                for i in range(2)
            ],
            state=(0, 0, 900, 0, 0, 0.1, 1, 0, 0, 0, 0, 0, 0),
            max_time=40.0,
            rtol=1e-7,
            atol=1e-7,
        )
        result, histories = fly(config)
        lower, upper = (track[4][-1, 1] for track in result.tether_tracks)
        self.assertAlmostEqual(lower, 1.5 * G, delta=0.01 * G)
        self.assertAlmostEqual(upper, 2.3 * G, delta=0.02 * G)
        speed = -histories[2][-1][1][5]
        rho = 1.225 * (1 - 2.25577e-5 * histories[2][-1][1][2]) ** 4.2559
        self.assertAlmostEqual(speed, math.sqrt(2 * 3.3 * G / (rho * 2.0)), delta=0.02)

    def test_canopy_snatch_matches_an_independent_integrator(self):
        """Line stretch below an opened canopy, solved again with two point masses."""
        m_low, m_top, k, damping, length = 3.0, 1.2, 5000.0, 0.15, 6.0
        cd_s, radius, height, added = 0.9, 0.6, 0.6, 1.0
        canopy = ParachuteConfig(
            name="main",
            cd_s=cd_s,
            trigger="apogee",
            lag=0.0,
            radius=radius,
            height=height,
            porosity=0.0,
        )
        config = configure(
            [body(m_low, 0.3), body(m_top, 0.9, parachutes=[canopy])],
            [
                SeparationConfig(
                    trigger="time",
                    trigger_value=0.05,
                    tether=cord(length, k, damping, 0.3, 0.9),
                )
            ],
            state=(0, 0, 500, 0, 0, 0.1, 1, 0, 0, 0, 0, 0, 0),
            max_time=3.0,
        )
        result, _ = fly(config)
        environment = result.environment
        chute = result.primary_rocket.parachutes[0]
        volume = 2 / 3 * math.pi * radius**2 * height
        added = chute.added_mass_coefficient

        def rhs(_, y):
            z1, v1, z2, v2 = y
            rho = environment.density.get_value_opt(z2)
            top = m_top + added * rho * volume
            stretch = (z2 - z1) - length
            reduced = m_low * top / (m_low + top)
            tension = 0.0
            if stretch > 0:
                damper = 2 * damping * math.sqrt(k * reduced)
                tension = max(0.0, k * stretch + damper * (v2 - v1))
            drag = 0.5 * rho * cd_s * v2 * v2
            return [v1, tension / m_low - G, v2, (drag - m_top * G - tension) / top]

        track = result.tether_tracks[0][4]
        start = next(r for r in result.stage_tracks[0][2] if r[0] >= 0.05 - 1e-9)
        top0 = next(r for r in result.stage_tracks[1][2] if r[0] >= 0.05 - 1e-9)
        times = track[track[:, 0] > 0.06, 0]
        exact = solve_ivp(
            rhs,
            (start[0], 3.0),
            [start[3], start[6], top0[3], top0[6]],
            method="DOP853",
            rtol=1e-11,
            atol=1e-11,
            max_step=5e-4,
            dense_output=True,
        )
        distance = np.array([exact.sol(t)[2] - exact.sol(t)[0] for t in times])
        np.testing.assert_allclose(track[track[:, 0] > 0.06, 2], distance, atol=2e-4)
        fine = np.linspace(start[0], 3.0, 200_001)
        z1, v1, z2, v2 = exact.sol(fine)
        rho = np.array([environment.density.get_value_opt(z) for z in z2[::1000]])
        top = m_top + added * np.interp(fine, fine[::1000], rho) * volume
        damper = 2 * damping * np.sqrt(k * m_low * top / (m_low + top))
        stretch = z2 - z1 - length
        force = np.where(stretch > 0, k * stretch + damper * (v2 - v1), 0)
        self.assertGreater(force.max(), 500)
        self.assertAlmostEqual(
            result.summary["tethers"][0]["max_tension_n"],
            force.max(),
            delta=0.005 * force.max(),
        )

    def test_cord_force_turns_a_loaded_stage_about_its_real_center_of_mass(self):
        """Propellant moves the center of mass away from the point RocketPy tracks."""
        config, _ = compile_payload(two_stage_design_payload())
        stage = config.stages[1]
        rocket = build_rocket(build_motor(stage.motor), stage.rocket)
        environment = build_environment(config.environment)
        state = np.array([0, 0, 1000, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0], dtype=float)
        loaded = multistage._ActiveBody(
            stage_indices=(1,),
            rocket=rocket,
            helper=multistage._make_helper(rocket, environment, config),
            state=state,
            has_active_motor=True,
            motor_ignited=False,
            motor_ignition_time_s=None,
            scheduled_ignition_s=None,
            max_ignition_tilt_deg=None,
        )
        force, station = np.array([30.0, -10.0, 50.0]), 0.95
        rates = np.zeros(13)
        multistage._apply_external_force(
            loaded,
            0.0,
            state,
            rates,
            force,
            np.eye(3),
            multistage._body_point_from_cdm(rocket, station),
        )
        mass = rocket.total_mass(-1)
        center = rocket.center_of_mass(-1)
        tracked = rocket.center_of_dry_mass_position
        self.assertGreater(abs(center - tracked), 0.01)
        tensor = rocket.get_inertia_tensor_at_time(-1)
        inertia = np.array([[tensor[i][j] for j in range(3)] for i in range(3)])
        inertia -= mass * (center - tracked) ** 2 * np.diag([1, 1, 0])
        spin = np.linalg.solve(inertia, np.cross([0, 0, station - center], force))
        np.testing.assert_allclose(rates[10:13], spin, rtol=1e-9, atol=1e-9)
        np.testing.assert_allclose(
            rates[3:6],
            force / mass + np.cross(spin, [0, 0, tracked - center]),
            rtol=1e-9,
        )

    def test_fueled_rocket_obeys_rigid_body_motion_about_its_center_of_mass(self):
        """Air loads, spin and gravity with propellant aboard against Euler's equations."""
        config, _ = compile_payload(two_stage_design_payload())
        stage = config.stages[1]
        rocket = build_rocket(
            build_motor(stage.motor),
            stage.rocket,
            surfaces=[(build_surface(s), s.position) for s in stage.surfaces],
        )
        air = build_environment(config.environment)
        air.earth_rotation_vector = [0.0, 0.0, 0.0]
        flight = multistage._make_helper(rocket, air, config)
        density = air.density.get_value_opt(1000)
        sound = air.speed_of_sound.get_value_opt(1000)
        for clock, offset in ((-1.0, True), (50.0, False)):
            for spin in ([0, 0, 0], [0.5, 3.0, 1.0]):
                spin = np.array(spin, dtype=float)
                half = math.radians(3) / 2
                state = [0, 0, 1000, 0, 0, 60, math.cos(half), math.sin(half), 0, 0]
                rotation = multistage._quat_to_matrix(np.array(state[6:10]))
                moving = rotation.T @ np.array(state[3:6])
                alpha, beta = (math.atan2(moving[i], moving[2]) for i in (1, 0))
                force, moment = np.zeros(3), np.zeros(3)
                force[2] = -(
                    0.5
                    * density
                    * 60**2
                    * rocket.area
                    * rocket.power_off_drag_7d(alpha, beta, 60 / sound, 1e5, *spin)
                )
                for surface, _ in rocket.aerodynamic_surfaces:
                    point = np.array(list(rocket.surfaces_cp_to_cdm[surface]))
                    stream = -(moving + np.cross(spin, point))
                    speed = np.linalg.norm(stream)
                    loads = surface.compute_forces_and_moments(
                        stream,
                        speed,
                        speed / sound,
                        density,
                        point,
                        multistage.Vector(list(spin)),
                        1e5,
                    )
                    force += np.array(loads[:3], dtype=float)
                    moment += np.array(loads[3:], dtype=float)
                mass = rocket.total_mass(clock)
                tracked = rocket.center_of_dry_mass_position
                lever = np.array([0, 0, tracked - rocket.center_of_mass(clock)])
                self.assertEqual(abs(lever[2]) > 0.01, offset)
                tensor = rocket.get_inertia_tensor_at_time(clock)
                inertia = np.array([[tensor[i][j] for j in range(3)] for i in range(3)])
                inertia -= mass * lever[2] ** 2 * np.diag([1, 1, 0])
                turning = np.linalg.solve(
                    inertia,
                    moment + np.cross(lever, force) - np.cross(spin, inertia @ spin),
                )
                expected = rotation @ (
                    force / mass
                    + np.cross(turning, lever)
                    + np.cross(spin, np.cross(spin, lever))
                )
                expected[2] -= air.gravity.get_value_opt(1000)
                rates = flight.u_dot_generalized(clock, [*state, *spin])
                with self.subTest(clock=clock, spin=list(spin)):
                    np.testing.assert_allclose(rates[10:13], turning, atol=2e-6)
                    np.testing.assert_allclose(rates[3:6], expected, atol=2e-6)

    def test_peak_load_does_not_depend_on_solver_tolerance(self):
        peaks = []
        for tolerance in (1e-6, 1e-10):
            config = configure(
                [body(2.0, 0.3), body(1.0, 0.8)],
                [
                    SeparationConfig(
                        trigger="time",
                        trigger_value=0.1,
                        impulse_n_s=4.0,
                        tether=cord(2.0, 20000.0, 0.15, 0.1, 1.1),
                    )
                ],
                state=(0, 0, 400, 0, 0, 20, 1, 0, 0, 0, 1.0, 0, 0),
                max_time=1.5,
                rtol=tolerance,
                atol=tolerance,
            )
            peaks.append(fly(config)[0].summary["tethers"][0]["max_tension_n"])
        self.assertAlmostEqual(peaks[0], peaks[1], delta=0.003 * peaks[1])


if __name__ == "__main__":
    unittest.main()
