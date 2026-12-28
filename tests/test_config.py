from pathlib import Path

import pytest

from safelrt.config import ConfigError, load_config, validate

ROOT = Path(__file__).resolve().parents[1]


def test_shipped_config_is_valid():
    cfg = load_config(ROOT / "config" / "config.yaml")
    assert cfg["cameras"][0]["name"] == "cam1"
    assert cfg["model"]["weights"] == "Model/v1.pt" and (ROOT / "Model" / "v1.pt").exists()


def test_duplicate_zone_names_rejected():
    cfg = {"cameras": [{"name": "c", "url": "0",
                        "safety": {"classes": ["person"], "zones": [{"name": "A"}]},
                        "crowd": {"classes": ["mouse"], "zones": [{"name": "A"}]}}]}
    with pytest.raises(ConfigError):
        validate(cfg)


def test_camera_without_analytics_rejected():
    with pytest.raises(ConfigError):
        validate({"cameras": [{"name": "c", "url": "0"}]})
