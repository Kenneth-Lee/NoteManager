"""Proof-of-concept renderer for the NoteManager mascot icon.

Pure stdlib: draws a mascot writing in a notebook, downsamples 4x, writes
PNG previews and a multi-size Windows .ico (32-bit BMP entries).

This is a design experiment, not yet wired into ``nmr desktop``.
"""

from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path

CANVAS = 256.0
SUPERSAMPLE = 4
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


class Canvas:
    """RGBA byte buffer at supersampled resolution."""

    def __init__(self, size: int) -> None:
        self.size = size
        self.buf = bytearray(size * size * 4)

    def _idx(self, x: int, y: int) -> int:
        return (y * self.size + x) * 4

    def fill_mask(self, mask, color, alpha: float = 1.0) -> None:
        """Composite *color* through a predicate over the whole canvas."""
        r, g, b, a = color
        a = int(a * alpha)
        if a <= 0:
            return
        buf = self.buf
        size = self.size
        for y in range(size):
            base = y * size * 4
            for x in range(size):
                if not mask(x + 0.5, y + 0.5):
                    continue
                i = base + x * 4
                if a >= 255:
                    buf[i] = r
                    buf[i + 1] = g
                    buf[i + 2] = b
                    buf[i + 3] = 255
                else:
                    inv = 255 - a
                    buf[i] = (r * a + buf[i] * inv) // 255
                    buf[i + 1] = (g * a + buf[i + 1] * inv) // 255
                    buf[i + 2] = (b * a + buf[i + 2] * inv) // 255
                    buf[i + 3] = min(255, buf[i + 3] + a)

    def fill_shape(self, bounds, inside, color, alpha: float = 1.0) -> None:
        """Composite inside a bounding box (logical 0..256 coordinates)."""
        scale = self.size / CANVAS
        r, g, b, a = color
        a = int(a * alpha)
        if a <= 0:
            return
        x0, y0, x1, y1 = bounds
        px0 = max(0, int(math.floor(x0 * scale)))
        py0 = max(0, int(math.floor(y0 * scale)))
        px1 = min(self.size, int(math.ceil(x1 * scale)))
        py1 = min(self.size, int(math.ceil(y1 * scale)))
        buf = self.buf
        for y in range(py0, py1):
            base = y * self.size * 4
            ly = (y + 0.5) / scale
            for x in range(px0, px1):
                lx = (x + 0.5) / scale
                if not inside(lx, ly):
                    continue
                i = base + x * 4
                if a >= 255:
                    buf[i] = r
                    buf[i + 1] = g
                    buf[i + 2] = b
                    buf[i + 3] = 255
                else:
                    inv = 255 - a
                    buf[i] = (r * a + buf[i] * inv) // 255
                    buf[i + 1] = (g * a + buf[i + 1] * inv) // 255
                    buf[i + 2] = (b * a + buf[i + 2] * inv) // 255
                    buf[i + 3] = min(255, buf[i + 3] + a)

    def downsample(self, factor: int = SUPERSAMPLE) -> "Canvas":
        out = Canvas(self.size // factor)
        src = self.buf
        dst = out.buf
        f = factor
        for y in range(out.size):
            for x in range(out.size):
                r = g = b = a = 0
                for dy in range(f):
                    row = ((y * f + dy) * self.size + x * f) * 4
                    for dx in range(f):
                        i = row + dx * 4
                        aa = src[i + 3]
                        r += src[i] * aa
                        g += src[i + 1] * aa
                        b += src[i + 2] * aa
                        a += aa
                n = f * f
                j = (y * out.size + x) * 4
                if a:
                    dst[j] = r // a
                    dst[j + 1] = g // a
                    dst[j + 2] = b // a
                dst[j + 3] = a // n
        return out


# ---------------------------------------------------------------------------
# shape predicates

def rounded_rect(cx, cy, w, h, radius, angle=0.0):
    hw, hh = w / 2, h / 2
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    r = min(radius, hw, hh)

    def inside(x, y):
        dx, dy = x - cx, y - cy
        lx = dx * ca + dy * sa
        ly = -dx * sa + dy * ca
        qx = abs(lx) - (hw - r)
        qy = abs(ly) - (hh - r)
        if qx <= 0 and qy <= 0:
            return abs(lx) <= hw and abs(ly) <= hh
        if qx > 0 and qy > 0:
            return qx * qx + qy * qy <= r * r
        return abs(lx) <= hw and abs(ly) <= hh

    return inside


def rounded_rect_bounds(cx, cy, w, h, radius, angle=0.0):
    diag = math.hypot(w, h) / 2 + 2
    return (cx - diag, cy - diag, cx + diag, cy + diag)


def circle(cx, cy, r):
    return lambda x, y: (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def circle_bounds(cx, cy, r):
    return (cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2)


def ellipse(cx, cy, rx, ry):
    return lambda x, y: ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0


def ellipse_bounds(cx, cy, rx, ry):
    return (cx - rx - 2, cy - ry - 2, cx + rx + 2, cy + ry + 2)


def capsule(x1, y1, x2, y2, r):
    dx, dy = x2 - x1, y2 - y1
    length2 = dx * dx + dy * dy

    def inside(x, y):
        if length2 == 0:
            return (x - x1) ** 2 + (y - y1) ** 2 <= r * r
        t = ((x - x1) * dx + (y - y1) * dy) / length2
        t = max(0.0, min(1.0, t))
        px, py = x1 + t * dx, y1 + t * dy
        return (x - px) ** 2 + (y - py) ** 2 <= r * r

    return inside


def capsule_bounds(x1, y1, x2, y2, r):
    return (min(x1, x2) - r - 2, min(y1, y2) - r - 2,
            max(x1, x2) + r + 2, max(y1, y2) + r + 2)


def polygon(points):
    def inside(x, y):
        # ray casting
        n = len(points)
        inside_flag = False
        j = n - 1
        for i in range(n):
            xi, yi = points[i]
            xj, yj = points[j]
            if ((yi > y) != (yj > y)) and (
                x < (xj - xi) * (y - yi) / (yj - yi) + xi
            ):
                inside_flag = not inside_flag
            j = i
        return inside_flag

    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return inside, (min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2)


def clip(*preds):
    def inside(x, y):
        return all(p(x, y) for p in preds)
    return inside


def union(*preds):
    def inside(x, y):
        return any(p(x, y) for p in preds)
    return inside


# ---------------------------------------------------------------------------
# the mascot

def draw(size: int) -> Canvas:
    c = Canvas(size * SUPERSAMPLE)
    S = CANVAS
    scale = c.size / S

    def sb(x):
        return x * scale

    def bounds_of(x0, y0, x1, y1):
        return (x0, y0, x1, y1)

    # --- background tile -------------------------------------------------
    bg = rounded_rect(128, 128, 244, 244, 56)
    for y in range(c.size):
        ly = (y + 0.5) / scale
        t = max(0.0, min(1.0, (ly - 8) / 240))
        top = (47, 142, 240)
        bot = (8, 70, 150)
        col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
        row = (y * c.size) * 4
        for x in range(c.size):
            lx = (x + 0.5) / scale
            if not bg(lx, ly):
                continue
            i = row + x * 4
            c.buf[i] = col[0]
            c.buf[i + 1] = col[1]
            c.buf[i + 2] = col[2]
            c.buf[i + 3] = 255
    # soft top highlight
    c.fill_shape(
        circle_bounds(86, 54, 88),
        clip(circle(86, 54, 88), lambda x, y: y < 128),
        (255, 255, 255, 255),
        alpha=0.10,
    )

    # --- back page -------------------------------------------------------
    c.fill_shape(
        rounded_rect_bounds(148, 172, 138, 126, 14, -12),
        rounded_rect(148, 172, 138, 126, 14, -12),
        (196, 218, 244, 255),
    )
    c.fill_shape(
        rounded_rect_bounds(146, 168, 136, 124, 14, -8),
        rounded_rect(146, 168, 136, 124, 14, -8),
        (235, 244, 255, 255),
    )

    # --- mascot: body, head, ears, face (behind the page top edge) ------
    fur = (255, 184, 77, 255)
    fur_dark = (218, 132, 26, 255)
    cream = (255, 240, 214, 255)

    # body, mostly hidden behind the notebook
    c.fill_shape(
        ellipse_bounds(74, 158, 42, 50),
        ellipse(74, 158, 42, 50),
        fur_dark,
    )
    c.fill_shape(
        ellipse_bounds(74, 158, 38, 46),
        ellipse(74, 158, 38, 46),
        fur,
    )

    # ears
    left_ear = [(46, 70), (58, 30), (82, 52)]
    right_ear = [(104, 50), (128, 30), (138, 72)]
    for pts in (left_ear, right_ear):
        outer, b = polygon(pts)
        c.fill_shape(b, outer, fur_dark)
    for pts in (left_ear, right_ear):
        inner, b = polygon([pts[0], pts[1], pts[2]])
        # slightly shrunken triangle for inner ear
        cx = sum(p[0] for p in pts) / 3
        cy = sum(p[1] for p in pts) / 3
        inner_pts = [(cx + (p[0] - cx) * 0.62, cy + (p[1] - cy) * 0.62) for p in pts]
        ip, ib = polygon(inner_pts)
        c.fill_shape(ib, ip, (255, 150, 160, 255))

    # head (outline then fill)
    c.fill_shape(circle_bounds(84, 92, 48), circle(84, 92, 48), fur_dark)
    c.fill_shape(circle_bounds(84, 92, 45), circle(84, 92, 45), fur)

    # muzzle / face patch
    c.fill_shape(
        ellipse_bounds(86, 98, 27, 19),
        ellipse(86, 98, 27, 19),
        cream,
    )

    # eyes
    for ex in (68, 100):
        c.fill_shape(circle_bounds(ex, 80, 6), circle(ex, 80, 6), (58, 42, 30, 255))
        c.fill_shape(circle_bounds(ex - 2, 78, 2), circle(ex - 2, 78, 2), (255, 255, 255, 255))
    # blush
    for bx in (56, 112):
        c.fill_shape(circle_bounds(bx, 96, 8), circle(bx, 96, 8), (255, 140, 150, 255), alpha=0.55)
    # nose + smile
    nose, nb = polygon([(80, 93), (88, 93), (84, 99)])
    c.fill_shape(nb, nose, (214, 111, 92, 255))
    for t in (0.25, 0.5, 0.75):
        x = 84 + (t - 0.5) * 30
        y = 102 + 7 * (1 - (2 * t - 1) ** 2)
        c.fill_shape(circle_bounds(x, y, 2.1), circle(x, y, 2.1), (120, 72, 38, 255))

    # --- page shadow + page ---------------------------------------------
    c.fill_shape(
        rounded_rect_bounds(153, 172, 142, 132, 16, -7),
        rounded_rect(153, 172, 142, 132, 16, -7),
        (4, 31, 66, 255),
        alpha=0.35,
    )
    page = rounded_rect(148, 168, 142, 132, 16, -7)
    c.fill_shape(
        rounded_rect_bounds(148, 168, 142, 132, 16, -7),
        page,
        (255, 253, 246, 255),
    )
    # page border
    c.fill_shape(
        rounded_rect_bounds(148, 168, 142, 132, 16, -7),
        clip(
            rounded_rect(148, 168, 142, 132, 16, -7),
            lambda x, y: not rounded_rect(148, 168, 138, 128, 15, -7)(x, y),
        ),
        (214, 228, 245, 255),
    )

    # ruled lines + margin, clipped to page
    for ly in (-40, -18, 4, 26, 48):
        c.fill_shape(
            (70, 130, 230, 230),
            clip(page, capsule(90, 168 + ly, 206, 150 + ly, 1.6)),
            (198, 218, 241, 255),
        )
    c.fill_shape(
        (90, 110, 120, 230),
        clip(page, capsule(101, 112, 112, 222, 1.4)),
        (243, 178, 178, 255),
    )

    # folded corner bottom-right (in page-local coords)
    ca, sa = math.cos(math.radians(-7)), math.sin(math.radians(-7))

    def page_point(lx, ly):
        return (148 + lx * ca - ly * sa, 168 + lx * sa + ly * ca)

    fold_pts = [page_point(70, 26), page_point(70, 66), page_point(30, 66)]
    fold_inside, fold_bounds = polygon(fold_pts)
    c.fill_shape(fold_bounds, clip(page, fold_inside), (228, 238, 250, 255))
    c.fill_shape(
        fold_bounds,
        clip(page, capsule(*page_point(30, 66), *page_point(70, 26), 1.2)),
        (203, 220, 242, 255),
    )

    # --- arm + paw on the page ------------------------------------------
    for (x1, y1, x2, y2) in ((90, 140, 122, 146), (122, 146, 150, 158)):
        c.fill_shape(
            capsule_bounds(x1, y1, x2, y2, 8),
            capsule(x1, y1, x2, y2, 8),
            fur_dark,
        )
        c.fill_shape(
            capsule_bounds(x1, y1, x2, y2, 6),
            capsule(x1, y1, x2, y2, 6),
            fur,
        )
    c.fill_shape(circle_bounds(150, 158, 13), circle(150, 158, 13), fur_dark)
    c.fill_shape(circle_bounds(150, 158, 10.5), circle(150, 158, 10.5), fur)
    for tx in (144, 150, 156):
        c.fill_shape(circle_bounds(tx, 152, 2.8), circle(tx, 152, 2.8), cream, alpha=0.9)

    # --- pencil ----------------------------------------------------------
    top = (206, 104)
    bottom = (126, 194)
    dx, dy = bottom[0] - top[0], bottom[1] - top[1]
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux

    # eraser + ferrule at the top end
    ex, ey = top[0] - ux * 8, top[1] - uy * 8
    c.fill_shape(
        capsule_bounds(ex, ey, top[0], top[1], 8.5),
        capsule(ex, ey, top[0], top[1], 8.5),
        (244, 146, 164, 255),
    )
    fx, fy = top[0] + ux * 9, top[1] + uy * 9
    c.fill_shape(
        capsule_bounds(top[0], top[1], fx, fy, 8.5),
        capsule(top[0], top[1], fx, fy, 8.5),
        (198, 210, 226, 255),
    )
    # barrel
    c.fill_shape(
        capsule_bounds(fx, fy, bottom[0], bottom[1], 10),
        capsule(fx, fy, bottom[0], bottom[1], 10),
        (218, 154, 26, 255),
    )
    c.fill_shape(
        capsule_bounds(fx, fy, bottom[0], bottom[1], 7.5),
        capsule(fx, fy, bottom[0], bottom[1], 7.5),
        (255, 210, 77, 255),
    )
    # barrel stripe
    c.fill_shape(
        capsule_bounds(fx + nx * 3, fy + ny * 3, bottom[0] + nx * 3, bottom[1] + ny * 3, 1.4),
        capsule(fx + nx * 3, fy + ny * 3, bottom[0] + nx * 3, bottom[1] + ny * 3, 1.4),
        (240, 168, 60, 255),
    )
    # wood tip
    tip = (bottom[0] + ux * 22, bottom[1] + uy * 22)
    wood = [
        (bottom[0] + nx * 7.5, bottom[1] + ny * 7.5),
        (bottom[0] - nx * 7.5, bottom[1] - ny * 7.5),
        tip,
    ]
    wp, wb = polygon(wood)
    c.fill_shape(wb, wp, (242, 205, 154, 255))
    graphite = [
        (tip[0] - ux * 7 + nx * 3.2, tip[1] - uy * 7 + ny * 3.2),
        (tip[0] - ux * 7 - nx * 3.2, tip[1] - uy * 7 - ny * 3.2),
        tip,
    ]
    gp, gb = polygon(graphite)
    c.fill_shape(gb, gp, (54, 60, 70, 255))

    # --- writing strokes + sparkle --------------------------------------
    ink = (47, 142, 240, 255)
    for (x1, y1, x2, y2) in ((158, 196, 176, 190), (164, 208, 188, 202)):
        c.fill_shape(
            capsule_bounds(x1, y1, x2, y2, 2.4),
            capsule(x1, y1, x2, y2, 2.4),
            ink,
        )
    # small four-point sparkle, top right
    sx, sy = 214, 64
    star = [
        (sx, sy - 14), (sx + 3.5, sy - 3.5), (sx + 14, sy),
        (sx + 3.5, sy + 3.5), (sx, sy + 14), (sx - 3.5, sy + 3.5),
        (sx - 14, sy), (sx - 3.5, sy - 3.5),
    ]
    sp, sb = polygon(star)
    c.fill_shape(sb, sp, (255, 255, 255, 255), alpha=0.92)
    c.fill_shape(circle_bounds(194, 92, 3.2), circle(194, 92, 3.2), (255, 255, 255, 255), alpha=0.7)

    return c.downsample(SUPERSAMPLE)


def rgba_to_png(canvas: Canvas) -> bytes:
    raw = bytearray()
    for y in range(canvas.size):
        raw.append(0)
        start = y * canvas.size * 4
        raw.extend(canvas.buf[start:start + canvas.size * 4])

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", canvas.size, canvas.size, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def bmp_entry(canvas: Canvas) -> bytes:
    """32-bit BMP (BMPINFOHEADER + BGRA bottom-up + AND mask), as used in ICO."""
    size = canvas.size
    header = struct.pack(
        "<IiiHHIIiiII",
        40, size, size * 2, 1, 32, 0, size * size * 4, 0, 0, 0, 0,
    )
    pixels = bytearray()
    for y in range(size - 1, -1, -1):
        row = y * size * 4
        for x in range(size):
            i = row + x * 4
            r, g, b, a = canvas.buf[i], canvas.buf[i + 1], canvas.buf[i + 2], canvas.buf[i + 3]
            pixels.extend((b, g, r, a))
    mask_row = ((size + 31) // 32) * 4
    mask = bytes(mask_row * size)
    return header + bytes(pixels) + mask


def write_ico(path: Path, images: list[Canvas]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    offset = 6 + 16 * len(images)
    entries = []
    payloads = []
    for canvas in images:
        payload = bmp_entry(canvas)
        w = 0 if canvas.size >= 256 else canvas.size
        entries.append(
            struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(payload), offset)
        )
        payloads.append(payload)
        offset += len(payload)
    data.extend(b"".join(entries))
    for payload in payloads:
        data.extend(payload)
    path.write_bytes(bytes(data))


def main() -> int:
    out_dir = Path(__file__).resolve().parent
    package_icon = out_dir.parents[1] / "notemanager" / "assets" / "notemanager.ico"
    images = [draw(s) for s in SIZES]
    for canvas in images:
        if canvas.size in (16, 32, 256):
            (out_dir / f"mascot-{canvas.size}.png").write_bytes(rgba_to_png(canvas))
    write_ico(package_icon, images)
    print(f"wrote {package_icon}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
