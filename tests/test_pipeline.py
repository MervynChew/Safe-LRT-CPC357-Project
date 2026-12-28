"""The whole camera node with a fake camera and detector: events as SAFE-LRT_SPEC.md section 5.3 wants them."""

import json

import numpy as np
import pytest

from safelrt import pipeline
from safelrt.detector import Detection
from safelrt.events import EventSink

W, H = 640, 480
ZONES = {"platform": [[0, .3], [1, .3], [1, .5], [0, .5]], "track": [[0, .05], [1, .05], [1, .25], [0, .25]],
         "A": [[0, .55], [.5, .55], [.5, 1], [0, 1]], "B": [[.5, .55], [1, .55], [1, 1], [.5, 1]]}
CAM = {"name": "cam1", "url": "0", "stale_timeout_s": 3.0,
       "safety": {"classes": ["mouse"], "anchor": "center",
                  "zones": [{"name": "platform", "type": "platform"}, {"name": "track", "type": "track"}]},
       "crowd": {"classes": ["mouse"], "zones": [{"name": "A"}, {"name": "B"}],
                 "announcement": {"message": "Go to {to}"}}}
OLD_FIELDS = {"camera", "analytic", "zone_type", "was_occupied", "zones", "capacity", "occupancy_pct",
              "max_dwell_s", "avg_dwell_s"}


def box(cx, cy, size=60, tid=1):
    return Detection(cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2, .9, "mouse", tid)


ON_PLATFORM, ON_TRACK = box(320, 190, tid=11), box(320, 70, tid=12)


class Node:
    """Camera node at 10 frames per second with a clock that we control."""

    def __init__(self, tmp_path, monkeypatch, snapshot_dir="snapshots"):
        self.dets, self.frame, self.t, self.said = [], None, 100.0, []
        self.frame_t, self.frame_id = 0.0, 0
        monkeypatch.setattr(pipeline, "Detector", lambda **kw: (lambda frame, conf: list(self.dets)))
        self.log = tmp_path / "events.jsonl"
        self.snapshots = tmp_path / snapshot_dir if snapshot_dir else None
        self.pipe = pipeline.CameraPipeline(CAM, {"weights": "x"}, ZONES, EventSink(self.log), self.snapshots, self)
        self.pipe.reader.latest = lambda: (self.frame, self.frame_t, self.frame_id)
        self.t_start = self.t

    def say(self, text):                       # stands in for the speaker
        self.said.append(text)

    def run(self, seconds, dets=(), camera=True):
        """Returns the events of this period, read back from the log file."""
        before = len(self.events())
        self.dets = dets
        for _ in range(round(seconds * 10)):
            self.t += 0.1
            if camera:
                self.frame, self.frame_t = np.zeros((H, W, 3), np.uint8), self.t
                self.frame_id += 1
            self.pipe.step(self.t, self.t_start)
        return self.events()[before:]

    def events(self):
        return [json.loads(x) for x in self.log.read_text(encoding="utf-8").splitlines()] if self.log.exists() else []


@pytest.fixture
def node(tmp_path, monkeypatch):
    return Node(tmp_path, monkeypatch)


def names(events):
    return [e["event"] for e in events]


def test_zone_enter_and_exit(node):
    events = node.run(1, [ON_PLATFORM]) + node.run(2)
    enter, leave = (e for e in events if e["event"].startswith("zone_"))
    assert list(enter) == ["event", "ts", "zone", "persons", "track_ids", "snapshot"]
    assert (enter["zone"], enter["persons"], enter["track_ids"]) == ("platform", 1, [11])
    assert list(leave) == ["event", "ts", "zone", "duration_s", "max_persons"]


def test_snapshot_is_a_file_name_and_the_picture_is_on_the_laptop(node):
    name = next(e for e in node.run(1, [ON_TRACK]) if e["event"] == "zone_enter")["snapshot"]
    assert "/" not in name and "\\" not in name and name.endswith("_cam1_track.jpg")
    assert (node.snapshots / name).stat().st_size > 1000


def test_snapshot_is_null_when_it_cannot_be_saved(tmp_path, monkeypatch):
    (tmp_path / "blocked").write_text("a file where the folder should be")
    for folder in ("blocked", None):
        node = Node(tmp_path, monkeypatch, folder)
        assert next(e for e in node.run(1, [ON_TRACK]) if e["event"] == "zone_enter")["snapshot"] is None


def test_status_has_the_people_in_the_safety_zones(node):
    status = [e for e in node.run(5, [ON_PLATFORM, ON_TRACK, box(100, 380)]) if e["event"] == "crowd_status"][-1]
    assert (status["platform_count"], status["track_count"], status["a_count"], status["total"]) == (1, 1, 1, 1)


def test_fault_and_restore_are_sent_once_and_no_status_in_between(node):
    node.run(3, [ON_PLATFORM])
    assert names(node.run(10, camera=False)) .count("camera_fault") == 1
    fault = node.events()[-1]                   # nothing at all after camera_fault
    assert list(fault) == ["event", "ts"] and fault["event"] == "camera_fault"
    back = node.run(3, [ON_PLATFORM])
    assert names(back)[0] == "camera_restored" and names(back).count("camera_restored") == 1
    assert "crowd_status" in names(back)


def test_nothing_is_reported_before_the_first_picture(node):
    assert names(node.run(2.9, camera=False)) == []             # still connecting
    assert names(node.run(5, camera=False)) == ["camera_fault"]


def test_screen_shows_no_signal_while_the_camera_is_stopped(node, monkeypatch):
    shown, messages = [], []
    live_view, message = pipeline.viz.live_view, pipeline.viz.message
    monkeypatch.setattr(pipeline.viz, "live_view", lambda *a: shown.append(a[3:]) or live_view(*a))
    monkeypatch.setattr(pipeline.viz, "message", lambda f, *a: messages.append(a) or message(f, *a))

    def values():
        return [row.value for section in shown[-1][1] for row in section.rows]

    node.run(2, [ON_TRACK])
    live = node.pipe.vis
    assert "fps" in shown[-1][0] and values()[1] == "1 person" and not messages
    node.run(2.5, camera=False)
    assert node.pipe.vis is live                # a short gap is not a fault yet
    node.run(5, camera=False)
    assert shown[-1][0] == "No signal" and values() == ["No signal"] * 4
    title, lines = messages[-1]
    assert title == "No signal" and "Last picture" in lines[0][0] and lines[1][0] == "Last seen in track: 1 person"
    assert len(messages) == 1 and node.pipe.vis.shape == live.shape
    node.run(2)
    assert "fps" in shown[-1][0] and values() == ["No people"] * 4


def test_screen_shows_no_signal_when_the_camera_never_starts(node):
    node.run(2.9, camera=False)
    assert node.pipe.vis is None
    node.run(1, camera=False)
    assert node.pipe.vis is not None


def test_announcement_is_spoken_and_no_removed_fields_are_left(node):
    crowd = [box(80, 330, 130, 1), box(240, 330, 130, 2), box(80, 420, 130, 3), box(240, 420, 130, 4)]
    events = node.run(4, crowd + [ON_PLATFORM]) + node.run(3) + node.run(5, camera=False) + node.run(3)
    assert node.said == ["Go to B"]
    assert set(names(events)) == {"zone_enter", "zone_exit", "crowd_status", "crowd_announcement",
                                  "camera_fault", "camera_restored"}
    assert not OLD_FIELDS & {field for e in events for field in e}
