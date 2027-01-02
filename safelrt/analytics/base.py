# Base class for the safety and crowd monitor

from abc import ABC, abstractmethod


# Both monitors have these functions so that the pipeline can run them in the same way
class Analytic(ABC):
    def __init__(self, camera: str, cfg: dict):
        self.camera = camera
        self.cfg = cfg
        self.classes = set(cfg.get("classes", []))

    @property
    @abstractmethod
    def min_conf(self) -> float:
        """Lowest confidence needed"""

    @abstractmethod
    def update(self, detections, frame_shape, t: float) -> list:
        ...

    @abstractmethod
    def draw(self, frame, scale: float = 1.0) -> None:
        ...

    @abstractmethod
    def set_fault(self, fault: bool) -> None:
        ...

    @classmethod
    @abstractmethod
    def setup_specs(cls, cfg: dict) -> list:
        """Zones that need to be drawn in the setup"""

    # Events that need to be sent regularly, such as the crowd level
    def periodic(self, t: float, safety_counts: dict) -> list:
        return []

    # Number of people in the yellow zone and on the track
    def safety_counts(self) -> dict:
        return {}

    def draw_labels(self, frame) -> None:
        pass

    # Information for the side panel
    def panel(self):
        return None

    def relevant(self, detections) -> list:
        return [d for d in detections if d.cls_name in self.classes]
