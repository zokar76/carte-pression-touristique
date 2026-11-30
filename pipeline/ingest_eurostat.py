"""Ingestion des jeux Eurostat listés dans config/sources.yaml (TSV compressés, jeu complet).

Usage : python -m pipeline.ingest_eurostat [--force]
"""
from __future__ import annotations

import sys

from pipeline.common import RAW, download, load_yaml


def main(force: bool = False) -> None:
    cfg = load_yaml("sources.yaml")["eurostat"]
    for code, info in cfg["datasets"].items():
        url = cfg["base_url"].format(code=code)
        dest = RAW / "eurostat" / f"{code}.tsv.gz"
        download(url, dest, cfg["licence"], force=force)
        print(f"[eurostat] {code:18s} ok  ({dest.stat().st_size/1e6:.1f} Mo) — {info['usage']}")


if __name__ == "__main__":
    main(force="--force" in sys.argv)
