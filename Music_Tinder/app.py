"""FastAPI app and uvicorn entry point: run with `python app.py`."""
from __future__ import annotations

import logging
import random
import threading
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
import uvicorn
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

import config
from catalog import DeezerClient, DeezerError, Pool
from recommender import Recommender
from store import Store

log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

_SERVED_LIMIT = 50
_served: OrderedDict[int, tuple[float | None, str]] = OrderedDict()
_served_lock = threading.Lock()

_preview_cache: dict[int, str] = {}
_preview_cache_lock = threading.Lock()


def _record_served(cards: list[dict[str, Any]]) -> None:
    """Track recently served cards so swipes can trust the original score/source."""
    with _served_lock:
        for card in cards:
            track_id = int(card["track_id"])
            _served[track_id] = (card.get("model_score"), card.get("pick_source") or "cold")
            _served.move_to_end(track_id)
        while len(_served) > _SERVED_LIMIT:
            _served.popitem(last=False)


def _parse_exclude(raw: str | None) -> set[int]:
    """Parse a comma-separated list of track ids to exclude from a card batch."""
    ids: set[int] = set()
    for part in (raw or "").split(","):
        part = part.strip()
        if part:
            try:
                ids.add(int(part))
            except ValueError:
                continue
    return ids


def _resolve_preview(state: AppState, track_id: int, refresh: bool) -> str | None:
    """Return a preview URL: pool record first, else a cached/fresh Deezer /track lookup."""
    if not refresh:
        record = state.pool.get(track_id)
        if record and record.get("preview_url"):
            return str(record["preview_url"])
        with _preview_cache_lock:
            cached = _preview_cache.get(track_id)
        if cached:
            return cached
    try:
        data = state.client.get(f"track/{track_id}")
    except DeezerError:
        data = None
    url = (data or {}).get("preview") or None
    if url:
        with _preview_cache_lock:
            _preview_cache[track_id] = str(url)
        return str(url)
    return None


def _iter_upstream(upstream: requests.Response):
    """Yield upstream bytes and always release the connection."""
    try:
        for chunk in upstream.iter_content(chunk_size=8192):
            if chunk:
                yield chunk
    finally:
        upstream.close()


class AppState:
    """Runtime state created at startup (importing this module has no side effects)."""

    def __init__(self) -> None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
        self.store = Store()
        self.session_id = self._resume_or_new_session()
        self.store.start_session(self.session_id)
        self.client = DeezerClient()
        self.pool = Pool(self.client)
        self.recommender = Recommender(store=self.store)
        self.rng = random.Random()
        threading.Thread(target=self._warm_up, name="pool-init", daemon=True).start()

    def _resume_or_new_session(self) -> str:
        """Reuse the newest session if it was active recently, else mint one."""
        recent = self.store.list_sessions(limit=1)
        if recent:
            last_at = recent[0].get("last_at")
            try:
                last = datetime.fromisoformat(str(last_at))
            except (TypeError, ValueError):
                last = None
            if last is not None:
                if last.tzinfo is None:
                    last = last.replace(tzinfo=timezone.utc)
                gap = datetime.now(timezone.utc) - last
                if gap < timedelta(minutes=config.SESSION_GAP_MIN):
                    return str(recent[0]["session_id"])
        return uuid.uuid4().hex[:12]

    def _warm_up(self) -> None:
        try:
            self.pool.fill_initial()
        except Exception as exc:  # noqa: BLE001 - app must start even when Deezer is down
            log.warning("pool warm-up failed: %s", exc)
            self.pool.set_error(str(exc))


_state: AppState | None = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _state
    _state = AppState()
    try:
        yield
    finally:
        _state = None


app = FastAPI(title="Music Tinder", version="1.0", lifespan=lifespan)


def get_state() -> AppState:
    if _state is None:
        raise HTTPException(status_code=503, detail="app is starting")
    return _state


def _stats(state: AppState) -> dict[str, Any]:
    stats = state.store.stats()
    info = state.recommender.bundle_info()
    stats.update(
        {
            "model_ready": state.recommender.model_ready,
            "accuracy": info.get("cv_accuracy"),
            "trained_at": info.get("trained_at"),
            "model_rows": info.get("n_rows", 0),
            "pool_size": state.pool.size,
            "pool_ready": state.pool.ready_count,
        }
    )
    return stats


def _pick(state: AppState, count: int, exclude: set[int] | None = None) -> list[dict[str, Any]]:
    """Return up to `count` distinct unseen, unserved cards chosen by the recommender."""
    seen = state.store.seen
    with _served_lock:
        skip = seen | set(_served) | set(exclude or ())
    candidates = state.pool.ensure_ready(seen, need=1, timeout=8.0)
    candidates = [c for c in candidates if c["track_id"] not in skip]
    if not candidates:
        detail = state.pool.error or "no candidates yet - Deezer may be unreachable"
        raise HTTPException(status_code=503, detail=detail)
    cards: list[dict[str, Any]] = []
    used: set[int] = set()
    for _ in range(count):
        available = [c for c in candidates if c["track_id"] not in used]
        if not available:
            break
        record, source, score = state.recommender.pick(available, state.rng)
        used.add(record["track_id"])
        track = state.pool.public(record)
        track["pick_source"] = source
        track["model_score"] = score
        cards.append(track)
    if cards:
        probs = state.recommender.score(cards) if state.recommender.model_ready else None
        values = (
            [float(p) for p in probs]
            if probs is not None and len(probs) == len(cards)
            else [None] * len(cards)
        )
        for card, value in zip(cards, values):
            card["like_probability"] = value
            card["model_score"] = value
    _record_served(cards)
    if state.pool.unseen_count(seen) < 10:
        state.pool.refresh_async(seen)
    return cards


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    path = STATIC_DIR / "index.html"
    if not path.exists():
        raise HTTPException(status_code=500, detail="static/index.html is missing")
    return FileResponse(path, media_type="text/html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/api/health")
def health() -> dict[str, Any]:
    state = _state
    if state is None:
        return {"ok": False, "status": "starting"}
    deezer = "ok" if state.pool.ready_count else ("error" if state.pool.error else "loading")
    return {
        "ok": True,
        "status": deezer,
        "deezer": deezer,
        "error": state.pool.error,
        "pool_size": state.pool.size,
        "pool_ready": state.pool.ready_count,
        "model_ready": state.recommender.model_ready,
        "swipes": state.store.count,
        "session_id": state.session_id,
        "sessions_total": state.store.sessions_total,
    }


@app.get("/api/sessions")
def api_sessions(limit: int = 20) -> dict[str, Any]:
    """Swipe-session history, newest first, current session flagged."""
    state = get_state()
    sessions = state.store.list_sessions(max(1, min(200, limit)))
    for item in sessions:
        item["current"] = item.get("session_id") == state.session_id
    return {"current_id": state.session_id, "sessions": sessions}


@app.get("/api/next")
def api_next(exclude: str | None = None) -> dict[str, Any]:
    state = get_state()
    cards = _pick(state, 1, exclude=_parse_exclude(exclude))
    return {"track": cards[0], "stats": _stats(state)}


@app.get("/api/cards")
def api_cards(n: int = 3, exclude: str | None = None) -> dict[str, Any]:
    state = get_state()
    return {"tracks": _pick(state, max(1, min(5, n)), exclude=_parse_exclude(exclude)), "stats": _stats(state)}


@app.get("/api/preview/{track_id}")
def api_preview(track_id: int, refresh: int = 0) -> Response:
    state = get_state()
    url = _resolve_preview(state, track_id, bool(refresh))
    if not url:
        return JSONResponse(
            status_code=502,
            content={"ok": False, "reason": "preview_unavailable", "detail": "no preview for this track"},
        )
    try:
        upstream = requests.get(url, stream=True, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    except requests.RequestException as exc:
        return JSONResponse(
            status_code=502,
            content={"ok": False, "reason": "preview_unavailable", "detail": str(exc)},
        )
    if upstream.status_code != 200:
        upstream.close()
        return JSONResponse(
            status_code=502,
            content={
                "ok": False,
                "reason": "preview_unavailable",
                "detail": f"upstream returned HTTP {upstream.status_code}",
            },
        )
    return StreamingResponse(
        _iter_upstream(upstream),
        media_type="audio/mpeg",
        headers={"Cache-Control": "public, max-age=600", "Accept-Ranges": "none"},
    )


class SwipeIn(BaseModel):
    track_id: int
    decision: int


@app.post("/api/swipe")
def api_swipe(body: SwipeIn) -> dict[str, Any]:
    state = get_state()
    if body.decision not in (0, 1):
        raise HTTPException(status_code=422, detail="decision must be 0 (dislike) or 1 (like)")
    if state.store.is_seen(body.track_id) and any(
        row.get("track_id") == body.track_id for row in state.store.read_rows()
    ):
        return JSONResponse(status_code=409, content={"ok": False, "reason": "already_swiped"})
    record = state.pool.get(body.track_id)
    if record is None:
        return JSONResponse(status_code=404, content={"ok": False, "reason": "unknown_track"})
    track = state.pool.public(record)
    with _served_lock:
        served = _served.pop(body.track_id, None)
    if served is not None:
        model_score, source = served
    else:
        source = "unknown"
        scores = state.recommender.score([record])
        model_score = float(scores[0]) if scores is not None and len(scores) else None
    row = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "session_id": state.session_id,
        "track_id": track["track_id"],
        "title": track.get("title"),
        "artist": track.get("artist"),
        "artist_id": track.get("artist_id"),
        "album": track.get("album"),
        "genre": track.get("genre"),
        "duration_sec": track.get("duration_sec"),
        "release_year": track.get("release_year"),
        "rank": track.get("rank"),
        "nb_fan": track.get("nb_fan"),
        "n_genres": track.get("n_genres"),
        "explicit": track.get("explicit"),
        "artist_track_count_in_pool": track.get("artist_track_count_in_pool"),
        "position_in_source": track.get("position_in_source"),
        "decision": body.decision,
        "source": source,
        "model_score": model_score,
        "preview_url": track.get("preview_url"),
    }
    state.store.append(row)
    state.store.record_swipe(state.session_id, body.decision)
    if body.decision == 1 and track.get("artist_id"):
        state.pool.add_related_async(int(track["artist_id"]))
    state.recommender.maybe_retrain(state.store.count)
    return {"ok": True, "stats": _stats(state)}


@app.get("/api/stats")
def api_stats() -> dict[str, Any]:
    return _stats(get_state())


@app.post("/api/undo")
def api_undo() -> dict[str, Any]:
    state = get_state()
    removed = state.store.undo()
    if removed is None:
        raise HTTPException(status_code=400, detail="nothing to undo")
    track = None
    try:
        track_id = int(str(removed.get("track_id", "")))
    except ValueError:
        track_id = 0
    if track_id:
        record = state.pool.get(track_id)
        if record is not None:
            track = state.pool.public(record)
            source = removed.get("source")
            track["pick_source"] = source if source in {"cold", "explore", "exploit"} else "cold"
            try:
                score = float(str(removed.get("model_score") or ""))
            except ValueError:
                score = None
            track["model_score"] = score
    return {"ok": True, "track": track, "stats": _stats(state)}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    uvicorn.run(app, host=config.HOST, port=config.PORT)
