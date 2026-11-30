"""Ingestion OpenHolidays API : pays, subdivisions et vacances scolaires (3 ans par appel max).

Sortie : data/raw/openholidays/{countries.json, subdivisions_XX.json, school_XX.json} + .meta.json
Usage : python -m pipeline.ingest_holidays [--force]
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time

import requests

from pipeline.common import RAW, USER_AGENT, load_yaml


def _get(url: str, dest, licence: str, force: bool):
    meta_path = dest.with_name(dest.name + ".meta.json")
    if dest.exists() and meta_path.exists() and not force:
        return json.loads(dest.read_text(encoding="utf-8"))
    for attempt in range(4):
        r = requests.get(url, timeout=120, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        if r.status_code == 429:
            time.sleep(5 * (attempt + 1))
            continue
        r.raise_for_status()
        break
    dest.write_bytes(r.content)
    meta_path.write_text(json.dumps({
        "url": url, "date_extraction": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "licence": licence, "sha256": hashlib.sha256(r.content).hexdigest(), "octets": len(r.content),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    time.sleep(0.3)
    return r.json()


def main(force: bool = False) -> None:
    cfg = load_yaml("sources.yaml")["openholidays"]
    base, lic = cfg["base_url"], cfg["licence"]
    y0, y1 = min(cfg["annees"]), max(cfg["annees"])
    out = RAW / "openholidays"
    out.mkdir(parents=True, exist_ok=True)
    countries = _get(f"{base}/Countries", out / "countries.json", lic, force)
    n = 0
    for c in countries:
        cc = c["isoCode"]
        _get(f"{base}/Subdivisions?countryIsoCode={cc}", out / f"subdivisions_{cc}.json", lic, force)
        hol = _get(f"{base}/SchoolHolidays?countryIsoCode={cc}&validFrom={y0}-01-01&validTo={y1}-12-31",
                   out / f"school_{cc}.json", lic, force)
        n += len(hol)
    print(f"[openholidays] {len(countries)} pays, {n} périodes de vacances scolaires {y0}-{y1}")


if __name__ == "__main__":
    main("--force" in sys.argv)
