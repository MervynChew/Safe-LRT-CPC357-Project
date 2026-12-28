"""Zone setup tool: drawing, undo, clearing, starting over and saving (no window needed)."""

import numpy as np

from safelrt import visualizer as viz
from safelrt.zone_setup import ZoneEditor, button_at, render

W, H = 640, 480
SPECS = [("platform", "outline the floor"), ("track", "outline the track"), ("A", "outline crowd zone A")]
OLD = {"platform": [[0, 0], [1, 0], [1, 1]], "track": [[0, 0], [.5, 0], [.5, .5]]}
ENTER, ESC, R, Q = 13, 27, ord("r"), ord("q")


def draw(ed, pts=((64, 48), (320, 48), (320, 240))):
    for p in pts:
        ed.add(p)


def test_save_moves_to_the_next_zone_and_normalises():
    ed = ZoneEditor(SPECS, {})
    draw(ed)
    ed.press(ENTER, W, H)
    assert ed.name == "track" and ed.pts == []
    assert ed.drawn == {"platform": [[.1, .1], [.5, .1], [.5, .5]]}


def test_enter_needs_three_points():
    ed = ZoneEditor(SPECS, {})
    draw(ed, [(1, 1), (2, 2)])
    ed.press(ENTER, W, H)
    assert ed.name == "platform" and ed.drawn == {} and "3 points" in ed.message


def test_r_clears_the_points_of_the_current_zone_only():
    for key in (R, ord("R")):
        ed = ZoneEditor(SPECS, {})
        draw(ed)
        ed.press(ENTER, W, H)
        draw(ed)
        ed.press(key, W, H)
        assert ed.pts == [] and ed.name == "track" and "platform" in ed.drawn


def test_r_without_points_starts_over_with_an_empty_picture():
    ed = ZoneEditor(SPECS, OLD)
    draw(ed)
    ed.press(ENTER, W, H)                       # platform redrawn, now at track
    assert ed.outlines() == {"platform": ed.drawn["platform"]}
    ed.press(R, W, H)
    assert ed.name == "platform" and ed.outlines() == {}
    ed.press(ESC, W, H)
    assert ed.name == "track" and ed.outlines() == {}


def test_start_over_then_quit_keeps_the_zones_on_file():
    ed = ZoneEditor(SPECS, OLD)
    ed.press(R, W, H)
    ed.press(Q, W, H)
    assert ed.done and ed.result() == OLD


def test_finished_after_the_last_zone():
    ed = ZoneEditor(SPECS, OLD)
    for _ in SPECS:
        ed.press(ESC, W, H)
    assert ed.done and ed.result() == OLD


def test_buttons_act_like_their_keys():
    view, _, areas = render(np.zeros((H, W, 3), np.uint8), "cam1", ZoneEditor(SPECS, OLD))
    codes = [button_at(areas, (x1 + x2) / 2, (y1 + y2) / 2) for x1, y1, x2, y2, _ in areas]
    assert codes == [ENTER, R, ESC, Q]
    assert button_at(areas, 5, 200) is None
    assert view.shape[1] == viz.VIEW_W and all(x2 < view.shape[1] for _, _, x2, _, _ in areas)
