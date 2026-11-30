"""Indicateurs : intensité, densité, saisonnalité, rangs percentiles, indice de pression, confiance.

Les rangs percentiles sont calculés sur l'ensemble du panel unités × mois d'une même période
(et non mois par mois), cf. cahier des charges §4.2. Panel « pays » à part ; régions, NUTS 3 et
zones partagent un panel commun pour être comparables entre elles.

Sortie : data/processed/indices.parquet
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from pipeline.common import PROCESSED, load_yaml

SHARE_PLAT_MEDIUM = 0.30  # part plateformes (ajustée) au-delà de laquelle l'hypothèse de recouvrement pèse


def pct_rank(s: pd.Series) -> pd.Series:
    """Rang percentile 0-100 (rang moyen en cas d'égalité), NaN conservés."""
    n = s.notna().sum()
    if n <= 1:
        return pd.Series(np.where(s.notna(), 50.0, np.nan), index=s.index)
    return (s.rank(method="average") - 1) / (n - 1) * 100


def compute(cells: pd.DataFrame, weights: dict[str, float], n_ref_years: int = 3) -> pd.DataFrame:
    df = cells.copy()
    df["I"] = df["T"] / df["pop"] * 100
    df["D"] = df["T"] / df["km2"]
    mean_n = df.groupby(["layer", "period", "geo"])["N"].transform("mean")
    df["S"] = df["N"] / mean_n
    for col in ("I", "D", "S", "T", "N"):
        df.loc[~np.isfinite(df[col].astype(float)), col] = np.nan
    # Panel de rangs : pays à part ; régions, NUTS 3 et zones dans un panel commun (indices comparables
    # d'une couche à l'autre, cf. DECISIONS D-031).
    df["panel"] = np.where(df["layer"] == "pays", "pays", "infranational")
    grp = df.groupby(["panel", "period"])
    df["pI"] = grp["I"].transform(lambda s: pct_rank(np.log(s.where(s > 0))))
    df["pD"] = grp["D"].transform(lambda s: pct_rank(np.log(s.where(s > 0))))
    df["pS"] = grp["S"].transform(pct_rank)
    w = np.array([weights["intensite"], weights["densite"], weights["saisonnalite"]], dtype=float)
    w = w / w.sum()
    df["IP"] = w[0] * df["pI"] + w[1] * df["pD"] + w[2] * df["pS"]

    share_plat = df["N_plat_adj"] / df["N"]
    df["part_plateformes"] = share_plat
    reasons = []
    conf = []
    expected_years = df["period"].map(lambda p: n_ref_years if p == "ref" else 1)
    for col, default in (("partiel", False), ("sous_estimation", ""), ("approx", False), ("periode_reelle", ""),
                         ("hotels_seulement", False), ("methode_communale", "")):
        if col not in df:
            df[col] = default
        df[col] = df[col].fillna(default)
    for niveau, ny, ny_exp, plat, sp, flags, partiel, sous, approx, preel, hotels, meth in zip(
        df["niveau_source"], df["n_years"], expected_years, df["N_plat_raw"], share_plat, df["plat_flags"],
        df["partiel"], df["sous_estimation"], df["approx"], df["periode_reelle"], df["hotels_seulement"],
        df["methode_communale"],
    ):
        r = []
        if niveau == "n.d.":
            conf.append("n.d.")
            reasons.append("aucune donnée")
            continue
        if niveau in ("C", "D"):
            r.append(f"niveau {niveau}")
        if niveau == "B":
            r.append("niveau B (réparti depuis un niveau supérieur)")
        if partiel:
            r.append("secret statistique : somme partielle de communes (sous-estimée)")
        if meth == "clé de capacité":
            r.append("communes estimées par clé de capacité INSEE (erreur validée ~35-50 %, profil du département)")
        if meth == "proxy OSM":
            r.append("communes estimées par proxy OpenStreetMap (niveau D, calibré sur la Norvège)")
        if hotels:
            r.append("source communale limitée aux hôtels : chalets, campings, locations non comptés (sous-estimée)")
        if sous:
            r.append("probablement sous-estimée : " + sous.replace(",", ", "))
        if approx:
            r.append("périmètre NUTS plus large que la destination")
        if pd.isna(plat):
            r.append("plateformes non disponibles")
        elif sp > SHARE_PLAT_MEDIUM:
            r.append("forte part plateformes (recouvrement incertain)")
        if "u" in (flags or ""):
            r.append("donnée plateformes peu fiable (u)")
        if preel and ny < ny_exp:
            r.append(f"référence {preel.replace(',', '-')} (série SSB depuis 2024)")
        elif ny < ny_exp:
            r.append(f"période de référence incomplète ({ny}/{ny_exp} ans)")
        reasons.append("; ".join(r))
        if niveau in ("C", "D") or meth:
            conf.append("faible")
        elif r:
            conf.append("moyen")
        else:
            conf.append("élevé")
    df["confiance"] = conf
    df["confiance_motif"] = reasons
    return df


def main() -> None:
    cfg = load_yaml("poids.yaml")
    cells = pd.read_parquet(PROCESSED / "cells.parquet")
    zones = json.loads((PROCESSED / "zones_resolved.json").read_text(encoding="utf-8"))
    zmeta = pd.DataFrame([{"geo": z["id"], "layer": "zones", "sous_estimation": ",".join(z["sous_estimation"]),
                           "approx": bool(z.get("approx"))} for z in zones])
    cells = cells.merge(zmeta, on=["geo", "layer"], how="left")
    out = compute(cells, cfg["poids"], len(cfg["annees_reference"]))
    out.to_parquet(PROCESSED / "indices.parquet", index=False)
    ref = out[out["period"] == "ref"]
    print(f"[indices] {len(out)} cellules ; confiance (réf.) : {ref['confiance'].value_counts().to_dict()}")


if __name__ == "__main__":
    main()
