"""Build pdfs/aurelia-floor-plans.pdf: an image-only "scan" with no text, fonts, or tags.

Page 1 is a drawn floor plan and page 2 is a table of room dimensions. Both are drawn as
pictures at 200 dpi, roughed up to look scanned, and stored as one full-page JPEG each.

Usage: python floor_plans.py OUT.pdf
"""
import io
import math
import sys
from pathlib import Path

import numpy as np
import pikepdf
from pikepdf import Array, Dictionary, Name
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DPI = 200
W, H = round(8.5 * DPI), 11 * DPI
SS = 3               # draw at 3x, then shrink, for smooth lines
PX = DPI / 16        # 1/16 inch = 1 foot
FONTS = Path("/usr/share/fonts/truetype/halo")
BLACK, GREY = 30, 120

# name, x, y, width, depth (feet, to wall centers). Ring-rise is up the page.
MAIN = [
    ("Bedroom Four", 0, 0, 18, 20),
    ("Bath Four", 18, 0, 10, 10),
    ("Wardrobe Four", 18, 10, 10, 10),
    ("Arrival Hall", 28, 0, 16, 20),
    ("Guest Bath", 44, 0, 8, 10),
    ("Cloakroom", 44, 10, 8, 10),
    ("Bath Five", 52, 0, 10, 10),
    ("Wardrobe Five", 52, 10, 10, 10),
    ("Bedroom Five", 62, 0, 18, 20),
    ("Library", 80, 0, 20, 20),
    ("Main Gallery", 0, 20, 100, 8),
    ("Kitchen", 0, 28, 22, 22),
    ("Dining Room", 22, 28, 20, 22),
    ("Great Room", 42, 28, 36, 22),
    ("Stair Hall", 78, 28, 10, 22),
    ("Ring Lounge", 88, 28, 12, 22),
]
UPPER = [
    ("Bedroom Two", 0, 0, 18, 20),
    ("Bath Two", 18, 0, 10, 10),
    ("Wardrobe Two", 18, 10, 10, 10),
    ("Bath Three", 28, 0, 10, 10),
    ("Wardrobe Three", 28, 10, 10, 10),
    ("Bedroom Three", 38, 0, 18, 20),
    ("Master Bedroom", 56, 0, 24, 20),
    ("Master Bath", 80, 0, 20, 20),
    ("Upper Gallery", 0, 20, 88, 8),
    ("Dressing Room", 88, 20, 12, 30),
    ("Stair Landing", 78, 28, 10, 22),
]
ENTRY = (30, 0, 12, 7)   # entry porch cut out of the Arrival Hall
OUTSIDE = [
    ("Private Ice Terrace", 0, 50, 60, 14),
    ("Infinity Ring-Pool", 62, 52, 36, 10),
    ("Transit Berth", 28, -14, 16, 14),
]


def area(room):
    name, _, _, w, d = room
    return w * d - (ENTRY[2] * ENTRY[3] if name == "Arrival Hall" else 0)


MAIN_AREA, UPPER_AREA = sum(map(area, MAIN)), sum(map(area, UPPER))
NAMES = [r[0] for r in MAIN + UPPER]
assert MAIN_AREA + UPPER_AREA == 8200
assert sum("Bedroom" in n for n in NAMES) == 5
assert sum("Bath" in n for n in NAMES) == 6


# ---------------------------------------------------------------- drawing

def font(size, face="hanken-grotesk-500-normal"):
    return ImageFont.truetype(str(FONTS / f"{face}.ttf"), round(size * SS))


SERIF = "cormorant-garamond-600-normal"
BOLD = "hanken-grotesk-600-normal"


class Sheet:
    """A page drawn in 200 dpi pixels."""

    def __init__(self):
        self.img = Image.new("L", (W * SS, H * SS), 255)
        self.d = ImageDraw.Draw(self.img)

    def text(self, x, y, s, size, face="hanken-grotesk-500-normal", anchor="lm", fill=BLACK):
        self.d.text((x * SS, y * SS), s, font=font(size, face), anchor=anchor, fill=fill)

    def line(self, pts, width=1.5, fill=BLACK):
        self.d.line([(x * SS, y * SS) for x, y in pts], fill=fill, width=round(width * SS))

    def dashed(self, a, b, width=1.5, dash=9, gap=7, fill=GREY):
        length = math.dist(a, b)
        n = 0.0
        while n < length:
            m = min(n + dash, length)
            at = lambda t: (a[0] + (b[0] - a[0]) * t / length, a[1] + (b[1] - a[1]) * t / length)
            self.line([at(n), at(m)], width, fill)
            n += dash + gap


class Plan:
    """One floor, drawn in feet from its top-left corner."""

    def __init__(self, sheet, x0, y0):
        self.s, self.x0, self.y0 = sheet, x0, y0

    def p(self, x, y):
        return self.x0 + x * PX, self.y0 + y * PX

    def wall(self, pts, thick):
        pts = [self.p(*q) for q in pts]
        self.s.line(pts, thick * PX)
        r = thick * PX / 2 * SS        # square off the corners
        for x, y in pts:
            self.s.d.rectangle([x * SS - r, y * SS - r, x * SS + r, y * SS + r], fill=BLACK)

    def thin(self, pts, width=1.5, fill=BLACK):
        self.s.line([self.p(*q) for q in pts], width, fill)

    def dashed(self, a, b, **kw):
        self.s.dashed(self.p(*a), self.p(*b), **kw)

    def rect(self, x, y, w, d, radius=0, width=1.5, fill=None, outline=BLACK):
        (a, b), (c, e) = self.p(x, y), self.p(x + w, y + d)
        self.s.d.rounded_rectangle([a * SS, b * SS, c * SS, e * SS], radius * PX * SS,
                                   fill=fill, outline=outline, width=round(width * SS))

    def ellipse(self, x, y, w, d, width=1.5):
        (a, b), (c, e) = self.p(x, y), self.p(x + w, y + d)
        self.s.d.ellipse([a * SS, b * SS, c * SS, e * SS], outline=BLACK, width=round(width * SS))

    def gap(self, x0, y0, x1, y1):
        """Clear a stretch of wall."""
        t = 0.7 * PX
        (a, b), (c, e) = self.p(x0, y0), self.p(x1, y1)
        box = [a - t, b, c + t, e] if x0 == x1 else [a, b - t, c, e + t]
        self.s.d.rectangle([v * SS for v in box], fill=255)

    def window(self, x0, y0, x1, y1):
        self.gap(x0, y0, x1, y1)
        for off in (-0.45, 0, 0.45):
            dx, dy = (off, 0) if x0 == x1 else (0, off)
            self.thin([(x0 + dx, y0 + dy), (x1 + dx, y1 + dy)], 1.3)

    def door(self, hinge, end, swing):
        """A hinged door: the wall runs hinge to end, and the leaf opens toward `swing`."""
        (hx, hy), (ex, ey), (sx, sy) = hinge, end, swing
        self.gap(min(hx, ex), min(hy, ey), max(hx, ex), max(hy, ey))
        w = math.dist(hinge, end)
        tip = (hx + sx * w, hy + sy * w)
        self.thin([hinge, tip], 2.2)
        a0 = math.atan2(ey - hy, ex - hx)
        a1 = math.atan2(sy, sx)
        a1 += 2 * math.pi * round((a0 - a1) / (2 * math.pi))
        arc = [(hx + w * math.cos(a0 + (a1 - a0) * t / 24),
                hy + w * math.sin(a0 + (a1 - a0) * t / 24)) for t in range(25)]
        self.thin(arc, 1)

    def label(self, x, y, name, dims="", size=17, two_line=False):
        px, py = self.p(x, y)
        words = name.split(" ") if two_line else [name]
        rows = [(w, size, BOLD) for w in words] + ([(dims, size - 2, "hanken-grotesk-400-normal")] if dims else [])
        top = py - (len(rows) - 1) * (size + 4) / 2
        for i, (t, sz, face) in enumerate(rows):
            self.s.text(px, top + i * (size + 4), t, sz, face, "mm")

    # furniture
    def bed(self, x, y, flip=False):
        self.rect(x, y, 7, 6.4, 0.3)
        px = x + 5.1 if flip else x + 0.5
        for dy in (0.5, 3.5):
            self.rect(px, y + dy, 1.4, 2.4, 0.4)
        fold = x + 4.3 if flip else x + 2.7
        self.thin([(fold, y), (fold, y + 6.4)], 1.2)

    def bath(self, x, w):
        self.rect(x + 0.8, 0.9, 5, 2.4, 0.3)
        self.rect(x + 1.1, 1.2, 4.4, 1.8, 0.9, 1.1)
        self.rect(x + w - 2, 0.9, 1.3, 0.7, 0)
        self.ellipse(x + w - 2, 1.6, 1.3, 1.7)

    def stair(self, cx, cy, r=4.3):
        inner = 1.5
        a0, a1, n = -0.45 * math.pi, 1.3 * math.pi, 22
        pt = lambda rad, t: (cx + rad * math.cos(a0 + (a1 - a0) * t / n), cy + rad * math.sin(a0 + (a1 - a0) * t / n))
        for rad in (inner, r):
            self.thin([pt(rad, t / 4) for t in range(n * 4 + 1)], 2)
        for t in range(n + 1):
            self.thin([pt(inner, t), pt(r, t)], 1.2)
        mid = (inner + r) / 2
        self.thin([pt(mid, t / 4) for t in range(4, n * 4 - 5)], 1.2)
        self.thin([pt(mid - 0.6, n - 2.6), pt(mid, n - 1.4), pt(mid + 0.6, n - 2.6)], 1.2)


def dims(room):
    return f"{room[3]}' x {room[4]}'"


def room_label(plan, rooms, name, x, y, **kw):
    room = next(r for r in rooms if r[0] == name)
    plan.label(x, y, name, dims(room), **kw)


def draw_main(sheet, x0, y0):
    p = Plan(sheet, x0, y0)
    # outside
    name, x, y, w, d = OUTSIDE[0]
    p.rect(x, y, w, d, width=2)
    for i in range(1, 15):
        p.thin([(x + i * 4, y), (x + i * 4, y + d)], 0.7, 205)
    name, x, y, w, d = OUTSIDE[1]
    p.rect(x - 2, y - 2, w + 4, d + 4, 1, 1.5)
    p.rect(x, y, w, d, 4.5, 2.2)
    p.rect(x + 0.7, y + 0.7, w - 1.4, d - 1.4, 4, 1)
    name, x, y, w, d = OUTSIDE[2]
    p.rect(x, y, w, d, 2, 2)

    # walls
    for _, x, y, w, d in MAIN:
        p.wall([(x, y), (x + w, y), (x + w, y + d), (x, y + d), (x, y)], 0.5)
    p.gap(30, 0, 42, 0)
    ex, ey, ew, ed = ENTRY
    p.wall([(0, 0), (ex, 0), (ex, ed), (ex + ew, ed), (ex + ew, 0), (100, 0), (100, 50), (0, 50), (0, 0)], 1)

    # glass, openings, doors
    for a, b in ((3, 15), (65, 77), (83, 97)):
        p.window(a, 0, b, 0)
    for a, b in ((2, 20), (24, 40), (44, 76), (79.5, 86.5), (89.5, 98.5)):
        p.window(a, 50, b, 50)
    p.window(0, 30, 0, 47); p.window(0, 21.5, 0, 26.5); p.window(100, 21.5, 100, 26.5)
    p.window(100, 30, 100, 47); p.window(0, 4, 0, 16)
    for a, b in ((31, 41), (8, 14), (28, 36), (45, 75), (79, 87)):   # wide openings to the gallery
        y = 20 if (a, b) == (31, 41) else 28
        p.gap(a, y, b, y)
    for x, a, b in ((22, 35, 43), (42, 34, 44), (78, 31, 47)):
        p.gap(x, a, x, b)
    p.door((33, 7), (36, 7), (0, 1)); p.door((39, 7), (36, 7), (0, 1))
    p.door((3, 20), (6, 20), (0, -1)); p.door((18, 5), (18, 8), (-1, 0)); p.door((18, 16), (18, 13), (-1, 0))
    p.door((44, 13), (44, 16), (-1, 0)); p.door((50, 10), (47, 10), (0, 1))
    p.door((62, 5), (62, 8), (1, 0)); p.door((62, 16), (62, 13), (1, 0)); p.door((77, 20), (74, 20), (0, -1))
    p.door((87, 20), (90, 20), (0, -1)); p.door((93, 20), (90, 20), (0, -1))
    p.door((97, 28), (94, 28), (0, 1))

    # furniture
    p.bed(1, 3); p.bed(72, 3, flip=True)
    p.bath(18, 10); p.bath(52, 10)
    p.rect(44.8, 0.9, 3, 1.5, 0.2); p.ellipse(45.5, 1.1, 1.6, 1); p.rect(50, 0.9, 1.3, 0.7); p.ellipse(50, 1.6, 1.3, 1.7)
    for y in (10.8, 18.2):
        p.rect(52.6, y, 8.8, 1.2, 0, 1)
    for y in (10.8, 18.2):
        p.rect(19, y, 8.4, 1.2, 0, 1)
    p.rect(80.8, 2, 1.4, 16, 0, 1); p.rect(97.8, 2, 1.4, 16, 0, 1); p.rect(86.5, 4, 7, 3, 0.2)
    p.rect(1, 46.4, 20, 2.4); p.rect(6, 34, 10, 3.4, 0.2)
    p.rect(27.5, 31.5, 9, 4, 2)
    for x in (28.6, 30.9, 33.2):
        p.rect(x, 30, 1.8, 1.2, 0.3, 1.1); p.rect(x, 35.8, 1.8, 1.2, 0.3, 1.1)
    p.rect(47, 44.5, 10, 3.2, 0.8); p.rect(47, 38, 3.2, 6, 0.8); p.rect(52, 39.5, 4.6, 3, 0.3); p.ellipse(66, 40, 6, 6)
    p.rect(90, 43, 8, 3.4, 0.8); p.ellipse(92.4, 38.4, 3.2, 3.2)
    p.stair(83, 41)

    # labels
    lab = lambda n, x, y, **kw: room_label(p, MAIN, n, x, y, **kw)
    lab("Bedroom Four", 8.6, 13); lab("Bath Four", 23, 6.6); p.label(23, 15, "Wardrobe", "10' x 10'")
    lab("Arrival Hall", 36, 15.3); lab("Guest Bath", 48, 6, size=16); p.label(48, 17.4, "Cloakroom", size=15)
    lab("Bath Five", 57, 6.6); p.label(57, 15, "Wardrobe", "10' x 10'")
    lab("Bedroom Five", 71.4, 13); lab("Library", 90, 11.3)
    p.label(22, 24, "Main Gallery   100' x 8'"); lab("Kitchen", 11, 41.5); lab("Dining Room", 32, 43)
    p.label(60.5, 32.6, "Great Room", "36' x 22', double height", size=20)
    lab("Stair Hall", 83, 33); lab("Ring Lounge", 94, 34, size=16)
    p.label(30, 57, "Private Ice Terrace", "60' x 14'", size=19); p.label(80, 57, "Infinity Ring-Pool", "36' x 10'", size=19)
    p.label(36, -7, "Transit Berth", "16' x 14'"); p.label(36, 3, "Entry", size=16)


def draw_upper(sheet, x0, y0):
    p = Plan(sheet, x0, y0)
    # below this level
    for a, b in (((0, 28), (0, 50)), ((0, 50), (78, 50)), ((42, 28), (42, 50))):
        p.dashed(a, b)
    p.dashed((42, 28), (78, 50), width=1); p.dashed((42, 50), (78, 28), width=1)

    for _, x, y, w, d in UPPER:
        p.wall([(x, y), (x + w, y), (x + w, y + d), (x, y + d), (x, y)], 0.5)
    p.wall([(0, 0), (100, 0), (100, 50), (78, 50), (78, 28), (0, 28), (0, 0)], 1)

    for a, b in ((3, 15), (41, 53), (60, 76), (83, 97)):
        p.window(a, 0, b, 0)
    for a, b in ((2, 19), (22, 40)):
        p.window(a, 28, b, 28)
    for a, b in ((79.5, 86.5), (89.5, 98.5)):
        p.window(a, 50, b, 50)
    p.window(100, 4, 100, 16); p.window(100, 24, 100, 46); p.window(0, 4, 0, 16); p.window(0, 21.5, 0, 26.5)
    p.gap(42.5, 28, 77.5, 28)                     # balustrade over the great room
    p.thin([(42.5, 27.8), (77.5, 27.8)], 1.3); p.thin([(42.5, 28.3), (77.5, 28.3)], 1.3)
    p.gap(79, 28, 87, 28); p.gap(78, 31, 78, 47)
    p.thin([(77.8, 31), (77.8, 47)], 1.3); p.thin([(78.3, 31), (78.3, 47)], 1.3)
    p.door((3, 20), (6, 20), (0, -1)); p.door((18, 5), (18, 8), (-1, 0)); p.door((18, 16), (18, 13), (-1, 0))
    p.door((38, 5), (38, 8), (1, 0)); p.door((38, 16), (38, 13), (1, 0)); p.door((53, 20), (50, 20), (0, -1))
    p.door((59, 20), (62, 20), (0, -1)); p.door((65, 20), (62, 20), (0, -1))
    p.door((80, 16), (80, 13), (-1, 0)); p.door((92, 20), (95, 20), (0, 1))

    p.bed(1, 3); p.bed(48, 3, flip=True); p.bath(18, 10); p.bath(28, 10)
    p.rect(62, 2.6, 8, 7.6, 0.3)
    for x in (62.6, 66.4):
        p.rect(x, 3.1, 3, 1.5, 0.4)
    p.thin([(62, 5.6), (70, 5.6)], 1.2); p.ellipse(59.6, 3, 1.8, 1.8); p.ellipse(70.6, 3, 1.8, 1.8)
    for x in (18, 28):
        for y in (10.8, 18.2):
            p.rect(x + 0.8, y, 8.4, 1.2, 0, 1)
    p.rect(86, 1.5, 8, 4, 2); p.rect(86.5, 2, 7, 3, 1.5, 1.1)
    p.rect(97, 6, 2.2, 9, 0.2); p.ellipse(97.4, 7, 1.4, 1.8); p.ellipse(97.4, 11.8, 1.4, 1.8)
    p.rect(81, 1, 1.3, 0.7); p.ellipse(81, 1.7, 1.3, 1.7)
    for x in (88.6, 97.8):
        p.rect(x, 24, 1.6, 24, 0, 1)
    p.rect(92.3, 40, 3.4, 5, 0.3)
    p.stair(83, 41)

    lab = lambda n, x, y, **kw: room_label(p, UPPER, n, x, y, **kw)
    lab("Bedroom Two", 8.6, 13); lab("Bath Two", 23, 6.6); p.label(23, 15, "Wardrobe", "10' x 10'")
    lab("Bath Three", 33, 6.6); p.label(33, 15, "Wardrobe", "10' x 10'"); lab("Bedroom Three", 47.4, 13, size=17)
    lab("Master Bedroom", 69, 13.4, size=18); lab("Master Bath", 89, 11); p.label(30, 24, "Upper Gallery   88' x 8'")
    lab("Dressing Room", 94, 33, size=16, two_line=True); p.label(83, 32.6, "Landing", "10' x 22'")
    p.label(21, 39, "Roof", size=15)
    (a, b), (c, e) = p.p(51, 37.6), p.p(69, 40.4)
    sheet.d.rectangle([a * SS, b * SS, c * SS, e * SS], fill=255)
    p.label(60, 39, "Open to Great Room below", size=15)


def heading(sheet, subtitle):
    sheet.text(225, 135, "Aurelia", 78, SERIF, "lm")
    sheet.text(1475, 122, "Halo Estates", 34, SERIF, "rm")
    sheet.text(1475, 160, subtitle, 19, anchor="rm")
    sheet.line([(225, 195), (1475, 195)], 2)


def plan_page():
    s = Sheet()
    heading(s, "Floor Plans, B Ring, Saturn")
    s.text(225, 385, "Main Level", 36, SERIF)
    s.text(225, 422, f"{MAIN_AREA:,} ft²", 19)
    draw_main(s, 225, 470)
    s.text(225, 1356, "Upper Level", 36, SERIF)
    s.text(420, 1361, f"{UPPER_AREA:,} ft²", 19)
    draw_upper(s, 225, 1400)
    # ring-rise arrow
    x, y = 1410, 330
    s.d.ellipse([(x - 46) * SS, (y - 46) * SS, (x + 46) * SS, (y + 46) * SS], outline=BLACK, width=2 * SS)
    s.d.polygon([(x * SS, (y - 60) * SS), ((x - 15) * SS, (y + 24) * SS), (x * SS, (y + 12) * SS), ((x + 15) * SS, (y + 24) * SS)], fill=BLACK)
    s.text(x, y + 72, "Ring-rise", 18, BOLD, "mm")
    s.text(225, 2090, "5 bedrooms, 6 bathrooms, 8,200 ft² interior", 20, BOLD)
    s.text(1475, 2090, "Scale: 1/16 inch = 1 foot", 18, anchor="rm")
    return s.img


def table_page():
    s = Sheet()
    heading(s, "Room Dimensions")
    y = 270

    def section(title, rooms, total=None):
        nonlocal y
        s.text(225, y, title, 34, SERIF)
        s.text(1060, y + 4, "Dimensions (ft)", 18, BOLD, "rm")
        s.text(1475, y + 4, "Area (ft²)", 18, BOLD, "rm")
        y += 30
        s.line([(225, y), (1475, y)], 2)
        for room in rooms:
            y += 40
            note = " *" if room[0] == "Arrival Hall" else ""
            s.text(240, y - 18, room[0] + note, 20, "hanken-grotesk-400-normal")
            s.text(1060, y - 18, f"{room[3]} x {room[4]}", 20, "hanken-grotesk-400-normal", "rm")
            s.text(1475, y - 18, f"{area(room):,}", 20, "hanken-grotesk-400-normal", "rm")
            s.line([(225, y), (1475, y)], 0.7, 170)
        if total:
            y += 42
            s.text(240, y - 20, total[0], 20, BOLD)
            s.text(1475, y - 20, f"{total[1]:,}", 20, BOLD, "rm")
        y += 52

    section("Main Level", MAIN, ("Main level total", MAIN_AREA))
    section("Upper Level", UPPER, ("Upper level total", UPPER_AREA))
    y -= 2
    s.d.rectangle([225 * SS, (y - 30) * SS, 1475 * SS, (y + 26) * SS], outline=BLACK, width=2 * SS)
    s.text(240, y - 2, "Total interior: 5 bedrooms, 6 bathrooms", 22, BOLD)
    s.text(1460, y - 2, f"{MAIN_AREA + UPPER_AREA:,}", 22, BOLD, "rm")
    y += 84
    section("Outside (not included in total)", OUTSIDE)
    s.text(225, 2100, "Measured to wall centers.   * Arrival Hall excludes the 12 x 7 ft entry porch.", 17)
    return s.img


# ---------------------------------------------------------------- scanning

def scan(img, angle, seed):
    """Make a clean drawing look like a sheet of paper laid slightly crooked on a scanner."""
    rng = np.random.default_rng(seed)
    page = img.resize((W, H), Image.LANCZOS)
    paper = page.rotate(angle, Image.BICUBIC, fillcolor=205)      # 205: the scanner lid
    ink = np.asarray(paper.filter(ImageFilter.GaussianBlur(0.6)), dtype=np.float32)

    def grain(cell, strength):
        small = rng.normal(0, 1, (H // cell + 2, W // cell + 2)).astype(np.float32)
        big = Image.fromarray(small).resize((W, H), Image.BICUBIC)
        return np.asarray(big) * strength

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    shade = -9 * (xx / W - 0.45) ** 2 * 4 - 5 * (yy / H - 0.5) ** 2 * 4   # uneven lamp
    grey = 30 + ink * (244 - 30) / 255 + shade + grain(1, 4.5) + grain(3, 2.5) + grain(60, 1.6)

    for _ in range(45):                                           # dust
        x, y, r = rng.integers(0, W), rng.integers(0, H), rng.uniform(0.6, 1.9)
        grey[(xx - x) ** 2 + (yy - y) ** 2 < r * r] -= rng.uniform(40, 110)

    rgb = np.stack([grey + 2, grey, grey - 7], axis=-1)           # warm paper
    out = io.BytesIO()
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(out, "JPEG", quality=76, dpi=(DPI, DPI))
    return out.getvalue()


def main(path: Path):
    pdf = pikepdf.new()
    for jpeg in (scan(plan_page(), 0.7, 1), scan(table_page(), -0.5, 2)):
        image = pikepdf.Stream(pdf, jpeg, Dictionary(
            Type=Name.XObject, Subtype=Name.Image, Width=W, Height=H,
            ColorSpace=Name.DeviceRGB, BitsPerComponent=8, Filter=Name.DCTDecode))
        page = pdf.add_blank_page(page_size=(612, 792))
        page.Resources = Dictionary(XObject=Dictionary(Scan=image))
        page.Contents = pikepdf.Stream(pdf, b"q 612 0 0 792 0 0 cm /Scan Do Q")
    pdf.save(path, deterministic_id=True)
    print(f"{path}: {path.stat().st_size / 1e6:.1f} MB, {len(pdf.pages)} image-only pages")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
