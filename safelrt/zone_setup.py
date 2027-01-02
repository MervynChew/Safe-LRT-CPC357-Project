# Window to draw the zones by clicking on the video

import logging
import time

import cv2
import numpy as np

from . import visualizer as viz
from .config import save_zones
from .stream import StreamReader

log = logging.getLogger("safelrt.setup")

ENTER, ESC = 13, 27
BUTTONS = [("Enter", "Save zone", ENTER), ("R", "Clear", ord("r")), ("Esc", "Skip zone", ESC), ("Q", "Quit", ord("q"))]
MOUSE_HELP = "Left click: add point    Right click: undo"
HEADER_H, FOOTER_H = 78, 48


# Keep the points of the current zone and the zones that are done
class ZoneEditor:
    def __init__(self, specs: list, old: dict):
        self.specs = specs  # zone name and hint
        self.old = dict(old)  # zones from the last setup
        self.drawn = {}  # zones done in this setup
        self.show_old = True
        self.current = 0
        self.pts = []
        self.message = ""

    @property
    def done(self) -> bool:
        return self.current >= len(self.specs)

    @property
    def name(self) -> str:
        return self.specs[self.current][0]

    # Show the other zones as reference
    def outlines(self) -> dict:
        zones = {**(self.old if self.show_old else {}), **self.drawn}
        return {k: v for k, v in zones.items() if k != self.name and len(v) >= 3}

    # Zones that are not drawn again will keep the old one
    def result(self) -> dict:
        return {**self.old, **self.drawn}

    def add(self, pt):
        self.pts.append(pt)
        self.message = ""

    def undo(self):
        if self.pts:
            self.pts.pop()

    # Handle the keys and buttons
    def press(self, key: int, w: int, h: int):
        if key in (ENTER, 10):
            if len(self.pts) < 3:
                self.message = "A zone needs at least 3 points"
                return
            self.drawn[self.name] = [[round(x / w, 5), round(y / h, 5)] for x, y in self.pts]
            print(f"  saved '{self.name}' ({len(self.pts)} points)")
            self._go_to(self.current + 1)
        elif key in (ord("r"), ord("R")):
            if self.pts:
                self.pts = []
                self.message = "Points cleared. Press R again to start over from the first zone"
            else:
                self.drawn, self.show_old = {}, False
                self._go_to(0)
                self.message = "Started over. A zone you do not redraw keeps its old outline"
        elif key == ESC:
            print(f"  skipped '{self.name}'")
            self._go_to(self.current + 1)
        elif key in (ord("q"), ord("Q")):
            self.current = len(self.specs)

    def _go_to(self, index: int):
        self.current, self.pts, self.message = index, [], ""


# Draw the setup window
def render(frame, cam_name: str, ed: ZoneEditor, cursor=None, hover=None):
    img, s = viz.enlarge(frame)
    h, w = img.shape[:2]

    for other, norm in ed.outlines().items():
        poly = viz.to_px_points(norm, w, h)
        cv2.polylines(img, [poly], True, viz.MUTED, viz.px(img, 1), cv2.LINE_AA)
        viz.zone_label(img, poly, other, "", viz.GRAY)

    corners = [(round(x * s), round(y * s)) for x, y in ed.pts]
    if len(corners) >= 3:
        viz.fill_zones(img, [(np.array(corners, np.int32), viz.BLUE)])
    elif len(corners) == 2:
        cv2.line(img, corners[0], corners[1], viz.BLUE, viz.px(img, 2), cv2.LINE_AA)
    if corners and cursor:  # show the next line while moving the mouse
        c = (round(cursor[0] * s), round(cursor[1] * s))
        for p in {corners[-1], corners[0]}:
            cv2.line(img, p, c, viz.WHITE, viz.px(img, 1), cv2.LINE_AA)
    for p in corners:
        cv2.circle(img, p, viz.px(img, 6), viz.WHITE, -1, cv2.LINE_AA)
        cv2.circle(img, p, viz.px(img, 4), viz.BLUE, -1, cv2.LINE_AA)

    view = viz.add_bars(img, HEADER_H, FOOTER_H)
    margin = viz.px(view, 16)
    viz.header(view, "Zone setup", cam_name)
    x = view.shape[1] - margin  # zone list on the right side
    for i in reversed(range(len(ed.specs))):
        active = i == ed.current
        name = ed.specs[i][0] + (" (saved)" if ed.specs[i][0] in ed.drawn else "")
        tw, th = viz.text_size(view, name, 16, bold=active)
        x -= tw
        y = viz.px(view, 10)
        viz.text(view, name, x, y, viz.WHITE if active else viz.MUTED, 16, bold=active)
        if active:
            cv2.line(view, (x, y + th), (x + tw, y + th), viz.WHITE, viz.px(view, 2))
        x -= viz.px(view, 22)

    y = viz.px(view, 44)
    hint = ed.specs[ed.current][1]
    viz.text(view, ed.message or hint[:1].upper() + hint[1:], margin, y, viz.YELLOW if ed.message else viz.WHITE, 16)
    count = f"{len(ed.pts)} point{'' if len(ed.pts) == 1 else 's'}"
    viz.text(view, count, view.shape[1] - margin - viz.text_size(view, count, 15)[0], y, viz.MUTED, 15)

    areas = viz.buttons(view, BUTTONS, hover)
    viz.text(view, MOUSE_HELP, view.shape[1] - margin - viz.text_size(view, MOUSE_HELP, 14)[0],
             view.shape[0] - viz.px(view, 33), viz.MUTED, 14)
    return view, s, areas


# Check which button is clicked
def button_at(areas, x: float, y: float):
    return next((code for x1, y1, x2, y2, code in areas if x1 <= x <= x2 and y1 <= y <= y2), None)


# Open the setup window and save the zones
def run_zone_setup(cam_name: str, url: str, specs: list, zones: dict, zones_path) -> None:
    reader = StreamReader(cam_name, url)
    reader.start()
    log.info("waiting for the first frame from %s ...", url)
    deadline = time.time() + 20
    while reader.latest()[0] is None and time.time() < deadline:
        time.sleep(0.1)
    if reader.latest()[0] is None:
        reader.stop()
        raise SystemExit("No frame received - check the stream URL / MediaMTX first.")

    ed = ZoneEditor(specs, zones.get(cam_name, {}))
    win = f"SAFE-LRT zone setup {cam_name}"
    viz.screen_size()  # must be called before the window opens
    cv2.namedWindow(win, cv2.WINDOW_AUTOSIZE)
    # Used to convert the mouse position into the position in the video
    shown = {"shrink": 1.0, "scale": 1.0, "top": 0, "size": (0, 0), "buttons": []}
    mouse = {"cursor": None, "hover": None, "key": None}

    def on_mouse(event, x, y, flags, param):
        x, y = x / shown["shrink"], y / shown["shrink"]
        cx, cy = x / shown["scale"], (y - shown["top"]) / shown["scale"]
        inside = 0 <= cx < shown["size"][0] and 0 <= cy < shown["size"][1]  # the mouse is on the video and not on the bar
        mouse.update(cursor=(cx, cy) if inside else None, hover=(x, y))
        if event == cv2.EVENT_LBUTTONDOWN:
            if inside:
                ed.add((cx, cy))
            else:
                mouse["key"] = button_at(shown["buttons"], x, y)
        elif event == cv2.EVENT_RBUTTONDOWN:
            ed.undo()

    cv2.setMouseCallback(win, on_mouse)
    print("\n" + MOUSE_HELP + "    " + "    ".join(f"{key}: {action}" for key, action, _ in BUTTONS))

    announced = None
    while not ed.done:
        if announced != ed.name:
            announced = ed.name
            print(f"\nZone '{ed.name}': {ed.specs[ed.current][1]}")
        frame = reader.latest()[0]
        h, w = frame.shape[:2]
        view, scale, areas = render(frame, cam_name, ed, mouse["cursor"], mouse["hover"])
        disp = viz.fit_for_display(view)
        shown.update(shrink=disp.shape[1] / view.shape[1], scale=scale, top=viz.px(view, HEADER_H),
                     size=(w, h), buttons=areas)
        cv2.imshow(win, disp)
        key = cv2.waitKey(30) & 0xFF
        if mouse["key"] is not None:
            key, mouse["key"] = mouse["key"], None
        ed.press(key, w, h)

    zones[cam_name] = ed.result()
    save_zones(zones_path, zones)
    print(f"\nZones saved to {zones_path}")
    reader.stop()
    cv2.destroyAllWindows()
