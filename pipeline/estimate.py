"""Estimation des nuitées par cellule (couche × unité × période × mois) — cascade A/B/C/D.

Couches
- pays (NUTS 0) et regions (NUTS 2) : A = tour_occ_nin2m ; C = annuel × profil national (repli).
- nuts3 : A = tour_occ_nin2m publié en NUTS 3 (416 régions) ; sinon B = NUTS 2 mensuel × part
  annuelle officielle du NUTS 3 dans son NUTS 2 (tour_occ_nin3) ; plateformes : NUTS 2 mensuel ×
  part annuelle plateformes (tour_ce_oan3).
- zones : somme des unités NUTS membres ; ou communes norvégiennes SSB 12894 (A) + plateformes
  NUTS 3 réparties au prorata des nuitées officielles communales (B) ; sinon n.d.

Sortie : data/processed/cells.parquet
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from pipeline.common import PROCESSED, days_in_month, load_yaml

LAYER_LEVEL = {"pays": 0, "regions": 2}
NIV_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3, "n.d.": 4}


# ---------------------------------------------------------------- officiel NUTS 0 / 2
def _official_with_fallback(om: pd.DataFrame, oa: pd.DataFrame) -> pd.DataFrame:
    """Nuitées officielles TOTAL par geo/année/mois (niveaux 0 et 2), avec niveau A ou C."""
    m = om[(om["c_resid"] == "TOTAL") & om["level"].isin([0, 2])][["geo", "level", "year", "month", "nights"]].copy()
    m["niveau"] = np.where(m["nights"].notna(), "A", None)
    nat = m[(m["level"] == 0) & m["nights"].notna()].copy()
    nat["share"] = nat["nights"] / nat.groupby(["geo", "year"])["nights"].transform("sum")
    complete = nat.groupby(["geo", "year"])["month"].transform("count") == 12
    nat = nat[complete][["geo", "year", "month", "share"]].rename(columns={"geo": "cc"})
    ann = oa[(oa["c_resid"] == "TOTAL")][["geo", "year", "nights"]].rename(columns={"nights": "annual"})
    geos = m[["geo", "level"]].drop_duplicates()
    years = sorted(m["year"].unique())
    grid = geos.merge(pd.DataFrame({"year": years}), how="cross").merge(pd.DataFrame({"month": range(1, 13)}), how="cross")
    g = grid.merge(m, on=["geo", "level", "year", "month"], how="left")
    missing = g["nights"].isna()
    if missing.any():
        g["cc"] = g["geo"].str[:2]
        g = g.merge(ann, on=["geo", "year"], how="left").merge(nat, on=["cc", "year", "month"], how="left")
        n_obs = g.groupby(["geo", "year"])["nights"].transform("count")
        use_c = missing & (n_obs == 0) & g["annual"].notna() & g["share"].notna()
        g.loc[use_c, "nights"] = g.loc[use_c, "annual"] * g.loc[use_c, "share"]
        g.loc[use_c, "niveau"] = "C"
        g = g.drop(columns=["cc", "annual", "share"])
    return g


def _shares(annual: pd.DataFrame, codes: list[str], years: list[int]) -> pd.DataFrame:
    """Part annuelle de chaque NUTS 3 dans son NUTS 2 parent, par année (repli : année la plus proche)."""
    a = annual[annual["geo"].isin(codes)].pivot_table(index="geo", columns="year", values="nights")
    out = []
    for y in years:
        if a.empty:
            break
        col = min(a.columns, key=lambda c: (abs(c - y), -c))
        s = a[y] if y in a.columns else a[col]
        s = s.fillna(a.apply(lambda r: r.dropna().iloc[-1] if r.notna().any() else np.nan, axis=1))
        df = pd.DataFrame({"geo": s.index, "v": s.values, "year": y})
        df["parent"] = df["geo"].str[:4]
        df["share"] = df["v"] / df.groupby("parent")["v"].transform("sum")
        out.append(df[["geo", "parent", "year", "share"]])
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["geo", "parent", "year", "share"])


def _nuts3_monthly(om, n3a, plat, years, n3_codes):
    """Officiel et plateformes NUTS 3 mensuels, niveaux A (publié) ou B (réparti)."""
    off2 = om[(om["c_resid"] == "TOTAL") & (om["level"] == 2)][["geo", "year", "month", "nights"]].rename(columns={"geo": "parent", "nights": "off2"})
    plat2 = plat.rename(columns={"geo": "parent", "plat_raw": "plat2"})
    sh_off = _shares(n3a[n3a["source"] == "officiel"], n3_codes, years)
    sh_pl = _shares(n3a[n3a["source"] == "plateformes"], n3_codes, years).rename(columns={"share": "share_pl"})
    g = sh_off.merge(sh_pl[["geo", "year", "share_pl"]], on=["geo", "year"], how="left")
    g["share_pl"] = g["share_pl"].fillna(g["share"])
    g = g.merge(pd.DataFrame({"month": range(1, 13)}), how="cross")
    g = g.merge(off2, on=["parent", "year", "month"], how="left").merge(plat2[["parent", "year", "month", "plat2", "plat_flag"]], on=["parent", "year", "month"], how="left")
    g["nights_B"] = g["off2"] * g["share"]
    g["plat_raw"] = g["plat2"] * g["share_pl"]
    a3 = om[(om["c_resid"] == "TOTAL") & (om["level"] == 3)][["geo", "year", "month", "nights"]].rename(columns={"nights": "nights_A"})
    full = a3.dropna().groupby(["geo", "year"])["month"].transform("count") == 12
    a3 = a3.dropna()[full]
    g = g.merge(a3, on=["geo", "year", "month"], how="left")
    g["nights"] = g["nights_A"].fillna(g["nights_B"])
    g["niveau"] = np.where(g["nights_A"].notna(), "A", np.where(g["nights_B"].notna(), "B", "n.d."))
    g["level"] = 3
    return g[["geo", "level", "year", "month", "nights", "niveau", "plat_raw", "plat_flag", "nights_A", "nights_B"]]


def _surfaces(area, geo_area):
    land = area[area["landuse"] == "L0008"].sort_values("year").groupby("geo").tail(1)[["geo", "km2"]]
    tot = area[area["landuse"] == "TOTAL"].sort_values("year").groupby("geo").tail(1)[["geo", "km2"]]
    surf = land.assign(surface_source="Eurostat reg_area3 (surface terrestre)")
    surf = pd.concat([surf, tot[~tot["geo"].isin(surf["geo"])].assign(surface_source="Eurostat reg_area3 (surface totale)")])
    ga = geo_area[~geo_area["geo"].isin(surf["geo"])].rename(columns={"km2_geom": "km2"})
    return pd.concat([surf, ga.assign(surface_source="Calculée sur la géométrie GISCO 1:20M (sphère)")], ignore_index=True)


def _pick_by_year(df: pd.DataFrame, value: str, years: list[int]) -> pd.DataFrame:
    """Valeur moyenne sur `years`, avec repli sur l'année disponible la plus proche."""
    out = []
    for geo, grp in df.groupby("geo"):
        avail = grp.set_index("year")[value]
        vals = [avail.loc[y] if y in avail.index else avail.loc[min(avail.index, key=lambda a: (abs(a - y), -a))] for y in years]
        out.append((geo, float(np.mean(vals))))
    return pd.DataFrame(out, columns=["geo", value])


def _aggregate(cells: pd.DataFrame, periods: dict, pop: pd.DataFrame, surf: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for period, years in periods.items():
        sub = cells[cells["year"].isin(years)].copy()
        sub.loc[sub["N"].isna(), "niveau"] = None  # une année manquante ne dégrade pas les autres
        agg = (sub.groupby(["geo", "level", "month"]).agg(
            N_off=("nights", "mean"), N_plat_raw=("plat_raw", "mean"), N_plat_adj=("plat_adj", "mean"),
            N=("N", "mean"), T=("T", "mean"), n_years=("N", "count"),
            niveau_source=("niveau", lambda s: max(s.dropna(), key=lambda x: NIV_ORDER[x], default="n.d.")),
            plat_flags=("plat_flag", lambda s: "".join(sorted(set("".join(s.dropna().astype(str)))))),
        ).reset_index())
        agg["period"] = period
        p = _pick_by_year(pop[pop["geo"].isin(agg["geo"].unique())], "pop", years)
        rows.append(agg.merge(p, on="geo", how="left").merge(surf, on="geo", how="left"))
    out = pd.concat(rows, ignore_index=True)
    out.loc[out["N"].isna(), "niveau_source"] = "n.d."
    return out


def _finish(cells: pd.DataFrame, overlap_cfg: dict) -> pd.DataFrame:
    cells["overlap"] = cells["geo"].str[:2].map(overlap_cfg.get("par_pays") or {}).fillna(overlap_cfg["defaut"])
    cells["plat_adj"] = cells["plat_raw"] * (1 - cells["overlap"])
    cells["N"] = cells["nights"] + cells["plat_adj"].fillna(0)
    cells.loc[cells["nights"].isna(), "N"] = np.nan
    cells["days"] = [days_in_month(y, m) for y, m in zip(cells["year"], cells["month"])]
    cells["T"] = cells["N"] / cells["days"]
    return cells


# ---------------------------------------------------------------- zones
def _ssb_fill(ssb_t: pd.DataFrame, om: pd.DataFrame) -> pd.DataFrame:
    """Cellules SSB masquées (secret statistique) : résidu Eurostat NUTS 3 mensuel − somme des
    cellules communales publiées, réparti à parts égales entre les cellules masquées du NUTS 3.
    Les cellules ainsi complétées sont marquées `estime` (niveau B)."""
    es = om[(om["c_resid"] == "TOTAL") & om["geo"].str.startswith("NO") & (om["geo"].str.len() == 5)]
    es = es[["geo", "year", "month", "nights"]].rename(columns={"geo": "nuts3", "nights": "es"})
    t = ssb_t.copy()
    t["known"] = t["nights"].fillna(0)
    g = t.groupby(["nuts3", "year", "month"]).agg(known=("known", "sum"), n_null=("n_null", "sum")).reset_index()
    g = g.merge(es, on=["nuts3", "year", "month"], how="left")
    g["fill"] = np.where((g["n_null"] > 0) & g["es"].notna(), np.clip(g["es"] - g["known"], 0, None) / g["n_null"].clip(lower=1), np.nan)
    t = t.merge(g[["nuts3", "year", "month", "fill"]], on=["nuts3", "year", "month"], how="left")
    can = (t["n_null"] > 0) & t["fill"].notna()
    t["estime"] = can
    t.loc[can, "nights"] = t.loc[can, "known"] + t.loc[can, "n_null"] * t.loc[can, "fill"]
    t["partiel"] = (t["n_null"] > 0) & ~can
    return t.drop(columns=["known", "fill"])


def _zone_from_communes(z, cm, ca, c3, n3_off, periods, overlap_cfg, lau_i):
    """Zone définie par des communes hors Norvège (ISTAT, Hagstofa, Statistics Finland, OFS).

    Officiel : mensuel communal (A) ; à défaut, annuel communal × profil mensuel officiel du NUTS 3 (C).
    Plateformes : NUTS 3 mensuel × part de la commune dans les nuitées officielles annuelles du NUTS 3 (B).
    Retourne None si aucune commune n'a de donnée.
    """
    codes = z["lau"]
    sub = cm[cm["lau"].isin(codes)]
    subA = ca[ca["lau"].isin(codes)]
    if sub.empty and subA.empty:
        return None
    hotels_only = bool(sub["hotels_seulement"].any()) if not sub.empty else False
    rho = (overlap_cfg.get("par_pays") or {}).get(z["pays"], overlap_cfg["defaut"])
    nuts3_of = {}
    for lau_id in codes:
        n = sub[sub["lau"] == lau_id]["nuts3"].dropna()
        n = n if not n.empty else subA[subA["lau"] == lau_id]["nuts3"].dropna()
        nuts3_of[lau_id] = n.iloc[0] if not n.empty else z.get("contexte")
    out = []
    for period, years in periods.items():
        per_year = []
        for y in years:
            tot = np.zeros(12)
            plat = np.zeros(12)
            has = np.zeros(12, dtype=bool)
            has_plat = False
            level_c = partiel = False
            for lau_id in codes:
                s = sub[(sub["lau"] == lau_id) & (sub["year"] == y)].set_index("month")["nights"].reindex(range(1, 13))
                n3 = nuts3_of[lau_id]
                prof = c3[(c3["geo"] == n3) & (c3["year"] == y)].set_index("month")
                if s.notna().all():
                    vals = s.values
                else:
                    a = subA[(subA["lau"] == lau_id) & (subA["year"] == y)]["nights"]
                    if not a.empty and pd.notna(a.iloc[0]) and not prof.empty and prof["nights"].notna().all():
                        vals = a.iloc[0] * (prof["nights"] / prof["nights"].sum()).reindex(range(1, 13)).values
                        level_c = True
                    elif s.notna().any():
                        vals = s.fillna(0).values
                        partiel = True
                    else:
                        partiel = True
                        continue
                tot += vals
                has |= ~np.isnan(vals)
                ann = float(np.nansum(vals))
                n3a = n3_off.get((n3, y))
                if not prof.empty and n3a and n3a > 0 and prof["plat_raw"].notna().any():
                    plat += prof["plat_raw"].reindex(range(1, 13)).fillna(0).values * min(ann / n3a, 1.0)
                    has_plat = True
            if not has.any():
                continue
            d = pd.DataFrame({"month": range(1, 13), "nights": np.where(has, tot, np.nan)})
            d["plat_raw"] = plat if has_plat else np.nan
            d["plat_adj"] = d["plat_raw"] * (1 - rho)
            d["N"] = d["nights"] + d["plat_adj"].fillna(0)
            d["T"] = d["N"] / [days_in_month(y, k) for k in range(1, 13)]
            d["level_c"], d["partiel"], d["year"] = level_c, partiel, y
            per_year.append(d)
        if not per_year:
            continue
        py = pd.concat(per_year)
        g = py.groupby("month")
        d = pd.DataFrame({
            "N_off": g["nights"].mean(), "N_plat_raw": g["plat_raw"].mean(), "N_plat_adj": g["plat_adj"].mean(),
            "N": g["N"].mean(), "T": g["T"].mean(), "n_years": g["N"].count(), "partiel": g["partiel"].any(),
        }).reset_index()
        srcs = set(sub["source"])
        methode = ("proxy OSM" if any("OSM" in x for x in srcs) else
                   "clé de capacité" if any("capacité" in x for x in srcs) else "")
        niv = {"proxy OSM": "D", "clé de capacité": "B"}.get(methode, "C" if py["level_c"].any() else "A")
        d["niveau_source"] = np.where(d["N"].isna(), "n.d.", niv)
        d["methode_communale"] = methode
        d["plat_flags"] = ""
        li = [g_ for g_ in codes if g_ in lau_i.index]
        d["pop"] = lau_i.loc[li, "pop"].sum(min_count=len(li)) if li else np.nan
        d["km2"] = lau_i.loc[li, "km2"].sum(min_count=len(li)) if li else np.nan
        d["surface_source"] = "GISCO LAU 2024 (communes)"
        d["hotels_seulement"] = hotels_only
        d["source_communale"] = ", ".join(sorted(set(sub["source"]))) or "ISTAT (annuel)"
        out.append(d.assign(period=period))
    return pd.concat(out, ignore_index=True) if out else None


def _zones(zones, agg_all, ssb, lau, plat3_monthly, periods, overlap_cfg, pop, surf, om, cm=None, ca=None, c3=None, n3_off=None):
    """Cellules des zones : somme de membres NUTS, communes SSB, ou n.d."""
    rows = []
    idx = agg_all.set_index(["period", "geo"])
    lau_i = lau.set_index("lau")
    ssb_t = ssb[ssb["origin"] == "TOTAL"].copy()
    ssb_t["nuts3"] = ssb_t["kommune"].map(lambda k: {**_FYLKE}.get(k[:2]))
    ssb_t = _ssb_fill(ssb_t, om)
    # total officiel SSB par NUTS 3 (fylke) et année → clé de répartition des plateformes
    ssb_year = ssb_t.groupby(["kommune", "year"])["nights"].sum(min_count=1)
    fylke_year = ssb_t.groupby(["nuts3", "year"])["nights"].sum(min_count=1)
    rho = (overlap_cfg.get("par_pays") or {}).get("NO", overlap_cfg["defaut"])
    for z in zones:
        base = {"geo": z["id"], "level": 9}
        if z["mode"] == "nuts":
            for period in periods:
                try:
                    mem = pd.concat([idx.loc[(period, c)] for c in z["nuts"]])
                except KeyError:
                    continue
                g = mem.groupby("month")
                d = pd.DataFrame({
                    "N_off": g["N_off"].sum(min_count=len(z["nuts"])), "N_plat_raw": g["N_plat_raw"].sum(min_count=1),
                    "N_plat_adj": g["N_plat_adj"].sum(min_count=1), "N": g["N"].sum(min_count=len(z["nuts"])),
                    "T": g["T"].sum(min_count=len(z["nuts"])), "n_years": g["n_years"].min(),
                    "niveau_source": g["niveau_source"].agg(lambda s: max(s, key=lambda x: NIV_ORDER[x])),
                    "plat_flags": g["plat_flags"].agg(lambda s: "".join(sorted(set("".join(s))))),
                }).reset_index()
                first = mem.reset_index().groupby("geo").first()  # une ligne par unité membre
                d["pop"] = first["pop"].sum(min_count=len(z["nuts"]))
                d["km2"] = first["km2"].sum(min_count=len(z["nuts"]))
                d["surface_source"] = "Somme des unités NUTS membres"
                rows.append(d.assign(period=period, **base))
        elif z["mode"] == "communes_ssb":
            codes = [c["code"] for c in z["communes"]]
            sub = ssb_t[ssb_t["kommune"].isin(codes)]
            for period, years in periods.items():
                s = sub[sub["year"].isin(years)]
                if s.empty:
                    continue
                per_year = []
                for y, sy in s.groupby("year"):
                    m = sy.groupby("month").agg(nights=("nights", lambda v: v.sum(min_count=1)),
                                                partiel=("partiel", "any"), n=("kommune", "nunique"),
                                                estime=("nights", lambda v: 0.0))
                    est = sy[sy["estime"]].groupby("month")["n_null"].count()
                    m["estime"] = est.reindex(m.index).fillna(0) > 0
                    m["partiel"] |= m["n"] < len(codes)
                    # plateformes : NUTS 3 mensuel × part de la commune dans les nuitées officielles du NUTS 3
                    plat = 0.0
                    has_plat = False
                    for c in z["communes"]:
                        n3, kyear = c["nuts3"], ssb_year.get((c["code"], y), np.nan)
                        fy = fylke_year.get((n3, y), np.nan)
                        p3 = plat3_monthly[(plat3_monthly["geo"] == n3) & (plat3_monthly["year"] == y)].set_index("month")["plat_raw"]
                        if not p3.empty and pd.notna(kyear) and pd.notna(fy) and fy > 0:
                            plat = plat + p3.reindex(range(1, 13)) * (kyear / fy)
                            has_plat = True
                    m = m.reindex(range(1, 13))
                    m["plat_raw"] = plat if has_plat else np.nan
                    m["plat_adj"] = m["plat_raw"] * (1 - rho)
                    m["N"] = m["nights"] + m["plat_adj"].fillna(0)
                    m["T"] = m["N"] / [days_in_month(y, k) for k in range(1, 13)]
                    m["year"] = y
                    per_year.append(m.reset_index())
                py = pd.concat(per_year)
                g = py.groupby("month")
                d = pd.DataFrame({
                    "N_off": g["nights"].mean(), "N_plat_raw": g["plat_raw"].mean(), "N_plat_adj": g["plat_adj"].mean(),
                    "N": g["N"].mean(), "T": g["T"].mean(), "n_years": g["N"].count(),
                    "partiel": g["partiel"].any(), "estime": g["estime"].any(),
                }).reset_index()
                d["niveau_source"] = np.where(d["N"].isna(), "n.d.", np.where(d["estime"], "B", "A"))
                d["plat_flags"] = ""
                lau_ids = [f"NO_{c}" for c in codes if f"NO_{c}" in lau_i.index]
                d["pop"] = lau_i.loc[lau_ids, "pop"].sum(min_count=len(lau_ids)) if lau_ids else np.nan
                d["km2"] = lau_i.loc[lau_ids, "km2"].sum(min_count=len(lau_ids)) if lau_ids else np.nan
                d["surface_source"] = "GISCO LAU 2024 (communes)"
                if z["geom_nuts"]:  # Svalbard : pas de LAU → NUTS 3
                    pp = _pick_by_year(pop[pop["geo"].isin(z["geom_nuts"])], "pop", years)
                    d["pop"] = pp["pop"].sum()
                    d["km2"] = surf[surf["geo"].isin(z["geom_nuts"])]["km2"].sum()
                    d["surface_source"] = surf[surf["geo"].isin(z["geom_nuts"])]["surface_source"].iloc[0]
                d["periode_reelle"] = ",".join(str(y) for y in sorted(py["year"].unique()))
                rows.append(d.assign(period=period, **base))
        else:  # communes hors Norvège : sources communales nationales, sinon n.d.
            if z["mode"] == "communes" and cm is not None:
                d = _zone_from_communes(z, cm, ca, c3, n3_off, periods, overlap_cfg, lau_i)
                if d is not None:
                    rows.append(d.assign(**base))
                    continue
            for period in periods:
                d = pd.DataFrame({"month": range(1, 13)})
                d["niveau_source"] = "n.d."
                d["n_years"] = 0
                d["plat_flags"] = ""
                if z.get("lau"):
                    li = [g for g in z["lau"] if g in lau_i.index]
                    d["pop"] = lau_i.loc[li, "pop"].sum(min_count=len(li))
                    d["km2"] = lau_i.loc[li, "km2"].sum(min_count=len(li))
                    d["surface_source"] = "GISCO LAU 2024 (communes)"
                rows.append(d.assign(period=period, **base))
    out = pd.concat(rows, ignore_index=True)
    out["layer"] = "zones"
    return out


_FYLKE = {}


def main() -> None:
    cfg = load_yaml("poids.yaml")
    overlap_cfg = cfg["recouvrement_plateformes"]
    P = PROCESSED
    om, oa = pd.read_parquet(P / "official_monthly.parquet"), pd.read_parquet(P / "official_annual.parquet")
    pl = pd.read_parquet(P / "platforms_monthly.parquet")
    pop, area = pd.read_parquet(P / "population.parquet"), pd.read_parquet(P / "area.parquet")
    geo_area = pd.read_parquet(P / "geometry_area.parquet")
    n3a = pd.read_parquet(P / "nuts3_annual.parquet")
    ssb, lau = pd.read_parquet(P / "ssb_monthly.parquet"), pd.read_parquet(P / "lau.parquet")
    zones = json.loads((P / "zones_resolved.json").read_text(encoding="utf-8"))
    from pipeline.geometry import NO_FYLKE_NUTS3
    _FYLKE.update(NO_FYLKE_NUTS3)

    periods = {"ref": cfg["annees_reference"], **{str(y): [y] for y in cfg["annees_affichables"]}}
    all_years = sorted({y for ys in periods.values() for y in ys})
    surf = _surfaces(area, geo_area)
    plat = pl[pl["c_resid"] == "TOTAL"][["geo", "year", "month", "nights", "flag"]].rename(
        columns={"nights": "plat_raw", "flag": "plat_flag"})

    # pays + NUTS 2
    c02 = _official_with_fallback(om, oa).merge(plat, on=["geo", "year", "month"], how="left")
    c02 = _finish(c02, overlap_cfg)
    agg02 = _aggregate(c02, periods, pop, surf)
    agg02["layer"] = agg02["level"].map({v: k for k, v in LAYER_LEVEL.items()})

    # NUTS 3
    n3_codes = sorted(geo_area["geo"][geo_area["geo"].str.len() == 5])
    c3 = _nuts3_monthly(om, n3a, plat, all_years, n3_codes)
    c3 = _finish(c3, overlap_cfg)
    c3.to_parquet(P / "nuts3_monthly_detail.parquet", index=False)
    agg3 = _aggregate(c3, periods, pop, surf)
    agg3["layer"] = "nuts3"

    out = pd.concat([agg02, agg3], ignore_index=True)
    out = out[out["layer"].notna() & out["geo"].isin(geo_area["geo"])]

    plat3 = c3[["geo", "year", "month", "plat_raw"]]
    cm = pd.read_parquet(P / "communes_monthly.parquet")
    # Communes estimées par proxy OSM (niveau D) : nuitées mensuelles officielles du NUTS 3 × part OSM
    if (P / "osm_shares.parquet").exists():
        osm = pd.read_parquet(P / "osm_shares.parquet")
        if len(osm):
            o = osm.merge(c3[["geo", "year", "month", "nights"]].rename(columns={"geo": "nuts3", "nights": "n3"}), on="nuts3")
            o["nights"] = o["n3"] * o["share"]
            o = o.assign(cc=o["lau"].str[:2], nom=o["lau"], source="OSM (proxy calibré)", hotels_seulement=False)
            cm = pd.concat([cm[~cm["lau"].isin(osm["lau"])],
                            o[["lau", "cc", "nom", "nuts3", "year", "month", "nights", "source", "hotels_seulement"]]],
                           ignore_index=True)
    ca = pd.read_parquet(P / "communes_annual.parquet")
    n3o = n3a[n3a["source"] == "officiel"].set_index(["geo", "year"])["nights"].to_dict()
    zc = _zones(zones, out, ssb, lau, plat3, periods, overlap_cfg, pop, surf, om, cm, ca, c3, n3o)
    out = pd.concat([out, zc], ignore_index=True)
    out.loc[out["N"].isna(), "niveau_source"] = "n.d."
    out.to_parquet(P / "cells.parquet", index=False)
    for layer, g in out[out["period"] == "ref"].groupby("layer"):
        print(f"[estimate] {layer:8s} {g['geo'].nunique():5d} unités ; niveaux (réf.) : {g['niveau_source'].value_counts().to_dict()}")


if __name__ == "__main__":
    main()
