# Zones drawn by the user, saved between 0 and 1 so that they still work when the video size changes

from dataclasses import dataclass, field

import cv2
import numpy as np


@dataclass
class Polygon:
    norm: np.ndarray  # points of the zone
    _cache_key: tuple = field(default=(), repr=False)
    _cache_px: np.ndarray = field(default=None, repr=False)

    @classmethod
    def from_points(cls, pts) -> "Polygon":
        arr = np.asarray(pts, dtype=np.float32)
        if arr.ndim != 2 or arr.shape[0] < 3 or arr.shape[1] != 2:
            raise ValueError(f"polygon needs >= 3 (x, y) points, got {arr.shape}")
        return cls(arr)

    # Convert the points into pixels
    def to_px(self, w: int, h: int) -> np.ndarray:
        if self._cache_key != (w, h):
            self._cache_px = (self.norm * np.array([w, h])).round().astype(np.int32)
            self._cache_key = (w, h)
        return self._cache_px

    def contains(self, pt, w: int, h: int) -> bool:
        return cv2.pointPolygonTest(self.to_px(w, h), (float(pt[0]), float(pt[1])), False) >= 0

    # Distance from the edge of the zone, positive is inside and negative is outside
    def depth(self, pt, w: int, h: int) -> float:
        return cv2.pointPolygonTest(self.to_px(w, h), (float(pt[0]), float(pt[1])), True)

    # Calculate how many % of the zone is covered by the boxes, overlapped area is only counted once
    def coverage_pct(self, boxes, w: int, h: int) -> float:
        if not boxes:
            return 0.0
        zone = np.zeros((h, w), np.uint8)
        cv2.fillPoly(zone, [self.to_px(w, h)], 1)
        covered = np.zeros_like(zone)
        for box in boxes:
            x1, y1, x2, y2 = (max(0, int(round(v))) for v in box)
            covered[y1:y2, x1:x2] = 1
        return 100.0 * cv2.countNonZero(zone & covered) / max(cv2.countNonZero(zone), 1)
