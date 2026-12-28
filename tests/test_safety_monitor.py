"""Safety analytic: zone assignment (incl. upper-body rule), debounce and fail-safe."""

from safelrt.analytics.safety_monitor import SafetyMonitor
from safelrt.detector import Detection

W, H = 1000, 600
# Camera on the platform looking across: platform floor at the bottom, edge at y=0.6, track above it.
POLYS = {
    "platform": [[0, .6], [1, .6], [1, 1], [0, 1]],
    "track": [[0, .2], [1, .2], [1, .6], [0, .6]],
}
CFG = {
    "classes": ["person"],
    "zones": [
        {"name": "platform", "type": "platform", "conf": 0.5, "enter_frames": 3, "exit_frames": 5},
        {"name": "track", "type": "track", "conf": 0.35, "enter_frames": 3, "exit_frames": 5},
    ],
}


def person(x1, y1, x2, y2, conf=0.8, tid=None):
    return Detection(x1, y1, x2, y2, conf, "person", tid)


def zone_of(box):
    m = SafetyMonitor("cam1", CFG, POLYS)
    out = m.assign([person(*box)], W, H)
    hits = [k for k, v in out.items() if v]
    return hits[0] if hits else None


def test_standing_on_platform_full_body():
    assert zone_of((400, 150, 480, 420)) == "platform"


def test_in_track_only_upper_body_visible():
    # legs hidden by the platform edge: short box ending at the edge line
    assert zone_of((600, 250, 680, 362)) == "track"


def test_crouching_on_platform_is_not_track():
    assert zone_of((200, 300, 290, 400)) == "platform"


def test_lying_across_rails():
    assert zone_of((300, 250, 480, 300)) == "track"


def test_far_side_is_ignored():
    assert zone_of((800, 20, 840, 110)) is None


def test_other_classes_are_ignored():
    m = SafetyMonitor("cam1", CFG, POLYS)
    mouse = Detection(400, 150, 480, 420, 0.9, "mouse")
    events = [e for _ in range(5) for e in m.update([mouse], (H, W, 3), 0.0)]
    assert events == []


def test_low_confidence_ignored_on_platform_but_kept_on_track():
    m = SafetyMonitor("cam1", CFG, POLYS)
    out = m.assign([person(400, 150, 480, 420, conf=0.4), person(300, 250, 480, 300, conf=0.4)], W, H)
    assert len(out["platform"]) == 0 and len(out["track"]) == 1


def test_debounce_enter_and_exit_with_duration():
    m = SafetyMonitor("cam1", CFG, POLYS)
    p = person(400, 150, 480, 420, tid=7)
    kinds = []
    t = 0.0
    for _ in range(2):                       # 2 frames: not yet confirmed
        kinds += [e["event"] for e in m.update([p], (H, W, 3), t)]
        t += 0.1
    assert kinds == []
    ev = m.update([p], (H, W, 3), t)         # 3rd frame -> enter
    assert {k: v for k, v in ev[0].items() if k != "ts"} == {
        "event": "zone_enter", "zone": "platform", "persons": 1, "track_ids": [7]}
    for _ in range(4):                       # 4 empty frames: still occupied
        t += 0.1
        assert m.update([], (H, W, 3), t) == []
    t += 0.1
    ev = m.update([], (H, W, 3), t)          # 5th empty frame -> exit
    assert list(ev[0]) == ["event", "ts", "zone", "duration_s", "max_persons"]
    assert ev[0]["event"] == "zone_exit" and ev[0]["duration_s"] == 0.5 and ev[0]["max_persons"] == 1


def test_single_missed_frame_does_not_end_incident():
    m = SafetyMonitor("cam1", CFG, POLYS)
    p = person(400, 150, 480, 420)
    seq = [p, p, p, None, p, p]              # one missed detection in the middle
    events = []
    for i, d in enumerate(seq):
        events += m.update([d] if d else [], (H, W, 3), i * 0.1)
    assert [e["event"] for e in events] == ["zone_enter"]


def test_max_persons_is_the_highest_count_and_starts_again():
    m = SafetyMonitor("cam1", CFG, POLYS)
    p = [person(100 + 200 * i, 150, 180 + 200 * i, 420) for i in range(3)]
    exits = []
    for frames in ([p[:1]] * 3 + [p] * 2 + [p[:2]] * 2 + [[]] * 5, [p[:1]] * 4 + [[]] * 5):
        for i, dets in enumerate(frames):
            exits += [e for e in m.update(dets, (H, W, 3), i * 0.1) if e["event"] == "zone_exit"]
    assert [e["max_persons"] for e in exits] == [3, 1]


def test_camera_fault_keeps_alarm():
    m = SafetyMonitor("cam1", CFG, POLYS)
    p = person(400, 150, 480, 420)
    for i in range(3):
        m.update([p], (H, W, 3), i * 0.1)
    m.set_fault(True)
    assert m.zones[0].fault and m.zones[0].occupied is True       # fail-safe: not silently cleared


def test_panel_shows_platform_and_track_separately_with_counts():
    m = SafetyMonitor("cam1", CFG, POLYS)
    on_platform = [person(400, 150, 480, 420), person(600, 150, 680, 420)]
    on_track = [person(300, 250, 480, 300)]

    def rows():
        return {r.name: r.value for r in m.panel().rows}

    assert rows() == {"Platform": "No people", "Track": "No people"}
    for i in range(3):                       # 3 frames = enter_frames: shown as soon as it is confirmed
        events = m.update(on_platform, (H, W, 3), i * 0.1)
    assert events[0]["persons"] == 2 and rows() == {"Platform": "2 people", "Track": "No people"}
    assert m.safety_counts() == {"platform_count": 2, "track_count": 0}
    for i in range(5):
        m.update(on_platform + on_track, (H, W, 3), 1 + i * 0.1)
    assert rows() == {"Platform": "2 people", "Track": "1 person"}
    m.update(on_platform[:1], (H, W, 3), 2)  # one missed frame does not change the display
    assert rows() == {"Platform": "2 people", "Track": "1 person"}
    for i in range(5):
        m.update([], (H, W, 3), 3 + i * 0.1)
    assert rows() == {"Platform": "No people", "Track": "No people"}
    m.set_fault(True)
    assert set(rows().values()) == {"No signal"}
