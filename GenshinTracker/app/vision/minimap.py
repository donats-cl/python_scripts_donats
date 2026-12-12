"""Player localisation from the in-game minimap (image matching, no game memory).

The minimap is a north-up render of the world at a fixed zoom, so a patch cut
from it can be located on a georeferenced basemap. Scale correctness matters:
the patch is resized so that it spans the same number of basemap pixels as the
world area it covers (`patch_meters`).
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class Fix:
    x: float
    y: float
    score: float
    ok: bool = True


def find_minimap_circle(frame: np.ndarray, roi: tuple[int, int, int, int]) -> tuple[int, int, int] | None:
    """Locate the minimap ring inside an ROI (absolute pixel coordinates)."""
    l, t, r, b = roi
    crop = frame[t:b, l:r]
    if crop.size == 0:
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    gray = cv2.medianBlur(gray, 5)
    h, w = gray.shape
    circles = cv2.HoughCircles(
        gray,
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=min(h, w),
        param1=120,
        param2=55,
        minRadius=int(min(h, w) * 0.30),
        maxRadius=int(min(h, w) * 0.52),
    )
    if circles is None:
        return None
    cx, cy, rad = np.round(circles[0][0]).astype(int)
    return (l + int(cx), t + int(cy), int(rad))


def patch_from_circle(frame: np.ndarray, circle: tuple[int, int, int], shrink: float = 0.86) -> np.ndarray:
    cx, cy, rad = circle
    r = max(8, int(rad * shrink))
    x0, y0 = max(0, cx - r), max(0, cy - r)
    x1, y1 = min(frame.shape[1], cx + r), min(frame.shape[0], cy + r)
    return frame[y0:y1, x0:x1]


def prepare(patch_bgr: np.ndarray, size: int) -> tuple[np.ndarray, np.ndarray]:
    """Gray + local contrast, plus a mask that drops the player arrow and the rim."""
    gray = cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2GRAY) if patch_bgr.ndim == 3 else patch_bgr
    gray = cv2.resize(gray, (size, size), interpolation=cv2.INTER_AREA)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(gray)
    mask = np.full((size, size), 255, np.uint8)
    c = size // 2
    cv2.circle(mask, (c, c), int(size * 0.13), 0, -1)  # player arrow
    cv2.circle(mask, (c, c), int(size * 0.47), 0, max(1, size // 40))  # rim / compass
    return gray, mask


class MapMatcher:
    """Finds a minimap patch on a basemap: coarse-to-fine, hint-gated search."""

    MIN_TPL = 12

    def __init__(self, basemap: np.ndarray, box, patch_meters: float = 120.0, max_levels: int = 6):
        img = basemap if basemap.ndim == 2 else cv2.cvtColor(basemap, cv2.COLOR_BGR2GRAY)
        img = np.ascontiguousarray(img.astype(np.uint8))
        self.pyr = [img]
        for _ in range(max_levels - 1):
            if min(self.pyr[-1].shape[:2]) < 256:
                break
            self.pyr.append(cv2.pyrDown(self.pyr[-1]))
        bh, bw = self.pyr[0].shape[:2]
        self.px_per_unit = bw / box.w
        self.tpl_px = int(np.clip(patch_meters * self.px_per_unit, 24, 256))

    @property
    def shape(self) -> tuple[int, int]:
        return self.pyr[0].shape[:2]

    def _match(self, level: int, tpl: np.ndarray, hint, mask=None):
        img = self.pyr[level]
        ih, iw = img.shape[:2]
        th, tw = tpl.shape[:2]
        if th > ih or tw > iw:
            return None
        ox = oy = 0
        if hint is not None:
            margin = max(th, tw) + 4
            ox = max(0, int(hint[0]) - margin)
            oy = max(0, int(hint[1]) - margin)
            img = img[oy : min(ih, int(hint[1]) + margin + th), ox : min(iw, int(hint[0]) + margin + tw)]
            if img.shape[0] < th or img.shape[1] < tw:
                return None
        if mask is not None:
            try:
                res = cv2.matchTemplate(img, tpl, cv2.TM_CCORR_NORMED, mask=mask)
            except cv2.error:
                res = cv2.matchTemplate(img, tpl, cv2.TM_CCOEFF_NORMED)
        else:
            res = cv2.matchTemplate(img, tpl, cv2.TM_CCOEFF_NORMED)
        res = np.nan_to_num(res, nan=-1.0, posinf=-1.0, neginf=-1.0)
        _, score, _, loc = cv2.minMaxLoc(res)
        return (ox + loc[0], oy + loc[1], float(score))

    def _start_level(self) -> int:
        for level in range(len(self.pyr) - 1, 0, -1):
            if self.tpl_px / (2**level) >= self.MIN_TPL:
                return level
        return 0

    def locate(self, patch_bgr: np.ndarray, hint: tuple[int, int] | None = None) -> tuple[int, int, float]:
        gray, mask = prepare(patch_bgr, self.tpl_px)
        start = self._start_level()
        hint_l = (hint[0] >> start, hint[1] >> start) if hint else None
        peak = None
        peak_level = 0
        for level in range(start, -1, -1):
            f = 2**level
            size = max(8, self.tpl_px // f)
            tpl = cv2.resize(gray, (size, size), interpolation=cv2.INTER_AREA)
            m = cv2.resize(mask, (size, size), interpolation=cv2.INTER_NEAREST) if level == 0 else None
            found = self._match(level, tpl, hint_l, m)
            if found is None:
                continue
            peak = found
            peak_level = level
            hint_l = (found[0] * 2, found[1] * 2)
        if peak is None:
            return (0, 0, -1.0)
        scale = 2**peak_level
        tpl_w = max(8, self.tpl_px // scale)
        cx = (peak[0] + tpl_w / 2.0) * scale
        cy = (peak[1] + tpl_w / 2.0) * scale
        return (int(round(cx)), int(round(cy)), peak[2])


class Kalman:
    """Constant-velocity filter for 2D position (world units)."""

    def __init__(self, q: float = 0.5, r: float = 40.0):
        self.kf = cv2.KalmanFilter(4, 2)
        self.kf.measurementMatrix = np.array([[1, 0, 0, 0], [0, 1, 0, 0]], np.float32)
        self.kf.transitionMatrix = np.array(
            [[1, 0, 1, 0], [0, 1, 0, 1], [0, 0, 1, 0], [0, 0, 0, 1]], np.float32
        )
        self.kf.processNoiseCov = np.eye(4, dtype=np.float32) * q
        self.kf.measurementNoiseCov = np.eye(2, dtype=np.float32) * r
        self.kf.errorCovPost = np.eye(4, dtype=np.float32)
        self.ready = False

    def reset(self, x: float, y: float) -> None:
        self.kf.statePost = np.array([[x], [y], [0], [0]], np.float32)
        self.ready = True

    def update(self, x: float, y: float) -> tuple[float, float]:
        if not self.ready:
            self.reset(x, y)
            return x, y
        self.kf.predict()
        out = self.kf.correct(np.array([[x], [y]], np.float32))
        return float(out[0][0]), float(out[1][0])


class MinimapTracker:
    """Frame -> world position, with confidence gating and smoothing."""

    def __init__(self, matcher: MapMatcher, box, min_score: float = 0.45):
        self.matcher = matcher
        self.box = box
        self.min_score = min_score
        self.kf = Kalman()
        self.last: Fix | None = None
        self.misses = 0

    def update(self, frame: np.ndarray, roi: tuple[int, int, int, int]) -> Fix | None:
        circle = find_minimap_circle(frame, roi)
        if circle is None:
            self.misses += 1
            return self.last
        patch = patch_from_circle(frame, circle)
        hint = None
        if self.last is not None:
            hint = (
                int((self.last.x - self.box.x0) * self.matcher.px_per_unit),
                int((self.last.y - self.box.y0) * self.matcher.px_per_unit),
            )
        cx, cy, score = self.matcher.locate(patch, hint)
        if score < self.min_score:
            self.misses += 1
            if self.misses > 8:
                self.last = None
            return self.last
        wx = self.box.x0 + cx / self.matcher.px_per_unit
        wy = self.box.y0 + cy / self.matcher.px_per_unit
        sx, sy = self.kf.update(wx, wy)
        self.misses = 0
        self.last = Fix(sx, sy, score)
        return self.last
