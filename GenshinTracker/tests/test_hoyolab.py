import json

import pytest

from src.data.hoyolab import HoyolabClient, Marker, category_for_root

MAP_VERSION = "bd70cde160dbd523926208d9fa8961a1"

INFO = {
    "retcode": 0,
    "message": "OK",
    "data": {
        "info": {
            "detail_v2": {
                "total_size": [36864, 32768],
                "padding": [7625, 6881],
                "origin": [24207, 16411],
                "map_version": MAP_VERSION,
                "min_zoom": -4,
                "max_zoom": 0,
                "original_map_size": [21613, 19006],
            }
        }
    },
}

POINTS = {
    "retcode": 0,
    "message": "OK",
    "data": {
        "point_list": [
            {"id": 101, "label_id": 11, "x_pos": 1.5, "y_pos": -2.5, "area_id": 3},
            {"id": 102, "label_id": 10, "x_pos": 100.0, "y_pos": 200.0, "area_id": 4},
            {"id": 103, "label_id": 30, "x_pos": 0.0, "y_pos": 0.0, "area_id": 5},
            {"id": 104, "label_id": 999, "x_pos": 7.0, "y_pos": 8.0, "area_id": 6},
        ]
    },
}

LABELS = {
    "retcode": 0,
    "message": "OK",
    "data": {
        "tree": [
            {
                "id": 1,
                "name": "Телепорт",
                "children": [
                    {"id": 10, "name": "Точка телепортации", "children": []},
                ],
            },
            {
                "id": 2,
                "name": "Сокровища",
                "children": [
                    {
                        "id": 20,
                        "name": "Мондштадт",
                        "children": [
                            {"id": 11, "name": "Обычный сундук", "children": []},
                        ],
                    }
                ],
            },
            {
                "id": 3,
                "name": "Сокровища с загадкой",
                "children": [{"id": 30, "name": "Загадка", "children": []}],
            },
        ]
    },
}


def make_client(tmp_path, monkeypatch):
    calls = []

    def fake_request(self, url):
        calls.append(url)
        if "/info" in url:
            return INFO
        if "/point/list" in url:
            return POINTS
        if "/label/tree" in url:
            return LABELS
        raise AssertionError(f"unexpected url {url}")

    client = HoyolabClient(tmp_path / "cache")
    monkeypatch.setattr(HoyolabClient, "_request_json", fake_request)
    return client, calls


def test_category_for_root():
    assert category_for_root("Сокровища") == "chest"
    assert category_for_root("Опыт") == "chest"
    assert category_for_root("Сокровища с загадкой") == "puzzle"
    assert category_for_root("Телепорт") == "teleport"
    assert category_for_root("Рыбалка") == "other"
    assert category_for_root("Метки") == "other"
    assert category_for_root("") == "other"


def test_get_map_meta(tmp_path, monkeypatch):
    client, calls = make_client(tmp_path, monkeypatch)
    meta = client.get_map_meta()
    assert meta.map_id == 2
    assert meta.map_version == MAP_VERSION
    assert meta.total_size == (36864, 32768)
    assert meta.origin == (24207.0, 16411.0)
    assert meta.min_zoom == -4
    assert meta.max_zoom == 0
    assert len(calls) == 1
    assert "/map/info" in calls[0]
    assert "map_id=2" in calls[0]
    assert "lang=ru-ru" in calls[0]


def test_get_labels_nested_paths(tmp_path, monkeypatch):
    client, _ = make_client(tmp_path, monkeypatch)
    labels = client.get_labels()
    assert labels[10] == {
        "name": "Точка телепортации",
        "path": "Телепорт / Точка телепортации",
        "root": "Телепорт",
    }
    assert labels[11] == {
        "name": "Обычный сундук",
        "path": "Сокровища / Мондштадт / Обычный сундук",
        "root": "Сокровища",
    }
    assert labels[1]["path"] == "Телепорт"
    assert labels[1]["root"] == "Телепорт"
    assert labels[30]["root"] == "Сокровища с загадкой"


def test_get_markers_join_and_categories(tmp_path, monkeypatch):
    client, _ = make_client(tmp_path, monkeypatch)
    markers = client.get_markers()
    assert len(markers) == 4
    by_id = {m.id: m for m in markers}
    assert isinstance(by_id[101], Marker)
    assert by_id[101].category == "chest"
    assert by_id[101].label == "Сокровища / Мондштадт / Обычный сундук"
    assert by_id[101].x == 1.5
    assert by_id[101].y == -2.5
    assert by_id[101].area_id == 3
    assert by_id[102].category == "teleport"
    assert by_id[102].label == "Телепорт / Точка телепортации"
    assert by_id[103].category == "puzzle"
    assert by_id[104].category == "other"
    assert by_id[104].label == ""


def test_caching_avoids_repeated_requests(tmp_path, monkeypatch):
    client, calls = make_client(tmp_path, monkeypatch)
    client.get_map_meta()
    client.get_map_meta()
    client.get_labels()
    client.get_labels()
    client.get_markers()
    client.get_markers()
    assert len(calls) == 3
    files = {p.name for p in (tmp_path / "cache").iterdir()}
    assert {"meta.json", "labels.json", "markers.json"} <= files


def test_cache_survives_new_client(tmp_path, monkeypatch):
    client, calls = make_client(tmp_path, monkeypatch)
    meta1 = client.get_map_meta()
    labels1 = client.get_labels()
    markers1 = client.get_markers()
    assert len(calls) == 3

    # New instance reading same cache; _request_json explodes if called.
    def boom(self, url):
        raise AssertionError("network must not be used when cache exists")

    monkeypatch.setattr(HoyolabClient, "_request_json", boom)
    client2 = HoyolabClient(tmp_path / "cache")
    assert client2.get_map_meta() == meta1
    assert client2.get_labels() == labels1
    assert client2.get_markers() == markers1


def test_markers_json_is_compact(tmp_path, monkeypatch):
    client, _ = make_client(tmp_path, monkeypatch)
    client.get_markers()
    raw = json.loads((tmp_path / "cache" / "markers.json").read_text(encoding="utf-8"))
    assert raw[0] == [101, 11, 1.5, -2.5, 3, "chest", "Сокровища / Мондштадт / Обычный сундук"]
    text = (tmp_path / "cache" / "markers.json").read_text(encoding="utf-8")
    assert "Сокровища" in text  # ensure_ascii=False


def test_tile_url_format(tmp_path, monkeypatch):
    client, _ = make_client(tmp_path, monkeypatch)
    assert client.tile_url(-2, 20, 16) == (
        f"https://act-webstatic.hoyoverse.com/map_manage/map/2/{MAP_VERSION}/20_16_N2.png"
    )
    assert client.tile_url(0, 0, 0) == (
        f"https://act-webstatic.hoyoverse.com/map_manage/map/2/{MAP_VERSION}/0_0_P0.png"
    )
    assert client.tile_url(-4, 4, 4).endswith("/4_4_N4.png")


def test_fetch_tile_uses_cache_and_skips_failures(tmp_path, monkeypatch):
    client, _ = make_client(tmp_path, monkeypatch)
    client.get_map_meta()
    tile_file = tmp_path / "cache" / "tiles" / MAP_VERSION / "-2" / "20_16.png"
    tile_file.parent.mkdir(parents=True)
    tile_file.write_bytes(b"cached-tile-bytes")
    assert client.fetch_tile(-2, 20, 16) == b"cached-tile-bytes"

    class Resp:
        status_code = 404
        content = b""

    class Session:
        def get(self, *a, **k):
            return Resp()

    c2 = HoyolabClient(tmp_path / "cache", session=Session())
    assert c2.fetch_tile(-2, 21, 16) == b""
    assert not (tmp_path / "cache" / "tiles" / MAP_VERSION / "-2" / "21_16.png").exists()


def test_mosaic_short_circuits_without_cv2(tmp_path, monkeypatch):
    client, calls = make_client(tmp_path, monkeypatch)
    out = tmp_path / "cache" / "mosaic_z-2.jpg"
    out.parent.mkdir(parents=True)
    out.write_bytes(b"existing")
    assert client.build_mosaic(-2) == out
    assert calls == []
