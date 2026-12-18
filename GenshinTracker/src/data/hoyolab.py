"""HoYoLAB interactive map client: metadata, labels, markers, tile cache and mosaic."""
from __future__ import annotations

import json
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

CATEGORIES = {
    "chest": "Сундуки",
    "puzzle": "Загадки/испытания",
    "teleport": "Телепорты",
    "other": "Прочее",
}

_API_BASE = "https://sg-public-api-static.hoyolab.com/common/map_user/ys_obc/v1/map"
_TILE_BASE = "https://act-webstatic.hoyoverse.com/map_manage/map"
_HEADERS = {"User-Agent": "Mozilla/5.0"}
_TIMEOUT = 30
_TILE_SIZE = 256
_MIN_TILE_BYTES = 1024  # smaller responses are blank/transparent placeholder tiles


@dataclass(frozen=True)
class Marker:
    id: int
    label_id: int
    x: float
    y: float
    area_id: int
    category: str
    label: str


@dataclass(frozen=True)
class MapMeta:
    map_id: int
    map_version: str
    total_size: tuple[int, int]
    origin: tuple[float, float]
    min_zoom: int
    max_zoom: int


def category_for_root(root: str) -> str:
    if root in ("Сокровища", "Опыт"):
        return "chest"
    if root == "Сокровища с загадкой":
        return "puzzle"
    if root == "Телепорт":
        return "teleport"
    return "other"


class HoyolabClient:
    def __init__(
        self,
        cache_dir: Path | str,
        map_id: int = 2,
        lang: str = "ru-ru",
        session: requests.Session | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.map_id = map_id
        self.lang = lang
        self.session = session or requests.Session()
        self._meta: MapMeta | None = None
        self._labels: dict[int, dict] | None = None
        self._markers: list[Marker] | None = None

    # ---------------------------------------------------------------- http

    def _request_json(self, url: str) -> dict:
        try:
            resp = self.session.get(url, headers=_HEADERS, timeout=_TIMEOUT)
            resp.raise_for_status()
        except requests.RequestException as e:
            raise RuntimeError(f"Request failed: {url}: {e}") from e
        try:
            payload = resp.json()
        except ValueError as e:
            raise RuntimeError(f"Invalid JSON from {url}: {e}") from e
        if not isinstance(payload, dict):
            raise RuntimeError(f"Unexpected response from {url}: not a JSON object")
        retcode = payload.get("retcode", 0)
        if retcode != 0:
            raise RuntimeError(
                f"API error from {url}: retcode={retcode} message={payload.get('message', '')!r}"
            )
        return payload

    def _api_url(self, endpoint: str) -> str:
        return (
            f"{_API_BASE}/{endpoint}?map_id={self.map_id}&app_sn=ys_obc&lang={self.lang}"
        )

    @staticmethod
    def _write_json(path: Path, obj: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    # ---------------------------------------------------------------- meta

    def get_map_meta(self, refresh: bool = False) -> MapMeta:
        meta_path = self.cache_dir / "meta.json"
        if self._meta is not None and not refresh:
            return self._meta
        if not refresh and meta_path.exists():
            self._meta = self._load_meta(meta_path)
            return self._meta
        try:
            payload = self._request_json(self._api_url("info"))
            detail = payload["data"]["info"]["detail_v2"]
            meta = MapMeta(
                map_id=self.map_id,
                map_version=detail["map_version"],
                total_size=(int(detail["total_size"][0]), int(detail["total_size"][1])),
                origin=(float(detail["origin"][0]), float(detail["origin"][1])),
                min_zoom=int(detail["min_zoom"]),
                max_zoom=int(detail["max_zoom"]),
            )
        except (RuntimeError, KeyError, IndexError, TypeError, ValueError) as e:
            if meta_path.exists():
                self._meta = self._load_meta(meta_path)
                return self._meta
            raise RuntimeError(f"Failed to load map meta: {e}") from e
        self._write_json(
            meta_path,
            {
                "map_id": meta.map_id,
                "map_version": meta.map_version,
                "total_size": list(meta.total_size),
                "origin": list(meta.origin),
                "min_zoom": meta.min_zoom,
                "max_zoom": meta.max_zoom,
            },
        )
        self._meta = meta
        return meta

    @staticmethod
    def _load_meta(path: Path) -> MapMeta:
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            return MapMeta(
                map_id=int(d["map_id"]),
                map_version=str(d["map_version"]),
                total_size=(int(d["total_size"][0]), int(d["total_size"][1])),
                origin=(float(d["origin"][0]), float(d["origin"][1])),
                min_zoom=int(d["min_zoom"]),
                max_zoom=int(d["max_zoom"]),
            )
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            raise RuntimeError(f"Corrupt meta cache {path}: {e}") from e

    # -------------------------------------------------------------- labels

    def get_labels(self, refresh: bool = False) -> dict[int, dict]:
        labels_path = self.cache_dir / "labels.json"
        if self._labels is not None and not refresh:
            return self._labels
        if not refresh and labels_path.exists():
            try:
                raw = json.loads(labels_path.read_text(encoding="utf-8"))
                self._labels = {int(k): v for k, v in raw.items()}
                return self._labels
            except (OSError, ValueError, AttributeError) as e:
                raise RuntimeError(f"Corrupt labels cache {labels_path}: {e}") from e
        payload = self._request_json(self._api_url("label/tree"))
        try:
            tree = payload["data"]["tree"]
        except (KeyError, TypeError) as e:
            raise RuntimeError(f"Unexpected label tree response: {e}") from e
        labels: dict[int, dict] = {}

        def walk(node: dict, parents: list[str]) -> None:
            name = str(node.get("name", ""))
            names = parents + [name]
            labels[int(node["id"])] = {
                "name": name,
                "path": " / ".join(names),
                "root": names[0],
            }
            for child in node.get("children") or []:
                if isinstance(child, dict):
                    walk(child, names)

        roots = tree if isinstance(tree, list) else [tree]
        for root in roots:
            if isinstance(root, dict):
                walk(root, [])
        self._write_json(labels_path, {str(k): v for k, v in labels.items()})
        self._labels = labels
        return labels

    # ------------------------------------------------------------- markers

    def get_markers(self, refresh: bool = False) -> list[Marker]:
        markers_path = self.cache_dir / "markers.json"
        if self._markers is not None and not refresh:
            return self._markers
        if not refresh and markers_path.exists():
            try:
                raw = json.loads(markers_path.read_text(encoding="utf-8"))
                self._markers = [
                    Marker(
                        id=int(r[0]),
                        label_id=int(r[1]),
                        x=float(r[2]),
                        y=float(r[3]),
                        area_id=int(r[4]),
                        category=str(r[5]),
                        label=str(r[6]),
                    )
                    for r in raw
                ]
                return self._markers
            except (OSError, ValueError, IndexError, TypeError) as e:
                raise RuntimeError(f"Corrupt markers cache {markers_path}: {e}") from e
        payload = self._request_json(self._api_url("point/list"))
        try:
            point_list = payload["data"]["point_list"]
        except (KeyError, TypeError) as e:
            raise RuntimeError(f"Unexpected point list response: {e}") from e
        labels = self.get_labels()
        markers: list[Marker] = []
        for p in point_list:
            label_id = int(p.get("label_id", 0))
            info = labels.get(label_id)
            if info is not None:
                category = category_for_root(info["root"])
                label = info["path"]
            else:
                category = "other"
                label = ""
            markers.append(
                Marker(
                    id=int(p["id"]),
                    label_id=label_id,
                    x=float(p["x_pos"]),
                    y=float(p["y_pos"]),
                    area_id=int(p.get("area_id", 0)),
                    category=category,
                    label=label,
                )
            )
        self._write_json(
            markers_path,
            [
                [m.id, m.label_id, m.x, m.y, m.area_id, m.category, m.label]
                for m in markers
            ],
        )
        self._markers = markers
        return markers

    # --------------------------------------------------------------- tiles

    def tile_url(self, z: int, x: int, y: int) -> str:
        meta = self.get_map_meta()
        zname = f"P{z}" if z >= 0 else f"N{-z}"
        return f"{_TILE_BASE}/{self.map_id}/{meta.map_version}/{x}_{y}_{zname}.png"

    def _tile_cache_path(self, version: str, z: int, x: int, y: int) -> Path:
        return self.cache_dir / "tiles" / version / str(z) / f"{x}_{y}.png"

    def fetch_tile(self, z: int, x: int, y: int) -> bytes:
        meta = self.get_map_meta()
        path = self._tile_cache_path(meta.map_version, z, x, y)
        if path.exists():
            try:
                data = path.read_bytes()
                if data:
                    return data
            except OSError:
                pass
        url = self.tile_url(z, x, y)
        try:
            resp = self.session.get(url, headers=_HEADERS, timeout=_TIMEOUT)
            if resp.status_code != 200:
                return b""
            data = resp.content
        except requests.RequestException:
            return b""
        if len(data) < _MIN_TILE_BYTES:
            return b""  # blank / transparent placeholder tile
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        except OSError:
            pass
        return data

    # -------------------------------------------------------------- mosaic

    def build_mosaic(
        self,
        zoom: int = -2,
        refresh: bool = False,
        progress: Callable[[int, int], None] | None = None,
    ) -> Path:
        out = self.cache_dir / f"mosaic_z{zoom}.jpg"
        if out.exists() and not refresh:
            return out

        import cv2
        import numpy as np

        meta = self.get_map_meta()
        if not (meta.min_zoom <= zoom <= meta.max_zoom):
            raise RuntimeError(
                f"Zoom {zoom} out of range [{meta.min_zoom}..{meta.max_zoom}]"
            )
        scale = 2 ** zoom
        width = int(round(meta.total_size[0] * scale))
        height = int(round(meta.total_size[1] * scale))
        if width <= 0 or height <= 0:
            raise RuntimeError(f"Invalid mosaic size {width}x{height} for zoom {zoom}")
        cols = math.ceil(width / _TILE_SIZE)
        rows = math.ceil(height / _TILE_SIZE)
        jobs = [(x, y) for y in range(rows) for x in range(cols)]
        total = len(jobs)
        background = 60
        canvas = np.full((height, width, 3), background, dtype=np.uint8)

        def load(job: tuple[int, int]):
            x, y = job
            data = self.fetch_tile(zoom, x, y)
            if not data:
                return x, y, None
            try:
                img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
            except Exception:
                img = None
            return x, y, img

        done = 0
        with ThreadPoolExecutor(max_workers=8) as ex:
            for x, y, img in ex.map(load, jobs):
                if img is not None:
                    px, py = x * _TILE_SIZE, y * _TILE_SIZE
                    h = min(_TILE_SIZE, height - py)
                    w = min(_TILE_SIZE, width - px)
                    region = canvas[py : py + h, px : px + w]
                    if img.ndim == 2:
                        region[:] = img[:h, :w, None]
                    elif img.shape[2] == 4:
                        bgr = img[:h, :w, :3].astype(np.float32)
                        alpha = (img[:h, :w, 3:4].astype(np.float32)) / 255.0
                        region[:] = (
                            region.astype(np.float32) * (1.0 - alpha) + bgr * alpha
                        ).astype(np.uint8)
                    else:
                        region[:] = img[:h, :w, :3]
                done += 1
                if progress is not None:
                    progress(done, total)

        out.parent.mkdir(parents=True, exist_ok=True)
        ok = cv2.imwrite(
            str(out), canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 82]
        )
        if not ok:
            raise RuntimeError(f"Failed to write mosaic {out}")
        return out
