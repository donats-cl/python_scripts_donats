import pytest

from src.data.store import STATUSES, Store


def test_default_unknown(tmp_path):
    store = Store(tmp_path / "marks.db")
    try:
        assert store.get_status(1) == "unknown"
    finally:
        store.close()


def test_set_and_get(tmp_path):
    store = Store(tmp_path / "marks.db")
    try:
        store.set_status(5, "looted")
        assert store.get_status(5) == "looted"
    finally:
        store.close()


def test_overwrite(tmp_path):
    store = Store(tmp_path / "marks.db")
    try:
        store.set_status(5, "looted")
        store.set_status(5, "empty")
        assert store.get_status(5) == "empty"
    finally:
        store.close()


def test_invalid_status_raises(tmp_path):
    store = Store(tmp_path / "marks.db")
    try:
        with pytest.raises(ValueError):
            store.set_status(1, "bogus")
    finally:
        store.close()


def test_all_statuses_excludes_unknown(tmp_path):
    store = Store(tmp_path / "marks.db")
    try:
        store.set_status(1, "looted")
        store.set_status(2, "unknown")
        store.set_status(3, "empty")
        assert store.all_statuses() == {1: "looted", 3: "empty"}
    finally:
        store.close()


def test_persists_across_reopen(tmp_path):
    db = tmp_path / "marks.db"
    store = Store(db)
    store.set_status(7, "looted")
    store.close()

    reopened = Store(db)
    try:
        assert reopened.get_status(7) == "looted"
    finally:
        reopened.close()


def test_statuses_constant():
    assert STATUSES == ("unknown", "looted", "empty")
