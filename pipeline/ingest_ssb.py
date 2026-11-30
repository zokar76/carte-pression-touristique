"""Ingestion Statistisk sentralbyrå (Norvège) — table 12894, nuitées mensuelles par commune.

API PxWeb v0 (POST JSON, réponse JSON-stat2). Toutes les communes, les 2 types d'hébergement,
pays d'origine : total (00000), Norvège (000), étranger (ccc).
Usage : python -m pipeline.ingest_ssb [--force]
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys

import requests

from pipeline.common import RAW, USER_AGENT, load_yaml

API = "https://data.ssb.no/api/v0/no/table/{t}"


def fetch_12894(force: bool = False) -> None:
    cfg = load_yaml("sources.yaml")["ssb"]
    dest = RAW / "ssb" / "12894.json"
    meta_path = dest.with_name(dest.name + ".meta.json")
    if dest.exists() and meta_path.exists() and not force:
        print("[ssb] 12894 déjà présent")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    query = {
        "query": [
            {"code": "Region", "selection": {"filter": "all", "values": ["*"]}},
            {"code": "InnKvartering1", "selection": {"filter": "all", "values": ["*"]}},
            {"code": "Landkoder2", "selection": {"filter": "item", "values": ["00000", "000", "ccc"]}},
            {"code": "Tid", "selection": {"filter": "all", "values": ["*"]}},
        ],
        "response": {"format": "json-stat2"},
    }
    url = API.format(t="12894")
    r = requests.post(url, json=query, timeout=300, headers={"User-Agent": USER_AGENT})
    r.raise_for_status()
    dest.write_bytes(r.content)
    meta = {"url": url, "requete": query,
            "date_extraction": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "licence": cfg["licence"], "sha256": hashlib.sha256(r.content).hexdigest(), "octets": len(r.content)}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ssb] 12894 ok ({len(r.content)/1e6:.1f} Mo)")


def main(force: bool = False) -> None:
    fetch_12894(force)


if __name__ == "__main__":
    main("--force" in sys.argv)
