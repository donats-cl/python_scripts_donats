from dataclasses import dataclass

import pytest

from src.geo import azimuth, distance, nearest, px_to_world, world_to_px


@dataclass
class Marker:
    x: float
    y: float


def test_roundtrip():
    origin = (100.0, 200.0)
    px = world_to_px(12.5, -7.25, origin, zoom=2)
    assert px_to_world(*px, origin, zoom=2) == pytest.approx((12.5, -7.25))


def test_known_value():
    assert world_to_px(0.0, 0.0, (100.0, 200.0)) == (100.0, 200.0)


def test_zoom_halves():
    assert world_to_px(0.0, 0.0, (100.0, 200.0), zoom=-2) == (25.0, 50.0)


def test_distance_345():
    assert distance((0.0, 0.0), (3.0, 4.0)) == pytest.approx(5.0)


def test_azimuth_cardinals():
    assert azimuth((0.0, 0.0), (0.0, -1.0)) == pytest.approx(0.0)
    assert azimuth((0.0, 0.0), (1.0, 0.0)) == pytest.approx(90.0)
    assert azimuth((0.0, 0.0), (0.0, 1.0)) == pytest.approx(180.0)
    assert azimuth((0.0, 0.0), (-1.0, 0.0)) == pytest.approx(270.0)


def test_nearest_radius_filter():
    markers = [Marker(0.0, 10.0), Marker(0.0, 30.0)]
    found = nearest((0.0, 0.0), markers, radius=20.0)
    assert found is not None
    assert found[0] is markers[0]
    assert found[1] == pytest.approx(10.0)


def test_nearest_none_when_nothing_in_radius():
    markers = [Marker(0.0, 100.0)]
    assert nearest((0.0, 0.0), markers, radius=20.0) is None
