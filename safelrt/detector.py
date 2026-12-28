"""Shared object detector (YOLO) with optional multi-object tracking (ByteTrack).

One detector per camera runs ONE inference per frame for the union of classes
that all analytics on that camera need. Each analytic then filters the shared
detection list by its own classes and confidence.
"""

import logging
from dataclasses import dataclass
from typing import Iterable, Optional

import numpy as np

log = logging.getLogger("safelrt.detector")


@dataclass(frozen=True)
class Detection:
    x1: float
    y1: float
    x2: float
    y2: float
    conf: float
    cls_name: str
    track_id: Optional[int] = None    # stable ID across frames when tracking is on

    @property
    def width(self) -> float:
        return max(self.x2 - self.x1, 1.0)

    @property
    def height(self) -> float:
        return max(self.y2 - self.y1, 1.0)

    @property
    def bottom_center(self):
        return ((self.x1 + self.x2) / 2.0, self.y2)

    @property
    def center(self):
        return ((self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0)

    def anchor(self, mode: str):
        """'bottom' = feet of a person (side view); 'center' = object seen from above."""
        return self.center if mode == "center" else self.bottom_center


class Detector:
    def __init__(self, weights: str, class_names: Iterable[str], imgsz: int = 640,
                 device=None, tracker: Optional[str] = "bytetrack.yaml", max_det: int = 300):
        from ultralytics import YOLO   # imported lazily: zone setup does not need torch

        self.model = YOLO(weights)
        name_to_id = {v: k for k, v in self.model.names.items()}
        unknown = [c for c in class_names if c not in name_to_id]
        if unknown:
            raise ValueError(f"Unknown classes {unknown}. Valid: {sorted(name_to_id)}")
        self.class_ids = sorted({name_to_id[c] for c in class_names})
        self.imgsz = imgsz
        self.device = device
        self.tracker = tracker or None
        self.max_det = max_det
        log.info("detector %s classes=%s tracker=%s", weights,
                 [self.model.names[i] for i in self.class_ids], self.tracker)

    def __call__(self, frame, conf: float) -> list:
        kwargs = dict(classes=self.class_ids, conf=conf, imgsz=self.imgsz, device=self.device,
                      max_det=self.max_det, agnostic_nms=True, verbose=False)
        # agnostic_nms: one physical object never counts twice as two classes (e.g. mouse + remote)
        if self.tracker:
            res = self.model.track(frame, persist=True, tracker=self.tracker, **kwargs)[0]
        else:
            res = self.model.predict(frame, **kwargs)[0]

        boxes = res.boxes
        if boxes is None or len(boxes) == 0:
            return []
        xyxy = boxes.xyxy.cpu().numpy()
        confs = boxes.conf.cpu().numpy()
        clss = boxes.cls.cpu().numpy().astype(int)
        ids = boxes.id.cpu().numpy().astype(int) if boxes.id is not None else [None] * len(xyxy)
        names = self.model.names
        return [Detection(float(b[0]), float(b[1]), float(b[2]), float(b[3]), float(c), names[k],
                          int(i) if i is not None else None)
                for b, c, k, i in zip(xyxy, confs, clss, ids)]
