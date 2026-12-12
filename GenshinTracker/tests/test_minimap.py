import cv2
import numpy as np
import pytest

from app import basemap, geo
from app.vision.minimap import Kalman, MapMatcher, find_minimap_circle, prepare


def _degrade(img, sigma=4.0, quality=60):
    noisy = np.clip(img.astype(np.float32) + np.random.default_rng(0).normal(0, sigma, img.shape), 0, 255)
    ok, buf = cv2.imencode(".jpg", noisy.astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, quality])
    return cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)


@pytest.fixture(scope="module")
def world():
    bm = basemap.synthetic(1024, seed=1)
    box = geo.BBox(0, 0, 4096, 4096)
    return bm, box, MapMatcher(bm, box, patch_meters=120.0)


def test_matcher_scale_is_sane(world):
    bm, box, m = world
    assert m.px_per_unit == pytest.approx(1024 / 4096)
    assert m.tpl_px == int(120 * 0.25) or m.tpl_px >= 24


def test_locate_exact(world):
    bm, box, m = world
    tpl = m.tpl_px
    x, y = 300, 500
    patch = bm[y : y + tpl, x : x + tpl]
    cx, cy, score = m.locate(patch)
    assert score > 0.9
    assert abs(cx - (x + tpl / 2)) <= 2
    assert abs(cy - (y + tpl / 2)) <= 2


def test_locate_survives_compression(world):
    bm, box, m = world
    tpl = m.tpl_px
    x, y = 620, 240
    patch = _degrade(bm[y : y + tpl, x : x + tpl])
    cx, cy, score = m.locate(patch)
    assert score > 0.45
    assert abs(cx - (x + tpl / 2)) <= 4
    assert abs(cy - (y + tpl / 2)) <= 4


def test_locate_with_hint_is_local(world):
    bm, box, m = world
    tpl = m.tpl_px
    x, y = 700, 700
    patch = bm[y : y + tpl, x : x + tpl]
    cx, cy, score = m.locate(patch, hint=(x + tpl // 2 + 6, y + tpl // 2 - 5))
    assert score > 0.9
    assert abs(cx - (x + tpl / 2)) <= 3


def test_prepare_mask_blanks_center():
    img = np.random.default_rng(2).integers(0, 255, (64, 64), dtype=np.uint8)
    gray, mask = prepare(img, 128)
    assert gray.shape == (128, 128) and mask.shape == (128, 128)
    assert mask[64, 64] == 0  # player arrow
    assert mask[0, 0] == 0  # outside the rim
    assert mask[64, 30] == 255


def test_find_minimap_circle_on_drawn_ring():
    frame = np.full((900, 1600, 3), 20, np.uint8)
    cv2.circle(frame, (200, 200), 160, (240, 240, 240), 6)
    found = find_minimap_circle(frame, (0, 0, 600, 600))
    assert found is not None
    cx, cy, rad = found
    assert abs(cx - 200) <= 12 and abs(cy - 200) <= 12 and abs(rad - 160) <= 14


def test_kalman_smooths():
    k = Kalman()
    k.update(0, 0)
    for i in range(1, 20):
        x, y = k.update(10.0 * i, 0.0)
    assert 150 < x < 210
