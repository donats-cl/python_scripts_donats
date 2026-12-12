"""Epsilon-greedy recommender and non-blocking background retraining."""
from __future__ import annotations

import logging
import random
import threading
from pathlib import Path
from typing import Any

import joblib
import numpy as np

import config
from store import Store
from train import FEATURE_COLUMNS, fit_and_save, load_dataset, records_to_frame

log = logging.getLogger(__name__)

Track = dict[str, Any]


class Recommender:
    """Scores candidate tracks with the learned model, with epsilon exploration."""

    def __init__(self, model_path: Path | str = config.MODEL_PATH, store: Store | None = None) -> None:
        self.model_path = Path(model_path)
        self._store = store
        self._lock = threading.RLock()
        self._bundle: dict[str, Any] | None = None
        self._training = False
        self._last_rows = 0
        self._last_attempt = 0
        self.load()

    # ------------------------------------------------------------------ model
    def load(self) -> None:
        """Load the joblib bundle if present and compatible."""
        if not self.model_path.exists():
            return
        try:
            bundle = joblib.load(self.model_path)
        except Exception as exc:  # noqa: BLE001 - a broken model must not block startup
            log.warning("could not load model %s: %s", self.model_path, exc)
            return
        if not isinstance(bundle, dict) or bundle.get("pipeline") is None:
            return
        columns = list(bundle.get("feature_columns") or [])
        if columns and columns != FEATURE_COLUMNS:
            log.warning("model feature columns are outdated; ignoring %s", self.model_path)
            return
        with self._lock:
            self._bundle = bundle
            self._last_rows = int(bundle.get("n_rows") or 0)

    @property
    def model_ready(self) -> bool:
        bundle = self._bundle
        return bool(bundle) and int(bundle.get("n_rows") or 0) >= config.MIN_MODEL_ROWS

    def bundle_info(self) -> dict[str, Any]:
        bundle = self._bundle or {}
        return {
            "trained_at": bundle.get("trained_at"),
            "n_rows": int(bundle.get("n_rows") or 0),
            "cv_accuracy": bundle.get("cv_accuracy"),
        }

    def score(self, records: list[Track]) -> np.ndarray | None:
        """Like-probabilities for candidate records, or None if scoring fails."""
        bundle = self._bundle
        if not bundle or not records:
            return None
        try:
            frame = records_to_frame(records)
            pipeline = bundle["pipeline"]
            probabilities = np.asarray(pipeline.predict_proba(frame))
            classes = [int(c) for c in getattr(pipeline, "classes_", [0, 1])]
            column = classes.index(1) if 1 in classes else probabilities.shape[1] - 1
            return probabilities[:, column]
        except Exception as exc:  # noqa: BLE001 - fall back to exploration
            log.warning("model scoring failed: %s", exc)
            return None

    def pick(self, candidates: list[Track], rng: random.Random) -> tuple[Track, str, float | None]:
        """Pick (record, source, model_score) with epsilon-greedy over top-20 candidates."""
        if not candidates:
            raise ValueError("no candidates to pick from")
        scores = self.score(candidates) if self.model_ready else None
        if scores is not None and len(scores) == len(candidates):
            if rng.random() < config.EPSILON:
                index = rng.randrange(len(candidates))
                return candidates[index], "explore", float(scores[index])
            top = np.argsort(scores)[-min(20, len(candidates)):]
            best = int(top[int(np.argmax(scores[top]))])
            return candidates[best], "exploit", float(scores[best])
        index = rng.randrange(len(candidates))
        return candidates[index], "cold", None

    # --------------------------------------------------------------- retraining
    def maybe_retrain(self, total_rows: int) -> None:
        """Kick off a background retrain when enough new swipes accumulated."""
        if total_rows < config.MIN_TRAIN_ROWS:
            return
        with self._lock:
            if self._training:
                return
            if self._bundle is None:
                due = total_rows - self._last_attempt >= 5
            elif not self.model_ready:
                due = total_rows >= config.MIN_MODEL_ROWS and total_rows - self._last_attempt >= 5
            else:
                due = total_rows - self._last_rows >= config.RETRAIN_EVERY
            if not due:
                return
            self._last_attempt = total_rows
            self._training = True
        threading.Thread(target=self._retrain, args=(total_rows,), name="retrain", daemon=True).start()

    def _retrain(self, total_rows: int) -> None:
        try:
            if self._store is not None:
                rows = [r for r in self._store.snapshot_rows() if r.get("decision") in (0, 1)]
                frame = records_to_frame(rows)
                frame["decision"] = [r["decision"] for r in rows]
            else:
                frame = load_dataset(config.CSV_PATH)
            if len(frame) < config.MIN_TRAIN_ROWS or frame["decision"].nunique() < 2:
                return
            bundle = fit_and_save(frame, self.model_path)
            if bundle:
                with self._lock:
                    self._bundle = bundle
                    self._last_rows = int(bundle["n_rows"])
                log.info("taste model retrained on %s rows", bundle["n_rows"])
        except Exception as exc:  # noqa: BLE001 - never crash a request thread
            log.warning("background retrain failed: %s", exc)
        finally:
            with self._lock:
                self._training = False
