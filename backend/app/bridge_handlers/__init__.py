"""Domain handler mixins composed by DesktopBridge."""

from app.bridge_handlers.avionics import AvionicsBridgeMixin
from app.bridge_handlers.cad_cfd import CadCfdBridgeMixin
from app.bridge_handlers.environment import EnvironmentBridgeMixin
from app.bridge_handlers.simulations import SimulationBridgeMixin

__all__ = [
    "AvionicsBridgeMixin",
    "CadCfdBridgeMixin",
    "EnvironmentBridgeMixin",
    "SimulationBridgeMixin",
]
