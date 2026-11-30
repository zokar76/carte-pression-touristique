"""Vacances scolaires → part de la population scolaire en vacances par marché émetteur, puis
indice de calendrier par unité (cahier des charges §4.3).

1. Pour chaque pays c couvert par OpenHolidays et chaque jour d : H_c(d) = part de la population
   (proxy de la population scolaire) en vacances, pondérée par la population des subdivisions.
   Population : appariement par nom avec NUTS 1-3 (Eurostat) puis communes LAU (GISCO) ;
   à défaut, part égale entre enfants d'une même subdivision, ou médiane du pays.
2. Pour une unité u du pays c0 : K_u(d) = Σ_m w_um H_m(d) / couverture, où w_u,dom = part des
   nuitées des résidents (NUTS 2 parent, tour_occ_nin2m) et w_u,m = (1 − part dom.) × part du
   marché m dans les nuitées étrangères du pays (tour_occ_ninraw). Les marchés non couverts
   (NO, SE, DK, FI, IS, UK, EL…) sont exclus et la couverture est publiée ; K = n.d. si < 30 %.

Sorties : data/processed/holiday_share.parquet (pays × jour), data/processed/calendar.json
(unités : K par mois, par quinzaine, couverture, pics expliqués).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata
from collections import defaultdict

import numpy as np
import pandas as pd

from pipeline.common import PROCESSED, RAW, load_yaml

MIN_COVERAGE = 0.30


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _flatten(subs, parent=None, out=None):
    out = {} if out is None else out
    for s in subs:
        cat = (s.get("category") or [{}])[0].get("text", "")
        out[s["code"]] = {"name": s["name"][0]["text"], "parent": parent, "cat": cat,
                          "children": [c["code"] for c in s.get("children", [])],
                          "short": s.get("shortName", s["code"])}
        _flatten(s.get("children", []), s["code"], out)
    return out


def _pop_lookup(cc: str, pop: pd.DataFrame, names: dict, lau: pd.DataFrame) -> dict[str, float]:
    p = pop[pop["geo"].str.startswith(cc if cc != "GR" else "EL")]
    latest = p.sort_values("year").groupby("geo").tail(1).set_index("geo")["pop"]
    by_name = {}
    for code, val in latest.items():
        nm = names.get(code)
        if nm:
            by_name.setdefault(_norm(nm), val)
    lau_c = lau[(lau["cc"] == cc) & lau["pop"].notna()]
    by_lau = {_norm(n): v for n, v in zip(lau_c["nom"], lau_c["pop"])}
    return {**by_lau, **by_name}  # priorité aux noms NUTS


def country_share(cc: str, subs: list, hol: list, days: pd.DatetimeIndex, poplk: dict) -> tuple[np.ndarray, dict, dict]:
    tree = _flatten(subs)
    groups = {c for c, v in tree.items() if v["cat"].lower() in ("zone", "zones")}
    top = [c for c, v in tree.items() if v["parent"] is None and c not in groups]
    if not top:
        top = ["__national__"]
    def pop_of(code):
        return poplk.get(_norm(tree[code]["name"])) if code in tree else None
    w = {u: pop_of(u) for u in top}
    matched = sum(1 for v in w.values() if v) / len(w)
    if matched >= 0.5:   # subdivisions non appariées (souvent des territoires minuscules) : poids nul
        w = {u: (v or 0.0) for u, v in w.items()}
    else:                # appariement insuffisant : poids égaux
        w = {u: 1.0 for u in w}
    total = sum(w.values())
    frac = {u: np.zeros(len(days)) for u in top}
    day0 = days[0]
    labels = defaultdict(dict)  # jour-index → {libellé: part de la population concernée}
    for h in hol:
        a = (pd.Timestamp(h["startDate"]) - day0).days
        b = (pd.Timestamp(h["endDate"]) - day0).days
        if b < 0 or a >= len(days):
            continue
        a, b = max(a, 0), min(b, len(days) - 1)
        codes = [s["code"] for s in h.get("subdivisions", [])]
        if h.get("nationwide") or not codes or top == ["__national__"]:
            for u in top:
                frac[u][a:b + 1] = 1.0
            lab, part = f"{cc} (tout le pays)", 1.0
        else:
            zone_codes = [c for c in codes if c in groups]
            for c in codes:
                if c in groups:
                    continue
                u = c
                while u in tree and tree[u]["parent"] is not None:
                    u = tree[u]["parent"]
                if u not in frac:
                    continue
                if c == u:
                    f = 1.0
                else:
                    pc, pu = pop_of(c), pop_of(u)
                    sib = tree[tree[c]["parent"]]["children"] if tree[c]["parent"] in tree else [c]
                    f = (pc / pu) if (pc and pu) else 1.0 / max(len(sib), 1)
                frac[u][a:b + 1] = np.minimum(1.0, frac[u][a:b + 1] + f)
            tops = set()
            for c in codes:
                u = c
                while u in tree and tree[u]["parent"] is not None:
                    u = tree[u]["parent"]
                if u in w:
                    tops.add(u)
            part = sum(w[u] for u in tops) / total if total else 0
            if zone_codes:
                lab = f"{cc} " + " + ".join(sorted(tree[c]["name"].lower() for c in zone_codes))
            elif part > 0.95:
                lab = f"{cc} (tout le pays)"
            else:
                names_ = sorted(tops, key=lambda u: -w[u])
                lab = f"{cc} " + ", ".join(tree[u]["name"] for u in names_[:3]) + ("…" if len(names_) > 3 else "")
        for d in range(a, b + 1):
            labels[d][lab] = max(labels[d].get(lab, 0), part)
    share = sum(w[u] * frac[u] for u in top) / total
    return share, {"subdivisions": len(top), "appariement_population": round(matched, 2)}, labels


def main() -> None:
    cfg = load_yaml("poids.yaml")
    years = cfg["annees_reference"]
    days = pd.date_range(f"{min(years)}-01-01", f"{max(years)}-12-31", freq="D")
    oh = RAW / "openholidays"
    countries = [c["isoCode"] for c in json.loads((oh / "countries.json").read_text(encoding="utf-8"))]
    pop = pd.read_parquet(PROCESSED / "population.parquet")
    lau = pd.read_parquet(PROCESSED / "lau.parquet")
    names = {}
    with open(RAW / "gisco" / "NUTS_AT_2024.csv", encoding="utf-8") as f:
        import csv
        for r in csv.DictReader(f):
            names[r["NUTS_ID"]] = r["NUTS_NAME"]
    H, meta, labels = {}, {}, {}
    for cc in countries:
        subs = json.loads((oh / f"subdivisions_{cc}.json").read_text(encoding="utf-8"))
        hol = json.loads((oh / f"school_{cc}.json").read_text(encoding="utf-8"))
        if not hol:
            continue
        key = "EL" if cc == "GR" else cc
        H[key], meta[key], labels[key] = country_share(cc, subs, hol, days, _pop_lookup(cc, pop, names, lau))
    hs = pd.DataFrame(H, index=days)
    hs.index.name = "date"
    hs.reset_index().to_parquet(PROCESSED / "holiday_share.parquet", index=False)

    # Marchés : part domestique (NUTS 2 parent ou pays) et répartition des étrangers (national).
    om = pd.read_parquet(PROCESSED / "official_annual.parquet")
    o = om[om["year"].isin(years)].pivot_table(index="geo", columns="c_resid", values="nights", aggfunc="mean")
    dom_share = (o["DOM"] / o["TOTAL"]).dropna().to_dict()
    ssb = pd.read_parquet(PROCESSED / "ssb_monthly.parquet")
    org = pd.read_parquet(PROCESSED / "origin_shares.parquet")
    org = org[org["year"].isin(years) & (org["origin"].str.len() == 2)]
    org = org.groupby(["geo", "origin"])["nights"].mean().reset_index()
    foreign = {}
    for cc, g in org.groupby("geo"):
        g = g[g["origin"] != cc]
        foreign[cc] = (g.set_index("origin")["nights"] / g["nights"].sum()).to_dict()

    cells = pd.read_parquet(PROCESSED / "cells.parquet")
    zones = {z["id"]: z for z in json.loads((PROCESSED / "zones_resolved.json").read_text(encoding="utf-8"))}
    units = cells[cells["period"] == "ref"][["layer", "geo"]].drop_duplicates()

    month_idx = hs.index.month.values
    half = (hs.index.month.values - 1) * 2 + (hs.index.day.values > 15)
    out = {}
    for layer, geo in units.itertuples(index=False):
        if layer == "zones":
            z = zones[geo]
            cc = z["pays"]
            if z["mode"] == "communes_ssb":
                s = ssb[ssb["kommune"].isin([c["code"] for c in z["communes"]]) & ssb["year"].isin(years)]
                t = s.groupby("origin")["nights"].sum()
                ds = t.get("DOM", np.nan) / t.get("TOTAL", np.nan) if t.get("TOTAL") else np.nan
            elif z["mode"] == "nuts":
                vals = [dom_share.get(c[:4]) for c in z["nuts"]]
                vals = [v for v in vals if v is not None]
                ds = float(np.mean(vals)) if vals else dom_share.get(cc)
            else:
                ds = dom_share.get(cc)
        else:
            cc = geo[:2]
            ds = dom_share.get(geo[:4] if layer in ("regions", "nuts3") else cc, dom_share.get(cc))
        if ds is None or pd.isna(ds):
            continue
        weights = {cc: ds}
        for m, sh in foreign.get(cc, {}).items():
            weights[m] = weights.get(m, 0) + (1 - ds) * sh
        cov = sum(v for m, v in weights.items() if m in hs.columns)
        rec = {"couverture": round(cov, 2), "part_domestique": round(float(ds), 2)}
        if cov >= MIN_COVERAGE:
            k = sum(v * hs[m].values for m, v in weights.items() if m in hs.columns) / cov
            rec["K_mois"] = [round(float(k[month_idx == mm].mean()) * 100, 1) for mm in range(1, 13)]
            rec["K_quinzaine"] = [round(float(k[half == q].mean()) * 100, 1) for q in range(24)]
            # pics : 3 quinzaines au K le plus élevé, avec marchés et subdivisions contributeurs
            peaks = []
            for q in np.argsort(rec["K_quinzaine"])[::-1][:3]:
                contrib = []
                for m, v in weights.items():
                    if m in hs.columns:
                        c_ = v * hs[m].values[half == q].mean() / cov
                        if c_ > 0.02:
                            labs: dict = {}
                            for d in np.where(half == q)[0]:
                                for lab, part in labels[m].get(int(d), {}).items():
                                    labs[lab] = labs.get(lab, 0) + part
                            nd = max(int((half == q).sum()), 1)
                            top_labs = [l for l, v in sorted(labs.items(), key=lambda kv: -kv[1]) if v / nd >= 0.05][:3]
                            contrib.append((round(c_ * 100, 1), m, top_labs))
                contrib.sort(reverse=True)
                peaks.append({"quinzaine": int(q), "K": rec["K_quinzaine"][q],
                              "marches": [{"pays": m, "contribution": c_, "vacances": l} for c_, m, l in contrib[:4]]})
            rec["pics"] = peaks
        out[f"{layer}:{geo}"] = rec
    (PROCESSED / "calendar.json").write_text(json.dumps({"pays_couverts": meta, "unites": out}, ensure_ascii=False), encoding="utf-8")
    ok = sum(1 for v in out.values() if "K_mois" in v)
    print(f"[holidays] {len(H)} pays émetteurs couverts ; indice calculé pour {ok}/{len(out)} unités")


if __name__ == "__main__":
    main()
