"""Zone polygons stored in normalised coordinates (0..1), so they survive resolution changes."""

from dataclasses import dataclass, field

import cv2
import numpy as np


@dataclass
class Polygon:
    norm: np.ndarray                      # Nx2 float32, values 0..1
    _cache_key: tuple = field(default=(), repr=False)
    _cache_px: np.ndarray = field(default=None, repr=False)

    @classmethod
    def from_points(cls, pts) -> "Polygon":
        arr = np.asarray(pts, dtype=np.float32)
        if arr.ndim != 2 or arr.shape[0] < 3 or arr.shape[1] != 2:
            raise ValueError(f"polygon needs >= 3 (x, y) points, got {arr.shape}")
        return cls(arr)

    def to_px(self, w: int, h: int) -> np.ndarray:
        """Pixel polygon for a frame of size w x h (cached per frame size)."""
        if self._cache_key != (w, h):
            self._cache_px = (self.norm * np.array([w, h])).round().astype(np.int32)
            self._cache_key = (w, h)
        return self._cache_px

    def contains(self, pt, w: int, h: int) -> bool:
        return cv2.pointPolygonTest(self.to_px(w, h), (float(pt[0]), float(pt[1])), False) >= 0

    def depth(self, pt, w: int, h: int) -> float:
        """Signed distance in px: > 0 inside, < 0 outside."""
        return cv2.pointPolygonTest(self.to_px(w, h), (float(pt[0]), float(pt[1])), True)

    def coverage_pct(self, boxes, w: int, h: int) -> float:
        """Share of the polygon covered by the (x1, y1, x2, y2) boxes, 0..100.

        Overlapping boxes are counted once and the parts outside the polygon are
        ignored, so the result can never exceed 100 %.
        """
        if not boxes:
            return 0.0
        zone = np.zeros((h, w), np.uint8)
        cv2.fillPoly(zone, [self.to_px(w, h)], 1)
        covered = np.zeros_like(zone)
        for box in boxes:
            x1, y1, x2, y2 = (max(0, int(round(v))) for v in box)
            covered[y1:y2, x1:x2] = 1
        return 100.0 * cv2.countNonZero(zone & covered) / max(cv2.countNonZero(zone), 1)
