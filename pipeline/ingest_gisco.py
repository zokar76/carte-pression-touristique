"""Ingestion des géométries GISCO (NUTS 2024 et pays, échelle 1:20M, WGS84).

Usage : python -m pipeline.ingest_gisco [--force]
"""
from __future__ import annotations

import sys

from pipeline.common import RAW, download, load_yaml


def main(force: bool = False) -> None:
    cfg = load_yaml("sources.yaml")["gisco"]
    for name, url in cfg["files"].items():
        dest = RAW / "gisco" / url.rsplit("/", 1)[1]
        download(url, dest, cfg["licence"], force=force)
        print(f"[gisco] {name:15s} ok  ({dest.stat().st_size/1e6:.1f} Mo)")


if __name__ == "__main__":
    main(force="--force" in sys.argv)
