from __future__ import annotations

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.vision.minimap import MinimapConfig, MinimapLocator


def make_world(size: int = 1024, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = np.full((size, size), 90, dtype=np.uint8)
    for _ in range(400):
        kind = int(rng.integers(0, 3))
        color = int(rng.integers(150, 256))
        if kind == 0:
            center = (int(rng.integers(0, size)), int(rng.integers(0, size)))
            axes = (int(rng.integers(4, 25)), int(rng.integers(4, 25)))
            cv2.ellipse(img, center, axes, float(rng.integers(0, 180)), 0, 360, color, -1)
        elif kind == 1:
            p1 = (int(rng.integers(0, size)), int(rng.integers(0, size)))
            p2 = (int(rng.integers(0, size)), int(rng.integers(0, size)))
            cv2.line(img, p1, p2, color, int(rng.integers(1, 4)))
        else:
            p1 = (int(rng.integers(0, size)), int(rng.integers(0, size)))
            p2 = (p1[0] + int(rng.integers(6, 40)), p1[1] + int(rng.integers(6, 40)))
            cv2.rectangle(img, p1, p2, color, -1)
    noise = rng.integers(-12, 13, size=(size, size), dtype=np.int16)
    img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    return img


def make_minimap(world: np.ndarray, cx: int, cy: int, angle: float = 25.0,
                 scale: float = 0.5, win: int = 300, canvas: int = 400) -> np.ndarray:
    half = win // 2
    sub = world[cy - half : cy + half, cx - half : cx + half]
    assert sub.shape == (win, win), sub.shape
    M = cv2.getRotationMatrix2D((win / 2.0, win / 2.0), angle, scale)
    rotated = cv2.warpAffine(sub, M, (win, win))
    bgr = cv2.cvtColor(rotated, cv2.COLOR_GRAY2BGR)
    out = np.zeros((canvas, canvas, 3), dtype=np.uint8)
    off = (canvas - win) // 2
    out[off : off + win, off : off + win] = bgr
    return out


@dataclass(frozen=True)
class FakeMeta:
    map_id: int = 2
    map_version: str = "x"
    total_size: tuple[int, int] = (36864, 32768)
    origin: tuple[float, float] = (1000.0, 1000.0)
    min_zoom: int = -4
    max_zoom: int = 0


class FakeClient:
    def __init__(self) -> None:
        self._tiles: dict[tuple[int, int], bytes] = {}

    def add_tile(self, tx: int, ty: int, tile_gray: np.ndarray) -> None:
        ok, buf = cv2.imencode(".png", tile_gray)
        assert ok
        self._tiles[(tx, ty)] = buf.tobytes()

    def fetch_tile(self, z: int, x: int, y: int) -> bytes:
        assert z == 0
        return self._tiles.get((x, y), b"")


def test_prep_minimap_mask() -> None:
    img = np.full((300, 300, 3), 128, dtype=np.uint8)
    gray, mask = MinimapLocator._prep_minimap(img)
    assert gray.shape == (300, 300)
    assert mask.shape == (300, 300)
    assert mask[0, 0] == 0 and mask[0, -1] == 0 and mask[-1, 0] == 0
    assert mask[150, 150] != 0


def test_match_recovers_center() -> None:
    world = make_world()
    mini = make_minimap(world, 600, 500)
    loc = MinimapLocator(FakeClient(), FakeMeta(), MinimapConfig())
    res = loc.match(world, mini)
    assert res is not None
    cx, cy, score = res
    assert abs(cx - 600) <= 12 and abs(cy - 500) <= 12
    assert score >= 10


def test_match_blank_returns_none() -> None:
    world = make_world()
    blank = np.full((400, 400, 3), 128, dtype=np.uint8)
    loc = MinimapLocator(FakeClient(), FakeMeta(), MinimapConfig())
    assert loc.match(world, blank) is None


def test_get_patch_and_locate_tile_math() -> None:
    world = make_world()
    origin = (1000.0, 1000.0)
    tx0, ty0 = 4, 3
    client = FakeClient()
    for qy in range(4):
        for qx in range(4):
            tile = world[qy * 256 : (qy + 1) * 256, qx * 256 : (qx + 1) * 256]
            client.add_tile(tx0 + qx, ty0 + qy, tile)
    # image occupies map px [tx0*256, tx0*256+1024) x [ty0*256, ty0*256+1024)
    base_x = tx0 * 256
    base_y = ty0 * 256
    img_cx, img_cy = 600, 500
    expected_world = (base_x + img_cx - origin[0], base_y + img_cy - origin[1])

    mini = make_minimap(world, img_cx, img_cy)
    frame = np.zeros((500, 500, 3), dtype=np.uint8)
    frame[50:450, 50:450] = mini
    cfg = MinimapConfig(rect=(0, 0, 500, 500))
    loc = MinimapLocator(client, FakeMeta(), cfg)

    patch = loc.get_patch(expected_world[0], expected_world[1], half=256)
    assert patch is not None and patch.shape == (512, 512)

    res = loc.locate(frame, expected_world, half=256)
    assert res is not None
    wx, wy, score = res
    assert abs(wx - expected_world[0]) <= 15 and abs(wy - expected_world[1]) <= 15
    assert score >= 10

    loc.close()


def test_locate_without_tiles_returns_none() -> None:
    world = make_world()
    mini = make_minimap(world, 600, 500)
    loc = MinimapLocator(FakeClient(), FakeMeta(), MinimapConfig(rect=(0, 0, 400, 400)))
    assert loc.locate(mini, (600.0, 500.0), half=256) is None
    loc.close()
