"""Pure coordinate helpers for the Genshin map."""

from __future__ import annotations

import math


def world_to_px(x: float, y: float, origin: tuple[float, float], zoom: int = 0) -> tuple[float, float]:
    """Convert world coordinates to pixel coordinates at a zoom level."""
    scale = 2 ** zoom
    return ((x + origin[0]) * scale, (y + origin[1]) * scale)


def px_to_world(px: float, py: float, origin: tuple[float, float], zoom: int = 0) -> tuple[float, float]:
    """Convert pixel coordinates to world coordinates at a zoom level."""
    scale = 2 ** zoom
    return (px / scale - origin[0], py / scale - origin[1])


def distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Euclidean distance between two world points."""
    return math.hypot(b[0] - a[0], b[1] - a[1])


def azimuth(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Compass azimuth from a to b in degrees (0 = north, clockwise)."""
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    return math.degrees(math.atan2(dx, -dy)) % 360


def nearest(pos: tuple[float, float], markers, radius: float | None = None):
    """Return (marker, dist) for the nearest marker within radius, else None."""
    best = None
    for marker in markers:
        d = distance(pos, (marker.x, marker.y))
        if radius is not None and d > radius:
            continue
        if best is None or d < best[1]:
            best = (marker, d)
    return best
