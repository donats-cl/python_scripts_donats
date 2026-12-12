"""Central configuration for the Music Tinder app."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"

CSV_PATH = DATA_DIR / "swipes.csv"
SEEN_PATH = DATA_DIR / "seen.json"
MODEL_PATH = MODELS_DIR / "taste.joblib"

EPSILON = 0.25
SESSION_GAP_MIN = 120  # reuse the newest swipe session if active this recently
RETRAIN_EVERY = 20
POOL_TARGET = 120
MIN_MODEL_ROWS = 30
MIN_TRAIN_ROWS = 20

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))

DEEZER_BASE = "https://api.deezer.com"
REQUEST_TIMEOUT = 10
REQUESTS_PER_SECOND = 8.0
