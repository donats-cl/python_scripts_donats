import numpy as np

from app.vision.loot import LootDetector


def _frame(rng, bright=0.0, panel=False):
    f = np.clip(40 + rng.normal(0, 3, (540, 300, 3)), 0, 255).astype(np.uint8)
    if panel:
        f[60:300, 40:260] = np.clip(120 + rng.normal(0, 30, (240, 220, 3)), 0, 255).astype(np.uint8)
        for i in range(6):
            f[80 + i * 34 : 96 + i * 34, 60:240] = 235
    return f


def test_no_event_on_static_scene():
    rng = np.random.default_rng(1)
    det = LootDetector((0, 0, 300, 540))
    for i in range(30):
        assert det.detect(_frame(rng), ts=i * 0.25) is None


def test_event_on_panel_appearance():
    rng = np.random.default_rng(2)
    det = LootDetector((0, 0, 300, 540))
    for i in range(12):
        det.detect(_frame(rng), ts=i * 0.25)
    event = None
    for i in range(12, 24):
        event = det.detect(_frame(rng, panel=True), ts=i * 0.25)
        if event:
            break
    assert event is not None
    assert event.score > det.threshold


def test_cooldown_blocks_double_fire():
    rng = np.random.default_rng(3)
    det = LootDetector((0, 0, 300, 540))
    for i in range(12):
        det.detect(_frame(rng), ts=i * 0.25)
    first = None
    for i in range(12, 24):
        first = det.detect(_frame(rng, panel=True), ts=i * 0.25)
        if first:
            break
    assert first is not None
    assert det.detect(_frame(rng, panel=True), ts=first.ts + 1.0) is None
