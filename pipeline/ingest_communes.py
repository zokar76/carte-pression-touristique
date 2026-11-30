"""Ingestion des sources communales nationales (phase 2b).

- ISTAT (Italie) : fichier complet « Occupancy in collective accommodation establishments »
  (communes, mensuel 2022-2025 + annuel), xlsx dans un zip.
- Hagstofa Íslands : SAM01603, nuitées tous hébergements par commune et par mois ; MAN02005, population.
- Statistics Finland : 11lm, nuitées hôtelières par commune et par mois (20 communes).
- OFS (Suisse) : HESTA px-x-1003020000_201, nuitées hôtelières par commune et par mois (186 communes).

Usage : python -m pipeline.ingest_communes [--force]
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time

import requests

from pipeline.common import RAW, USER_AGENT, download, load_yaml

YEARS = [2022, 2023, 2024, 2025]


def _post(url: str, query: dict, dest, licence: str, force: bool) -> None:
    meta_path = dest.with_name(dest.name + ".meta.json")
    if dest.exists() and meta_path.exists() and not force:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(5):
        r = requests.post(url, json=query, timeout=300, headers={"User-Agent": USER_AGENT})
        if r.status_code == 429:
            time.sleep(10 * (attempt + 1))
            continue
        r.raise_for_status()
        break
    dest.write_bytes(r.content)
    meta_path.write_text(json.dumps({
        "url": url, "requete": query, "date_extraction": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "licence": licence, "sha256": hashlib.sha256(r.content).hexdigest(), "octets": len(r.content),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    time.sleep(2)


def main(force: bool = False) -> None:
    cfg = load_yaml("sources.yaml")["communes"]
    # ISTAT
    c = cfg["istat"]
    download(c["url"], RAW / "istat" / "DCSC_Occupancy_in_collective_accommodation.zip", c["licence"], force)
    print("[communes] ISTAT ok")
    # Islande : nuitées par commune et par mois
    c = cfg["hagstofa"]
    _post(c["url_nuitees"], {"query": [
        {"code": "Þjóðerni", "selection": {"filter": "item", "values": ["Total"]}},
        {"code": "Ár", "selection": {"filter": "item", "values": [str(y) for y in YEARS]}},
        {"code": "Mánuður", "selection": {"filter": "all", "values": ["*"]}},
        {"code": "Sveitarfélag", "selection": {"filter": "all", "values": ["*"]}},
        {"code": "Eining", "selection": {"filter": "item", "values": ["0"]}},
    ], "response": {"format": "json-stat2"}}, RAW / "hagstofa" / "SAM01603.json", c["licence"], force)
    meta = requests.get(c["url_population"], timeout=60, headers={"User-Agent": USER_AGENT}).json()
    sel = []
    for v in meta["variables"]:
        if v.get("time") or v["code"] in ("Ár", "Year"):
            sel.append({"code": v["code"], "selection": {"filter": "item", "values": [x for x in v["values"] if x in ("2024", "2025")]}})
        elif v["code"] in ("Sveitarfélag", "Municipality"):
            sel.append({"code": v["code"], "selection": {"filter": "all", "values": ["*"]}})
        else:  # âge, sexe : total
            sel.append({"code": v["code"], "selection": {"filter": "item", "values": [v["values"][0]]}})
    _post(c["url_population"], {"query": sel, "response": {"format": "json-stat2"}},
          RAW / "hagstofa" / "MAN02005.json", c["licence"], force)
    print("[communes] Hagstofa ok")
    # Finlande
    c = cfg["statfin"]
    months = [f"{y}M{m:02d}" for y in YEARS for m in range(1, 13)]
    _post(c["url"], {"query": [
        {"code": "kunta_86_20190101", "selection": {"filter": "all", "values": ["*"]}},
        {"code": "contentscode", "selection": {"filter": "item", "values": ["yopyneet"]}},
        {"code": "timeperiod_m", "selection": {"filter": "item", "values": months}},
    ], "response": {"format": "json-stat2"}}, RAW / "statfin" / "11lm.json", c["licence"], force)
    print("[communes] Statistics Finland ok")
    # Suisse
    c = cfg["ofs"]
    _post(c["url"], {"query": [
        {"code": "Jahr", "selection": {"filter": "item", "values": [str(y) for y in YEARS]}},
        {"code": "Monat", "selection": {"filter": "item", "values": [str(m) for m in range(1, 13)]}},
        {"code": "Gemeinde", "selection": {"filter": "all", "values": ["*"]}},
        {"code": "Indikator", "selection": {"filter": "item", "values": [c["indicateur_nuitees"]]}},
    ], "response": {"format": "json-stat2"}}, RAW / "ofs" / "hesta_communes.json", c["licence"], force)
    print("[communes] OFS HESTA ok")
    # France : capacités communales et nuitées mensuelles (INSEE Melodi)
    c = cfg["insee_cap"]
    download(c["url"], RAW / "insee" / "DS_TOUR_CAP.parquet", c["licence"], force)
    c = cfg["insee_freq"]
    dest = RAW / "insee" / "DS_TOUR_FREQ_mensuel.json"
    if force or not dest.exists():
        obs = []
        for y in YEARS:
            for m in range(1, 13):
                url = (f"{c['url']}?FREQ=M&TOUR_MEASURE=NIGHT_SPENT&TOUR_RESID=_T&UNIT_LOC_RANKING=_T"
                       f"&HOTEL_STA=_T&TIME_PERIOD={y}-{m:02d}")
                for attempt in range(5):
                    r = requests.get(url, timeout=120, headers={"User-Agent": USER_AGENT})
                    if r.status_code == 429:
                        time.sleep(10 * (attempt + 1))
                        continue
                    r.raise_for_status()
                    break
                obs += r.json()["observations"]
                time.sleep(0.5)
        raw = json.dumps(obs, ensure_ascii=False).encode("utf-8")
        dest.write_bytes(raw)
        dest.with_name(dest.name + ".meta.json").write_text(json.dumps({
            "url": c["url"] + "?FREQ=M&TOUR_MEASURE=NIGHT_SPENT&TOUR_RESID=_T&UNIT_LOC_RANKING=_T&HOTEL_STA=_T&TIME_PERIOD=AAAA-MM",
            "date_extraction": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "licence": c["licence"], "sha256": hashlib.sha256(raw).hexdigest(), "octets": len(raw)}, ensure_ascii=False, indent=2),
            encoding="utf-8")
    print("[communes] INSEE ok")
    c = cfg["insee_pop"]
    download(c["url"], RAW / "insee" / "populations_reference_2023.json", c["licence"], force)
    c = cfg["istat_cap"]
    download(c["url"], RAW / "istat" / "DCSC_Capacity_municipal.zip", c["licence"], force)
    print("[communes] ISTAT capacités ok")


if __name__ == "__main__":
    main("--force" in sys.argv)
