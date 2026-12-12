"""Basemap loading/generation for the minimap matcher."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def load(path: str | Path) -> np.ndarray | None:
    p = Path(path)
    if not p.exists():
        return None
    try:
        with np.load(p) as data:
            img = data["img"]
    except Exception:
        img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return None
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return img.astype(np.uint8, copy=False)


def save(img: np.ndarray, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    np.savez_compressed(p, img=img.astype(np.uint8))
    return p


def from_image(path: str | Path, max_side: int = 4096) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise FileNotFoundError(path)
    h, w = img.shape[:2]
    k = max_side / max(h, w)
    if k < 1:
        img = cv2.resize(img, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
    return cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8)).apply(img)


def synthetic(size: int = 2048, seed: int = 3) -> np.ndarray:
    """Procedural terrain-ish texture: enough uniqueness for template matching."""
    rnd = np.random.default_rng(seed)
    base = rnd.random((size // 8, size // 8)).astype(np.float32)
    img = cv2.resize(base, (size, size), interpolation=cv2.INTER_CUBIC)
    for k in (31, 13, 5):
        img = cv2.GaussianBlur(img, (k, k), 0)
    ridges = np.abs(np.gradient(img)[0]) + np.abs(np.gradient(img)[1])
    img = cv2.normalize(img, None, 0, 200, cv2.NORM_MINMAX)
    ridges = cv2.normalize(ridges, None, 0, 55, cv2.NORM_MINMAX)
    out = np.clip(img + ridges, 0, 255).astype(np.uint8)
    return out
