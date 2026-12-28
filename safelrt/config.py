"""Configuration loading and validation."""

import json
from pathlib import Path

import yaml

from .analytics import REGISTRY


class ConfigError(ValueError):
    pass


def load_config(path: Path) -> dict:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"config file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    validate(cfg)
    return cfg


def validate(cfg: dict) -> None:
    cams = cfg.get("cameras")
    if not cams:
        raise ConfigError("config needs at least one entry under 'cameras'")
    seen = set()
    for cam in cams:
        name = cam.get("name")
        if not name or "url" not in cam:
            raise ConfigError("every camera needs 'name' and 'url'")
        if name in seen:
            raise ConfigError(f"duplicate camera name '{name}'")
        seen.add(name)

        enabled = [k for k in REGISTRY if cam.get(k) and cam[k].get("enabled", True)]
        if not enabled:
            raise ConfigError(f"camera '{name}': enable at least one of {list(REGISTRY)}")
        zone_names = []
        for key in enabled:
            sec = cam[key]
            if not sec.get("classes"):
                raise ConfigError(f"camera '{name}' / {key}: 'classes' is required")
            for z in sec.get("zones", []):
                if "name" not in z:
                    raise ConfigError(f"camera '{name}' / {key}: every zone needs a 'name'")
                zone_names.append(z["name"])
        dupes = {z for z in zone_names if zone_names.count(z) > 1}
        if dupes:
            raise ConfigError(f"camera '{name}': zone names must be unique, duplicated: {sorted(dupes)}")


def enabled_sections(cam: dict) -> dict:
    """{analytic_key: section_cfg} for the analytics switched on for this camera."""
    return {k: cam[k] for k in REGISTRY if cam.get(k) and cam[k].get("enabled", True)}


def resolve(root: Path, p) -> Path:
    p = Path(p)
    return p if p.is_absolute() else (root / p)


def load_zones(path: Path) -> dict:
    """{camera: {zone_name: [[x, y], ...]}} in normalised coordinates."""
    path = Path(path)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_zones(path: Path, zones: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(zones, indent=2), encoding="utf-8")
