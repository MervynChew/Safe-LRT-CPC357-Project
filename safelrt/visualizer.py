"""Drawing helpers shared by the live view and the zone setup tool (OpenCV, BGR colours).

Sizes are given for a picture VIEW_W pixels wide and scale with the real width,
so the interface looks the same for every camera resolution.
"""

import math
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

GREEN = (87, 139, 46)
YELLOW = (46, 165, 232)
RED = (47, 54, 201)
GRAY = (140, 134, 128)
BLUE = (176, 112, 40)
WHITE = (246, 246, 246)
MUTED = (172, 166, 160)
LIGHT = (214, 209, 204)
INK = (41, 37, 34)          # background of the bars
LINE = (74, 69, 65)         # thin lines and buttons on INK
TEXT_TINT = {GREEN: (146, 196, 112), YELLOW: YELLOW, RED: (126, 134, 244), GRAY: MUTED}   # readable on INK

VIEW_W = 1080
HEADER_H = 44
SIDE_W = 290

_FONTS = ("segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf")
_BOLD_FONTS = ("seguisb.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf")


# ---- what an analytic reports to the side panel --------------------------------------------
@dataclass(frozen=True)
class Row:
    """One zone. With pct it also gets a bar, a mark at limit and a short note."""
    name: str
    value: str
    color: tuple
    pct: Optional[float] = None
    limit: float = 100.0
    note: str = ""


@dataclass(frozen=True)
class Section:
    title: str
    rows: list = field(default_factory=list)
    advice: Optional[tuple] = None              # (text, colour)


def people(n: int) -> str:
    return "No people" if n == 0 else ("1 person" if n == 1 else f"{n} people")


# ---- sizes ---------------------------------------------------------------------------
def px(img, size: float, u: float = None) -> int:
    """A size for a VIEW_W wide picture, converted to pixels of this picture.

    u: pixels per unit, for a picture that also contains the side panel.
    """
    return max(1, round(size * (u or img.shape[1] / VIEW_W)))


def enlarge(frame):
    """(picture, scale): small camera frames are scaled up first, so lines and text stay sharp."""
    h, w = frame.shape[:2]
    if w >= VIEW_W:
        return frame.copy(), 1.0
    s = VIEW_W / w
    return cv2.resize(frame, (VIEW_W, round(h * s)), interpolation=cv2.INTER_CUBIC), s


@lru_cache(maxsize=1)
def screen_size():
    """Screen size in pixels. Call before opening a window: on Windows it also switches off, for
    this program only, the display scaling (it blurs the picture) and the input method editor
    (e.g. Chinese Pinyin, it swallows letter keys such as R and Q)."""
    if sys.platform == "win32":
        import ctypes
        user32 = ctypes.windll.user32
        user32.SetProcessDPIAware()
        ctypes.windll.imm32.ImmDisableIME(0xFFFFFFFF)
        return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    return 1920, 1080


def fit_for_display(img):
    """Shrink the picture if it would not fit on the screen."""
    sw, sh = screen_size()
    h, w = img.shape[:2]
    s = min(1.0, 0.9 * sw / w, 0.88 * sh / h)
    return img if s == 1.0 else cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)


# ---- text ----------------------------------------------------------------------------
@lru_cache(maxsize=32)
def _font(size: int, bold: bool):
    for name in (_BOLD_FONTS if bold else _FONTS):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


@lru_cache(maxsize=512)
def _text_mask(text: str, size: int, bold: bool) -> np.ndarray:
    """Anti-aliased text as a height x width x 1 opacity mask (0..1)."""
    font = _font(size, bold)
    img = Image.new("L", (max(1, math.ceil(font.getlength(text))), sum(font.getmetrics())))
    ImageDraw.Draw(img).text((0, 0), text, fill=255, font=font)
    return np.asarray(img, np.float32)[..., None] / 255


def text_size(img, text, size: float = 16, bold: bool = False, u: float = None):
    h, w = _text_mask(text, px(img, size, u), bold).shape[:2]
    return w, h


def text(img, text, x, y, color=WHITE, size: float = 16, bold: bool = False, u: float = None) -> int:
    """Draw text with its top-left corner at (x, y). Returns the x position after the text."""
    mask = _text_mask(text, px(img, size, u), bold)
    x, y = int(x), int(y)
    end = x + mask.shape[1]
    x0, y0 = max(x, 0), max(y, 0)
    roi = img[y0:y + mask.shape[0], x0:x + mask.shape[1]]
    if roi.size:
        mask = mask[y0 - y:, x0 - x:][:roi.shape[0], :roi.shape[1]]
        roi[:] = roi + (np.array(color, np.float32) - roi) * mask
    return end


# ---- on the picture --------------------------------------------------------------------
def fill_zones(frame, polys_colors):
    """Light tint + outline for a list of (pixel_polygon, colour). Alarms get a stronger tint."""
    for poly, color in polys_colors:
        x, y, w, h = cv2.boundingRect(poly)
        x, y = max(x, 0), max(y, 0)
        roi = frame[y:y + h, x:x + w]                # only the part that changes: much faster
        if not roi.size:
            continue
        tint = roi.copy()
        cv2.fillPoly(tint, [poly], color, offset=(-x, -y))
        alpha = 0.22 if color == RED else 0.14
        cv2.addWeighted(tint, alpha, roi, 1 - alpha, 0, roi)
    for poly, color in polys_colors:
        cv2.polylines(frame, [poly], True, color, px(frame, 2), cv2.LINE_AA)


def tag(frame, x, y, name, info="", color=GRAY, size: float = 16):
    """Small filled label standing on the point (x, y): bold name, then normal text."""
    pad, gap = px(frame, 7), px(frame, 8)
    nw, th = text_size(frame, name, size, bold=True)
    w = nw + 2 * pad + (gap + text_size(frame, info, size)[0] if info else 0)
    h = th + px(frame, 4)
    x = int(max(0, min(x, frame.shape[1] - w)))
    y = int(y) - h if y >= h else int(max(0, y))        # no room above the point: hang below it
    cv2.rectangle(frame, (x, y), (x + w - 1, y + h - 1), color, -1)
    ink = INK if color == YELLOW else WHITE
    end = text(frame, name, x + pad, y + px(frame, 2), ink, size, bold=True)
    if info:
        text(frame, info, end + gap, y + px(frame, 2), ink, size)


def zone_label(frame, poly, name, info, color):
    """Label on the top-left corner of a zone, outside it, so it does not hide what is inside."""
    x, y = poly[poly.sum(axis=1).argmin()]
    tag(frame, x - px(frame, 1), y, name[:1].upper() + name[1:], info, color)


def detections(frame, dets, display_names=None, scale: float = 1.0):
    """display_names: optional {class_name: shown_label}, e.g. {"mouse": "person"} for the prototype."""
    display_names = display_names or {}
    for d in dets:
        x1, y1, x2, y2 = (round(v * scale) for v in (d.x1, d.y1, d.x2, d.y2))
        cv2.rectangle(frame, (x1, y1), (x2, y2), BLUE, px(frame, 2))
        name = display_names.get(d.cls_name, d.cls_name)
        tag(frame, x1 - px(frame, 1), y1, name if d.track_id is None else f"{name} {d.track_id}",
            f"{d.conf:.2f}", BLUE, size=13)


def anchor_point(frame, pt, scale: float = 1.0, color=BLUE):
    center = (round(pt[0] * scale), round(pt[1] * scale))
    cv2.circle(frame, center, px(frame, 5), WHITE, -1, cv2.LINE_AA)
    cv2.circle(frame, center, px(frame, 3), color, -1, cv2.LINE_AA)


def dimmed(frame):
    """Dark grey copy of a picture: clearly not live any more."""
    return cv2.cvtColor(cv2.convertScaleAbs(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), alpha=0.35), cv2.COLOR_GRAY2BGR)


def message(frame, title, lines):
    """Large message in the middle of the picture. lines: [(text, colour)] below the title."""
    rows = [(title, WHITE, 34, True)] + [(words, color, 17, False) for words, color in lines]
    sizes = [text_size(frame, words, size, bold) for words, _, size, bold in rows]
    pad = px(frame, 24)
    w, h = max(s[0] for s in sizes) + 2 * pad, sum(s[1] for s in sizes) + 2 * pad
    x, y = (frame.shape[1] - w) // 2, (frame.shape[0] - h) // 2
    cv2.rectangle(frame, (x, y), (x + w, y + h), INK, -1)
    y += pad
    for (words, color, size, bold), (tw, th) in zip(rows, sizes):
        text(frame, words, (frame.shape[1] - tw) // 2, y, color, size, bold)
        y += th


# ---- around the picture -------------------------------------------------------------
def add_bars(frame, top: float, bottom: float):
    """The picture between two bars, so status text never covers the camera image."""
    return cv2.copyMakeBorder(frame, px(frame, top), px(frame, bottom), 0, 0, cv2.BORDER_CONSTANT, value=INK)


def header(view, title, subtitle, right="", u=None):
    """First line of the top bar: title and camera on the left, small text on the right."""
    margin = px(view, 16, u)
    end = text(view, title, margin, px(view, 9, u), WHITE, 18, True, u)
    text(view, subtitle, end + px(view, 12, u), px(view, 11, u), MUTED, 16, u=u)
    if right:
        text(view, right, view.shape[1] - margin - text_size(view, right, 15, u=u)[0], px(view, 12, u), MUTED, 15, u=u)


def live_view(frame, title, subtitle, right, sections):
    """The picture with a header and a side panel: one section per analytic, one row per zone."""
    u = frame.shape[1] / VIEW_W
    top, side = px(frame, HEADER_H), px(frame, SIDE_W)
    view = cv2.copyMakeBorder(frame, top, 0, 0, side, cv2.BORDER_CONSTANT, value=INK)
    header(view, title, subtitle, right, u)
    y = top
    for section in sections:
        y = _section(view, section, frame.shape[1], y, u)
    return view


def _section(view, section, x1, y, u) -> int:
    """Draws one section of the side panel from y downwards. Returns the y below it."""
    def p(size):
        return px(view, size, u)

    def right_text(value, y, color, size, bold=False):
        text(view, value, x2 - text_size(view, value, size, bold, u)[0], y, color, size, bold, u)

    edge = view.shape[1]
    x, x2 = x1 + p(18), edge - p(18)
    text(view, section.title, x, y + p(16), MUTED, 15, u=u)
    y += p(46)
    for row in section.rows:
        h = p(50 if row.pct is None else 92)
        alarm = row.pct is None and row.color != GREEN        # a crowded zone is shown by its bar instead
        if alarm or row.color == GRAY:
            cv2.rectangle(view, (x1, y), (edge, y + h), row.color, -1)
        else:
            cv2.line(view, (x, y), (x2, y), LINE, 1)
        text(view, row.name, x, y + p(12), WHITE, 17, u=u)
        right_text(row.value, y + p(12), WHITE, 17, True)
        if row.pct is not None and row.color != GRAY:
            bar_y, bar_h, width = y + p(46), p(8), x2 - x
            cv2.rectangle(view, (x, bar_y), (x2, bar_y + bar_h), LINE, -1)
            if row.pct > 0:
                fill = max(1, round(width * min(row.pct, 100) / 100))
                cv2.rectangle(view, (x, bar_y), (x + fill, bar_y + bar_h), row.color, -1)
            mark = x + round(width * min(row.limit, 100) / 100)   # where "crowded" starts
            cv2.line(view, (mark, bar_y - p(3)), (mark, bar_y + bar_h + p(3)), WHITE, p(2))
            text(view, f"{row.pct:.0f}% packed", x, bar_y + p(14), MUTED, 14, u=u)
            right_text(row.note, bar_y + p(14), TEXT_TINT[row.color], 14, True)
        y += h
    if section.advice:
        words, color = section.advice
        lines = _wrap(view, words, x2 - x, 17, u)
        line_h = text_size(view, "A", 17, True, u)[1]
        h = p(24) + line_h * len(lines)
        if color == GREEN:
            cv2.line(view, (x, y), (x2, y), LINE, 1)
        else:
            cv2.rectangle(view, (x1, y), (edge, y + h), color, -1)
        for i, line in enumerate(lines):
            text(view, line, x, y + p(12) + i * line_h, INK if color == YELLOW else WHITE, 17, True, u)
        y += h
    return y + p(10)


def _wrap(img, words, width, size, u) -> list:
    lines = [""]
    for word in words.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and text_size(img, longer, size, True, u)[0] > width:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


def buttons(view, items, hover=None) -> list:
    """Bottom bar of the setup tool. items: [(key name, action, key code)], hover: mouse position.

    Returns [(x1, y1, x2, y2, key code)], so a click on a button can act like its key.
    """
    areas, pad = [], px(view, 10)
    x, y1, y2 = px(view, 16), view.shape[0] - px(view, 39), view.shape[0] - px(view, 8)
    for key, action, code in items:
        kw, th = text_size(view, key, 14, bold=True)
        x2 = x + pad + kw + px(view, 8) + text_size(view, action, 14)[0] + pad
        over = hover is not None and x <= hover[0] <= x2 and y1 <= hover[1] <= y2
        cv2.rectangle(view, (x, y1), (x2, y2), BLUE if over else LINE, -1)
        ty = (y1 + y2 - th) // 2
        end = text(view, key, x + pad, ty, WHITE, 14, bold=True)
        text(view, action, end + px(view, 8), ty, WHITE if over else LIGHT, 14)
        areas.append((x, y1, x2, y2, code))
        x = x2 + px(view, 10)
    return areas


def to_px_points(norm_pts, w, h) -> np.ndarray:
    return (np.asarray(norm_pts) * np.array([w, h])).astype(np.int32)
