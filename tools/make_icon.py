#!/usr/bin/env python3
"""Generate assets/icon.ico: the Screen Time monitor mark, rasterized from its 64x64 SVG with stdlib only."""
from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path

SIZES = (16, 24, 32, 48, 64, 128, 256)
SS = 4  # supersampling per axis for anti-aliased edges
TILE = (0x4A, 0x2C, 0x6E)  # #4A2C6E
WHITE = (0xFF, 0xFF, 0xFF)
LAVENDER = (0xD9, 0xC6, 0xF0)  # #D9C6F0
STROKE_R = 3.5 / 2.0
BARS = ((22.0, 34.0, 30.0), (29.0, 34.0, 25.0), (36.0, 34.0, 28.0), (43.0, 34.0, 23.0))


def _rrect_sdf(x: float, y: float, cx: float, cy: float, hx: float, hy: float, r: float) -> float:
    qx = abs(x - cx) - (hx - r)
    qy = abs(y - cy) - (hy - r)
    ax = qx if qx > 0.0 else 0.0
    ay = qy if qy > 0.0 else 0.0
    return math.hypot(ax, ay) + min(max(qx, qy), 0.0) - r


def _seg_dist(x: float, y: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx = x2 - x1
    dy = y2 - y1
    t = ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)
    t = 0.0 if t < 0.0 else 1.0 if t > 1.0 else t
    return math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))


def _sample(x: float, y: float) -> tuple[int, int, int] | None:
    """SVG paint order at a point in 64-unit viewBox space: tile, monitor, stand, bars."""
    if _rrect_sdf(x, y, 32.0, 32.0, 32.0, 32.0, 14.0) > 0.0:
        return None
    rgb = TILE
    if abs(_rrect_sdf(x, y, 32.0, 28.0, 19.0, 13.0, 4.0)) <= STROKE_R:
        rgb = WHITE
    if _seg_dist(x, y, 25.0, 49.0, 39.0, 49.0) <= STROKE_R or _seg_dist(x, y, 32.0, 41.0, 32.0, 49.0) <= STROKE_R:
        rgb = WHITE
    for bx, y0, y1 in BARS:
        if _seg_dist(x, y, bx, y0, bx, y1) <= STROKE_R:
            rgb = LAVENDER
    return rgb


def render_rgba(size: int) -> bytes:
    scale = 64.0 / size
    inv_ss = 1.0 / SS
    total = SS * SS
    rows = []
    for py in range(size):
        row = bytearray([0])  # PNG filter byte: None
        for px in range(size):
            r = g = b = 0.0
            hits = 0
            for sy in range(SS):
                v = (py + (sy + 0.5) * inv_ss) * scale
                for sx in range(SS):
                    u = (px + (sx + 0.5) * inv_ss) * scale
                    rgb = _sample(u, v)
                    if rgb is not None:
                        r += rgb[0]
                        g += rgb[1]
                        b += rgb[2]
                        hits += 1
            if hits > 0:
                # Un-premultiply: RGB is the mean of covered samples, alpha is coverage.
                row += bytes((
                    min(255, round(r / hits)),
                    min(255, round(g / hits)),
                    min(255, round(b / hits)),
                    round(255 * hits / total),
                ))
            else:
                row += b"\x00\x00\x00\x00"
        rows.append(bytes(row))
    return b"".join(rows)


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def encode_png(size: int, rgba_rows: bytes) -> bytes:
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(rgba_rows, 9))
        + _chunk(b"IEND", b"")
    )


def build_ico(path: Path) -> None:
    images = [(s, encode_png(s, render_rgba(s))) for s in SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = []
    blobs = []
    for size, png in images:
        w = 0 if size == 256 else size
        entries.append(struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(png), offset))
        blobs.append(png)
        offset += len(png)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + b"".join(entries) + b"".join(blobs))


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1] / "assets" / "icon.ico"
    build_ico(out)
    print(f"wrote {out} ({out.stat().st_size} bytes, {len(SIZES)} sizes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
