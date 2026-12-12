"""Synthetic point set used until real map data is imported."""
from __future__ import annotations

import math
import random

REGIONS = ["Монштадт", "Ли Юэ", "Инадзума"]
KINDS = ["chest", "chest", "chest", "exquisite", "precious", "luxurious"]


def demo_points(count: int = 160, center: float = 4096.0, seed: int = 7) -> list[dict]:
    rnd = random.Random(seed)
    out = []
    for i in range(count):
        ang = rnd.random() * math.tau
        rad = 220 + (i / count) * 1500 + rnd.uniform(-60, 60)
        x = center + math.cos(ang) * rad
        y = center + math.sin(ang) * rad
        out.append(
            {
                "id": f"demo-{i:04d}",
                "kind": rnd.choice(KINDS),
                "name": f"Сундук #{i}",
                "x": round(x, 1),
                "y": round(y, 1),
                "layer": "surface",
                "region": rnd.choice(REGIONS),
                "data_version": "demo",
            }
        )
    return out
