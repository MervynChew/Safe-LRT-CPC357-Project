# The 2 monitors used in this project, safety and crowd

from .base import Analytic
from .crowd_monitor import CrowdMonitor
from .safety_monitor import SafetyMonitor

# The names must be the same as in config.yaml
REGISTRY = {
    "safety": SafetyMonitor,
    "crowd": CrowdMonitor,
}

__all__ = ["Analytic", "SafetyMonitor", "CrowdMonitor", "REGISTRY"]
