"""Platform safety analytic: yellow-line danger zone + track zone.

Detection logic
---------------
* Platform zone: a person counts if their anchor point (feet = bottom-centre of
  the box for a side view) is inside the zone.
* Track zone (checked first, and it wins):
    (a) anchor point inside the track zone, or
    (b) upper-body rule: the platform edge hides the legs of someone standing
        in the track, so YOLO only sees head + shoulders. Counted when the box is
        short (height/width < max_aspect), its centre is in the track zone and its
        bottom is NOT clearly on a platform zone (a crouching passenger on the
        platform still has visible feet there, so it is not a false alarm).
* Debounce: `enter_frames` consecutive frames with a person -> zone_enter;
  `exit_frames` consecutive frames without -> zone_exit (with duration).
* `max_persons` in zone_exit: highest number of people seen while the zone was occupied.
* Fail-safe: a stale camera (camera_fault, sent by the pipeline) never clears an alarm here.
"""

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
    type: str                    # "platform" | "track"
    poly: Polygon
    conf: float = 0.5
    enter_frames: int = 4
    exit_frames: int = 10
    upper_body_rule: bool = False
    max_aspect: float = 1.8

    occupied: bool = False
    fault: bool = False
    max_persons: int = 0         # highest count since the zone became occupied
    since: float = 0.0
    track_ids: list = field(default_factory=list)
    recent: deque = field(default_factory=lambda: deque(maxlen=5))   # last counts, for a steady display
    _in: int = 0
    _out: int = 0

    def update(self, count: int, t: float):
        """Feed one frame's count. Returns ("enter"|"exit", info) on a state change."""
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

    @property
    def shown_persons(self) -> int:
        """Number of people to display: agrees with `occupied` and ignores single missed frames."""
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

    # ---- core logic ---------------------------------------------------------------
    def assign(self, detections, w: int, h: int) -> dict:
        """{zone_name: [Detection]} - every detection goes to at most one zone, track first."""
        out = {z.name: [] for z in self.zones}
        tracks = [z for z in self.zones if z.type == "track"]
        others = [z for z in self.zones if z.type != "track"]
        platforms = [z for z in self.zones if z.type == "platform"]
        tol = 0.02 * h   # "clearly inside the platform" margin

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
                # the pipeline adds "snapshot" after it has drawn and saved the picture
                events.append(make_event("zone_enter", zone=z.name, persons=len(dets), track_ids=z.track_ids))
            else:
                events.append(make_event("zone_exit", zone=z.name, **info))
        return events

    def set_fault(self, fault: bool) -> None:
        for z in self.zones:
            z.fault = fault     # keep 'occupied' as-is: a frozen camera must not silently clear an alarm
            z._in = z._out = 0
        self._last_assigned = {}

    def safety_counts(self) -> dict:
        # The steady count, not the raw one: it is above 0 exactly while the zone is occupied,
        # so it never contradicts zone_enter / zone_exit.
        return {f"{z.name}_count": z.shown_persons for z in self.zones}

    # ---- display ------------------------------------------------------------------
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
