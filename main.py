#!/usr/bin/env python3
"""SAFE-LRT edge vision node - entry point.

    python main.py --setup cam1            draw all zones of camera cam1 (safety + crowd)
    python main.py                         run every enabled analytic, with live view
    python main.py --headless              run without windows
    python main.py --source cam1=0         test with the laptop webcam (or a video file)
"""

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

from safelrt.analytics import REGISTRY                                    # noqa: E402
from safelrt.config import (ConfigError, enabled_sections, load_config,   # noqa: E402
                            load_zones, resolve)


def parse_args():
    ap = argparse.ArgumentParser(description="SAFE-LRT edge vision node")
    ap.add_argument("--config", default=str(ROOT / "config" / "config.yaml"))
    ap.add_argument("--setup", metavar="CAMERA", help="draw the zones for this camera")
    ap.add_argument("--headless", action="store_true", help="no video windows")
    ap.add_argument("--source", action="append", default=[], metavar="CAM=URL",
                    help="override a camera URL, e.g. cam1=0 (webcam) or cam1=test.mp4")
    ap.add_argument("--max-seconds", type=float, default=None, help="stop after N seconds (testing)")
    ap.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return ap.parse_args()


def main():
    args = parse_args()
    logging.basicConfig(level=args.log_level, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    try:
        cfg = load_config(Path(args.config))
    except ConfigError as e:
        sys.exit(f"Config error: {e}")

    for ov in args.source:
        name, _, url = ov.partition("=")
        cam = next((c for c in cfg["cameras"] if c["name"] == name), None)
        if cam is None:
            sys.exit(f"--source: no camera named '{name}' in config")
        cam["url"] = url

    if args.setup:
        from safelrt.zone_setup import run_zone_setup
        cam = next((c for c in cfg["cameras"] if c["name"] == args.setup), None)
        if cam is None:
            sys.exit(f"No camera named '{args.setup}' in config")
        specs = []
        for key, sec in enabled_sections(cam).items():
            specs += REGISTRY[key].setup_specs(sec)
        zones_path = resolve(ROOT, cfg.get("zones_file", "config/zones.json"))
        run_zone_setup(cam["name"], cam["url"], specs, load_zones(zones_path), zones_path)
    else:
        from safelrt.pipeline import run
        run(cfg, ROOT, headless=args.headless, max_seconds=args.max_seconds)


if __name__ == "__main__":
    main()
