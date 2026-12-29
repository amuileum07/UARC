"""One recovery igniter circuit: battery, wire pair, joints and igniter in series."""

from typing import Annotated

from pydantic import Field

from .common import EngineConfig, NonNegative, Number, Positive

Percent = Annotated[NonNegative, Field(le=300)]


class IgnitionConfig(EngineConfig):
    battery_voltage_v: Annotated[Positive, Field(le=100)]
    battery_voltage_std_v: Annotated[NonNegative, Field(le=20)] = 0.0
    battery_resistance_ohm: NonNegative = 0.0
    # Distance to the igniter. The current passes it twice.
    wire_length_m: Annotated[NonNegative, Field(le=100)] = 0.0
    wire_awg: Annotated[int, Field(ge=4, le=40)] = 24
    # All solder joints, connectors, switches and traces together.
    connection_resistance_ohm: NonNegative = 0.0
    connection_std_pct: Percent = 0.0
    igniter_resistance_ohm: Positive
    igniter_std_pct: Percent = 0.0
    required_current_a: Positive


class IgnitionReport(EngineConfig):
    wire_resistance_ohm: NonNegative
    total_resistance_ohm: Positive
    current_a: Positive
    p05_current_a: NonNegative
    required_current_a: Positive
    # Series resistance the nominal circuit can still gain. Negative: already short.
    spare_resistance_ohm: Number
    # At the battery terminals while the igniter conducts.
    battery_terminal_v: NonNegative
    samples: Annotated[int, Field(gt=0)]
    failures: Annotated[int, Field(ge=0)]
