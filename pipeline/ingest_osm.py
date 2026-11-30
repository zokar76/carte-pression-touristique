"""Proxy OpenStreetMap : hébergements touristiques cartographiés (niveau D, cahier des charges §3.4).

Une requête Overpass par territoire, mise en cache dans data/raw/osm/ (aucune requête si le fichier
existe, sauf --force). Usage volontairement minimal : l'instance publique d'Overpass est destinée à
un usage humain ; ne pas relancer en boucle.

Territoires : Norvège (calibration, vérité SSB par commune), Västra Götaland (Bohuslän),
Haute-Autriche (Hallstatt).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time

import requests

from pipeline.common import RAW, USER_AGENT

URL = "https://overpass-api.de/api/interpreter"
TYPES = "hotel|guest_house|hostel|motel|camp_site|caravan_site|chalet|apartment|alpine_hut"
AREAS = {"NO": '["ISO3166-1"="NO"][admin_level=2]', "SE-O": '["ISO3166-2"="SE-O"]', "AT-4": '["ISO3166-2"="AT-4"]'}
# Emprises (sud, ouest, nord, est) : requêtes plus légères que par zone administrative ; les points
# hors des communes visées sont ignorés à l'affectation (point dans polygone).
BBOX = {"SE-O": (57.10, 10.95, 59.30, 14.60), "AT-4": (47.45, 12.70, 48.80, 14.95)}
LICENCE = "© contributeurs OpenStreetMap — ODbL 1.0, https://www.openstreetmap.org/copyright"


def fetch(code: str, force: bool = False) -> None:
    dest = RAW / "osm" / f"hebergements_{code}.json"
    if dest.exists() and not force:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if code in BBOX:
        b = ",".join(str(v) for v in BBOX[code])
        q = f'[out:json][timeout:120];(nwr["tourism"~"^({TYPES})$"]({b}););out center tags;'
    else:
        q = f'[out:json][timeout:180];area{AREAS[code]}->.a;(nwr["tourism"~"^({TYPES})$"](area.a););out center tags;'
    wait = 20
    for _ in range(5):
        r = requests.post(URL, data={"data": q}, timeout=300, headers={"User-Agent": USER_AGENT})
        if r.status_code in (429, 502, 503, 504):
            time.sleep(wait)
            wait *= 2
            continue
        r.raise_for_status()
        break
    else:
        raise RuntimeError(f"Overpass indisponible pour {code}")
    dest.write_bytes(r.content)
    dest.with_name(dest.name + ".meta.json").write_text(json.dumps({
        "url": URL, "requete": q, "date_extraction": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "licence": LICENCE, "sha256": hashlib.sha256(r.content).hexdigest(), "octets": len(r.content)},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[osm] {code} : {len(r.json()['elements'])} objets")
    time.sleep(10)


def main(force: bool = False) -> None:
    for code in AREAS:
        fetch(code, force)


if __name__ == "__main__":
    main("--force" in sys.argv)
