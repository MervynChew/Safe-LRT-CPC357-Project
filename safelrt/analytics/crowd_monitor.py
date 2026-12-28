"""Crowd analytic: people and density per zone, crowd level and passenger guidance.

Detection logic
---------------
* Each detection (class from config, e.g. "mouse" for the prototype or "person")
  is counted in at most one zone, by its anchor point ("center" for a top-down view).
* Density ("how packed"): area of the zone covered by the boxes of the objects
  counted in it / area of the zone, in %. Overlaps count once, so it is 0..100.
* Smoothing: rolling MEDIAN of count and density over `smoothing_frames` frames (a
  single missed or spurious detection cannot change them).
* Level (normal / busy / crowded) comes from the density. A new level must persist
  for `level_hold_frames` frames, and the density must fall `hysteresis_pct` below a
  threshold to leave a level, so levels don't flap at a threshold.
* crowd_status: counts, densities and levels every `status_interval_s` seconds. It is also
  the sign of life of the camera, so it is not sent while the camera does not work.
* Guidance: "Direct passengers from A to B" when one zone is crowded and another
  still has space; "deploy staff" when every zone is crowded.
* Announcement: the same guidance spoken to the passengers, repeated every
  `repeat_s` seconds while it applies. The pipeline plays the event's `message`.
"""

import logging
import statistics
from collections import deque
from dataclasses import dataclass, field

from .. import visualizer as viz
from ..events import make_event
from ..geometry import Polygon
from .base import Analytic

log = logging.getLogger("safelrt.crowd")

LEVELS = ("normal", "busy", "crowded")
LEVEL_COLOR = {"normal": viz.GREEN, "busy": viz.YELLOW, "crowded": viz.RED, "fault": viz.GRAY}


@dataclass
class CrowdZone:
    name: str
    poly: Polygon
    busy_pct: float = 40.0
    crowded_pct: float = 70.0
    hysteresis_pct: float = 4.0
    window: int = 9
    hold_frames: int = 3

    raw: deque = field(default_factory=deque)        # (count, density) per frame
    count: int = 0
    density: float = 0.0                             # % of the zone area that is covered
    level: str = "normal"
    fault: bool = False
    _pending: str = ""
    _pending_n: int = 0

    def level_for(self, density: float) -> str:
        """Level for a density. Thresholds already reached are `hysteresis_pct` easier to keep."""
        current = LEVELS.index(self.level)
        crowded_at = self.crowded_pct - (self.hysteresis_pct if current >= 2 else 0)
        busy_at = self.busy_pct - (self.hysteresis_pct if current >= 1 else 0)
        return "crowded" if density >= crowded_at else ("busy" if density >= busy_at else "normal")

    def update(self, raw_count: int, raw_density: float) -> None:
        """Feed one frame."""
        self.raw.append((raw_count, raw_density))
        while len(self.raw) > self.window:
            self.raw.popleft()
        self.count = int(round(statistics.median(c for c, _ in self.raw)))
        self.density = statistics.median(p for _, p in self.raw)

        target = self.level_for(self.density)
        if target == self.level:
            self._pending, self._pending_n = "", 0
            return
        if target == self._pending:
            self._pending_n += 1
        else:
            self._pending, self._pending_n = target, 1
        if self._pending_n >= self.hold_frames:
            self.level = target
            self._pending, self._pending_n = "", 0


def redirect(zones):
    """(crowded zones, least packed zone that still has space), or None if nobody should move."""
    live = [z for z in zones if not z.fault]
    crowded = sorted((z for z in live if z.level == "crowded"), key=lambda z: -z.density)
    space = [z for z in live if z.level != "crowded"]
    return (crowded, min(space, key=lambda z: z.density)) if crowded and space else None


def recommend(zones) -> str:
    live = [z for z in zones if not z.fault]
    if not live:
        return "No camera data - check camera"
    move = redirect(zones)
    if move:
        return f"Direct passengers from {', '.join(z.name for z in move[0])} to {move[1].name}"
    if any(z.level == "crowded" for z in live):
        return "All zones crowded - hold passengers at entrance / deploy staff"
    return "Normal"


DEFAULT_MESSAGE = "Please move to zone {to}. Do not all stay at zone {from}."


class CrowdMonitor(Analytic):
    def __init__(self, camera: str, cfg: dict, polys: dict):
        super().__init__(camera, cfg)
        self.classes = set(cfg.get("classes", ["person"]))
        self.conf = float(cfg.get("conf", 0.3))
        self.anchor = cfg.get("anchor", "center")
        self.status_every = float(cfg.get("status_interval_s", 2.0))
        ann = cfg.get("announcement") or {}
        self.announce = bool(ann) and ann.get("enabled", True)
        self.repeat_s = float(ann.get("repeat_s", 15.0))
        self.message = str(ann.get("message", DEFAULT_MESSAGE))
        self._announced = {}                         # (from, to) -> t of the last announcement
        self.zones = []
        for zc in cfg.get("zones", []):
            pts = polys.get(zc["name"])
            if not pts:
                log.warning("[%s] crowd zone '%s' has no polygon - run setup", camera, zc["name"])
                continue
            self.zones.append(CrowdZone(
                name=zc["name"], poly=Polygon.from_points(pts),
                busy_pct=float(zc.get("busy_pct", 40)),
                crowded_pct=float(zc.get("crowded_pct", 70)),
                hysteresis_pct=float(cfg.get("hysteresis_pct", 4)),
                window=int(cfg.get("smoothing_frames", 9)),
                hold_frames=int(cfg.get("level_hold_frames", 3)),
            ))
        self.advice = "Normal"
        self._last_status = None
        self._last_assigned = {}

    @property
    def min_conf(self) -> float:
        return self.conf

    @classmethod
    def setup_specs(cls, cfg: dict) -> list:
        return [(zc["name"], f"outline crowd zone {zc['name']}") for zc in cfg.get("zones", [])]

    def assign(self, detections, w: int, h: int) -> dict:
        out = {z.name: [] for z in self.zones}
        for d in detections:
            if d.conf < self.conf:
                continue
            pt = d.anchor(self.anchor)
            for z in self.zones:
                if z.poly.contains(pt, w, h):
                    out[z.name].append(d)
                    break
        return out

    def update(self, detections, frame_shape, t: float) -> list:
        h, w = frame_shape[:2]
        assigned = self.assign(self.relevant(detections), w, h)
        self._last_assigned = assigned
        for z in self.zones:
            dets = assigned[z.name]
            z.update(len(dets), z.poly.coverage_pct([(d.x1, d.y1, d.x2, d.y2) for d in dets], w, h))
        self.advice = recommend(self.zones)          # after every zone is up to date
        return self._announcement(t)

    def _announcement(self, t: float) -> list:
        move = redirect(self.zones) if self.announce else None
        if not move:
            return []
        src, dst = move[0][0].name, move[1].name     # most packed zone -> least packed zone
        last = self._announced.get((src, dst))
        if last is not None and t - last < self.repeat_s:
            return []
        self._announced[(src, dst)] = t
        text = self.message.replace("{from}", src).replace("{to}", dst)
        return [make_event("crowd_announcement", **{"from": src, "to": dst}, message=text)]

    def periodic(self, t: float, safety_counts: dict) -> list:
        if self._last_status is None:
            self._last_status = t
            return []
        if t - self._last_status < self.status_every or not self.zones:
            return []
        self._last_status = t
        zones = {}
        for z in self.zones:
            key = z.name.lower()
            zones.update({f"{key}_count": z.count, f"{key}_density": round(z.density), f"{key}_level": z.level})
        return [make_event("crowd_status", **zones, total=sum(z.count for z in self.zones),
                           **safety_counts, advice=self.advice)]

    def set_fault(self, fault: bool) -> None:
        for z in self.zones:
            z.fault = fault
            z.raw.clear()                            # do not mix frames from before and after the gap
        self._last_assigned = {}
        self.advice = recommend(self.zones)

    def draw(self, frame, scale: float = 1.0) -> None:
        h, w = frame.shape[:2]
        viz.fill_zones(frame, [(z.poly.to_px(w, h), self._color(z)) for z in self.zones])
        for dets in self._last_assigned.values():
            for d in dets:
                viz.anchor_point(frame, d.anchor(self.anchor), scale)

    @staticmethod
    def _color(z):
        return LEVEL_COLOR["fault" if z.fault else z.level]

    def draw_labels(self, frame) -> None:
        h, w = frame.shape[:2]
        for z in self.zones:
            info = viz.people(z.count).lower() + (f", {z.density:.0f}% packed" if z.count else "")
            viz.zone_label(frame, z.poly.to_px(w, h), f"Zone {z.name}", "no signal" if z.fault else info,
                           self._color(z))

    def panel(self):
        color = viz.GREEN if self.advice == "Normal" else viz.YELLOW
        if any(z.level == "crowded" and not z.fault for z in self.zones):
            color = viz.RED
        rows = [viz.Row(f"Zone {z.name}", "No signal" if z.fault else viz.people(z.count), self._color(z),
                        pct=z.density, limit=z.crowded_pct, note=z.level.capitalize()) for z in self.zones]
        return viz.Section("Crowd", rows, (self.advice, color) if self.advice != "Normal" else None)
