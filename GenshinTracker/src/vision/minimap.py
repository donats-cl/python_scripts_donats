"""Locate the player on the Genshin map from the minimap using ORB matching."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from src.geo import px_to_world

MIN_INLIERS = 10
MAX_MATCH_DIST = 50
SCALE_MIN = 0.25
SCALE_MAX = 1.5

TILE_SIZE = 256
MISSING_TILE_VALUE = 60
MAX_TILE_CACHE = 256


@dataclass
class MinimapConfig:
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)


class MinimapLocator:
    def __init__(self, client: Any, meta: Any, cfg: MinimapConfig):
        self._client = client
        self._meta = meta
        self._cfg = cfg
        self._tile_cache: dict[tuple[int, int], np.ndarray] = {}
        self._sct = None

    # -- screen capture -------------------------------------------------

    def capture(self) -> np.ndarray:
        try:
            import mss

            if self._sct is None:
                self._sct = mss.mss()
            monitor = self._sct.monitors[1]
            shot = self._sct.grab(monitor)
            frame = np.asarray(shot, dtype=np.uint8)[:, :, :3]
            return np.ascontiguousarray(frame)
        except Exception as exc:
            raise RuntimeError(f"mss screen capture failed: {exc}") from exc

    # -- minimap preprocessing / matching -------------------------------

    @staticmethod
    def _prep_minimap(minimap_bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        h, w = minimap_bgr.shape[:2]
        side = min(w, h)
        x0 = (w - side) // 2
        y0 = (h - side) // 2
        crop = minimap_bgr[y0 : y0 + side, x0 : x0 + side]
        if crop.ndim == 3:
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        else:
            gray = crop.copy()
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        gray = clahe.apply(gray)
        mask = np.zeros((side, side), dtype=np.uint8)
        radius = 0.92 * side / 2.0
        cv2.circle(mask, (side // 2, side // 2), int(round(radius)), 255, thickness=-1)
        return gray, mask

    def match(
        self, patch_gray: np.ndarray, minimap_bgr: np.ndarray
    ) -> tuple[float, float, float] | None:
        mini_gray, mask = self._prep_minimap(minimap_bgr)
        orb = cv2.ORB_create(nfeatures=3000, scaleFactor=1.2, nlevels=8)
        kp_patch, des_patch = orb.detectAndCompute(patch_gray, None)
        kp_mini, des_mini = orb.detectAndCompute(mini_gray, mask)
        if des_patch is None or des_mini is None:
            return None
        if len(kp_patch) < MIN_INLIERS or len(kp_mini) < MIN_INLIERS:
            return None
        matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        matches = [
            m for m in matcher.match(des_mini, des_patch) if m.distance < MAX_MATCH_DIST
        ]
        if len(matches) < MIN_INLIERS:
            return None
        src = np.float32([kp_mini[m.queryIdx].pt for m in matches]).reshape(-1, 1, 2)
        dst = np.float32([kp_patch[m.trainIdx].pt for m in matches]).reshape(-1, 1, 2)
        M, _ = cv2.estimateAffinePartial2D(
            src, dst, method=cv2.RANSAC, ransacReprojThreshold=5.0
        )
        if M is None:
            return None
        scale = float(np.sqrt(M[0, 0] ** 2 + M[1, 0] ** 2))
        # M maps minimap px -> patch px, so the minimap/screen ratio is 1/scale.
        if not (
            SCALE_MIN <= scale <= SCALE_MAX
            or SCALE_MIN <= 1.0 / scale <= SCALE_MAX
        ):
            return None
        src_pts = src.reshape(-1, 2)
        dst_pts = dst.reshape(-1, 2)
        projected = src_pts @ M[:, :2].T + M[:, 2]
        err = np.linalg.norm(projected - dst_pts, axis=1)
        inliers = int(np.count_nonzero(err <= 5.0))
        if inliers < MIN_INLIERS:
            return None
        mh, mw = mini_gray.shape[:2]
        center = M[:, :2] @ np.array([mw / 2.0, mh / 2.0]) + M[:, 2]
        return (float(center[0]), float(center[1]), float(inliers))

    # -- world map patches ----------------------------------------------

    def _tile(self, tx: int, ty: int) -> np.ndarray | None:
        key = (tx, ty)
        if key in self._tile_cache:
            return self._tile_cache[key]
        data = self._client.fetch_tile(0, tx, ty)
        gray = None
        if data:
            arr = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            if arr is not None and arr.size > 0:
                gray = arr
        if gray is not None:
            if len(self._tile_cache) >= MAX_TILE_CACHE:
                self._tile_cache.clear()
            self._tile_cache[key] = gray
        return gray

    def get_patch(self, cx: float, cy: float, half: int = 512) -> np.ndarray | None:
        origin = self._meta.origin
        px0 = int(cx + origin[0]) - half
        py0 = int(cy + origin[1]) - half
        size = 2 * half
        patch = np.full((size, size), MISSING_TILE_VALUE, dtype=np.uint8)
        tx0 = px0 // TILE_SIZE
        ty0 = py0 // TILE_SIZE
        tx1 = (px0 + size - 1) // TILE_SIZE
        ty1 = (py0 + size - 1) // TILE_SIZE
        total = (tx1 - tx0 + 1) * (ty1 - ty0 + 1)
        decoded = 0
        center_ok = False
        cxi = (px0 + half) // TILE_SIZE
        cyi = (py0 + half) // TILE_SIZE
        for ty in range(ty0, ty1 + 1):
            for tx in range(tx0, tx1 + 1):
                tile = self._tile(tx, ty)
                if tile is None:
                    continue
                decoded += 1
                if tx == cxi and ty == cyi:
                    center_ok = True
                th, tw = tile.shape[:2]
                tile_px = tx * TILE_SIZE
                tile_py = ty * TILE_SIZE
                # patch region [px0, px0+size) x [py0, py0+size) in map px
                ix0 = max(px0, tile_px)
                iy0 = max(py0, tile_py)
                ix1 = min(px0 + size, tile_px + tw)
                iy1 = min(py0 + size, tile_py + th)
                if ix0 >= ix1 or iy0 >= iy1:
                    continue
                patch[iy0 - py0 : iy1 - py0, ix0 - px0 : ix1 - px0] = tile[
                    iy0 - tile_py : iy1 - tile_py, ix0 - tile_px : ix1 - tile_px
                ]
        if not center_ok and decoded < max(1, int(0.25 * total)):
            return None
        return patch

    def locate(
        self, frame_bgr: np.ndarray, last_pos: tuple[float, float], half: int = 512
    ) -> tuple[float, float, float] | None:
        x, y, w, h = self._cfg.rect
        minimap = frame_bgr[y : y + h, x : x + w]
        if minimap.size == 0:
            return None
        patch = self.get_patch(last_pos[0], last_pos[1], half)
        if patch is None:
            return None
        res = self.match(patch, minimap)
        if res is None:
            return None
        cx, cy, score = res
        origin = self._meta.origin
        px0 = int(last_pos[0] + origin[0]) - half
        py0 = int(last_pos[1] + origin[1]) - half
        wx, wy = px_to_world(px0 + cx, py0 + cy, origin)
        return (wx, wy, score)

    def close(self) -> None:
        if self._sct is not None:
            try:
                self._sct.close()
            except Exception:
                pass
            self._sct = None
