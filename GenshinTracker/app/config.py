"""Configuration: TOML file + sane defaults (stdlib only)."""
from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class LayoutCfg:
    """Normalised (0..1) screen ROIs, resolution independent."""

    minimap_roi: tuple[float, float, float, float] = (0.004, 0.004, 0.30, 0.36)
    loot_roi: tuple[float, float, float, float] = (0.70, 0.10, 1.00, 0.62)


@dataclass
class CaptureCfg:
    fps: float = 5.0
    backend: str = "auto"  # auto | dxcam | mss
    monitor: int = 0


@dataclass
class OverlayCfg:
    attach_title: str = "geforce"
    mode: str = "map"  # map | hud
    map_size: tuple[float, float] = (0.80, 0.88)  # fraction of target window
    hud_size: tuple[int, int] = (380, 320)
    opacity: float = 0.95
    hide_when_unfocused: bool = True
    exclude_from_capture: bool = True


@dataclass
class DataCfg:
    tiles_url: str = ""  # "{z}/{x}/{y}.png"
    tiles_dir: str = "data/tiles"
    basemap: str = "data/basemap.npz"
    db: str = "data/tracker.db"
    world_size: float = 8192.0  # virtual map space, 1 unit ~ 1 m


@dataclass
class TrackingCfg:
    enabled: bool = True
    auto_mark: bool = True
    patch_size: int = 128
    min_score: float = 0.45
    mark_radius_m: float = 12.0
    minimap_meters: float = 120.0
    interval_s: float = 0.25


@dataclass
class Config:
    capture: CaptureCfg = field(default_factory=CaptureCfg)
    layout: LayoutCfg = field(default_factory=LayoutCfg)
    overlay: OverlayCfg = field(default_factory=OverlayCfg)
    data: DataCfg = field(default_factory=DataCfg)
    tracking: TrackingCfg = field(default_factory=TrackingCfg)
    hotkeys: dict[str, str] = field(
        default_factory=lambda: {
            "toggle_map": "alt+m",
            "toggle_clickthrough": "alt+l",
            "toggle_hud": "alt+n",
            "undo": "alt+z",
            "hide_all": "alt+h",
            "mark_nearest": "alt+space",
        }
    )

    def path(self, value: str) -> Path:
        p = Path(value)
        return p if p.is_absolute() else ROOT / p

    def to_dict(self) -> dict:
        return asdict(self)


def _fill(obj, data: dict):
    for key, value in data.items():
        if not hasattr(obj, key):
            continue
        cur = getattr(obj, key)
        if isinstance(cur, tuple):
            setattr(obj, key, tuple(value))
        elif isinstance(cur, dict) and isinstance(value, dict):
            cur.update(value)
        elif hasattr(cur, "__dataclass_fields__") and isinstance(value, dict):
            _fill(cur, value)
        else:
            setattr(obj, key, value)


def load(path: str | Path | None = None) -> Config:
    cfg = Config()
    p = Path(path) if path else ROOT / "config.toml"
    if p.exists():
        with p.open("rb") as fh:
            _fill(cfg, tomllib.load(fh))
    return cfg
