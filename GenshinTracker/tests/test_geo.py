import math

from app import geo


def test_bbox_and_norm_roundtrip():
    box = geo.BBox(0, 0, 8192, 4096)
    assert box.w == 8192 and box.h == 4096
    nx, ny = geo.to_norm(4096, 2048, box)
    assert nx == 0.5 and ny == 0.5
    x, y = geo.from_norm(nx, ny, box)
    assert math.isclose(x, 4096) and math.isclose(y, 2048)


def test_contains_pad():
    box = geo.BBox(0, 0, 100, 100)
    assert box.contains(50, 50)
    assert not box.contains(-5, 50)
    assert box.contains(-5, 50, pad=10)


def test_nearest_sorted_and_limited():
    pts = [geo.Pt("a", 0, 0), geo.Pt("b", 3, 0), geo.Pt("c", 10, 0)]
    hits = geo.nearest(pts, 0, 0, radius=20)
    assert [p.id for _, p in hits] == ["a", "b", "c"]
    assert hits[0][0] == 0
    assert len(geo.nearest(pts, 0, 0, radius=20, limit=2)) == 2
    assert geo.nearest(pts, 0, 0, radius=1) == []


def test_pack_dicts():
    rows = [{"id": 1, "x": "10.5", "y": 20, "status": None, "kind": "chest", "name": None}]
    packed = geo.pack(rows)
    assert packed[0].id == "1"
    assert packed[0].x == 10.5
    assert packed[0].status == ""
    assert packed[0].name == ""


def test_tile_of():
    box = geo.BBox(0, 0, 8192, 8192)
    assert geo.tile_of(0, 0, 0, box) == (0, 0)
    assert geo.tile_of(8191, 8191, 1, box) == (1, 1)
