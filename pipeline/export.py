"""Export pour le front : un JSON compact par couche × période + métadonnées des sources.

web/data/data_{layer}_{period}.json :
  {"layer", "period", "annees", "units": {geo: {
      "N": [12], "N_off": [12], "N_plat": [12], "T": [12], "I": [12], "D": [12], "S": [12],
      "pI": [12], "pD": [12], "pS": [12], "niv": [12], "conf": [12], "motif": [12],
      "pop", "km2", "surf_src", "n_ans"}}}
web/data/meta.json : sources (URL, date d'extraction, licence), poids, périodes, date de build.
"""
from __future__ import annotations

import datetime as dt
import json
import math

import pandas as pd

from pipeline.common import PROCESSED, RAW, WEB_DATA, load_yaml, read_meta

ARRAYS = {
    "N": ("N", 0), "N_off": ("N_off", 0), "N_plat": ("N_plat_adj", 0),
    "T": ("T", 0), "I": ("I", 2), "D": ("D", 2), "S": ("S", 3),
    "pI": ("pI", 1), "pD": ("pD", 1), "pS": ("pS", 1),
}


def _clean(v, nd):
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return None
    return round(float(v), nd) if nd else int(round(float(v)))


def main() -> None:
    cfg = load_yaml("poids.yaml")
    src_cfg = load_yaml("sources.yaml")
    df = pd.read_parquet(PROCESSED / "indices.parquet")
    WEB_DATA.mkdir(parents=True, exist_ok=True)
    periods = {"ref": cfg["annees_reference"], **{str(y): [y] for y in cfg["annees_affichables"]}}
    def compact(lst):
        return lst[0] if all(x == lst[0] for x in lst) else lst

    for (layer, period), grp in df.groupby(["layer", "period"]):
        units, motifs = {}, []
        mot_idx = {}
        for geo, g in grp.groupby("geo"):
            g = g.set_index("month").reindex(range(1, 13))
            u = {k: [_clean(v, nd) for v in g[col]] for k, (col, nd) in ARRAYS.items()}
            u["niv"] = compact([x if isinstance(x, str) else "n.d." for x in g["niveau_source"]])
            u["conf"] = compact([x if isinstance(x, str) else "n.d." for x in g["confiance"]])
            mi = []
            for x in g["confiance_motif"]:
                x = x if isinstance(x, str) else ""
                if x not in mot_idx:
                    mot_idx[x] = len(motifs)
                    motifs.append(x)
                mi.append(mot_idx[x])
            u["motif"] = compact(mi)
            first = g.dropna(subset=["geo"]).iloc[0]
            u["pop"] = _clean(first["pop"], 0)
            u["km2"] = _clean(first["km2"], 0)
            u["surf_src"] = first["surface_source"] if isinstance(first.get("surface_source"), str) else None
            u["n_ans"] = _clean(g["n_years"].max(), 0)
            if isinstance(first.get("periode_reelle"), str) and first.get("periode_reelle"):
                u["annees_reelles"] = first["periode_reelle"]
            units[geo] = u
        out = {"layer": layer, "period": period, "annees": periods[period], "motifs": motifs, "units": units}
        path = WEB_DATA / f"data_{layer}_{period}.json"
        path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        print(f"[export] {path.name:26s} {len(units):4d} unités  {path.stat().st_size/1e3:.0f} ko")

    sources = []
    for code, info in src_cfg["eurostat"]["datasets"].items():
        if info["phase"] > 2:
            continue
        meta = read_meta(RAW / "eurostat" / f"{code}.tsv.gz")
        sources.append({
            "code": code, "titre": info["titre"], "usage": info["usage"],
            "url": f"https://ec.europa.eu/eurostat/databrowser/view/{code}/default/table?lang=fr",
            "url_api": meta["url"], "date_extraction": meta["date_extraction"][:10],
            "licence": src_cfg["eurostat"]["licence"],
        })
    for name, url in src_cfg["gisco"]["files"].items():
        meta = read_meta(RAW / "gisco" / url.rsplit("/", 1)[1])
        titre = {"lau_2024": "Communes LAU 2024 (GISCO, 1:1M) — géométrie, population, surface",
                 "nuts_attributs_2024": "Typologies NUTS 2024 (littoral, montagne, urbain)"}.get(name, "Limites administratives GISCO 1:20M")
        sources.append({"code": f"GISCO {name}", "titre": titre,
                        "usage": "Géométries", "url": url, "url_api": url,
                        "date_extraction": meta["date_extraction"][:10], "licence": src_cfg["gisco"]["licence"]})
    for t, info in src_cfg["ssb"]["tables"].items():
        meta = read_meta(RAW / "ssb" / f"{t}.json")
        sources.append({"code": f"SSB {t}", "titre": info["titre"], "usage": info["usage"], "url": info["url_page"],
                        "url_api": meta["url"], "date_extraction": meta["date_extraction"][:10],
                        "licence": src_cfg["ssb"]["licence"]})
    for key, f in (("istat", "istat/DCSC_Occupancy_in_collective_accommodation.zip"), ("hagstofa", "hagstofa/SAM01603.json"),
                   ("statfin", "statfin/11lm.json"), ("ofs", "ofs/hesta_communes.json")):
        c = src_cfg["communes"][key]
        meta = read_meta(RAW / f)
        sources.append({"code": {"istat": "ISTAT communes", "hagstofa": "Hagstofa SAM01603", "statfin": "Statistics Finland 11lm",
                                 "ofs": "OFS HESTA communes"}[key], "titre": c["titre"], "usage": "Nuitées mensuelles par commune (zones)",
                        "url": c["url_page"], "url_api": meta["url"], "date_extraction": meta["date_extraction"][:10],
                        "licence": c["licence"]})
    meta = read_meta(RAW / "openholidays" / "countries.json")
    sources.append({"code": "OpenHolidays", "titre": "Vacances scolaires 2023-2025 par pays et subdivision",
                    "usage": "Indice de calendrier (pics liés aux vacances)", "url": "https://www.openholidaysapi.org",
                    "url_api": src_cfg["openholidays"]["base_url"], "date_extraction": meta["date_extraction"][:10],
                    "licence": src_cfg["openholidays"]["licence"]})

    # Calendrier des vacances : un fichier par couche (chargé à l'ouverture d'une fiche)
    cal = json.loads((PROCESSED / "calendar.json").read_text(encoding="utf-8"))
    by_layer: dict = {}
    for key, v in cal["unites"].items():
        layer, geo = key.split(":", 1)
        by_layer.setdefault(layer, {})[geo] = v
    for layer, d in by_layer.items():
        (WEB_DATA / f"calendar_{layer}.json").write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # Métadonnées des zones
    zones = json.loads((PROCESSED / "zones_resolved.json").read_text(encoding="utf-8"))
    zmeta = {z["id"]: {k: z.get(k) for k in ("nom", "pays", "type", "mode", "contexte", "approx", "sous_estimation", "nuts", "nuts2021", "cntr")}
             | {"communes": [c["nom"] for c in z.get("communes", [])]} for z in zones}
    (WEB_DATA / "zones_meta.json").write_text(json.dumps(zmeta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    meta_out = {
        "build": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "poids": cfg["poids"],
        "recouvrement_plateformes": cfg["recouvrement_plateformes"],
        "periodes": {k: v for k, v in periods.items()},
        "sources": sources,
        "calendrier_pays_couverts": sorted(cal["pays_couverts"]),
    }
    (WEB_DATA / "meta.json").write_text(json.dumps(meta_out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[export] meta.json")


if __name__ == "__main__":
    main()
