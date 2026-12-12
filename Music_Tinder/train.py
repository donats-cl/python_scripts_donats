"""Taste model: sklearn pipeline, cross-validation, CLI training entry point."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import KFold, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

import config

NUMERIC_FEATURES: list[str] = [
    "duration_sec",
    "release_year",
    "rank",
    "nb_fan",
    "n_genres",
    "explicit",
    "artist_track_count_in_pool",
    "position_in_source",
]
CATEGORICAL_FEATURES: list[str] = ["genre"]
FEATURE_COLUMNS: list[str] = NUMERIC_FEATURES + CATEGORICAL_FEATURES


def build_pipeline() -> Pipeline:
    """Fresh sklearn pipeline used by both training and background retraining."""
    numeric = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scaler", StandardScaler()),
        ]
    )
    prep = ColumnTransformer(
        [
            ("num", numeric, NUMERIC_FEATURES),
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL_FEATURES),
        ]
    )
    return Pipeline(
        [
            ("prep", prep),
            ("clf", LogisticRegression(max_iter=1000, class_weight="balanced")),
        ]
    )


def records_to_frame(records: Iterable[dict[str, Any]]) -> pd.DataFrame:
    """Build a model-ready feature frame from pool/CSV record dicts."""
    rows = [{col: record.get(col) for col in FEATURE_COLUMNS} for record in records]
    frame = pd.DataFrame(rows, columns=FEATURE_COLUMNS)
    for col in NUMERIC_FEATURES:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame["genre"] = frame["genre"].fillna("unknown").astype(str)
    return frame


def load_dataset(path: Path | str = config.CSV_PATH) -> pd.DataFrame:
    """Load the swipe CSV, dedupe by track_id (last swipe wins) and coerce types."""
    path = Path(path)
    empty = pd.DataFrame(columns=FEATURE_COLUMNS + ["decision"])
    if not path.exists():
        return empty
    try:
        frame = pd.read_csv(path, encoding="utf-8")
    except (
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
        OSError,
        UnicodeDecodeError,
    ):
        return empty
    if (
        frame.empty
        or "track_id" not in frame.columns
        or "decision" not in frame.columns
    ):
        return empty
    frame = frame.dropna(subset=["track_id", "decision"])
    frame = frame.drop_duplicates("track_id", keep="last")
    frame["decision"] = pd.to_numeric(frame["decision"], errors="coerce")
    frame = frame[frame["decision"].isin([0, 1])].copy()
    frame["decision"] = frame["decision"].astype(int)
    for col in NUMERIC_FEATURES:
        if col not in frame.columns:
            frame[col] = np.nan
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    if "genre" not in frame.columns:
        frame["genre"] = "unknown"
    frame["genre"] = frame["genre"].fillna("unknown").astype(str)
    return frame.reset_index(drop=True)


def build_xy(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Split a dataset frame into features and the like/dislike label."""
    features = records_to_frame(frame.to_dict("records"))
    labels = frame["decision"].astype(int).reset_index(drop=True)
    return features, labels


def evaluate_pipeline(frame: pd.DataFrame, max_splits: int = 5) -> dict[str, float]:
    """Cross-validated accuracy/precision/recall/f1/roc_auc (empty if too little data)."""
    features, labels = build_xy(frame)
    n_rows = len(labels)
    if n_rows < config.MIN_TRAIN_ROWS or labels.nunique() < 2:
        return {}
    min_class = int(labels.value_counts().min())
    if min_class >= 2:
        splits = max(2, min(max_splits, min_class))
        cv = StratifiedKFold(n_splits=splits, shuffle=True, random_state=42)
    else:
        splits = max(2, min(max_splits, n_rows))
        cv = KFold(n_splits=splits, shuffle=True, random_state=42)

    collected: dict[str, list[float]] = {
        "accuracy": [],
        "precision": [],
        "recall": [],
        "f1": [],
        "roc_auc": [],
    }
    for train_idx, test_idx in cv.split(features, labels):
        train_truth = labels.iloc[train_idx]
        if train_truth.nunique() < 2:
            continue  # logistic regression needs both classes in the training fold
        pipeline = build_pipeline()
        pipeline.fit(features.iloc[train_idx], train_truth)
        predicted = pipeline.predict(features.iloc[test_idx])
        truth = labels.iloc[test_idx]
        collected["accuracy"].append(accuracy_score(truth, predicted))
        collected["precision"].append(
            precision_score(truth, predicted, zero_division=0)
        )
        collected["recall"].append(recall_score(truth, predicted, zero_division=0))
        collected["f1"].append(f1_score(truth, predicted, zero_division=0))
        if truth.nunique() > 1:
            try:
                probabilities = pipeline.predict_proba(features.iloc[test_idx])[:, 1]
                collected["roc_auc"].append(roc_auc_score(truth, probabilities))
            except (ValueError, IndexError):
                pass
    return {
        name: float(np.mean(values)) for name, values in collected.items() if values
    }


def top_features(pipeline: Pipeline, limit: int = 12) -> list[tuple[str, float]]:
    """Largest logistic-regression coefficients with their expanded names."""
    try:
        prep = pipeline.named_steps["prep"]
        classifier = pipeline.named_steps["clf"]
        names = [str(name) for name in prep.get_feature_names_out()]
        coefficients = np.asarray(classifier.coef_)[0]
    except (KeyError, AttributeError, ValueError, IndexError):
        return []
    order = np.argsort(np.abs(coefficients))[::-1][:limit]
    return [(names[i], float(coefficients[i])) for i in order if i < len(names)]


def fit_and_save(
    frame: pd.DataFrame,
    path: Path | str = config.MODEL_PATH,
    evaluate: bool = True,
) -> dict[str, Any] | None:
    """Fit on all rows and persist the joblib bundle; None if data is unusable."""
    if len(frame) < config.MIN_TRAIN_ROWS or frame["decision"].nunique() < 2:
        return None
    metrics = evaluate_pipeline(frame) if evaluate else {}
    features, labels = build_xy(frame)
    pipeline = build_pipeline()
    pipeline.fit(features, labels)
    bundle: dict[str, Any] = {
        "pipeline": pipeline,
        "feature_columns": FEATURE_COLUMNS,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_rows": int(len(frame)),
        "cv_accuracy": metrics.get("accuracy"),
    }
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, target)
    return bundle


def main() -> int:
    """CLI: evaluate on the swipe CSV, fit, save the bundle, show top features."""
    frame = load_dataset(config.CSV_PATH)
    likes = int((frame["decision"] == 1).sum()) if len(frame) else 0
    dislikes = len(frame) - likes
    print(
        f"Loaded {len(frame)} labeled swipes ({likes} likes / {dislikes} dislikes) from {config.CSV_PATH}"
    )
    if len(frame) < config.MIN_TRAIN_ROWS:
        print(
            f"not enough data: need at least {config.MIN_TRAIN_ROWS} labeled swipes, have {len(frame)}."
        )
        return 0
    if frame["decision"].nunique() < 2:
        print("not enough data: need both likes and dislikes to train a model.")
        return 0

    metrics = evaluate_pipeline(frame)
    if metrics:
        for name in ("accuracy", "precision", "recall", "f1", "roc_auc"):
            if name in metrics:
                print(f"CV {name:9s}: {metrics[name]:.3f}")
    else:
        print("not enough data for cross-validation.")

    bundle = fit_and_save(frame, config.MODEL_PATH, evaluate=False)
    if bundle is None:
        print("training failed: not enough usable rows.")
        return 1
    print(
        f"Model saved to {config.MODEL_PATH} ({bundle['n_rows']} rows, trained_at={bundle['trained_at']})"
    )
    print("Top features (logistic-regression coefficients):")
    for name, weight in top_features(bundle["pipeline"]):
        print(f"  {name:38s} {weight:+.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
