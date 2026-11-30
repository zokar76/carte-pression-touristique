"""Proxy OpenStreetMap (niveau D) : part de chaque commune dans les nuitées de son NUTS 3.

1. Les hébergements OSM (hôtels, campings, chalets, auberges…) sont rattachés à leur commune LAU
   (point dans polygone).
2. Poids par type calibrés sur la Norvège, où la vérité communale existe (SSB 12894, 2024-2025) :
   on retient le jeu de poids qui minimise l'erreur médiane sur la part annuelle des communes dans
   leur comté. L'erreur obtenue est publiée (data/processed/osm_calibration.json).
3. Application (Suède, Autriche) : part(commune) = Σ poids / Σ poids du NUTS 3 ; les nuitées
   mensuelles du NUTS 3 sont réparties selon cette part (profil saisonnier du NUTS 3).

Sortie : data/processed/osm_shares.parquet (lau, nuts3, share, n_poi)
"""
from __future__ import annotations

import itertools
import json
import sqlite3

import numpy as np
import pandas as pd

from pipeline.common import PROCESSED, RAW
from pipeline.geometry import LAU_TABLE, NO_FYLKE_NUTS3, gpkg_geom, polys_of

TYPES = ["hotel", "guest_house", "hostel", "motel", "camp_site", "caravan_site", "chalet", "apartment", "alpine_hut"]
GROUPS = {"hotel": "hotel", "motel": "hotel", "guest_house": "petit", "hostel": "petit", "apartment": "petit",
          "camp_site": "camping", "caravan_site": "camping", "chalet": "chalet", "alpine_hut": "chalet"}


def _pip(x, y, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


def _in_geom(x, y, geom):
    for p in polys_of(geom):
        if _pip(x, y, p[0]) and not any(_pip(x, y, h) for h in p[1:]):
            return True
    return False


def _load_communes(prefix: str):
    con = sqlite3.connect(RAW / "gisco" / LAU_TABLE)
    out = []
    for gid, blob in con.execute(f"select GISCO_ID, geom from '{LAU_TABLE}' where GISCO_ID like ?", (prefix + "%",)):
        g = gpkg_geom(blob)
        xs = [c[0] for p in polys_of(g) for c in p[0]]
        ys = [c[1] for p in polys_of(g) for c in p[0]]
        out.append((gid, g, (min(xs), min(ys), max(xs), max(ys))))
    con.close()
    return out


def poi_by_commune(osm_file: str, prefix: str) -> pd.DataFrame:
    els = json.loads((RAW / "osm" / osm_file).read_text(encoding="utf-8"))["elements"]
    communes = _load_communes(prefix)
    rows = []
    for e in els:
        lat, lon = (e.get("lat"), e.get("lon")) if "lat" in e else (e.get("center", {}).get("lat"), e.get("center", {}).get("lon"))
        t = e.get("tags", {}).get("tourism")
        if lat is None or t not in GROUPS:
            continue
        for gid, g, (a, b, c, d) in communes:
            if a <= lon <= c and b <= lat <= d and _in_geom(lon, lat, g):
                rows.append((gid, GROUPS[t]))
                break
    df = pd.DataFrame(rows, columns=["lau", "groupe"])
    return df.groupby(["lau", "groupe"]).size().unstack(fill_value=0).reset_index(), [c[0] for c in communes]


def _shares(counts: pd.DataFrame, w: dict, key: str) -> pd.Series:
    score = sum(counts.get(g, 0) * v for g, v in w.items())
    return score / score.groupby(counts[key]).transform("sum")


def calibrate() -> tuple[dict, dict]:
    counts, all_no = poi_by_commune("hebergements_NO.json", "NO_")
    counts = pd.DataFrame({"lau": all_no}).merge(counts, on="lau", how="left").fillna(0)
    counts["nuts3"] = counts["lau"].str[3:5].map(NO_FYLKE_NUTS3)
    ssb = pd.read_parquet(PROCESSED / "ssb_monthly.parquet")
    t = ssb[(ssb["origin"] == "TOTAL") & ssb["year"].isin([2024, 2025])].groupby("kommune")["nights"].sum()
    truth = pd.DataFrame({"lau": "NO_" + t.index, "vrai": t.values})
    counts = counts.merge(truth, on="lau", how="inner")
    counts["part_vraie"] = counts["vrai"] / counts.groupby("nuts3")["vrai"].transform("sum")
    best = None
    grid = [1, 2, 4, 8]
    for wh, wp, wc, wch in itertools.product(grid, grid, grid, grid):
        w = {"hotel": wh, "petit": wp, "camping": wc, "chalet": wch}
        est = _shares(counts, w, "nuts3")
        m = counts["vrai"] > 0
        err = ((est[m] / counts.loc[m, "part_vraie"]) - 1).abs().median()
        if best is None or err < best[0]:
            best = (err, w, est)
    err, w, est = best
    m = counts["vrai"] > 0
    big = counts["vrai"] >= counts["vrai"].quantile(0.75)
    calib = {
        "poids": w, "communes": int(m.sum()),
        "erreur_part_annuelle_mediane_pct": round(float(err * 100), 1),
        "erreur_part_annuelle_mediane_quart_superieur_pct": round(float(((est[big] / counts.loc[big, "part_vraie"]) - 1).abs().median() * 100), 1),
        "correlation_parts": round(float(np.corrcoef(est[m], counts.loc[m, "part_vraie"])[0, 1]), 3),
        "lecture": "erreur sur le volume annuel d'une commune ; le profil mensuel est celui du NUTS 3 (non évalué ici)",
    }
    return w, calib


def apply(osm_file: str, prefix: str, w: dict, nuts3_of) -> pd.DataFrame:
    counts, allc = poi_by_commune(osm_file, prefix)
    counts = pd.DataFrame({"lau": allc}).merge(counts, on="lau", how="left").fillna(0)
    counts["nuts3"] = counts["lau"].map(nuts3_of)
    counts = counts[counts["nuts3"].notna()]
    counts["share"] = _shares(counts, w, "nuts3")
    counts["n_poi"] = counts[[c for c in ("hotel", "petit", "camping", "chalet") if c in counts]].sum(axis=1)
    return counts[["lau", "nuts3", "share", "n_poi"]]


def _nuts3_by_centroid(prefix: str, cc: str) -> dict:
    n3 = [f for f in json.loads((RAW / "gisco" / "NUTS_RG_20M_2024_4326_LEVL_3.geojson").read_text(encoding="utf-8"))["features"]
          if f["properties"]["CNTR_CODE"] == cc]
    out = {}
    for gid, g, (a, b, c, d) in _load_communes(prefix):
        x, y = (a + c) / 2, (b + d) / 2
        hit = next((f["properties"]["NUTS_ID"] for f in n3 if _in_geom(x, y, f["geometry"])), None)
        if hit is None:  # centre hors polygone (commune en croissant) : NUTS 3 le plus proche par bbox
            hit = min(n3, key=lambda f: abs(x - np.mean([p[0] for p in polys_of(f["geometry"])[0][0]])) +
                      abs(y - np.mean([p[1] for p in polys_of(f["geometry"])[0][0]])))["properties"]["NUTS_ID"]
        out[gid] = hit
    return out


def main() -> None:
    w, calib = calibrate()
    (PROCESSED / "osm_calibration.json").write_text(json.dumps(calib, ensure_ascii=False, indent=1), encoding="utf-8")
    parts = []
    if (RAW / "osm" / "hebergements_SE-O.json").exists():
        parts.append(apply("hebergements_SE-O.json", "SE_14", w, lambda l: "SE232"))
    if (RAW / "osm" / "hebergements_AT-4.json").exists():
        parts.append(apply("hebergements_AT-4.json", "AT_4", w, _nuts3_by_centroid("AT_4", "AT").get))
    out = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["lau", "nuts3", "share", "n_poi"])
    out.to_parquet(PROCESSED / "osm_shares.parquet", index=False)
    print(f"[osm] calibration Norvège : {calib} ; {len(out)} communes estimées")


if __name__ == "__main__":
    main()
