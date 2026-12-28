"""Analytics modules. Add a new analytic by subclassing Analytic and registering it here."""

from .base import Analytic
from .crowd_monitor import CrowdMonitor
from .safety_monitor import SafetyMonitor

# config key -> class. The pipeline builds every analytic whose section is enabled.
REGISTRY = {
    "safety": SafetyMonitor,
    "crowd": CrowdMonitor,
}

__all__ = ["Analytic", "SafetyMonitor", "CrowdMonitor", "REGISTRY"]
