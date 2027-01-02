"""Current through the recovery igniters, from the resistance of their circuit.

Direct current only. Bridgewire heating, capacitance and battery protection are left
out, and a current below the required one always counts as a failure.
"""

from math import pi

import numpy as np

from app.schemas.ignition import IgnitionConfig, IgnitionReport

COPPER_OHM_MM2_PER_M = 0.017241  # Annealed copper at 20 °C, NBS Handbook 100.
SAMPLES = 100_000


def wire_resistance(length_m: float, awg: int) -> float:
    """Resistance of both conductors of a solid copper pair at 20 °C."""
    diameter_mm = 0.127 * 92 ** ((36 - awg) / 39)
    return 2 * length_m * COPPER_OHM_MM2_PER_M / (pi * diameter_mm**2 / 4)


def _factors(std_pct: float, normal: np.ndarray) -> np.ndarray:
    """Lognormal multipliers with mean 1, as for the other Monte Carlo inputs."""
    variance = np.log1p((std_pct / 100) ** 2)
    return np.exp(np.sqrt(variance) * normal - variance / 2)


def sample_currents(
    circuit: IgnitionConfig, *, seed: int, samples: int, circuits: int
) -> np.ndarray:
    """Rows of trials, columns of circuits. One battery feeds every circuit."""
    # Streams 0 to 3 and 5 of a seed belong to the flight inputs.
    normal = np.random.default_rng((seed, 4)).standard_normal(
        (samples, 1 + 2 * circuits)
    )
    voltage = circuit.battery_voltage_v + circuit.battery_voltage_std_v * normal[:, :1]
    joints, igniters = normal[:, 1::2], normal[:, 2::2]
    resistance = (
        circuit.battery_resistance_ohm
        + wire_resistance(circuit.wire_length_m, circuit.wire_awg)
        + circuit.connection_resistance_ohm
        * _factors(circuit.connection_std_pct, joints)
        + circuit.igniter_resistance_ohm * _factors(circuit.igniter_std_pct, igniters)
    )
    return np.maximum(voltage, 0) / resistance


def unopened_parachutes(
    circuit: IgnitionConfig, *, seed: int, samples: int, parachutes: int
) -> list[list[int]]:
    """Per trial, the parachutes whose circuit misses the required current, from 1."""
    currents = sample_currents(circuit, seed=seed, samples=samples, circuits=parachutes)
    return [
        [i for i, current in enumerate(row, 1) if current < circuit.required_current_a]
        for row in currents.tolist()
    ]


def ignition_report(circuit: IgnitionConfig) -> IgnitionReport:
    wire = wire_resistance(circuit.wire_length_m, circuit.wire_awg)
    total = (
        circuit.battery_resistance_ohm
        + wire
        + circuit.connection_resistance_ohm
        + circuit.igniter_resistance_ohm
    )
    current = circuit.battery_voltage_v / total
    currents = sample_currents(circuit, seed=0, samples=SAMPLES, circuits=1)
    return IgnitionReport(
        wire_resistance_ohm=wire,
        total_resistance_ohm=total,
        current_a=current,
        p05_current_a=float(np.percentile(currents, 5)),
        required_current_a=circuit.required_current_a,
        spare_resistance_ohm=circuit.battery_voltage_v / circuit.required_current_a
        - total,
        battery_terminal_v=circuit.battery_voltage_v
        - current * circuit.battery_resistance_ohm,
        samples=SAMPLES,
        failures=int(np.count_nonzero(currents < circuit.required_current_a)),
    )
