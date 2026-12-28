"""Crowd analytic: counting, density, smoothing, level hysteresis, guidance, announcements."""

import pytest

from safelrt.analytics.crowd_monitor import CrowdMonitor, recommend
from safelrt.detector import Detection
from safelrt.geometry import Polygon

W, H = 1000, 600
POLYS = {"A": [[0, 0], [.5, 0], [.5, 1], [0, 1]], "B": [[.5, 0], [1, 0], [1, 1], [.5, 1]]}
CFG = {
    "classes": ["mouse"], "conf": 0.3, "anchor": "center",
    "smoothing_frames": 5, "level_hold_frames": 2, "status_interval_s": 1.0,
    "hysteresis_pct": 2,
    # one mouse covers 10 % of a zone: 2 mice = busy, 3 mice = crowded
    "zones": [{"name": "A", "busy_pct": 15, "crowded_pct": 25}, {"name": "B", "busy_pct": 15, "crowded_pct": 25}],
}
CFG_SPEAK = {**CFG, "announcement": {"repeat_s": 5, "message": "Go to {to}, leave {from}"}}


def mouse(cx, cy, tid=None, conf=0.8):
    return Detection(cx - 75, cy - 100, cx + 75, cy + 100, conf, "mouse", tid)


def mice_in_a(n, start_id=0):
    return [mouse(100 + 160 * i, 300, start_id + i) for i in range(n)]


def mice_in_b(n, start_id=50):
    return [mouse(600 + 160 * i, 300, start_id + i) for i in range(n)]


def run(monitor, frames, dt=0.1):
    events, t = [], 0.0
    for dets in frames:
        events += monitor.update(dets, (H, W, 3), t)
        t += dt
    return events


def test_counts_per_zone_and_ignores_other_classes():
    m = CrowdMonitor("cam1", CFG, POLYS)
    person = Detection(100, 100, 200, 400, 0.9, "person")
    frame = mice_in_a(2) + [mouse(800, 300)] + [person]
    run(m, [frame] * 5)
    a, b = m.zones
    assert (a.count, b.count) == (2, 1)


def test_low_confidence_not_counted():
    m = CrowdMonitor("cam1", CFG, POLYS)
    run(m, [[mouse(100, 300, conf=0.2)]] * 5)
    assert m.zones[0].count == 0


def test_median_ignores_single_spurious_frame():
    m = CrowdMonitor("cam1", CFG, POLYS)
    frames = [mice_in_a(1)] * 4 + [mice_in_a(3)] + [mice_in_a(1)] * 2
    run(m, frames)
    assert m.zones[0].count == 1
    assert m.zones[0].level == "normal"       # the one-frame spike never changed the level


def test_level_change_crowded_and_advice():
    m = CrowdMonitor("cam1", CFG, POLYS)
    events = run(m, [mice_in_a(3)] * 8)
    assert m.zones[0].level == "crowded" and m.advice == "Direct passengers from A to B"
    assert events == []                       # shown on screen and in crowd_status, no event of its own


def test_hysteresis_no_flapping_at_threshold():
    m = CrowdMonitor("cam1", CFG, POLYS)
    run(m, [mice_in_a(3)] * 8)                # A crowded
    assert m.zones[0].level == "crowded"
    levels = []
    for frame in [mice_in_a(2), mice_in_a(3)] * 6:      # alternate 2/3 every frame
        run(m, [frame])
        levels.append(m.zones[0].level)
    assert sum(a != b for a, b in zip(levels, levels[1:])) <= 1


def test_recommend_all_crowded():
    m = CrowdMonitor("cam1", CFG, POLYS)
    run(m, [mice_in_a(3) + mice_in_b(3)] * 8)
    assert recommend(m.zones).startswith("All zones crowded")


def test_status_event_every_interval_in_the_spec_format():
    m = CrowdMonitor("cam1", CFG, POLYS)
    t, events = 0.0, []
    for _ in range(31):                        # 3 s, status_interval_s = 1
        m.update(mice_in_a(3) + mice_in_b(1), (H, W, 3), t)
        events += m.periodic(t, {"platform_count": 1, "track_count": 0})
        t += 0.1
    assert 2 <= len(events) <= 3
    ev = events[-1]
    assert list(ev) == ["event", "ts", "a_count", "a_density", "a_level", "b_count", "b_density", "b_level",
                        "total", "platform_count", "track_count", "advice"]
    assert {k: v for k, v in ev.items() if k != "ts"} == {
        "event": "crowd_status", "a_count": 3, "a_density": 30, "a_level": "crowded",
        "b_count": 1, "b_density": 10, "b_level": "normal", "total": 4,
        "platform_count": 1, "track_count": 0, "advice": "Direct passengers from A to B"}


def test_fault_changes_advice_and_forgets_old_frames():
    m = CrowdMonitor("cam1", CFG, POLYS)
    run(m, [mice_in_a(3)] * 8)
    m.set_fault(True)
    assert recommend(m.zones).startswith("No camera data")
    m.set_fault(False)
    m.update([], (H, W, 3), 60.0)              # everybody left during the gap
    assert m.zones[0].count == 0


# ---- density ---------------------------------------------------------------------
def test_coverage_counts_overlap_once_and_clips_to_the_zone():
    left_half = Polygon.from_points(POLYS["A"])
    assert left_half.coverage_pct([], W, H) == 0
    assert left_half.coverage_pct([(0, 0, 250, 600)], W, H) == pytest.approx(50, abs=0.5)
    assert left_half.coverage_pct([(0, 0, 250, 600)] * 2, W, H) == pytest.approx(50, abs=0.5)
    assert left_half.coverage_pct([(-50, -50, W + 50, H + 50)], W, H) == 100


def test_density_is_covered_area_over_zone_area():
    m = CrowdMonitor("cam1", CFG, POLYS)
    run(m, [mice_in_a(2) + mice_in_b(1)] * 5)
    a, b = m.zones
    assert (a.count, b.count) == (2, 1)
    assert a.density == pytest.approx(20, abs=0.5) and b.density == pytest.approx(10, abs=0.5)


def test_level_follows_density_not_count():
    m = CrowdMonitor("cam1", CFG, POLYS)
    run(m, [[Detection(50, 50, 450, 550, 0.9, "mouse")]] * 8)   # one object, but it fills the zone
    assert m.zones[0].count == 1 and m.zones[0].level == "crowded"


def test_density_jitter_around_threshold_does_not_flap():
    z = CrowdMonitor("cam1", CFG, POLYS).zones[0]
    levels = []
    for d in [25.5] * 10 + ([24.5] * 6 + [25.5] * 6) * 4:
        z.update(3, d)
        levels.append(z.level)
    assert "".join(lv[0] for lv in levels).strip("n") == "c" * levels.count("crowded")   # normal -> crowded, once
    for _ in range(10):
        z.update(3, 22.0)                                       # clearly below the threshold
    assert z.level == "busy"


# ---- announcements ---------------------------------------------------------------
def announcements(events):
    return [e["message"] for e in events if e["event"] == "crowd_announcement"]


def test_announcement_a_to_b_and_vice_versa():
    assert announcements(run(CrowdMonitor("c", CFG_SPEAK, POLYS), [mice_in_a(3)] * 8)) == ["Go to B, leave A"]
    assert announcements(run(CrowdMonitor("c", CFG_SPEAK, POLYS), [mice_in_b(3)] * 8)) == ["Go to A, leave B"]


def test_announcement_when_other_zone_is_busy_but_has_space():
    m = CrowdMonitor("c", CFG_SPEAK, POLYS)
    assert announcements(run(m, [mice_in_a(3) + mice_in_b(2)] * 8)) == ["Go to B, leave A"]


def test_announcement_repeats_only_after_interval():
    events = run(CrowdMonitor("c", CFG_SPEAK, POLYS), [mice_in_a(3)] * 70)     # 7 s, repeat_s = 5
    assert len(announcements(events)) == 2


def test_no_announcement_without_need():
    for frame in ([], mice_in_a(2), mice_in_a(3) + mice_in_b(3)):              # empty, busy, both crowded
        assert announcements(run(CrowdMonitor("c", CFG_SPEAK, POLYS), [frame] * 70)) == []
    assert announcements(run(CrowdMonitor("c", CFG, POLYS), [mice_in_a(3)] * 70)) == []   # not configured
    off = {**CFG, "announcement": {"enabled": False}}
    assert announcements(run(CrowdMonitor("c", off, POLYS), [mice_in_a(3)] * 70)) == []
