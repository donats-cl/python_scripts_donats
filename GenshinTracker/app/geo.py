"""Geometry: world <-> map space, distances, nearest-point queries."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import NamedTuple


class Pt(NamedTuple):
    id: str
    x: float
    y: float
    status: str = ""
    kind: str = "chest"
    name: str = ""


def pack(rows) -> list[Pt]:
    return [
        Pt(str(r["id"]), float(r["x"]), float(r["y"]), r.get("status", "") or "", r.get("kind", "chest"), r.get("name", "") or "")
        for r in rows
    ]


@dataclass(frozen=True)
class BBox:
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 8192.0
    y1: float = 8192.0

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0

    def contains(self, x: float, y: float, pad: float = 0.0) -> bool:
        return (self.x0 - pad) <= x <= (self.x1 + pad) and (self.y0 - pad) <= y <= (self.y1 + pad)


def dist(ax: float, ay: float, bx: float, by: float) -> float:
    return math.hypot(ax - bx, ay - by)


def to_norm(x: float, y: float, box: BBox) -> tuple[float, float]:
    return ((x - box.x0) / box.w, (y - box.y0) / box.h)


def from_norm(nx: float, ny: float, box: BBox) -> tuple[float, float]:
    return (box.x0 + nx * box.w, box.y0 + ny * box.h)


def nearest(points, x: float, y: float, radius: float, limit: int = 5):
    """points: iterable of objects with .x/.y (and optional .layer)."""
    hits = []
    for p in points:
        d = dist(p.x, p.y, x, y)
        if d <= radius:
            hits.append((d, p))
    hits.sort(key=lambda t: t[0])
    return hits[:limit]


def tile_of(x: float, y: float, zoom: int, box: BBox) -> tuple[int, int]:
    n = 2**zoom
    return (
        int((x - box.x0) / box.w * n),
        int((y - box.y0) / box.h * n),
    )
