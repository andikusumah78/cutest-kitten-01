#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown — one AI-generated kitten picture.

A warm, endearing portrait of a ginger tabby kitten sitting in soft morning
light, a red yarn ball at its paw and a small butterfly above its ear.
Pure Python 3.13 standard library only: the PNG is encoded by hand with
zlib, every shape is drawn from vector primitives, and the fur texture comes
from a fixed-seed generator. No network, no files read, no randomness, no
time: two runs produce byte-identical output.

Run:  python3 main.py            (writes out/entry.png)
      MAKEFUN_OUTPUT_DIR=/x python3 main.py   (writes /x/entry.png)
"""

import math
import os
import struct
import zlib

W, H = 768, 768

# ---------------------------------------------------------------- palette
CREAM_TOP = (253, 246, 233)
PEACH_BOT = (251, 226, 199)
FLOOR = (243, 211, 182)
FLOOR_LINE = (232, 192, 158)
GLOW = (255, 214, 150)
ORANGE = (233, 152, 74)
ORANGE_DARK = (203, 112, 38)
ORANGE_DEEP = (182, 94, 30)
ORANGE_LIGHT = (245, 178, 105)
CREAM_FUR = (250, 226, 190)
PINK = (244, 143, 152)
PINK_DARK = (228, 110, 122)
PINK_SOFT = (248, 178, 168)
EYE_AMBER = (214, 138, 44)
EYE_RIM = (122, 74, 22)
BLACK = (32, 24, 18)
WHITE = (255, 255, 255)
WHISKER = (246, 238, 226)
SHADOW = (120, 70, 40)
YARN = (214, 69, 65)
YARN_DARK = (172, 44, 44)
WING = (150, 178, 232)
WING_DARK = (110, 138, 205)


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    def set(self, x, y, c, a=1.0):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            if a >= 1.0:
                self.px[i], self.px[i + 1], self.px[i + 2] = c
            else:
                b = 1.0 - a
                self.px[i] = int(c[0] * a + self.px[i] * b + 0.5)
                self.px[i + 1] = int(c[1] * a + self.px[i + 1] * b + 0.5)
                self.px[i + 2] = int(c[2] * a + self.px[i + 2] * b + 0.5)

    def rect(self, x, y, w, h, c, a=1.0):
        for yy in range(max(0, y), min(self.h, y + h)):
            for xx in range(max(0, x), min(self.w, x + w)):
                self.set(xx, yy, c, a)

    def hline(self, x, y, w, c, t=1):
        self.rect(x, y, w, t, c)

    def line(self, x0, y0, x1, y1, c, t=1, a=1.0):
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err, x, y = dx - dy, x0, y0
        while True:
            for aa in range(t):
                for bb in range(t):
                    self.set(x + aa, y + bb, c, a)
            if x == x1 and y == y1:
                return
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x += sx
            if e2 < dx:
                err += dx
                y += sy

    def circle(self, cx, cy, r, c, fill=True, a=1.0):
        for yy in range(cy - r, cy + r + 1):
            for xx in range(cx - r, cx + r + 1):
                d2 = (xx - cx) ** 2 + (yy - cy) ** 2
                if fill:
                    if d2 <= r * r:
                        self.set(xx, yy, c, a)
                elif abs(d2 - r * r) <= r:
                    self.set(xx, yy, c, a)

    def ellipse(self, cx, cy, rx, ry, c, fill=True, a=1.0):
        for yy in range(cy - ry, cy + ry + 1):
            for xx in range(cx - rx, cx + rx + 1):
                v = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
                if fill and v <= 1.0:
                    self.set(xx, yy, c, a)

    def poly(self, pts, c, a=1.0):
        ys = sorted({p[1] for p in pts})
        for y in range(min(ys), max(ys) + 1):
            xs = []
            for i in range(len(pts)):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % len(pts)]
                if y0 == y1:
                    continue
                if (y0 <= y < y1) or (y1 <= y < y0):
                    xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                for x in range(int(xs[j]), int(xs[j + 1]) + 1):
                    self.set(x, y, c, a)

    def glow(self, cx, cy, r, c, max_a):
        """Soft radial glow, alpha falling off with distance squared."""
        for yy in range(max(0, cy - r), min(self.h, cy + r + 1)):
            dy = (yy - cy) / r
            span = int(r * math.sqrt(max(0.0, 1.0 - dy * dy)))
            for xx in range(max(0, cx - span), min(self.w, cx + span + 1)):
                dx = (xx - cx) / r
                d2 = dx * dx + dy * dy
                if d2 < 1.0:
                    self.set(xx, yy, c, max_a * (1.0 - d2) * (1.0 - d2))

    def arc_stamps(self, cx, cy, rx, ry, a0, a1, r, c, steps=40, a=1.0):
        """A thick curved band made of stamped circles along an ellipse arc."""
        for i in range(steps + 1):
            t = a0 + (a1 - a0) * i / steps
            x = int(cx + rx * math.cos(t))
            y = int(cy + ry * math.sin(t))
            self.circle(x, y, r, c, fill=True, a=a)


# ------------------------------------------------------------- deterministic
class LCG:
    def __init__(self, seed=20261203):
        self.s = seed

    def next(self):
        self.s = (1103515245 * self.s + 12345) & 0x7FFFFFFF
        return self.s

    def range(self, lo, hi):
        return lo + self.next() % (hi - lo + 1)


# ------------------------------------------------------------------ kitten
def draw_background(cv):
    # warm vertical gradient
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(CREAM_TOP[i] + (PEACH_BOT[i] - CREAM_TOP[i]) * t)
                  for i in range(3))
        cv.hline(0, y, W, c)
    # floor band
    cv.rect(0, 618, W, H - 618, FLOOR)
    cv.hline(0, 618, W, FLOOR_LINE, 3)
    # morning sun glow, top left
    cv.glow(150, 110, 300, GLOW, 0.55)
    cv.glow(150, 110, 150, (255, 236, 190), 0.5)
    # soft bokeh
    for (x, y, r, a) in ((640, 120, 34, 0.20), (690, 230, 22, 0.16),
                         (90, 300, 26, 0.14), (620, 420, 18, 0.12),
                         (110, 500, 20, 0.12), (700, 90, 16, 0.18)):
        cv.circle(x, y, r, WHITE, fill=True, a=a)
    # halo behind the kitten
    cv.glow(384, 400, 330, WHITE, 0.35)


def draw_tail(cv):
    # tail lying on the floor to the right, tip curling up, behind the body.
    # Dense stamps along a smooth path so the band has no beaded seams.
    pts = [(515, 640), (560, 668), (610, 672), (645, 650), (648, 618)]
    samples = []
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        for k in range(16):
            t = k / 16.0
            samples.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    samples.append(pts[-1])
    n = len(samples)
    for (x, y), j in zip(samples, range(n)):
        r = 27 - 12 * j / (n - 1)
        cv.circle(int(x), int(y), int(r) + 4, ORANGE_DARK, fill=True)
    for (x, y), j in zip(samples, range(n)):
        r = 27 - 12 * j / (n - 1)
        cv.circle(int(x), int(y), int(r), ORANGE, fill=True)
    # stripes across the tail
    for j in (n // 3, 2 * n // 3):
        x, y = samples[j]
        cv.circle(int(x), int(y), 25, ORANGE_DARK, fill=True, a=0.45)
    # tail tip, lighter
    cv.circle(648, 618, 14, CREAM_FUR, fill=True)


def draw_body(cv):
    # soft shadow under the kitten
    cv.ellipse(384, 668, 215, 26, SHADOW, a=0.20)
    # sitting loaf body, with a darker outline first
    cv.ellipse(384, 560, 170, 136, ORANGE_DARK)
    cv.ellipse(384, 560, 164, 130, ORANGE)
    # cream chest
    cv.ellipse(384, 580, 96, 92, CREAM_FUR)
    cv.ellipse(384, 580, 96, 92, ORANGE_LIGHT, a=0.25)
    # body stripes, curved bands on both flanks
    cv.arc_stamps(384, 560, 150, 118, 2.35, 3.05, 9, ORANGE_DARK, steps=14, a=0.8)
    cv.arc_stamps(384, 560, 150, 118, 0.10, 0.80, 9, ORANGE_DARK, steps=14, a=0.8)
    cv.arc_stamps(384, 560, 132, 100, 2.45, 2.95, 8, ORANGE_DARK, steps=10, a=0.6)
    cv.arc_stamps(384, 560, 132, 100, 0.20, 0.70, 8, ORANGE_DARK, steps=10, a=0.6)
    # front paws, tucked side by side
    cv.ellipse(330, 656, 46, 30, ORANGE_DARK)
    cv.ellipse(438, 656, 46, 30, ORANGE_DARK)
    cv.ellipse(330, 654, 42, 26, ORANGE)
    cv.ellipse(438, 654, 42, 26, ORANGE)
    cv.ellipse(330, 660, 40, 18, CREAM_FUR)
    cv.ellipse(438, 660, 40, 18, CREAM_FUR)
    # toe lines
    for px in (330, 438):
        cv.line(px - 12, 648, px - 12, 668, ORANGE_DARK, 2, a=0.7)
        cv.line(px + 12, 648, px + 12, 668, ORANGE_DARK, 2, a=0.7)


def draw_ears(cv):
    # left ear: outline, fur, pink inner
    cv.poly([(238, 232), (292, 104), (372, 210)], ORANGE_DARK)
    cv.poly([(246, 226), (294, 118), (362, 204)], ORANGE)
    cv.poly([(268, 200), (298, 140), (338, 192)], PINK)
    cv.poly([(268, 200), (298, 140), (338, 192)], PINK_SOFT, a=0.4)
    # right ear
    cv.poly([(530, 232), (476, 104), (396, 210)], ORANGE_DARK)
    cv.poly([(522, 226), (474, 118), (406, 204)], ORANGE)
    cv.poly([(500, 200), (470, 140), (430, 192)], PINK)
    cv.poly([(500, 200), (470, 140), (430, 192)], PINK_SOFT, a=0.4)


def draw_head(cv):
    # head, with a darker outline first
    cv.circle(384, 330, 170, ORANGE_DARK, fill=True)
    cv.circle(384, 330, 164, ORANGE, fill=True)
    # forehead stripes
    for x0, x1, y0, y1 in ((344, 336, 176, 214), (384, 384, 168, 208),
                           (424, 432, 176, 214)):
        cv.line(x0, y0, x1, y1, ORANGE_DARK, 9, a=0.85)
    # cheek stripes
    cv.line(232, 330, 262, 344, ORANGE_DARK, 7, a=0.6)
    cv.line(536, 330, 506, 344, ORANGE_DARK, 7, a=0.6)
    cv.line(238, 372, 266, 382, ORANGE_DARK, 7, a=0.5)
    cv.line(530, 372, 502, 382, ORANGE_DARK, 7, a=0.5)
    # cream muzzle
    cv.ellipse(384, 408, 82, 54, CREAM_FUR)
    # blush
    cv.ellipse(292, 420, 26, 15, PINK_SOFT, a=0.55)
    cv.ellipse(476, 420, 26, 15, PINK_SOFT, a=0.55)


def draw_eyes(cv):
    for cx in (318, 450):
        # big round eyes: rim, amber iris, pupil, highlights
        cv.circle(cx, 330, 54, EYE_RIM, fill=True)
        cv.circle(cx, 330, 50, EYE_AMBER, fill=True)
        cv.circle(cx, 330, 50, (232, 164, 70), fill=True, a=0.35)
        cv.circle(cx, 330, 34, (196, 120, 34), fill=True, a=0.45)
        cv.circle(cx, 330, 22, BLACK, fill=True)
        cv.circle(cx - 16, 314, 11, WHITE, fill=True)
        cv.circle(cx + 12, 344, 5, WHITE, fill=True, a=0.9)
        # upper lash line
        cv.arc_stamps(cx, 330, 54, 54, math.pi * 1.15, math.pi * 1.85,
                      4, ORANGE_DEEP, steps=12, a=0.8)


def draw_face(cv):
    # nose: small pink rounded triangle
    cv.poly([(364, 380), (404, 380), (384, 402)], PINK_DARK)
    cv.poly([(368, 382), (400, 382), (384, 398)], PINK)
    cv.circle(384, 400, 6, PINK, fill=True)
    # philtrum + mouth
    cv.line(384, 402, 384, 416, PINK_DARK, 2, a=0.8)
    cv.arc_stamps(372, 414, 14, 10, 0.15, 1.35, 2, PINK_DARK, steps=8, a=0.8)
    cv.arc_stamps(396, 414, 14, 10, math.pi - 1.35, math.pi - 0.15,
                  2, PINK_DARK, steps=8, a=0.8)
    # whiskers, light and curved
    for (x0, y0, x1, y1) in ((322, 396, 214, 372), (320, 410, 208, 408),
                             (322, 424, 218, 446)):
        cv.line(x0, y0, x1, y1, WHISKER, 2, a=0.9)
        cv.line(x0, y0, (x0 + x1) // 2, (y0 + y1) // 2, WHISKER, 2, a=0.5)
    for (x0, y0, x1, y1) in ((446, 396, 554, 372), (448, 410, 560, 408),
                             (446, 424, 550, 446)):
        cv.line(x0, y0, x1, y1, WHISKER, 2, a=0.9)


def draw_fur(cv):
    # short deterministic strokes, lighter and darker, over head and body
    rng = LCG(20261203)
    for _ in range(700):
        # pick a point inside the head circle or the body ellipse
        if rng.next() % 2 == 0:
            cx, cy = 384, 330
            while True:
                x = rng.range(230, 538)
                y = rng.range(176, 484)
                if (x - cx) ** 2 + (y - cy) ** 2 <= 158 ** 2:
                    break
        else:
            cx, cy = 384, 560
            while True:
                x = rng.range(230, 538)
                y = rng.range(440, 680)
                if ((x - cx) / 158) ** 2 + ((y - cy) / 124) ** 2 <= 1.0:
                    break
        ln = rng.range(5, 13)
        ang = rng.range(-30, 30) * math.pi / 180.0 + math.pi / 2
        x1 = int(x + ln * math.cos(ang))
        y1 = int(y + ln * math.sin(ang))
        c = ORANGE_LIGHT if rng.next() % 2 == 0 else ORANGE_DARK
        cv.line(x, y, x1, y1, c, 1, a=0.22)


def draw_yarn(cv):
    # red yarn ball on the floor to the left, loose thread to the kitten's paw
    cv.line(190, 678, 306, 664, YARN_DARK, 3, a=0.9)
    cv.circle(150, 688, 44, YARN_DARK, fill=True)
    cv.circle(150, 688, 40, YARN, fill=True)
    # wrap curves on the ball
    cv.arc_stamps(150, 688, 32, 32, 0.3, 2.4, 3, YARN_DARK, steps=16, a=0.8)
    cv.arc_stamps(150, 688, 24, 24, 2.6, 4.6, 3, YARN_DARK, steps=16, a=0.8)
    cv.arc_stamps(150, 688, 38, 17, 0.9, 2.2, 3, YARN_DARK, steps=12, a=0.7)
    cv.circle(138, 674, 7, (232, 110, 105), fill=True, a=0.8)


def draw_butterfly(cv):
    # a tiny butterfly fluttering above the left ear
    cx, cy = 238, 96
    cv.ellipse(cx - 16, cy - 8, 15, 10, WING_DARK)
    cv.ellipse(cx + 16, cy - 8, 15, 10, WING_DARK)
    cv.ellipse(cx - 15, cy - 8, 12, 8, WING)
    cv.ellipse(cx + 15, cy - 8, 12, 8, WING)
    cv.ellipse(cx - 12, cy + 10, 9, 6, WING_DARK)
    cv.ellipse(cx + 12, cy + 10, 9, 6, WING_DARK)
    cv.ellipse(cx - 12, cy + 10, 7, 4, (190, 205, 245))
    cv.ellipse(cx + 12, cy + 10, 7, 4, (190, 205, 245))
    cv.line(cx, cy - 6, cx, cy + 14, BLACK, 2)
    cv.line(cx - 2, cy - 8, cx - 10, cy - 20, BLACK, 1)
    cv.line(cx + 2, cy - 8, cx + 10, cy - 20, BLACK, 1)
    cv.circle(cx - 10, cy - 20, 2, BLACK, fill=True)
    cv.circle(cx + 10, cy - 20, 2, BLACK, fill=True)


def build():
    cv = Canvas(W, H)
    draw_background(cv)
    draw_tail(cv)
    draw_body(cv)
    draw_ears(cv)
    draw_head(cv)
    draw_fur(cv)
    draw_eyes(cv)
    draw_face(cv)
    draw_yarn(cv)
    draw_butterfly(cv)
    return cv


# -------------------------------------------------------------------- png
def png_bytes(cv):
    raw = bytearray()
    for y in range(cv.h):
        raw.append(0)  # filter: none
        raw += cv.px[y * cv.w * 3:(y + 1) * cv.w * 3]

    def chunk(kind, data):
        out = struct.pack(">I", len(data)) + kind + data
        out += struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        return out

    ihdr = struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "out")
    os.makedirs(out_dir, exist_ok=True)
    data = png_bytes(build())
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as f:
        f.write(data)
    print(f"wrote {path} ({len(data)} bytes, {W}x{H})")


if __name__ == "__main__":
    main()
