#!/usr/bin/env python3
"""Eight Arms, One Ramen Pot - deterministic stdlib raster illustration.

Renders at 2x (2048x2048), boxes down to 1024x1024 and writes one PNG to
$OUTPUT_DIR/entry.png (default /output/entry.png).  No third-party modules.
"""
import math
import os
import struct
import zlib

W = 1024
SS = 2
IW = W * SS
IH = IW
BUF = bytearray(IW * IH * 3)

ARM = (238, 90, 66)
ARM_LIT = (255, 136, 104)
ARM_DARK = (158, 46, 38)
INK = (62, 27, 23)
CREAM = (255, 246, 230)
TEAL = (44, 116, 124)
TEAL_LT = (74, 164, 170)
GOLD = (248, 190, 86)
WOOD = (104, 56, 32)
WOOD_DK = (68, 34, 22)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def lit(c, t=0.28):
    return mix(c, (255, 246, 226), t)


def dim(c, t=0.28):
    return mix(c, (36, 20, 18), t)


def span(y, x0, x1, col):
    if y < 0 or y >= IH:
        return
    if x0 < 0:
        x0 = 0
    if x1 > IW:
        x1 = IW
    n = x1 - x0
    if n <= 0:
        return
    if not isinstance(col, bytes):
        col = bytes(col)
    o = (y * IW + x0) * 3
    BUF[o:o + n * 3] = col * n


def rect(x0, y0, x1, y1, col):
    col = bytes(col)
    a = max(0, int(math.floor(y0 * SS)))
    b = min(IH, int(math.ceil(y1 * SS)) + 1)
    for y in range(a, b):
        span(y, int(round(x0 * SS)), int(round(x1 * SS)), col)


def rrect(x0, y0, x1, y1, r, col):
    col = bytes(col)
    r = min(r, (x1 - x0) / 2.0, (y1 - y0) / 2.0)
    a = max(0, int(math.floor(y0 * SS)))
    b = min(IH - 1, int(math.ceil(y1 * SS)))
    for iy in range(a, b + 1):
        yf = (iy + 0.5) / SS
        if yf < y0 or yf > y1:
            continue
        inset = 0.0
        if yf < y0 + r:
            d = y0 + r - yf
            inset = r - math.sqrt(max(0.0, r * r - d * d))
        elif yf > y1 - r:
            d = yf - (y1 - r)
            inset = r - math.sqrt(max(0.0, r * r - d * d))
        span(iy, int(round((x0 + inset) * SS)), int(round((x1 - inset) * SS)), col)


def ellipse(cx, cy, rx, ry, col):
    col = bytes(col)
    a = max(0, int(math.floor((cy - ry) * SS)))
    b = min(IH - 1, int(math.ceil((cy + ry) * SS)))
    for iy in range(a, b + 1):
        dy = (iy + 0.5) / SS - cy
        q = 1.0 - (dy / ry) ** 2
        if q <= 0.0:
            continue
        hw = rx * math.sqrt(q)
        span(iy, int(round((cx - hw) * SS)), int(round((cx + hw) * SS)), col)


def circle(cx, cy, r, col):
    ellipse(cx, cy, r, r, col)


def poly(pts, col):
    col = bytes(col)
    ys = [p[1] for p in pts]
    a = max(0, int(math.floor(min(ys) * SS)))
    b = min(IH - 1, int(math.ceil(max(ys) * SS)))
    n = len(pts)
    for iy in range(a, b + 1):
        yf = (iy + 0.5) / SS
        xs = []
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 <= yf < y2) or (y2 <= yf < y1):
                xs.append(x1 + (yf - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            span(iy, int(round(xs[k] * SS)), int(round(xs[k + 1] * SS)), col)


def glow(cx, cy, r, col, amax):
    cr, cg, cb = col
    a0 = max(0, int((cy - r) * SS))
    a1 = min(IH - 1, int((cy + r) * SS))
    rr = float(r * r)
    for iy in range(a0, a1 + 1):
        dy = (iy + 0.5) / SS - cy
        hw2 = rr - dy * dy
        if hw2 <= 0.0:
            continue
        hw = math.sqrt(hw2)
        ix0 = max(0, int((cx - hw) * SS))
        ix1 = min(IW - 1, int((cx + hw) * SS))
        o = (iy * IW + ix0) * 3
        for ix in range(ix0, ix1 + 1):
            dx = (ix + 0.5) / SS - cx
            d = (dx * dx + dy * dy) / rr
            if d < 1.0:
                a = amax * (1.0 - d) ** 2
                k = 1.0 - a
                BUF[o] = int(BUF[o] * k + cr * a)
                BUF[o + 1] = int(BUF[o + 1] * k + cg * a)
                BUF[o + 2] = int(BUF[o + 2] * k + cb * a)
            o += 3


def grad_v(stops):
    for y in range(W):
        t = y / (W - 1.0)
        for i in range(len(stops) - 1):
            p0, c0 = stops[i]
            p1, c1 = stops[i + 1]
            if p0 <= t <= p1:
                c = mix(c0, c1, (t - p0) / (p1 - p0))
                break
        row = bytes(c) * IW
        o = y * SS * IW * 3
        BUF[o:o + IW * 3] = row
        BUF[o + IW * 3:o + 2 * IW * 3] = row


def curve(pts, n=48):
    """Catmull-Rom spline through pts, returned as a dense polyline."""
    P = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    segs = len(pts) - 1
    per = max(4, n // segs)
    for i in range(segs):
        p0, p1, p2, p3 = P[i], P[i + 1], P[i + 2], P[i + 3]
        for j in range(per):
            t = j / per
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    out.append(pts[-1])
    return out


def line(pts, width, col, n=44, taper=1.0):
    col = bytes(col)
    cs = curve(pts, n)
    r0 = width / 2.0
    m = len(cs)
    total = 1.0
    for i in range(1, m):
        total += math.hypot(cs[i][0] - cs[i - 1][0], cs[i][1] - cs[i - 1][1])
    circle(cs[0][0], cs[0][1], r0, col)
    done = 0.0
    for i in range(1, m):
        a = cs[i - 1]
        b = cs[i]
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        if d <= 0.0:
            continue
        steps = max(1, int(math.ceil(d / max(1.3, r0 * 0.55))))
        for j in range(1, steps + 1):
            t = j / steps
            x = a[0] + (b[0] - a[0]) * t
            y = a[1] + (b[1] - a[1]) * t
            g = (done + d * t) / total
            circle(x, y, r0 * (1.0 - (1.0 - taper) * g), col)
        done += d


def arm(pts, r0=26, r1=17):
    cs = curve(pts, 52)
    m = len(cs) - 1
    for i, (x, y) in enumerate(cs):
        r = r0 + (r1 - r0) * i / m
        circle(x, y, r + 4.5, ARM_DARK)
    for i, (x, y) in enumerate(cs):
        r = r0 + (r1 - r0) * i / m
        circle(x, y, r, ARM)
    for i, (x, y) in enumerate(cs):
        r = r0 + (r1 - r0) * i / m
        circle(x - r * 0.26, y - r * 0.34, r * 0.30, ARM_LIT)


def hand(x, y, r, knuckles=True):
    circle(x, y, r + 4.5, ARM_DARK)
    circle(x, y, r, ARM)
    ellipse(x - r * 0.28, y - r * 0.34, r * 0.42, r * 0.30, ARM_LIT)
    if knuckles:
        line([(x - r * 0.34, y + r * 0.34), (x - r * 0.02, y + r * 0.62)], 4, dim(ARM, 0.3), 8)
        line([(x + r * 0.06, y + r * 0.38), (x + r * 0.34, y + r * 0.58)], 4, dim(ARM, 0.3), 8)


# ---------------------------------------------------------------- background
def background():
    grad_v([(0.0, (70, 29, 23)), (0.15, (116, 46, 28)), (0.33, (180, 82, 42)),
            (0.52, (222, 130, 66)), (0.70, (241, 180, 100)), (0.86, (248, 217, 158)),
            (1.0, (234, 195, 132))])
    glow(512, 488, 400, (255, 226, 174), 0.64)
    # wall shelf
    rect(96, 206, 928, 228, (72, 38, 24))
    rect(96, 206, 928, 213, (166, 98, 54))
    rect(96, 223, 928, 229, (48, 26, 18))
    for bx in (140, 880):
        poly([(bx - 12, 229), (bx + 12, 229), (bx, 246)], (72, 38, 24))
    jars()


def jar(x, by, w, h, body, lid):
    dk = dim(body, 0.45)
    rrect(x - w / 2 - 3, by - h - 3, x + w / 2 + 3, by + 1, 11, dk)
    rrect(x - w / 2, by - h, x + w / 2, by, 9, body)
    rrect(x - w / 2 - 2, by - h - 11, x + w / 2 + 2, by - h + 6, 6, lid)
    rrect(x - w / 2 + 5, by - h + 9, x - w / 2 + 12, by - 8, 3, lit(body, 0.5))
    rrect(x - w / 2 + 4, by - h * 0.60, x + w / 2 - 4, by - h * 0.42, 4, (246, 232, 204))


def bottle(x, by, w, h, body, cap):
    dk = dim(body, 0.45)
    rrect(x - w / 2 - 3, by - h * 0.66 - 3, x + w / 2 + 3, by + 1, 11, dk)
    rrect(x - w / 2, by - h * 0.66, x + w / 2, by, 9, body)
    rrect(x - w * 0.24, by - h * 0.88, x + w * 0.24, by - h * 0.60, 4, body)
    rrect(x - w * 0.30, by - h * 0.99, x + w * 0.30, by - h * 0.86, 4, cap)
    rrect(x - w / 2 + 4, by - h * 0.60, x - w / 2 + 10, by - 8, 3, lit(body, 0.45))
    rrect(x - w / 2 + 3, by - h * 0.44, x + w / 2 - 3, by - h * 0.25, 4, (246, 232, 204))


def jars():
    cream = (244, 228, 198)
    jar(205, 208, 46, 66, (47, 127, 134), cream)
    bottle(272, 208, 30, 82, (232, 164, 62), (92, 50, 30))
    jar(338, 208, 42, 58, cream, (198, 68, 50))
    jar(404, 208, 36, 50, (64, 160, 163), cream)
    bottle(610, 208, 30, 78, (198, 72, 52), (92, 50, 30))
    jar(676, 208, 44, 62, (238, 196, 108), (92, 50, 30))
    jar(744, 208, 38, 72, (47, 127, 134), cream)
    bottle(810, 208, 28, 64, cream, (47, 127, 134))


def noren():
    x = 44.0
    # five evenly spaced strips spanning 44..980, each with the ramen-wave crest
    for i, yb in enumerate((98, 110, 94, 110, 98)):
        x1 = x + 171.2
        rrect(x - 2, -30, x1 + 2, yb + 3, 22, (24, 58, 66))
        rrect(x, -30, x1, yb, 20, (31, 80, 92))
        rrect(x + 6, yb - 30, x1 - 6, yb - 16, 4, (47, 111, 120))
        # cream ramen-wave motif
        line([(x + 20, yb - 48), (x + 50, yb - 60), (x + 84, yb - 47),
              (x + 118, yb - 60), (x1 - 20, yb - 48)], 7, (244, 226, 190), 30)
        circle((x + x1) / 2, 32, 15, (244, 226, 190))
        circle((x + x1) / 2, 32, 8, (31, 80, 92))
        x += 191.2


def lanterns():
    for lx in (96, 928):
        glow(lx, 170, 178, (255, 188, 94), 0.58)
        line([(lx, 76), (lx, 110)], 7, (56, 28, 20), 8)
        rrect(lx - 27, 102, lx + 27, 122, 5, (74, 32, 24))
        ellipse(lx, 170, 59, 65, (116, 34, 26))
        ellipse(lx, 170, 54, 61, (232, 84, 52))
        ellipse(lx - 9, 162, 34, 42, (255, 134, 74))
        for dx in (-32, -11, 11, 32):
            line([(lx + dx * 0.5, 118), (lx + dx * 0.92, 142), (lx + dx, 170),
                  (lx + dx * 0.9, 198), (lx + dx * 0.48, 222)], 4, (190, 58, 40), 18)
        rrect(lx - 31, 222, lx + 31, 238, 5, (74, 32, 24))
        line([(lx, 238), (lx - 5, 250), (lx + 5, 262), (lx, 274)], 6, (240, 172, 74), 16)
        circle(lx, 276, 8, (240, 172, 74))


def counter():
    rect(0, 838, 1024, 886, (233, 183, 116))
    rect(0, 838, 1024, 848, (250, 220, 168))
    rect(0, 878, 1024, 892, (148, 84, 46))
    rect(0, 892, 1024, 1024, (166, 94, 52))
    for x in (128, 256, 384, 512, 640, 768, 896):
        rect(x - 2, 892, x + 2, 1024, (140, 76, 42))
    rect(0, 948, 1024, 955, (152, 84, 46))


# ---------------------------------------------------------------- pot & bowls
def pot():
    ellipse(176, 860, 136, 15, (184, 124, 68))
    # side handles
    for s in (-1, 1):
        hx = 176 + s * 132
        line([(hx, 724), (hx + s * 22, 734), (hx + s * 24, 750), (hx + s * 16, 766), (hx - s * 4, 768)], 12, (24, 50, 60), 20)
        line([(hx, 724), (hx + s * 22, 734), (hx + s * 24, 750), (hx + s * 16, 766), (hx - s * 4, 768)], 7, (48, 108, 118), 20)
    # body (two passes: dark outline then teal-indigo)
    for iy in range(int(704 * SS), int(860 * SS) + 1):
        yf = (iy + 0.5) / SS
        t = (yf - 704.0) / 156.0
        hw = 128.0 - 30.0 * t * t
        span(iy, int(round((176 - hw - 4) * SS)), int(round((176 + hw + 4) * SS)), (20, 28, 36))
        span(iy, int(round((176 - hw) * SS)), int(round((176 + hw) * SS)), (42, 62, 78))
    ellipse(176, 850, 102, 14, (42, 62, 78))
    line([(90, 738), (83, 786), (92, 830)], 13, (66, 102, 116), 20)
    line([(88, 744), (82, 786)], 4, (110, 154, 166), 12)
    line([(252, 738), (255, 790), (246, 832)], 9, (30, 44, 56), 20)
    # rim and broth
    ellipse(176, 704, 142, 33, (18, 28, 38))
    ellipse(176, 702, 136, 28, (28, 82, 94))
    ellipse(176, 700, 124, 22, (14, 34, 44))
    ellipse(176, 699, 110, 17, (242, 176, 74))
    ellipse(150, 694, 42, 5, (252, 206, 118))
    # noodles in pot
    line([(108, 701), (140, 692), (174, 702), (210, 693), (242, 701)], 6, (248, 218, 148), 30)
    line([(128, 706), (160, 697), (196, 706), (226, 698)], 5, (236, 198, 128), 24)
    for gx, gy in ((142, 704), (190, 698), (222, 705), (116, 697)):
        circle(gx, gy, 3.2, (104, 176, 88))
    # rising steam (three curling columns, a soft wider wisp under each)
    for pts, wd in (([(96, 692), (80, 650), (104, 612), (86, 572), (102, 534), (90, 498), (100, 470)], 22),
                    ([(160, 690), (176, 648), (152, 610), (170, 570), (152, 534), (168, 500), (158, 466)], 24),
                    ([(228, 694), (212, 656), (236, 622), (218, 586), (232, 552), (222, 524)], 20)):
        line(pts, wd, (255, 244, 226), 44, 0.35)
    for pts, wd in (([(96, 692), (80, 650), (104, 612), (86, 572), (102, 534), (90, 498), (100, 470)], 12),
                    ([(160, 690), (176, 648), (152, 610), (170, 570), (152, 534), (168, 500), (158, 466)], 14),
                    ([(228, 694), (212, 656), (236, 622), (218, 586), (232, 552), (222, 524)], 10)):
        line(pts, wd, (255, 246, 230), 44, 0.45)
    circle(100, 462, 7, (255, 244, 226))
    circle(158, 458, 6, (255, 244, 226))
    circle(222, 518, 5, (255, 242, 222))


def bowl(cx, top, w, h, shadow=True, noodles=True):
    if shadow:
        ellipse(cx, top + h + 4, w * 0.62, 9, (188, 128, 72))
    hw0 = w / 2.0
    # body, outline + teal fill
    for iy in range(int(top * SS), int((top + h) * SS) + 1):
        yf = (iy + 0.5) / SS
        u = (yf - top) / h
        if u < 0.0 or u > 1.0:
            continue
        hw = hw0 * math.sqrt(max(0.0, 1.0 - u * u * 0.82))
        span(iy, int(round((cx - hw - 3.5) * SS)), int(round((cx + hw + 3.5) * SS)), (16, 34, 42))
        span(iy, int(round((cx - hw) * SS)), int(round((cx + hw) * SS)), (36, 110, 118))
    ellipse(cx, top + h - 1, hw0 * 0.44, 9, (24, 50, 58))
    # body highlight and cream wave band
    line([(cx - hw0 * 0.55, top + 16), (cx - hw0 * 0.64, top + h * 0.5), (cx - hw0 * 0.46, top + h * 0.82)], 6, (68, 158, 164), 16)
    line([(cx + hw0 * 0.38, top + 24), (cx + hw0 * 0.56, top + 32), (cx + hw0 * 0.66, top + 22)], 4, (238, 222, 192), 14)
    # rim, inner wall, broth
    ellipse(cx, top, hw0 + 7, 11, (16, 34, 42))
    ellipse(cx, top - 1, hw0 + 2, 8, (240, 226, 198))
    ellipse(cx, top + 1, hw0 - 9, 7.5, (242, 176, 74))
    # toppings
    if noodles:
        line([(cx - 34, top - 1), (cx - 20, top - 7), (cx - 4, top - 2), (cx + 12, top - 7), (cx + 28, top - 1)], 6, (248, 216, 144), 22)
        line([(cx - 28, top + 2), (cx - 12, top - 3), (cx + 4, top + 2), (cx + 20, top - 3)], 4.5, (236, 196, 124), 18)
    # egg half
    ellipse(cx - 24, top - 7, 15, 11, (52, 34, 26))
    ellipse(cx - 24, top - 7, 13, 9, (250, 238, 214))
    circle(cx - 24, top - 7, 7, (246, 178, 52))
    ellipse(cx - 27, top - 10, 3, 2, (255, 224, 150))
    # narutomaki
    circle(cx + 18, top - 9, 13, (60, 34, 30))
    circle(cx + 18, top - 9, 11, (250, 238, 224))
    circle(cx + 18, top - 9, 7.5, (238, 112, 130))
    circle(cx + 18, top - 9, 4.5, (250, 238, 224))
    circle(cx + 18, top - 9, 2.2, (238, 112, 130))
    # scallions
    for gx, gy in ((cx - 2, top - 9), (cx + 2, top - 4), (cx - 36, top - 1), (cx + 32, top - 5), (cx - 8, top - 3)):
        circle(gx, gy, 3, (104, 178, 88))
        circle(gx - 1, gy - 1, 1.4, (164, 218, 116))
    # steam curls
    line([(cx - 14, top - 22), (cx - 22, top - 42), (cx - 10, top - 60), (cx - 18, top - 78)], 7, (255, 242, 222), 24, 0.45)
    line([(cx + 12, top - 26), (cx + 20, top - 46), (cx + 8, top - 64), (cx + 16, top - 82)], 6, (255, 240, 218), 24, 0.45)


# ---------------------------------------------------------------- props & arms
def timer_prop(cx, cy, r):
    # hand curls onto the timer's lower-left rim so the timer is clearly held
    lx, ly, lr = 872, 432, 23
    arm([(652, 586), (712, 580), (776, 556), (828, 512), (858, 466), (lx, ly)], 25, 17)
    rrect(cx - 12, cy - r - 18, cx + 12, cy - r + 3, 5, (18, 42, 50))
    rrect(cx - 8, cy - r - 15, cx + 8, cy - r - 2, 3, (64, 150, 156))
    circle(cx, cy, r + 5, (16, 34, 42))
    circle(cx, cy, r, (58, 150, 156))
    circle(cx, cy, r - 7, (250, 237, 208))
    for i in range(12):
        a = math.radians(i * 30)
        rr = r * (0.76 if i % 3 else 0.70)
        circle(cx + math.sin(a) * rr, cy - math.cos(a) * rr, 2.3 if i % 3 else 3.2, (40, 60, 68))
    line([(cx, cy), (cx - 3, cy - 24)], 6, (214, 62, 48), 10)
    line([(cx, cy), (cx + 15, cy + 10)], 5, (40, 60, 68), 10)
    circle(cx, cy, 5, (40, 60, 68))
    circle(cx - 12, cy - 20, 4, (255, 255, 250))
    hand(lx, ly, lr)


def noodle_lift():
    hx, hy = 822, 420
    arm([(632, 530), (708, 502), (778, 464), (hx, hy)], 26, 17)
    # chopsticks
    line([(hx + 4, hy + 8), (744, 300)], 8, (52, 30, 20), 16)
    line([(hx + 2, hy + 8), (744, 300)], 5, (128, 78, 44), 16)
    line([(hx - 12, hy - 10), (764, 294)], 8, (52, 30, 20), 16)
    line([(hx - 12, hy - 10), (764, 294)], 5, (146, 92, 52), 16)
    strands = [
        [(742, 304), (724, 346), (744, 388), (726, 430), (740, 470), (730, 502)],
        [(752, 304), (772, 346), (752, 388), (774, 430), (756, 472), (766, 506)],
        [(744, 312), (760, 352), (740, 392), (760, 436), (744, 476)],
        [(770, 302), (788, 340), (772, 382), (790, 422), (778, 454)],
    ]
    for s in strands:
        line(s, 8, (194, 142, 62), 30, 0.9)
    for s in strands:
        line(s, 5, (252, 224, 152), 30, 0.9)
    # little curled noodle ends
    circle(730, 504, 6, (246, 214, 140))
    circle(766, 508, 6, (246, 214, 140))
    circle(778, 456, 5, (246, 214, 140))
    hand(hx, hy, 22)


def ladle_pour():
    hx, hy = 802, 686
    arm([(668, 630), (730, 650), (784, 668), (hx, hy)], 26, 18)
    # ladle handle + cup
    line([(760, 706), (800, 680), (846, 652)], 12, (22, 40, 48), 18)
    line([(762, 704), (802, 678), (844, 652)], 8, (96, 120, 132), 18)
    line([(770, 698), (804, 674)], 2.5, (164, 186, 194), 10)
    ellipse(850, 646, 36, 28, (22, 40, 48))
    ellipse(850, 644, 31, 24, (86, 110, 122))
    ellipse(848, 650, 23, 14, (246, 184, 86))
    ellipse(840, 652, 10, 5, (254, 212, 126))
    # pouring broth stream
    stream = [(842, 666), (856, 704), (870, 744), (880, 784), (886, 806)]
    line(stream, 16, (196, 126, 42), 26)
    line(stream, 11, (250, 188, 84), 26)
    line([(846, 680), (862, 724), (874, 768)], 3, (255, 228, 152), 18)
    circle(864, 796, 6, (250, 188, 84))
    circle(902, 794, 4, (250, 188, 84))
    circle(898, 782, 3, (254, 212, 126))
    hand(hx, hy, 22)


def stir_pot():
    hx, hy = 216, 722
    arm([(420, 654), (360, 686), (292, 708), (hx, hy)], 27, 18)
    spoon = [(148, 646), (196, 700), (246, 764)]
    line(spoon, 17, (54, 30, 18), 26)
    line(spoon, 12, (152, 94, 50), 26)
    line([(160, 660), (194, 698)], 3.5, (206, 148, 86), 14)
    circle(147, 644, 13, (54, 30, 18))
    circle(147, 644, 9.5, (152, 94, 50))
    hand(hx, hy, 23)


def onion_sprinkle():
    arm([(390, 576), (322, 552), (272, 512), (250, 470)], 26, 17)
    # little bowl of green onions, tipped
    ellipse(226, 448, 40, 24, (18, 36, 44))
    ellipse(222, 446, 35, 20, (52, 140, 146))
    ellipse(220, 437, 33, 14, (248, 234, 206))
    ellipse(220, 435, 27, 9, (96, 170, 82))
    for gx, gy, gr in ((206, 428, 8), (224, 424, 9), (242, 431, 7), (216, 432, 7), (234, 428, 6)):
        circle(gx, gy, gr + 2, (44, 104, 52))
        circle(gx, gy, gr, (102, 180, 86))
        circle(gx - 2, gy - 2, gr * 0.35, (166, 220, 118))
    hand(250, 470, 21)


def thumbs_up():
    hx, hy = 118, 606
    arm([(398, 634), (324, 652), (222, 634), (hx, hy)], 26, 19)
    # thumb
    thumb = [(114, 600), (102, 570), (98, 544)]
    line(thumb, 27, ARM_DARK, 18)
    line(thumb, 19, ARM, 18)
    line([(108, 590), (100, 566), (98, 552)], 5, ARM_LIT, 14)
    circle(97, 542, 13.5, ARM_DARK)
    circle(97, 542, 9.5, ARM)
    circle(93, 538, 4, ARM_LIT)
    # fist
    hand(hx, hy, 31, False)
    line([(hx - 16, hy + 10), (hx - 5, hy + 22)], 4.5, dim(ARM, 0.34), 8)
    line([(hx - 1, hy + 16), (hx + 12, hy + 24)], 4.5, dim(ARM, 0.34), 8)
    line([(hx + 14, hy + 10), (hx + 26, hy + 16)], 4.5, dim(ARM, 0.34), 8)


def towel_arm():
    arm([(398, 484), (350, 488), (326, 448), (336, 400)], 26, 18)


def serve_bowl():
    hx, hy = 706, 776
    arm([(610, 666), (626, 706), (660, 746), (hx, hy)], 27, 19)
    # motion arcs: the bowl is being set down
    line([(562, 786), (544, 808), (548, 834)], 6, (255, 234, 194), 16, 0.5)
    line([(578, 772), (560, 796), (560, 820)], 5, (255, 234, 194), 16, 0.5)
    hand(hx, hy, 25, False)
    line([(hx - 12, hy + 10), (hx - 4, hy + 24)], 4.5, dim(ARM, 0.34), 8)
    line([(hx + 4, hy + 10), (hx + 12, hy + 24)], 4.5, dim(ARM, 0.34), 8)


# ---------------------------------------------------------------- head
def head():
    # mantle
    ellipse(512, 458, 181, 213, (124, 38, 32))
    ellipse(512, 455, 176, 208, (236, 88, 64))
    # soft top-left shading and lower-right shade
    ellipse(466, 340, 82, 70, (250, 118, 88))
    ellipse(585, 585, 88, 70, (214, 72, 54))
    # lighter belly
    ellipse(512, 574, 121, 88, (255, 140, 108))
    ellipse(512, 462, 92, 58, (244, 102, 76))
    for sx, sy, sr in ((462, 610, 13), (552, 604, 15), (508, 636, 9), (588, 570, 9), (438, 574, 8)):
        circle(sx, sy, sr, (255, 178, 146))
        circle(sx - sr * 0.25, sy - sr * 0.3, sr * 0.35, (255, 208, 184))
    # headband tails (behind the band)
    for tail, wd in (([(664, 374), (696, 354), (720, 340)], 24), ([(664, 388), (692, 386), (712, 396)], 21)):
        line(tail, wd + 5, (186, 162, 142), 22)
        line(tail, wd, (255, 247, 232), 22)
    # eyes
    for ex in (438, 586):
        ellipse(ex, 472, 48, 42, (72, 26, 22))
        ellipse(ex, 472, 44, 38, (255, 247, 232))
        ellipse(ex - 13, 474, 21, 24, (74, 42, 30))
        ellipse(ex - 16, 472, 14, 18, (20, 14, 14))
        circle(ex - 24, 460, 7, (255, 252, 244))
        circle(ex - 5, 485, 3, (222, 190, 168))
    # determined brows, inner ends lower
    for pts in ([(380, 408), (428, 418), (474, 434)], [(644, 408), (596, 418), (550, 434)]):
        line(pts, 19, (98, 30, 25), 22)
        line(pts, 13, (122, 38, 30), 22)
    # cheeks and smirk
    ellipse(388, 526, 22, 13, (255, 148, 116))
    ellipse(636, 526, 22, 13, (255, 148, 116))
    line([(480, 552), (508, 564), (536, 554), (548, 544)], 11, (94, 28, 24), 26)
    line([(480, 552), (508, 564), (536, 554), (548, 544)], 6, (120, 34, 28), 26)
    # hachimaki band
    band = [(352, 398), (392, 378), (450, 364), (512, 358), (574, 364), (632, 378), (672, 398)]
    line(band, 41, (188, 164, 144), 44)
    line(band, 35, (255, 248, 236), 44)
    line([(392, 368), (450, 354), (512, 348), (574, 354), (632, 368)], 5, (255, 255, 252), 36)
    circle(512, 374, 23, (160, 40, 32))
    circle(512, 374, 20, (214, 58, 46))
    ellipse(504, 366, 8, 5, (242, 104, 88))
    # towel at the temple, with the wiping hand on top
    tw = [(340, 326), (326, 354), (340, 384), (328, 414), (336, 438)]
    line(tw, 47, (166, 132, 106), 26)
    line(tw, 40, (255, 246, 230), 26)
    line([(310, 400), (348, 392)], 7, TEAL, 10)
    line([(312, 420), (346, 414)], 7, TEAL, 10)
    hand(338, 374, 21, False)
    circle(304, 300, 10, TEAL_LT)
    poly([(296, 294), (312, 294), (304, 272)], TEAL_LT)
    circle(300, 296, 3, (214, 248, 246))
    circle(282, 344, 8, TEAL_LT)
    poly([(275, 339), (289, 339), (282, 322)], TEAL_LT)
    circle(279, 341, 2.4, (214, 248, 246))


def scallions():
    # a few slices dropping straight into the rim of the left bowl (cx=405, top=808)
    for x, y, r in ((356, 786, 5.0), (376, 764, 4.4), (398, 780, 5.2),
                    (422, 762, 4.6), (448, 784, 5.4), (388, 740, 4.2),
                    (434, 742, 4.8)):
        circle(x, y, r + 2, (40, 98, 50))
        circle(x, y, r, (106, 184, 88))
        circle(x - 1.5, y - 1.5, r * 0.35, (174, 226, 124))


def draw():
    background()
    noren()
    lanterns()
    counter()
    pot()
    # three ramen bowls across the counter (B is mid-serve, slightly lifted)
    bowl(405, 808, 116, 52)
    bowl(650, 798, 124, 54)
    bowl(886, 808, 118, 52)
    # eight arms, each with its own job
    timer_prop(905, 392, 46)      # 6: holding a timer
    noodle_lift()                  # 2: lifting noodles with chopsticks
    towel_arm()                    # 7: wiping sweat (towel drawn with head)
    thumbs_up()                    # 8: thumbs-up
    onion_sprinkle()               # 4: sprinkling green onions
    stir_pot()                     # 1: stirring the huge pot
    ladle_pour()                   # 3: pouring broth with a ladle
    serve_bowl()                   # 5: serving a finished bowl
    head()
    scallions()


# ---------------------------------------------------------------- output
def downsample():
    out = bytearray(W * W * 3)
    rowb = IW * 3
    for y in range(W):
        a = y * 2 * rowb
        b = a + rowb
        o = y * W * 3
        for x in range(W):
            i = a + x * 6
            j = b + x * 6
            out[o] = (BUF[i] + BUF[i + 3] + BUF[j] + BUF[j + 3] + 2) >> 2
            out[o + 1] = (BUF[i + 1] + BUF[i + 4] + BUF[j + 1] + BUF[j + 4] + 2) >> 2
            out[o + 2] = (BUF[i + 2] + BUF[i + 5] + BUF[j + 2] + BUF[j + 5] + 2) >> 2
            o += 3
    return out


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def write_png(path, rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(W):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    draw()
    rgb = downsample()
    size = write_png(path, rgb)
    print("wrote %s (%dx%d, %d bytes)" % (path, W, W, size))


if __name__ == "__main__":
    main()
