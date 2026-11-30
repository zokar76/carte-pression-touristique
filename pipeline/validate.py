"""Contrôles de qualité (§7) et analyses de sensibilité → data/processed/validation.json.

Le fichier VALIDATION.md cite ces résultats ; `python -m pipeline.validate` les régénère.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from pipeline import indices as ix
from pipeline.common import PROCESSED, days_in_month, load_yaml


def septile_class(s: pd.Series) -> pd.Series:
    br = s.dropna().quantile([k / 7 for k in range(1, 7)]).values
    return pd.Series(np.searchsorted(br, s.values, side="right"), index=s.index).where(s.notna())


def class_change_share(a: pd.Series, b: pd.Series) -> float:
    ca, cb = septile_class(a), septile_class(b)
    m = ca.notna() & cb.notna()
    return float((ca[m] != cb[m]).mean())


def _es53_test(r: pd.DataFrame) -> bool:
    br = r["IP"].dropna().quantile([k / 7 for k in range(1, 7)]).values
    e = r[r["geo"] == "ES53"].set_index("month")
    cls = lambda v: int(np.searchsorted(br, v, side="right"))  # noqa: E731
    summer, winter = cls(e.loc[[6, 7, 8], "IP"].mean()), cls(e.loc[[12, 1, 2], "IP"].mean())
    return summer >= 5 and summer - winter >= 3 and e.loc[[12, 1, 2], "S"].max() < 0.5


def main() -> dict:
    cfg = load_yaml("poids.yaml")
    om = pd.read_parquet(PROCESSED / "official_monthly.parquet")
    oa = pd.read_parquet(PROCESSED / "official_annual.parquet")
    cells = pd.read_parquet(PROCESSED / "cells.parquet")
    df = pd.read_parquet(PROCESSED / "indices.parquet")
    geos = set(cells["geo"])
    res: dict = {}

    # 1. Somme des mois = total annuel publié (< 2 %)
    t = om[(om["c_resid"] == "TOTAL") & om["geo"].isin(geos)]
    s = t.groupby(["geo", "year"]).agg(sum12=("nights", "sum"), n=("nights", "count")).reset_index()
    s = s[s["n"] == 12].merge(oa[oa["c_resid"] == "TOTAL"][["geo", "year", "nights"]], on=["geo", "year"])
    s = s[s["nights"] > 0]
    s["ecart"] = (s["sum12"] / s["nights"] - 1).abs()
    bad = s[s["ecart"] > 0.02]
    res["mois_vs_annuel"] = {"paires": len(s), "ecart_max": float(s["ecart"].max()),
                             "hors_tolerance": bad[["geo", "year", "ecart"]].round(4).values.tolist()}

    # 2. Somme des NUTS 2 ≈ pays (< 5 %)
    # Limité aux années affichées et aux pays-années où toutes les régions NUTS 2024 du pays
    # ont 12 mois (avant 2023, NL et PT sont publiés en NUTS 2021 → régions NUTS 2024 n.d.).
    years = cfg["annees_affichables"]
    n2 = t[(t["geo"].str.len() == 4) & t["year"].isin(years)].copy()
    n2["cc"] = n2["geo"].str[:2]
    expected = pd.Series([g for g in geos if len(g) == 4]).str[:2].value_counts()
    full = n2.groupby(["cc", "year"])["nights"].count() == n2["cc"].map(expected).groupby([n2["cc"], n2["year"]]).first() * 12
    incomplete = [f"{cc}-{y}" for (cc, y), ok in full.items() if not ok]
    n2 = n2.set_index(["cc", "year"]).loc[full[full].index].reset_index()
    agg = n2.groupby(["cc", "year", "month"])["nights"].sum(min_count=1).reset_index()
    nat = t[t["geo"].str.len() == 2].rename(columns={"geo": "cc", "nights": "nat"})[["cc", "year", "month", "nat"]]
    c = agg.merge(nat, on=["cc", "year", "month"]).dropna()
    c = c[c["nat"] > 0]
    c["ecart"] = (c["nights"] / c["nat"] - 1).abs()
    by = c.groupby("cc")["ecart"].max()
    res["nuts2_vs_pays"] = {"cellules": len(c), "ecart_max": float(by.max()),
                            "pays_hors_tolerance": by[by > 0.05].index.tolist(),
                            "pays_annees_incompletes_exclues": incomplete}

    # 3. Valeurs négatives / intensités aberrantes
    res["negatives"] = int((df[["N", "T", "I", "D"]] < 0).sum().sum())
    hi = df[(df["I"] > 500)]
    # Valeurs > 500 touristes / 100 hab. vérifiées manuellement et expliquées (§7 du cahier des charges)
    expliquees = {
        "mont-saint-michel": "commune de 23 habitants (INSEE 2023) avec hôtels intra-muros : ratio mécaniquement extrême",
    }
    res["intensite_sup_500"] = hi[~hi["geo"].isin(expliquees)][["layer", "period", "geo", "month", "I"]].round(1).values.tolist()
    res["intensite_sup_500_expliquees"] = {g: {"motif": m, "I_max": round(float(hi[hi["geo"] == g]["I"].max()), 0)}
                                          for g, m in expliquees.items() if (hi["geo"] == g).any()}

    # 4. Sensibilité aux pondérations (±0,15 sur chaque poids, renormalisé)
    ref = df[(df["period"] == "ref")]
    sens = {}
    for layer in ("regions", "pays", "nuts3", "zones"):
        r = ref[ref["layer"] == layer]
        base = r["IP"]
        for k in ("intensite", "densite", "saisonnalite"):
            for delta in (-0.15, 0.15):
                w = dict(cfg["poids"])
                w[k] = max(0.0, w[k] + delta)
                tot = sum(w.values())
                ip = sum(w[n] / tot * r[col] for n, col in (("intensite", "pI"), ("densite", "pD"), ("saisonnalite", "pS")))
                sens[f"{layer}:{k}{delta:+.2f}"] = round(class_change_share(base, ip), 4)
    res["sensibilite_poids"] = sens

    # 5. Sensibilité au recouvrement plateformes (0 et 1 au lieu de 0,5)
    over = {}
    cr = cells[cells["period"] == "ref"]
    base = ix.compute(cr, cfg["poids"])
    for r_ in (0.0, 1.0):
        alt = cr.copy()
        alt["N_plat_adj"] = alt["N_plat_raw"] * (1 - r_)
        factor = (alt["N_off"] + alt["N_plat_adj"].fillna(0)) / alt["N"]
        alt["N"] = alt["N"] * factor
        alt["T"] = alt["T"] * factor
        a = ix.compute(alt, cfg["poids"])
        for layer in ("regions", "pays", "nuts3", "zones"):
            m = base["layer"] == layer
            over[f"{layer}:r={r_}"] = round(class_change_share(base.loc[m, "IP"], a.loc[m, "IP"]), 4)
    res["sensibilite_recouvrement"] = over

    # 6. Validation croisée de la cascade : niveau C (annuel × profil national) vs A.
    reg = t[(t["geo"].str.len() == 4) & t["year"].isin(cfg["annees_reference"])].copy()
    reg["cc"] = reg["geo"].str[:2]
    natp = t[t["geo"].str.len() == 2].copy()
    natp["share"] = natp["nights"] / natp.groupby(["geo", "year"])["nights"].transform("sum")
    reg = reg.merge(natp.rename(columns={"geo": "cc"})[["cc", "year", "month", "share"]], on=["cc", "year", "month"])
    reg["annual"] = reg.groupby(["geo", "year"])["nights"].transform("sum")
    reg["estC"] = reg["annual"] * reg["share"]
    reg = reg[reg["nights"] > 0].dropna(subset=["estC"])
    reg["ape"] = (reg["estC"] / reg["nights"] - 1).abs()
    # erreur de classe de saisonnalité induite
    reg["S_A"] = reg["nights"] / reg.groupby(["geo", "year"])["nights"].transform("mean")
    reg["S_C"] = reg["estC"] / reg.groupby(["geo", "year"])["estC"].transform("mean")
    res["cascade_C_vs_A"] = {
        "cellules": len(reg),
        "erreur_absolue_moyenne_pct": round(float(reg["ape"].mean() * 100), 1),
        "erreur_mediane_pct": round(float(reg["ape"].median() * 100), 1),
        "p90_pct": round(float(reg["ape"].quantile(0.9) * 100), 1),
        "pire_regions": reg.groupby("geo")["ape"].mean().sort_values().tail(5).round(3).to_dict(),
    }

    # 7. Tests de vraisemblance (§7)
    rr = ref[ref["layer"] == "regions"].set_index(["geo", "month"])
    amp = ref[ref["layer"] == "regions"].groupby("geo")["S"].max()
    rank_amp = amp.rank(ascending=False)
    def prof(g, col="N"):
        return rr.loc[g][col].reindex(range(1, 13)).values
    hr = prof("HR03")
    es = prof("ES53")
    ith1, ith2 = prof("ITH1"), prof("ITH2")
    no7 = prof("NO07")
    tests = {
        "Croatie adriatique (HR03) parmi les 10 % les plus saisonnières, pic juillet-août": bool(
            rank_amp["HR03"] <= len(amp) * 0.10 and int(np.nanargmax(hr)) + 1 in (7, 8)),
        "Régions capitales (FR10, DE30) : saisonnalité faible (amplitude max S < 1,3)": bool(
            amp["FR10"] < 1.3 and amp["DE30"] < 1.3),
        "Dolomites (ITH1, ITH2) bimodales : pic hiver (jan-mars) > creux (avr-mai, nov) et pic été": bool(all(
            np.nanmax(p[[0, 1, 2]]) > np.nanmin(p[[3, 4, 10]]) * 1.3 and int(np.nanargmax(p)) + 1 in (7, 8)
            for p in (ith1, ith2))),
        "Nord-Norge (NO07, proxy Lofoten) : pic estival + pic secondaire fév-mars > nov-janv": bool(
            int(np.nanargmax(no7)) + 1 in (6, 7, 8) and np.nanmax(no7[[1, 2]]) > np.nanmax(no7[[10, 11, 0]])),
        # « Très chargées en été, calmes en hiver » : été dans les 2 classes les plus hautes,
        # hiver (moyenne DJF) au moins 3 classes plus bas, et saisonnalité hivernale < 0,5.
        "Baléares (ES53) : été classe ≥ 6, hiver ≥ 3 classes plus bas, S hiver < 0,5": bool(
            _es53_test(ref[ref["layer"] == "regions"]))
        ,
    }
    res["vraisemblance"] = tests
    res["profils"] = {g: [round(x) for x in prof(g)] for g in ("HR03", "ES53", "ITH1", "ITH2", "NO07", "FR10")}
    res["amplitude_rang"] = {g: int(rank_amp[g]) for g in ("HR03", "ES53", "FR10", "DE30")}
    res["n_regions_amplitude"] = int(len(amp))

    res.update(phase2(cfg, om, oa, df))
    res.update(phase2b(om, df))
    res.update(capacity_key_validation(om, json.loads((PROCESSED / "zones_resolved.json").read_text(encoding="utf-8"))))
    (PROCESSED / "validation.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k not in ("profils",)}, ensure_ascii=False, indent=1)[:6000])
    return res



def _err(est: pd.Series, ref: pd.Series) -> dict:
    m = ref.notna() & est.notna() & (ref > 0)
    e = (est[m] / ref[m] - 1).abs()
    return {"cellules": int(m.sum()), "erreur_absolue_moyenne_pct": round(float(e.mean() * 100), 1),
            "erreur_mediane_pct": round(float(e.median() * 100), 1), "p90_pct": round(float(e.quantile(0.9) * 100), 1)}


def phase2(cfg, om, oa, df) -> dict:
    res = {}
    det = pd.read_parquet(PROCESSED / "nuts3_monthly_detail.parquet")
    n3a = pd.read_parquet(PROCESSED / "nuts3_annual.parquet")
    a = det[det["nights_A"].notna()].copy()

    # Niveau C pour les NUTS 3 : total annuel officiel NUTS 3 × profil mensuel national
    nat = om[(om["c_resid"] == "TOTAL") & (om["level"] == 0)][["geo", "year", "month", "nights"]].rename(columns={"geo": "cc", "nights": "nat"})
    nat["share_nat"] = nat["nat"] / nat.groupby(["cc", "year"])["nat"].transform("sum")
    ann = n3a[n3a["source"] == "officiel"][["geo", "year", "nights"]].rename(columns={"nights": "annual"})
    a["cc"] = a["geo"].str[:2]
    a = a.merge(nat[["cc", "year", "month", "share_nat"]], on=["cc", "year", "month"], how="left").merge(ann, on=["geo", "year"], how="left")
    a["nights_C"] = a["annual"] * a["share_nat"]

    # Ajustement du niveau C par l'indice de calendrier (validation croisée sur 2 groupes de pays)
    cal = json.loads((PROCESSED / "calendar.json").read_text(encoding="utf-8"))["unites"]
    k_u = {(g.split(":")[1], m + 1): v["K_mois"][m] for g, v in cal.items() if g.startswith("nuts3:") and "K_mois" in v for m in range(12)}
    k_c = {(g.split(":")[1], m + 1): v["K_mois"][m] for g, v in cal.items() if g.startswith("pays:") and "K_mois" in v for m in range(12)}
    a["dK"] = [(k_u.get((g, m), np.nan) - k_c.get((c, m), np.nan)) / 100 for g, c, m in zip(a["geo"], a["cc"], a["month"])]
    b = a.dropna(subset=["dK", "nights_C"]).copy()
    countries = sorted(b["cc"].unique())
    folds = [set(countries[0::2]), set(countries[1::2])]

    def adjusted(frame, beta):
        f = frame.copy()
        f["w"] = f["share_nat"] * np.clip(1 + beta * f["dK"], 0.05, None)
        f["w"] = f["w"] / f.groupby(["geo", "year"])["w"].transform("sum")
        return f["annual"] * f["w"]

    betas = np.round(np.arange(0, 3.01, 0.1), 2)
    before, after, chosen = [], [], []
    for k in (0, 1):
        train, test = b[b["cc"].isin(folds[k])], b[b["cc"].isin(folds[1 - k])]
        errs = [((adjusted(train, be) / train["nights_A"] - 1).abs().mean(), be) for be in betas]
        best = min(errs)[1]
        chosen.append(float(best))
        before.append((test["nights_C"] / test["nights_A"] - 1).abs())
        after.append((adjusted(test, best) / test["nights_A"] - 1).abs())
    res["ajustement_calendrier_C"] = {
        "beta_par_pli": chosen, "cellules": int(sum(len(x) for x in before)),
        "pays": countries,
        "erreur_moyenne_avant_pct": round(float(pd.concat(before).mean() * 100), 1),
        "erreur_moyenne_apres_pct": round(float(pd.concat(after).mean() * 100), 1),
        "erreur_mediane_avant_pct": round(float(pd.concat(before).median() * 100), 1),
        "erreur_mediane_apres_pct": round(float(pd.concat(after).median() * 100), 1),
    }

    # Validation croisée de la cascade sur les NUTS 3 publiés en mensuel (A) : B et C vs A
    res["cascade_nuts3"] = {"B_vs_A": _err(a["nights_B"], a["nights_A"]), "C_vs_A": _err(a["nights_C"], a["nights_A"]),
                            "D_vs_A": "non disponible (proxys : phase 3)"}
    top20 = a.groupby("geo")["nights_A"].sum().sort_values(ascending=False).head(20).index
    t20 = a[a["geo"].isin(top20)]
    res["cascade_20_nuts3"] = {"unites": list(top20), "B_vs_A": _err(t20["nights_B"], t20["nights_A"]),
                               "C_vs_A": _err(t20["nights_C"], t20["nights_A"]),
                               "par_unite_B_pct": {g: round(float((x["nights_B"] / x["nights_A"] - 1).abs().mean() * 100), 1) for g, x in t20.groupby("geo")}}

    # Somme des NUTS 3 ≈ NUTS 2 parent (annuel officiel, < 5 %)
    o3 = n3a[(n3a["source"] == "officiel") & n3a["year"].isin(cfg["annees_affichables"])].copy()
    o3["parent"] = o3["geo"].str[:4]
    s3 = o3.groupby(["parent", "year"])["nights"].sum().reset_index()
    p2 = oa[(oa["c_resid"] == "TOTAL") & (oa["geo"].str.len() == 4)][["geo", "year", "nights"]].rename(columns={"geo": "parent", "nights": "n2"})
    c = s3.merge(p2, on=["parent", "year"]).query("n2 > 0")
    c["ecart"] = (c["nights"] / c["n2"] - 1).abs()
    bad = c[c["ecart"] > 0.05]
    res["nuts3_vs_nuts2"] = {"paires": len(c), "ecart_median": round(float(c["ecart"].median()), 4),
                             "hors_tolerance": bad[["parent", "year", "ecart"]].round(3).values.tolist()[:40],
                             "n_hors_tolerance": len(bad)}

    # Communes SSB (somme) vs Eurostat NUTS 3 mensuel (Norvège)
    from pipeline.geometry import NO_FYLKE_NUTS3
    ssb = pd.read_parquet(PROCESSED / "ssb_monthly.parquet")
    st = ssb[ssb["origin"] == "TOTAL"].copy()
    st["geo"] = st["kommune"].str[:2].map(NO_FYLKE_NUTS3)
    sg = st.groupby(["geo", "year", "month"])["nights"].sum(min_count=1).reset_index()
    e3 = om[(om["c_resid"] == "TOTAL") & om["geo"].str.startswith("NO") & (om["geo"].str.len() == 5)][["geo", "year", "month", "nights"]].rename(columns={"nights": "es"})
    m = sg.merge(e3, on=["geo", "year", "month"]).dropna()
    m["ratio"] = m["nights"] / m["es"]
    res["ssb_communes_vs_eurostat_nuts3"] = {
        "cellules": len(m), "ratio_median": round(float(m["ratio"].median()), 3),
        "ratio_p10": round(float(m["ratio"].quantile(0.1)), 3), "ratio_p90": round(float(m["ratio"].quantile(0.9)), 3),
        "lecture": "ratio < 1 : cellules communales masquées par le secret statistique (somme partielle)"}
    ssb_t = st[st["year"].isin([2024, 2025])]
    res["ssb_part_cellules_partielles"] = round(float(ssb_t["partiel"].mean()), 3)

    # Vraisemblance sur les zones
    z = df[(df["layer"] == "zones") & (df["period"] == "ref")].set_index(["geo", "month"])

    def prof(g):
        return z.loc[g]["N"].reindex(range(1, 13)).values
    lo, do = prof("lofoten"), prof("dolomites")
    res["vraisemblance_zones"] = {
        "Lofoten (communes SSB) : pic estival + pic secondaire fév-mars > nov-janv": bool(
            int(np.nanargmax(lo)) + 1 in (6, 7, 8) and np.nanmax(lo[[1, 2]]) > np.nanmax(lo[[10, 11, 0]])),
        "Dolomites (BZ+TN+BL) bimodales": bool(
            np.nanmax(do[[0, 1, 2]]) > np.nanmin(do[[3, 4, 10]]) * 1.3 and int(np.nanargmax(do)) + 1 in (7, 8)),
    }
    res["profils_zones"] = {g: [None if np.isnan(x) else round(float(x)) for x in prof(g)] for g in ("lofoten", "dolomites", "senja", "geirangerfjord", "tromso")}
    cov = z.groupby(level=0)["niveau_source"].agg(lambda s: (s != "n.d.").any())
    res["zones_couverture"] = {"total": int(len(cov)), "avec_donnees": int(cov.sum()), "nd": sorted(cov[~cov].index)}
    return res



def phase2b(om, df) -> dict:
    """Sources communales : cohérence avec Eurostat et vraisemblance des zones communales."""
    res = {}
    cm = pd.read_parquet(PROCESSED / "communes_monthly.parquet")
    e = om[(om["c_resid"] == "TOTAL")][["geo", "year", "month", "nights"]].rename(columns={"nights": "es"})
    # Italie : somme des communes publiées par province vs Eurostat NUTS 3 mensuel (A, 2024-2025)
    it = cm[(cm["cc"] == "IT") & cm["nuts3"].notna()].groupby(["nuts3", "year", "month"])["nights"].sum().reset_index()
    m = it.merge(e.rename(columns={"geo": "nuts3"}), on=["nuts3", "year", "month"]).query("es > 0")
    m["ratio"] = m["nights"] / m["es"]
    res["istat_communes_vs_eurostat_nuts3"] = {
        "cellules": len(m), "ratio_median": round(float(m["ratio"].median()), 3),
        "ratio_p10": round(float(m["ratio"].quantile(0.1)), 3), "ratio_p90": round(float(m["ratio"].quantile(0.9)), 3),
        "lecture": "< 1 : communes non diffusées (secret statistique) ; > 1 : écarts de champ ou de révision"}
    # Islande : somme des communes vs Eurostat IS00 mensuel
    isl = cm[cm["cc"] == "IS"].groupby(["year", "month"])["nights"].sum().reset_index().assign(geo="IS00")
    m = isl.merge(e, on=["geo", "year", "month"]).query("es > 0")
    m["ratio"] = m["nights"] / m["es"]
    res["hagstofa_communes_vs_eurostat_IS00"] = {
        "cellules": len(m), "ratio_median": round(float(m["ratio"].median()), 3),
        "ratio_min": round(float(m["ratio"].min()), 3), "ratio_max": round(float(m["ratio"].max()), 3)}
    z = df[(df["layer"] == "zones") & (df["period"] == "ref")].set_index(["geo", "month"])

    def prof(g):
        return z.loc[g]["N"].reindex(range(1, 13)).values
    vg, ab, levi, ct = prof("val-gardena"), prof("alta-badia"), prof("levi"), prof("cinque-terre")
    res["vraisemblance_zones_communales"] = {
        "Val Gardena et Alta Badia bimodales (hiver et été > 5 × avril-mai)": bool(all(
            min(np.nanmax(p[[0, 1, 2]]), np.nanmax(p[[6, 7]])) > 5 * np.nanmax(p[[3, 4]]) for p in (vg, ab))),
        "Levi (Kittilä) : pic hivernal (déc.-mars > juin-août)": bool(np.nanmean(levi[[11, 0, 1, 2]]) > np.nanmean(levi[[5, 6, 7]])),
        "Cinque Terre : été > 10 × janvier": bool(np.nanmax(ct[[6, 7]]) > 10 * ct[0]),
    }
    res["profils_zones_communales"] = {g: [None if np.isnan(x) else round(float(x)) for x in prof(g)]
                                       for g in ("cinque-terre", "val-gardena", "zermatt", "levi", "vik", "braies")}
    return res



def capacity_key_validation(om, zones_df) -> dict:
    """Validation de la clé de capacité (méthode française) sur l'Italie, où la vérité communale existe.

    Estimation = nuitées mensuelles Eurostat du NUTS 3 (niveau A, 2024-2025) × lits de la commune / lits du NUTS 3.
    """
    cm = pd.read_parquet(PROCESSED / "communes_monthly.parquet")
    cap = pd.read_parquet(PROCESSED / "istat_capacity.parquet")
    it = cm[(cm["cc"] == "IT") & cm["year"].isin([2024, 2025]) & cm["nuts3"].notna()]
    n3 = it[["lau", "nuts3"]].drop_duplicates()
    # toutes les communes (y compris non diffusées en mensuel) pour le total de lits du NUTS 3
    an = pd.read_parquet(PROCESSED / "communes_annual.parquet")[["lau", "nuts3"]].drop_duplicates()
    allc = pd.concat([n3, an]).drop_duplicates("lau")
    cap = cap.merge(allc, on="lau", how="inner")
    cap["share"] = cap["lits_total"] / cap.groupby(["nuts3", "year"])["lits_total"].transform("sum")
    e = om[(om["c_resid"] == "TOTAL") & (om["geo"].str.len() == 5)][["geo", "year", "month", "nights"]].rename(
        columns={"geo": "nuts3", "nights": "es"})
    m = it.merge(cap[["lau", "year", "share"]], on=["lau", "year"]).merge(e, on=["nuts3", "year", "month"])
    m = m[(m["nights"] > 0) & m["es"].notna()]
    m["est"] = m["es"] * m["share"]
    ape = (m["est"] / m["nights"] - 1).abs()
    ann = m.groupby(["lau", "year"]).agg(est=("est", "sum"), vrai=("nights", "sum"))
    ape_a = (ann["est"] / ann["vrai"] - 1).abs()
    # profil saisonnier : corrélation des parts mensuelles
    corr = m.groupby(["lau", "year"]).apply(lambda g: g["est"].corr(g["nights"]) if len(g) == 12 else np.nan)
    res = {"cellules": int(len(m)), "communes": int(m["lau"].nunique()),
           "erreur_mensuelle_mediane_pct": round(float(ape.median() * 100), 1),
           "erreur_mensuelle_moyenne_pct": round(float(ape.mean() * 100), 1),
           "erreur_annuelle_mediane_pct": round(float(ape_a.median() * 100), 1),
           "correlation_profil_mediane": round(float(corr.median()), 2)}
    # à l'échelle des zones italiennes définies par communes
    zz = {}
    for z in zones_df:
        if z["pays"] == "IT" and z["mode"] == "communes":
            g = m[m["lau"].isin(z["lau"])].groupby(["year", "month"])[["est", "nights"]].sum()
            if len(g):
                zz[z["id"]] = {"erreur_mensuelle_mediane_pct": round(float((g["est"] / g["nights"] - 1).abs().median() * 100), 1),
                               "erreur_annuelle_pct": round(float((g["est"].sum() / g["nights"].sum() - 1) * 100), 1)}
    res["par_zone"] = zz
    return {"cle_capacite_validation_italie": res}


if __name__ == "__main__":
    main()
