"""Common interface for every analytics module (safety, crowd, ...)."""

from abc import ABC, abstractmethod


class Analytic(ABC):
    """An analytic consumes the shared detections of one camera and emits events.

    The pipeline calls, for every processed frame:
        update(detections, frame_shape, t) -> list[event]
        draw(frame, scale)                 -> draws its zones (scale: frame px per camera px)
        draw_labels(frame)                 -> zone labels, on top of the detection boxes
    plus periodic() every loop while the camera works, and set_fault() when the camera
    stops or comes back (the pipeline sends that event itself, once per camera).
    """

    def __init__(self, camera: str, cfg: dict):
        self.camera = camera
        self.cfg = cfg
        self.classes = set(cfg.get("classes", []))

    # ---- required ------------------------------------------------------------
    @property
    @abstractmethod
    def min_conf(self) -> float:
        """Lowest confidence this analytic needs from the detector."""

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
        """[(zone_name, drawing_hint)] for the interactive zone tool."""

    # ---- optional ------------------------------------------------------------
    def periodic(self, t: float, safety_counts: dict) -> list:
        """Events that are sent regularly. safety_counts: safety_counts() of all analytics together."""
        return []

    def safety_counts(self) -> dict:
        """People in the safety zones now, for crowd_status."""
        return {}

    def draw_labels(self, frame) -> None:
        pass

    def panel(self):
        """visualizer.Section for the side panel, or None."""
        return None

    # ---- helpers -------------------------------------------------------------
    def relevant(self, detections) -> list:
        return [d for d in detections if d.cls_name in self.classes]
