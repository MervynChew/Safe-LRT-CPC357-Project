# Safety monitor for the yellow zone and track
# A person needs to be detected for a few frames before it is counted as an incident,
# so that 1 wrong detection will not trigger the warning
# upper_body_rule is for real people, when the legs are blocked by the edge of the platform

import logging
import statistics
from collections import deque
from dataclasses import dataclass, field

from .. import visualizer as viz
from ..events import make_event
from ..geometry import Polygon
from .base import Analytic

log = logging.getLogger("safelrt.safety")


@dataclass
class SafetyZone:
    name: str
    type: str  # platform or track
    poly: Polygon
    conf: float = 0.5
    enter_frames: int = 4
    exit_frames: int = 10
    upper_body_rule: bool = False
    max_aspect: float = 1.8

    occupied: bool = False
    fault: bool = False
    max_persons: int = 0  # highest number of people in this incident
    since: float = 0.0
    track_ids: list = field(default_factory=list)
    recent: deque = field(default_factory=lambda: deque(maxlen=5))  # last 5 counts, to show a stable number
    _in: int = 0
    _out: int = 0

    # Return enter or exit when the status of the zone changes
    def update(self, count: int, t: float):
        self.recent.append(count)
        if count > 0:
            self._in += 1
            self._out = 0
            if not self.occupied and self._in >= self.enter_frames:
                self.occupied, self.since, self.max_persons = True, t, count
                return "enter", {}
            self.max_persons = max(self.max_persons, count)
        else:
            self._out += 1
            self._in = 0
            if self.occupied and self._out >= self.exit_frames:
                self.occupied = False
                return "exit", {"duration_s": round(t - self.since, 2), "max_persons": self.max_persons}
        return None

    # Number of people shown on the screen
    @property
    def shown_persons(self) -> int:
        return max(1, round(statistics.median(self.recent))) if self.occupied else 0


class SafetyMonitor(Analytic):
    def __init__(self, camera: str, cfg: dict, polys: dict):
        super().__init__(camera, cfg)
        self.classes = set(cfg.get("classes", ["person"]))
        self.anchor = cfg.get("anchor", "bottom")
        self.zones = []
        for zc in cfg.get("zones", []):
            pts = polys.get(zc["name"])
            if not pts:
                log.warning("[%s] safety zone '%s' has no polygon - run setup", camera, zc["name"])
                continue
            ztype = zc.get("type", zc["name"])
            self.zones.append(SafetyZone(
                name=zc["name"], type=ztype, poly=Polygon.from_points(pts),
                conf=float(zc.get("conf", 0.5)),
                enter_frames=int(zc.get("enter_frames", 4)),
                exit_frames=int(zc.get("exit_frames", 10)),
                upper_body_rule=bool(zc.get("upper_body_rule", ztype == "track")),
                max_aspect=float(zc.get("max_aspect", 1.8)),
            ))
        self._last_assigned = {}

    @property
    def min_conf(self) -> float:
        return min((z.conf for z in self.zones), default=0.5)

    @classmethod
    def setup_specs(cls, cfg: dict) -> list:
        specs = []
        for zc in cfg.get("zones", []):
            if zc.get("type", zc["name"]) == "track":
                hint = "outline the WHOLE trackway as seen in the picture, from the platform edge to the far side"
            else:
                hint = "outline the floor from the yellow line to the platform edge"
            specs.append((zc["name"], hint))
        return specs

    # Each person is only counted in 1 zone, and the track is checked first
    def assign(self, detections, w: int, h: int) -> dict:
        out = {z.name: [] for z in self.zones}
        tracks = [z for z in self.zones if z.type == "track"]
        others = [z for z in self.zones if z.type != "track"]
        platforms = [z for z in self.zones if z.type == "platform"]
        tol = 0.02 * h  # small margin to make sure the person is really on the platform

        for d in detections:
            pt = d.anchor(self.anchor)
            placed = False
            for z in tracks:
                if d.conf < z.conf:
                    continue
                hit = z.poly.contains(pt, w, h)
                if not hit and z.upper_body_rule and d.height / d.width < z.max_aspect:
                    feet_on_platform = any(p.poly.depth(d.bottom_center, w, h) > tol for p in platforms)
                    hit = (not feet_on_platform) and z.poly.contains(d.center, w, h)
                if hit:
                    out[z.name].append(d)
                    placed = True
                    break
            if placed:
                continue
            for z in others:
                if d.conf >= z.conf and z.poly.contains(pt, w, h):
                    out[z.name].append(d)
                    break
        return out

    def update(self, detections, frame_shape, t: float) -> list:
        h, w = frame_shape[:2]
        assigned = self.assign(self.relevant(detections), w, h)
        self._last_assigned = assigned
        events = []
        for z in self.zones:
            dets = assigned[z.name]
            z.track_ids = sorted(d.track_id for d in dets if d.track_id is not None)
            change = z.update(len(dets), t)
            if not change:
                continue
            kind, info = change
            if kind == "enter":
                # the photo name is added later in pipeline.py
                events.append(make_event("zone_enter", zone=z.name, persons=len(dets), track_ids=z.track_ids))
            else:
                events.append(make_event("zone_exit", zone=z.name, **info))
        return events

    def set_fault(self, fault: bool) -> None:
        for z in self.zones:
            z.fault = fault  # keep the status, the warning should not disappear when the camera is disconnected
            z._in = z._out = 0
        self._last_assigned = {}

    def safety_counts(self) -> dict:
        # Use the stable count so that it always matches the enter and exit status
        return {f"{z.name}_count": z.shown_persons for z in self.zones}

    def draw(self, frame, scale: float = 1.0) -> None:
        h, w = frame.shape[:2]
        viz.fill_zones(frame, [(z.poly.to_px(w, h), self._color(z)) for z in self.zones])
        for dets in self._last_assigned.values():
            for d in dets:
                viz.anchor_point(frame, d.anchor(self.anchor), scale, viz.RED)

    @staticmethod
    def _color(z):
        return viz.GRAY if z.fault else (viz.RED if z.occupied else viz.GREEN)

    def draw_labels(self, frame) -> None:
        h, w = frame.shape[:2]
        for z in self.zones:
            state = "no signal" if z.fault else viz.people(z.shown_persons).lower()
            viz.zone_label(frame, z.poly.to_px(w, h), z.name, state, self._color(z))

    def panel(self):
        return viz.Section("Safety", [
            viz.Row(z.name[:1].upper() + z.name[1:], "No signal" if z.fault else viz.people(z.shown_persons),
                    self._color(z)) for z in self.zones])
