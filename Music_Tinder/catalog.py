"""Deezer client, feature extraction and the candidate pool."""
from __future__ import annotations

import logging
import threading
import time
from collections import Counter, deque
from typing import Any

import requests

import config

log = logging.getLogger(__name__)

Track = dict[str, Any]

GENRES: dict[int, str] = {
    132: "pop",
    116: "rap",
    152: "rock",
    165: "rnb",
    106: "electro",
    466: "folk",
    144: "reggae",
    129: "jazz",
    98: "classical",
    464: "metal",
    169: "soul",
    95: "kids",
}

SEARCH_QUERIES: list[str] = [
    "top hits",
    "new music",
    "best songs",
    "party hits",
    "love songs",
    "hip hop hits",
    "rock classics",
    "chill music",
    "dance hits",
    "acoustic songs",
]


class DeezerError(RuntimeError):
    """Raised when Deezer cannot be reached after a retry."""


class _Throttle:
    """Paces request starts globally to at most `rate` per second."""

    def __init__(self, rate: float) -> None:
        self._interval = 1.0 / max(rate, 0.1)
        self._lock = threading.Lock()
        self._next_at = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            if self._next_at > now:
                time.sleep(self._next_at - now)
                now = self._next_at
            self._next_at = max(now, self._next_at) + self._interval


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _year(value: Any) -> int | None:
    if not isinstance(value, str) or len(value) < 4 or not value[:4].isdigit():
        return None
    return int(value[:4])


class DeezerClient:
    """Minimal public Deezer API client with caches, retries and throttling."""

    def __init__(
        self,
        base: str = config.DEEZER_BASE,
        timeout: int = config.REQUEST_TIMEOUT,
        rate: float = config.REQUESTS_PER_SECOND,
    ) -> None:
        self.base = base.rstrip("/")
        self.timeout = timeout
        self._throttle = _Throttle(rate)
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "MusicTinder/1.0 (local demo)"})
        self._lock = threading.Lock()
        self._artists: dict[int, dict[str, Any] | None] = {}
        self._albums: dict[int, dict[str, Any] | None] = {}
        self._related: dict[int, list[dict[str, Any]]] = {}

    def get(self, path: str, **params: Any) -> dict[str, Any] | None:
        """GET a Deezer path; retries once, backs off on 429/403, returns None on 404."""
        url = f"{self.base}/{path.lstrip('/')}"
        for attempt in (0, 1):
            self._throttle.wait()
            try:
                response = self._session.get(url, params=params or None, timeout=self.timeout)
            except requests.RequestException as exc:
                if attempt:
                    raise DeezerError(f"network error: {exc}") from exc
                continue
            if response.status_code in (429, 403):
                time.sleep(1.5 * (attempt + 1))
                if attempt:
                    raise DeezerError(f"Deezer refused the request (HTTP {response.status_code})")
                continue
            if response.status_code >= 500:
                if attempt:
                    raise DeezerError(f"Deezer server error (HTTP {response.status_code})")
                time.sleep(0.5)
                continue
            if response.status_code != 200:
                return None
            try:
                data = response.json()
            except ValueError:
                if attempt:
                    raise DeezerError("invalid JSON from Deezer")
                continue
            if isinstance(data, dict) and data.get("error"):
                error = data.get("error")
                code = error.get("code") if isinstance(error, dict) else None
                if code == 4:  # quota exceeded
                    time.sleep(1.0 * (attempt + 1))
                    if attempt:
                        raise DeezerError("Deezer quota exceeded")
                    continue
                return None
            return data if isinstance(data, dict) else None
        return None

    def _items(self, path: str, **params: Any) -> list[dict[str, Any]]:
        data = self.get(path, **params)
        items = (data or {}).get("data")
        return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []

    def artist(self, artist_id: int) -> dict[str, Any] | None:
        if not artist_id:
            return None
        with self._lock:
            if artist_id in self._artists:
                return self._artists[artist_id]
        data = self.get(f"artist/{artist_id}")
        with self._lock:
            self._artists[artist_id] = data
        return data

    def album(self, album_id: int) -> dict[str, Any] | None:
        if not album_id:
            return None
        with self._lock:
            if album_id in self._albums:
                return self._albums[album_id]
        data = self.get(f"album/{album_id}")
        with self._lock:
            self._albums[album_id] = data
        return data

    def chart(self, genre_id: int | None = None, limit: int = 100, index: int = 0) -> list[dict[str, Any]]:
        """Global (genre_id=None) or per-genre Deezer chart tracks."""
        bucket = "0" if genre_id is None else str(genre_id)
        return self._items(f"chart/{bucket}/tracks", limit=limit, index=index)

    def search(self, query: str, limit: int = 50, index: int = 0) -> list[dict[str, Any]]:
        return self._items("search", q=query, limit=limit, index=index)

    def artist_top(self, artist_id: int, limit: int = 10) -> list[dict[str, Any]]:
        return self._items(f"artist/{artist_id}/top", limit=limit)

    def artist_related(self, artist_id: int) -> list[dict[str, Any]]:
        with self._lock:
            if artist_id in self._related:
                return self._related[artist_id]
        related = self._items(f"artist/{artist_id}/related")
        with self._lock:
            self._related[artist_id] = related
        return related


def normalize_track(raw: dict[str, Any], genre_hint: str | None, position: int) -> Track:
    """Convert a Deezer track object into our flat feature record."""
    artist = raw.get("artist") if isinstance(raw.get("artist"), dict) else {}
    album = raw.get("album") if isinstance(raw.get("album"), dict) else {}
    return {
        "track_id": int(raw["id"]),
        "title": str(raw.get("title") or ""),
        "artist": str(artist.get("name") or ""),
        "artist_id": _as_int(artist.get("id")) or 0,
        "album": str(album.get("title") or ""),
        "album_id": _as_int(album.get("id")) or 0,
        "cover_url": str(album.get("cover_medium") or ""),
        "preview_url": raw.get("preview") or None,
        "duration_sec": float(raw.get("duration") or 0),
        "release_year": None,
        "rank": float(raw.get("rank") or 0),
        "explicit": 1 if raw.get("explicit_lyrics") else 0,
        "genre": genre_hint or "unknown",
        "nb_fan": None,
        "n_genres": None,
        "artist_track_count_in_pool": 1,
        "position_in_source": int(position),
        "ready": False,
        "_genre_hint": genre_hint,
    }


class Pool:
    """Candidate pool enriched in the background with artist/album features."""

    def __init__(self, client: DeezerClient, target: int = config.POOL_TARGET) -> None:
        self.client = client
        self.target = target
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._tracks: dict[int, Track] = {}
        self._queue: deque[Track] = deque()
        self._queued: set[int] = set()
        self._artist_counts: Counter[int] = Counter()
        self._related_done: set[int] = set()
        self._refresh_lock = threading.Lock()
        self._query_i = 0
        self._genre_i = 0
        self._error: str | None = None
        threading.Thread(target=self._enrich_loop, name="pool-enrich", daemon=True).start()

    # ------------------------------------------------------------- properties
    @property
    def size(self) -> int:
        with self._lock:
            return len(self._tracks)

    @property
    def ready_count(self) -> int:
        with self._lock:
            return sum(1 for rec in self._tracks.values() if rec["ready"])

    @property
    def error(self) -> str | None:
        with self._lock:
            return self._error

    def set_error(self, message: str) -> None:
        with self._cond:
            self._error = message
            self._cond.notify_all()

    def get(self, track_id: int) -> Track | None:
        with self._lock:
            return self._tracks.get(track_id)

    def public(self, rec: Track) -> Track:
        """Copy of a pool record with fresh pool-relative counts."""
        with self._lock:
            out = {k: v for k, v in rec.items() if k != "ready" and not k.startswith("_")}
            out["artist_track_count_in_pool"] = self._artist_counts.get(rec["artist_id"], 1)
            return out

    # ------------------------------------------------------------------ adding
    def add(
        self, raw: dict[str, Any], genre_hint: str | None = None, position: int = 0, seen: set[int] | None = None
    ) -> bool:
        """Add a raw Deezer track to the pool and enrichment queue."""
        try:
            track_id = int(raw["id"])
        except (KeyError, TypeError, ValueError):
            return False
        with self._cond:
            if track_id in self._tracks or track_id in self._queued:
                return False
            if seen is not None and track_id in seen:
                return False
            unseen = len(self._tracks) if seen is None else sum(1 for tid in self._tracks if tid not in seen)
            if unseen >= self.target * 6:
                return False
            rec = normalize_track(raw, genre_hint, position)
            self._tracks[track_id] = rec
            self._artist_counts[rec["artist_id"]] += 1
            self._queued.add(track_id)
            self._queue.append(rec)
            if self._error and self._error.startswith("pool exhausted"):
                self._error = None
            self._cond.notify()
        return True

    def _enrich_loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue:
                    self._cond.wait()
                rec = self._queue.popleft()
            try:
                self._enrich(rec)
            except Exception as exc:  # noqa: BLE001 - enrichment must never kill the worker
                log.debug("enrichment failed for %s: %s", rec.get("track_id"), exc)
                self._finish(rec, {})

    def _enrich(self, rec: Track) -> None:
        feats: dict[str, Any] = {}
        artist = self.client.artist(rec["artist_id"])
        if artist:
            feats["nb_fan"] = _as_int(artist.get("nb_fan"))
            if artist.get("name"):
                feats["artist"] = str(artist["name"])
        album = self.client.album(rec["album_id"])
        if album:
            genres = album.get("genres")
            if isinstance(genres, dict):
                genres = genres.get("data")
            if isinstance(genres, list):
                feats["n_genres"] = len(genres)
                names = [g.get("name") for g in genres if isinstance(g, dict) and g.get("name")]
                if names:
                    feats["genre"] = str(names[0])
            year = _year(album.get("release_date"))
            if year:
                feats["release_year"] = year
            if album.get("title"):
                feats["album"] = str(album["title"])
        self._finish(rec, feats)

    def _finish(self, rec: Track, feats: dict[str, Any]) -> None:
        with self._cond:
            rec.update(feats)
            rec["ready"] = True
            self._queued.discard(rec["track_id"])
            self._cond.notify_all()

    # ------------------------------------------------------------------- reads
    def ensure_ready(self, seen: set[int], need: int = 1, timeout: float = 8.0) -> list[Track]:
        """Wait up to `timeout` for at least `need` unseen enriched tracks."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                ready = [r for r in self._tracks.values() if r["ready"] and r["track_id"] not in seen]
                if len(ready) >= need:
                    return ready
                if self._error and not ready:
                    return []
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return ready
                self._cond.wait(min(remaining, 0.5))

    def unseen_count(self, seen: set[int]) -> int:
        with self._lock:
            return sum(1 for r in self._tracks.values() if r["ready"] and r["track_id"] not in seen)

    # ------------------------------------------------------------------ filling
    def fill_initial(self) -> None:
        """Seed the pool from the global chart, then genre charts up to target."""
        try:
            for position, raw in enumerate(self.client.chart(None, limit=100)):
                self.add(raw, None, position)
            for genre_id, genre_name in GENRES.items():
                remaining = self.target - self.size
                if remaining <= 0:
                    break
                for position, raw in enumerate(self.client.chart(genre_id, limit=min(50, remaining))):
                    self.add(raw, genre_name, position)
        except DeezerError as exc:
            log.warning("initial pool fill failed: %s", exc)
            self.set_error(str(exc))
        except Exception as exc:  # noqa: BLE001
            log.exception("unexpected pool fill failure")
            self.set_error(str(exc))

    def refresh_async(self, seen: set[int]) -> None:
        """Fetch extra candidates in the background when fewer than 10 are unseen."""
        if self.unseen_count(seen) >= 10:
            return
        threading.Thread(target=self.refresh, args=(set(seen),), name="pool-refresh", daemon=True).start()

    def refresh(self, seen: set[int]) -> None:
        """Rotate searches and genre charts to add unseen tracks."""
        if not self._refresh_lock.acquire(blocking=False):
            return
        try:
            query = SEARCH_QUERIES[self._query_i % len(SEARCH_QUERIES)]
            index = (self._query_i // len(SEARCH_QUERIES)) * 50
            self._query_i += 1
            for position, raw in enumerate(self.client.search(query, limit=50, index=index)):
                self.add(raw, None, position, seen)
            genre_ids = list(GENRES)
            genre_id = genre_ids[self._genre_i % len(genre_ids)]
            self._genre_i += 1
            for position, raw in enumerate(self.client.chart(genre_id, limit=50)):
                self.add(raw, GENRES[genre_id], position, seen)
            with self._lock:
                exhausted = bool(self._tracks) and all(tid in seen for tid in self._tracks)
            if exhausted:
                self.set_error(f"pool exhausted: {len(seen)} seen tracks")
        except DeezerError as exc:
            log.warning("pool refresh failed: %s", exc)
        finally:
            self._refresh_lock.release()

    # ----------------------------------------------------------------- related
    def add_related_async(self, artist_id: int) -> None:
        """Queue top tracks of related artists after a like (once per artist)."""
        with self._lock:
            if artist_id in self._related_done:
                return
        threading.Thread(target=self._add_related, args=(artist_id,), name="pool-related", daemon=True).start()

    def _add_related(self, artist_id: int) -> None:
        try:
            related = self.client.artist_related(artist_id)[:5]
        except DeezerError as exc:
            log.debug("related lookup failed for %s: %s", artist_id, exc)
            return
        with self._lock:
            self._related_done.add(artist_id)
        for artist in related:
            related_id = _as_int(artist.get("id"))
            if not related_id:
                continue
            try:
                top = self.client.artist_top(related_id, limit=10)
            except DeezerError:
                continue
            for position, raw in enumerate(top):
                self.add(raw, None, position)
