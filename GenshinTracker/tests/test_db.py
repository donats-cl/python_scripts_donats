from app.db import Store


def make(tmp_path):
    return Store(tmp_path / "t.db")


def test_upsert_and_points(tmp_path):
    s = make(tmp_path)
    n = s.upsert_points(
        [
            {"id": "a", "x": 1, "y": 2, "kind": "chest", "region": "R"},
            {"id": "b", "x": 3, "y": 4, "kind": "precious", "region": "R"},
        ]
    )
    assert n == 2 and s.count() == 2
    s.upsert_points([{"id": "a", "x": 9, "y": 9, "kind": "chest"}])
    a = [p for p in s.points() if p["id"] == "a"][0]
    assert a["x"] == 9 and a["status"] == ""
    s.close()


def test_status_undo_stats(tmp_path):
    s = make(tmp_path)
    s.upsert_points(
        [
            {"id": "a", "x": 0, "y": 0, "kind": "chest", "region": "R"},
            {"id": "b", "x": 1, "y": 1, "kind": "chest", "region": "R"},
        ]
    )
    s.set_status("a", "opened")
    assert s.status_of("a") == "opened"
    st = s.stats()
    assert st["total"] == 2 and st["done"] == 1
    assert st["by_kind"]["chest"] == [2, 1]

    res = s.undo()
    assert res == {"point_id": "a", "status": ""}
    assert s.status_of("a") == ""
    assert s.stats()["done"] == 0
    assert s.undo() is None
    s.close()


def test_hide_opened_and_kinds(tmp_path):
    s = make(tmp_path)
    s.upsert_points(
        [
            {"id": "a", "x": 0, "y": 0, "kind": "chest"},
            {"id": "b", "x": 1, "y": 1, "kind": "luxurious"},
        ]
    )
    s.set_status("a", "opened")
    assert [p["id"] for p in s.points(hide_opened=True)] == ["b"]
    assert [p["id"] for p in s.points(kinds={"luxurious"})] == ["b"]
    s.close()


def test_routes_and_progress_roundtrip(tmp_path):
    s = make(tmp_path)
    s.upsert_points([{"id": "a", "x": 0, "y": 0}, {"id": "b", "x": 1, "y": 1}])
    s.upsert_route("r1", "Route", ["a", "b"])
    assert s.route_nodes("r1") == ["a", "b"]
    assert s.routes()[0]["name"] == "Route"

    s.set_status("a", "opened")
    dump = s.export_progress()
    s.set_status("a", "")
    assert s.import_progress(dump) == 1
    assert s.status_of("a") == "opened"
    s.close()
