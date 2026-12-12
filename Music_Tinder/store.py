"""Swipe dataset: append-only CSV plus persistent seen-track ids."""
from __future__ import annotations

import csv
import json
import logging
import math
import os
import shutil
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import config

log = logging.getLogger(__name__)

BACKUP_KEEP = 20

COLUMNS: list[str] = [
    "ts",
    "session_id",
    "track_id",
    "title",
    "artist",
    "artist_id",
    "album",
    "genre",
    "duration_sec",
    "release_year",
    "rank",
    "nb_fan",
    "n_genres",
    "explicit",
    "artist_track_count_in_pool",
    "position_in_source",
    "decision",
    "source",
    "model_score",
    "preview_url",
]

_INT_FIELDS = {
    "track_id",
    "artist_id",
    "release_year",
    "n_genres",
    "explicit",
    "artist_track_count_in_pool",
    "position_in_source",
    "decision",
}
_FLOAT_FIELDS = {"duration_sec", "rank", "nb_fan", "model_score"}


def _to_float(value: Any) -> float | None:
    """Parse a CSV cell into a float, returning None for blanks/bad values."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _to_int(value: Any) -> int | None:
    """Parse a CSV cell into an int (via float so '3.0' also works)."""
    number = _to_float(value)
    return int(number) if number is not None else None


def _coerce_row(raw: dict[str, str]) -> dict[str, Any]:
    """Normalise one raw CSV row into typed values."""
    row: dict[str, Any] = {}
    for col in COLUMNS:
        cell = raw.get(col)
        if col in _INT_FIELDS:
            row[col] = _to_int(cell)
        elif col in _FLOAT_FIELDS:
            row[col] = _to_float(cell)
        else:
            row[col] = (cell or "").strip()
    if not row["genre"]:
        row["genre"] = "unknown"
    return row


def _fmt(value: Any) -> str:
    """Format a value for CSV output (blank for None/NaN)."""
    if value is None:
        return ""
    if isinstance(value, float) and not math.isfinite(value):
        return ""
    return str(value)


class Store:
    """Thread-safe swipe store: one CSV row per swipe, deduped on read.

    `count` is the committed (deduplicated) swipe count; `_raw_count` tracks the
    raw number of appended CSV rows and is recomputed when a row is undone.
    """

    def __init__(self, csv_path: Path | str = config.CSV_PATH, seen_path: Path | str = config.SEEN_PATH) -> None:
        self.csv_path = Path(csv_path)
        self.seen_path = Path(seen_path)
        self.sessions_path = self.csv_path.parent / "sessions.json"
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self.seen_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._seen: set[int] = self._load_seen()
        self._sessions: dict[str, dict[str, Any]] = self._load_sessions()
        self._raw_count = self._read_raw_count()
        if self.csv_path.exists() and not self._has_backup_for_today():
            self._backup("startup")

    # --------------------------------------------------------------- backups
    @property
    def _backup_dir(self) -> Path:
        return self.csv_path.parent / "backups"

    def _has_backup_for_today(self) -> bool:
        """True when a backup for today's date already exists."""
        today = datetime.now().strftime("%Y%m%d")
        try:
            return any(self._backup_dir.glob(f"swipes-{today}-*.csv"))
        except OSError:
            return False

    def _backup(self, tag: str) -> Path | None:
        """Copy the CSV into the backups dir, keeping only the newest files."""
        if not self.csv_path.exists():
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = self._backup_dir / f"swipes-{stamp}-{tag}.csv"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.csv_path, target)
        except OSError:
            return None
        try:
            backups = sorted(self._backup_dir.glob("swipes-*.csv"), key=lambda p: p.name)
            for old in backups[:-BACKUP_KEEP]:
                try:
                    old.unlink()
                except OSError:
                    pass
        except OSError:
            pass
        return target

    # ------------------------------------------------------------------ seen
    def _load_seen(self) -> set[int]:
        seen: set[int] = set()
        if self.csv_path.exists():
            try:
                with self.csv_path.open("r", encoding="utf-8", newline="") as fh:
                    for raw in csv.DictReader(fh):
                        tid = _to_int(raw.get("track_id"))
                        if tid is not None:
                            seen.add(tid)
            except (OSError, csv.Error, UnicodeDecodeError):
                pass
        if self.seen_path.exists():
            try:
                stored = json.loads(self.seen_path.read_text(encoding="utf-8"))
                seen.update(int(t) for t in stored if str(t).lstrip("-").isdigit())
            except (OSError, ValueError, TypeError):
                pass
        return seen

    def _persist_seen(self) -> None:
        tmp = self.seen_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(self._seen)), encoding="utf-8")
        os.replace(tmp, self.seen_path)

    @property
    def seen(self) -> set[int]:
        """Copy of the seen track-id set."""
        with self._lock:
            return set(self._seen)

    def is_seen(self, track_id: int) -> bool:
        with self._lock:
            return track_id in self._seen

    def mark_seen(self, track_id: int) -> None:
        with self._lock:
            self._seen.add(int(track_id))
            self._persist_seen()

    # --------------------------------------------------------------- sessions
    @staticmethod
    def _new_session_entry() -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return {"started_at": now, "last_at": now, "swipes": 0, "likes": 0, "dislikes": 0}

    def _load_sessions(self) -> dict[str, dict[str, Any]]:
        """Load per-session counters; a missing/corrupt file starts a fresh map."""
        if not self.sessions_path.exists():
            return {}
        try:
            stored = json.loads(self.sessions_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("could not load session history %s: %s", self.sessions_path, exc)
            return {}
        if not isinstance(stored, dict):
            log.warning("session history %s is not a dict; starting empty", self.sessions_path)
            return {}
        return {str(key): dict(value) for key, value in stored.items() if isinstance(value, dict)}

    def _persist_sessions(self) -> None:
        tmp = self.sessions_path.with_name(self.sessions_path.name + ".tmp")
        tmp.write_text(json.dumps(self._sessions, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.sessions_path)

    @property
    def sessions_total(self) -> int:
        with self._lock:
            return len(self._sessions)

    def start_session(self, session_id: str) -> dict[str, Any]:
        """Create or refresh the history entry for one session id."""
        key = str(session_id)
        with self._lock:
            entry = self._sessions.get(key)
            if entry is None:
                entry = self._new_session_entry()
                self._sessions[key] = entry
            else:
                entry["last_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                for field in ("swipes", "likes", "dislikes"):
                    entry.setdefault(field, 0)
                entry.setdefault("started_at", entry["last_at"])
            self._persist_sessions()
            return dict(entry)

    def record_swipe(self, session_id: str, decision: int) -> None:
        """Bump the swipe counters for a session and persist."""
        key = str(session_id)
        with self._lock:
            entry = self._sessions.get(key)
            if entry is None:
                entry = self._new_session_entry()
                self._sessions[key] = entry
            entry["swipes"] = int(entry.get("swipes") or 0) + 1
            if int(decision) == 1:
                entry["likes"] = int(entry.get("likes") or 0) + 1
            else:
                entry["dislikes"] = int(entry.get("dislikes") or 0) + 1
            entry["last_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self._persist_sessions()

    def list_sessions(self, limit: int = 20) -> list[dict[str, Any]]:
        """Session history newest-activity first, derived from the CSV (source of truth).

        Grouping by ``session_id`` means history survives restarts and includes
        sessions recorded before this feature existed; sessions known only from
        ``sessions.json`` (started, no swipes yet) are merged in.
        """
        agg: dict[str, dict[str, Any]] = {}
        for row in self.read_rows():
            sid = str(row.get("session_id") or "unknown")
            ts = str(row.get("ts") or "")
            item = agg.get(sid)
            if item is None:
                item = {
                    "session_id": sid,
                    "started_at": ts,
                    "last_at": ts,
                    "swipes": 0,
                    "likes": 0,
                    "dislikes": 0,
                }
                agg[sid] = item
            item["swipes"] += 1
            if int(row.get("decision") or 0) == 1:
                item["likes"] += 1
            else:
                item["dislikes"] += 1
            if ts and (not item["started_at"] or ts < item["started_at"]):
                item["started_at"] = ts
            if ts > str(item["last_at"] or ""):
                item["last_at"] = ts
        with self._lock:
            for sid, entry in self._sessions.items():
                if sid not in agg:
                    agg[sid] = {"session_id": sid, **entry}
        items = list(agg.values())
        items.sort(key=lambda item: str(item.get("last_at") or ""), reverse=True)
        result: list[dict[str, Any]] = []
        for item in items[: max(0, int(limit))]:
            swipes = int(item.get("swipes") or 0)
            likes = int(item.get("likes") or 0)
            item["like_rate"] = round(likes / swipes, 2) if swipes else 0.0
            result.append(item)
        return result

    # ------------------------------------------------------------------- data
    def _read_raw_count(self) -> int:
        """Return the raw CSV data-row count (header excluded)."""
        if not self.csv_path.exists():
            return 0
        try:
            with self.csv_path.open("r", encoding="utf-8", newline="") as fh:
                return sum(1 for _ in csv.DictReader(fh))
        except (OSError, csv.Error, UnicodeDecodeError):
            return 0

    @property
    def count(self) -> int:
        """Number of committed (deduplicated) swipes."""
        return len(self.read_rows())

    def append(self, row: dict[str, Any]) -> None:
        """Append one swipe row (writes header only for a new file)."""
        clean = {col: _fmt(row.get(col)) for col in COLUMNS}
        with self._lock:
            new_file = not self.csv_path.exists() or self.csv_path.stat().st_size == 0
            with self.csv_path.open("a", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=COLUMNS)
                if new_file:
                    writer.writeheader()
                writer.writerow(clean)
            tid = _to_int(clean["track_id"])
            if tid is not None:
                self._seen.add(tid)
                self._persist_seen()
            self._raw_count += 1
            if self._raw_count % 25 == 0:
                self._backup("append")

    def read_rows(self) -> list[dict[str, Any]]:
        """All rows, deduplicated by track_id (last swipe wins)."""
        with self._lock:
            if not self.csv_path.exists():
                return []
            try:
                with self.csv_path.open("r", encoding="utf-8", newline="") as fh:
                    raw_rows = list(csv.DictReader(fh))
            except (OSError, csv.Error, UnicodeDecodeError):
                return []
        latest: dict[int, dict[str, Any]] = {}
        order: list[int] = []
        for raw in raw_rows:
            row = _coerce_row(raw)
            tid = row.get("track_id")
            if tid is None:
                continue
            if tid not in latest:
                order.append(tid)
            latest[tid] = row
        return [latest[tid] for tid in order]

    def stats(self) -> dict[str, Any]:
        """Counts plus the most liked genres/artists."""
        rows = self.read_rows()
        likes = [r for r in rows if r.get("decision") == 1]
        genres = Counter(r["genre"] for r in likes if r.get("genre") and r["genre"] != "unknown")
        artists = Counter(r["artist"] for r in likes if r.get("artist"))
        return {
            "likes": len(likes),
            "dislikes": len(rows) - len(likes),
            "total": len(rows),
            "top_genres": [{"genre": g, "count": c} for g, c in genres.most_common(5)],
            "top_artists": [{"artist": a, "count": c} for a, c in artists.most_common(5)],
        }

    def snapshot_rows(self) -> list[dict[str, Any]]:
        """Consistent read for training (deduplicated rows under the lock)."""
        return self.read_rows()

    def undo(self) -> dict[str, str] | None:
        """Remove the last CSV row atomically, then unmark that track."""
        with self._lock:
            if not self.csv_path.exists():
                return None
            try:
                with self.csv_path.open("r", encoding="utf-8", newline="") as fh:
                    rows = list(csv.reader(fh))
            except (OSError, csv.Error, UnicodeDecodeError):
                return None
            if len(rows) < 2:
                return None
            header, body = rows[0], rows[1:]
            last = body.pop()
            try:
                tid_index = header.index("track_id")
            except ValueError:
                tid_index = 2
            backup = self._backup("undo")
            tmp = self.csv_path.with_name(self.csv_path.name + ".tmp")
            try:
                with tmp.open("w", encoding="utf-8", newline="") as fh:
                    writer = csv.writer(fh)
                    writer.writerow(header)
                    writer.writerows(body)
                os.replace(tmp, self.csv_path)
            except OSError:
                return None
            expected = len(body)
            actual = self._read_raw_count()
            if actual != expected:
                if backup is not None:
                    try:
                        shutil.copy2(backup, self.csv_path)
                    except OSError:
                        pass
                self._raw_count = self._read_raw_count()
                log.warning(
                    "undo verification failed: expected %d rows, found %d; restored backup %s",
                    expected,
                    actual,
                    backup,
                )
                return None
            undone = _to_int(last[tid_index]) if len(last) > tid_index else None
            if undone is not None:
                self._seen.discard(undone)
                if any(len(r) > tid_index and _to_int(r[tid_index]) == undone for r in body):
                    self._seen.add(undone)
            self._persist_seen()
            self._raw_count = len(body)
            return dict(zip(header, last))
