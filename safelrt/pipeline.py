"""Per-camera processing pipeline and the main run loop.

    StreamReader ──frame──▶ Detector (1 YOLO pass, + tracking) ──detections──┬▶ SafetyMonitor ─┐
                                                                             └▶ CrowdMonitor  ─┼▶ EventSink (log file + MQTT)
                                                                                               ├▶ display / snapshots
                                                                                               └▶ Speaker (announcements)
"""

import logging
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from . import visualizer as viz
from .analytics import REGISTRY
from .audio import Speaker
from .config import enabled_sections, load_zones, resolve
from .detector import Detector
from .events import EventSink, make_event
from .stream import StreamReader

log = logging.getLogger("safelrt.pipeline")

PHOTO_QUALITY = 80       # JPEG quality of the copy that is sent to the VM (0-100)


class CameraPipeline:
    def __init__(self, cam_cfg: dict, model_cfg: dict, cam_zones: dict, sink: EventSink, snapshot_dir,
                 speaker: Speaker):
        self.name = cam_cfg["name"]
        self.stale_timeout = float(cam_cfg.get("stale_timeout_s", 3.0))
        self.reader = StreamReader(self.name, cam_cfg["url"])
        self.sink = sink
        self.speaker = speaker
        self.snapshot_dir = Path(snapshot_dir) if snapshot_dir else None

        self.analytics = [REGISTRY[key](self.name, sec, cam_zones)
                          for key, sec in enabled_sections(cam_cfg).items()]
        classes = set().union(*(a.classes for a in self.analytics))
        self.conf = min(a.min_conf for a in self.analytics)
        self.detector = Detector(
            weights=str(model_cfg["weights"]), class_names=classes,
            imgsz=int(model_cfg.get("imgsz", 640)), device=model_cfg.get("device"),
            tracker=model_cfg.get("tracker", "bytetrack.yaml"), max_det=int(model_cfg.get("max_det", 300)))

        self.display_names = model_cfg.get("display_names") or {}
        self.fault = False
        self.last_id = -1
        self.fps = 0.0
        self._last_t = None
        self.vis = None

    @property
    def has_zones(self) -> bool:
        return any(getattr(a, "zones", None) for a in self.analytics)

    def start(self):
        self.reader.start()

    def stop(self):
        self.reader.stop()

    def step(self, t: float, t_start: float) -> bool:
        """Process the newest frame if there is one. Returns True if a frame was processed."""
        frame, ts, fid = self.reader.latest()
        if frame is None:
            stale = (t - t_start) > self.stale_timeout     # grace period at start-up
        else:
            stale = (t - ts) > self.stale_timeout

        events = []
        if stale != self.fault:                            # one event per camera, not one per zone
            self.fault = stale
            for a in self.analytics:
                a.set_fault(stale)
            events.append(make_event("camera_fault" if stale else "camera_restored"))
            if stale:                                      # the next new picture brings the live view back
                self.vis = self.render_no_signal(frame, ts)

        processed = frame is not None and not stale and fid != self.last_id
        if processed:
            self.last_id = fid
            dets = self.detector(frame, self.conf)
            for a in self.analytics:
                events += a.update(dets, frame.shape, t)
            if self._last_t is not None and t > self._last_t:
                inst = 1.0 / (t - self._last_t)
                self.fps = inst if not self.fps else 0.9 * self.fps + 0.1 * inst
            self._last_t = t
            self.vis = self.render(frame, dets)

        if frame is not None and not stale:                # no status without a picture: zeros would be fake
            counts = {k: v for a in self.analytics for k, v in a.safety_counts().items()}
            for a in self.analytics:
                events += a.periodic(t, counts)
        self._publish(events)
        return processed

    def render(self, frame, dets):
        vis, scale = viz.enlarge(frame)
        for a in self.analytics:
            a.draw(vis, scale)
        viz.detections(vis, dets, self.display_names, scale)
        for a in self.analytics:
            a.draw_labels(vis)                       # last, so they stay readable
        return self._with_panel(vis, f"{self.fps:.0f} fps    {datetime.now():%d %b %Y  %H:%M:%S}")

    def render_no_signal(self, frame, ts):
        """The view while the camera does not work. frame is the last picture, or None if there never was one."""
        if frame is None:
            frame = np.zeros((480, 640, 3), np.uint8)
            lines = [("No picture received yet. Check the phone and MediaMTX.", viz.MUTED)]
        else:
            lines = [(f"Last picture: {datetime.fromtimestamp(ts):%d %b %Y  %H:%M:%S}", viz.MUTED)]
        vis, scale = viz.enlarge(viz.dimmed(frame))
        for a in self.analytics:
            a.draw(vis, scale)
            a.draw_labels(vis)
            # an alarm must not disappear from the screen just because the camera stopped
            lines += [(f"Last seen in {key.removesuffix('_count')}: {viz.people(n)}", viz.YELLOW)
                      for key, n in a.safety_counts().items() if n]
        viz.message(vis, "No signal", lines)
        return self._with_panel(vis, "No signal")

    def _with_panel(self, vis, status: str):
        return viz.live_view(vis, "SAFE-LRT", self.name, status,
                             [s for s in (a.panel() for a in self.analytics) if s])

    def _publish(self, events):
        for ev in events:
            if ev["event"] == "zone_enter":
                ev["snapshot"] = self._save_snapshot(ev["zone"])
            elif ev["event"] == "crowd_announcement":
                self.speaker.say(ev["message"])
            self.sink.publish({"event": ev["event"], "ts": ev["ts"], "camera_id": self.name, **ev})

    def _save_snapshot(self, zone: str):
        """Saves the current view on this laptop and sends a smaller copy to the VM.

        Returns the file name, or None if it could not be saved.
        """
        if self.snapshot_dir is None or self.vis is None:
            return None
        name = f"{datetime.now():%Y%m%d_%H%M%S_%f}_{self.name}_{zone}.jpg"
        try:
            self.snapshot_dir.mkdir(parents=True, exist_ok=True)
            if cv2.imwrite(str(self.snapshot_dir / name), self.vis):
                ok, jpg = cv2.imencode(".jpg", self.vis, [cv2.IMWRITE_JPEG_QUALITY, PHOTO_QUALITY])
                if ok:
                    self.sink.publish_photo(name, jpg.tobytes())
                return name
        except (OSError, cv2.error) as e:
            log.warning("snapshot error: %s", e)
        log.warning("could not save snapshot %s", name)
        return None


def run(cfg: dict, root: Path, headless: bool = False, max_seconds: float = None) -> None:
    out = cfg.get("output", {})
    model_cfg = dict(cfg.get("model") or {})
    model_cfg["weights"] = resolve(root, model_cfg.get("weights", "Model/v1.pt"))
    if not model_cfg["weights"].exists():
        raise SystemExit(f"Model not found: {model_cfg['weights']} (see model.weights in config.yaml)")
    snap_dir = out.get("snapshot_dir", "output/snapshots")
    snap_dir = resolve(root, snap_dir) if snap_dir else None
    zones = load_zones(resolve(root, cfg.get("zones_file", "config/zones.json")))
    speaker = Speaker()
    sink = EventSink(resolve(root, out.get("event_log", "output/events.jsonl")), cfg.get("mqtt"))

    pipelines = [CameraPipeline(c, model_cfg, zones.get(c["name"], {}), sink, snap_dir, speaker)
                 for c in cfg["cameras"]]
    if not any(p.has_zones for p in pipelines):
        raise SystemExit("No zones drawn yet. Run: python main.py --setup <camera>")

    for p in pipelines:
        p.start()
    t_start = time.time()
    log.info("running %d camera(s). Press q in a video window or Ctrl+C to stop.", len(pipelines))

    try:
        while True:
            t = time.time()
            processed = False
            for p in pipelines:
                processed |= p.step(t, t_start)
                if not headless and p.vis is not None:
                    cv2.imshow(f"SAFE-LRT {p.name}", viz.fit_for_display(p.vis))
            if not headless:
                if (cv2.waitKey(1) & 0xFF) == ord("q"):
                    break
            elif not processed:
                time.sleep(0.005)
            if max_seconds and time.time() - t_start > max_seconds:
                break
    except KeyboardInterrupt:
        pass
    finally:
        for p in pipelines:
            p.stop()
        speaker.stop()
        sink.close()
        if not headless:
            cv2.destroyAllWindows()
        log.info("stopped. fps: %s", ", ".join(f"{p.name}={p.fps:.1f}" for p in pipelines))