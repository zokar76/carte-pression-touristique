"""Harmonisation : TSV Eurostat bruts → tables Parquet propres dans data/processed/.

Tables produites
- official_monthly.parquet : geo, year, month (1-12), c_resid, nights, flag   (tour_occ_nin2m)
- official_annual.parquet  : geo, year, c_resid, nights, flag                 (tour_occ_nin2m, month=TOTAL)
- national_monthly.parquet : geo, year, month, nights, flag                   (tour_occ_nim, repli)
- platforms_monthly.parquet: geo, year, month, c_resid, nights, flag          (tour_ce_omn12 + tour_ce_omr)
- population.parquet       : geo, year, pop                                    (demo_r_pjanaggr3)
- area.parquet             : geo, year, landuse, km2                           (reg_area3)
- nuts3_annual.parquet     : geo, year, source (officiel/plateformes), nights  (tour_occ_nin3, tour_ce_oan3)
- origin_shares.parquet    : geo (pays), year, origin, nights                  (tour_occ_ninraw)
- ssb_monthly.parquet      : kommune, nom, year, month, origin, nights         (SSB 12894)
- lau.parquet              : lau, cc, nom, pop, km2                            (GISCO LAU 2024)
"""
from __future__ import annotations

import json
import sqlite3

import numpy as np
import pandas as pd

from pipeline.common import PROCESSED, RAW, read_eurostat_tsv

ES = RAW / "eurostat"
MONTHS = {f"M{m:02d}": m for m in range(1, 13)}


def _geo_level(geo: pd.Series) -> pd.Series:
    """Niveau NUTS déduit de la longueur du code (2 = pays, 3 = NUTS 1, 4 = NUTS 2, 5 = NUTS 3)."""
    return geo.str.len().map({2: 0, 3: 1, 4: 2, 5: 3}).astype("Int64")


def official() -> tuple[pd.DataFrame, pd.DataFrame]:
    df = read_eurostat_tsv(ES / "tour_occ_nin2m.tsv.gz", {"unit": "NR", "nace_r2": "I551-I553"})
    df = df.rename(columns={"value": "nights"})
    df["year"] = df["time"].astype(int)
    df["level"] = _geo_level(df["geo"])
    df = df[df["level"].isin([0, 2, 3])]
    monthly = df[df["month"] != "TOTAL"].copy()
    monthly["month"] = monthly["month"].map(MONTHS)
    annual = df[df["month"] == "TOTAL"].copy()
    cols = ["geo", "level", "year", "c_resid", "nights", "flag"]
    return monthly[cols[:3] + ["month"] + cols[3:]], annual[cols]


def national_monthly() -> pd.DataFrame:
    df = read_eurostat_tsv(
        ES / "tour_occ_nim.tsv.gz", {"unit": "NR", "nace_r2": "I551-I553", "c_resid": "TOTAL"}
    )
    df["year"] = df["time"].str[:4].astype(int)
    df["month"] = df["time"].str[5:7].astype(int)
    df = df[df["geo"].str.len() == 2]
    return df.rename(columns={"value": "nights"})[["geo", "year", "month", "nights", "flag"]]


def platforms() -> pd.DataFrame:
    parts = []
    for code in ("tour_ce_omn12", "tour_ce_omr"):
        df = read_eurostat_tsv(ES / f"{code}.tsv.gz", {"indic_to": "NGT_SP", "unit": "NR"})
        df = df[df["month"] != "TOTAL"].copy()
        df["month"] = df["month"].map(MONTHS)
        df["year"] = df["time"].astype(int)
        df["source"] = code
        parts.append(df)
    df = pd.concat(parts, ignore_index=True)
    df["level"] = _geo_level(df["geo"])
    df = df[df["level"].isin([0, 2])]
    # omr et omn12 couvrent tous deux le niveau pays : on garde omn12 en priorité.
    df = df.sort_values("source", ascending=False).drop_duplicates(["geo", "year", "month", "c_resid"])
    return df.rename(columns={"value": "nights"})[
        ["geo", "level", "year", "month", "c_resid", "nights", "flag", "source"]
    ]


def population() -> pd.DataFrame:
    df = read_eurostat_tsv(ES / "demo_r_pjanaggr3.tsv.gz", {"sex": "T", "age": "TOTAL", "unit": "NR"})
    df["year"] = df["time"].astype(int)
    return df.rename(columns={"value": "pop"})[["geo", "year", "pop", "flag"]].dropna(subset=["pop"])


def area() -> pd.DataFrame:
    df = read_eurostat_tsv(ES / "reg_area3.tsv.gz", {"unit": "KM2"})
    df["year"] = df["time"].astype(int)
    return df.rename(columns={"value": "km2"})[["geo", "year", "landuse", "km2", "flag"]].dropna(subset=["km2"])


def nuts3_annual() -> pd.DataFrame:
    """Nuitées annuelles NUTS 3 officielles (tour_occ_nin3) et plateformes (tour_ce_oan3)."""
    o = read_eurostat_tsv(ES / "tour_occ_nin3.tsv.gz", {"unit": "NR", "nace_r2": "I551-I553", "c_resid": "TOTAL"})
    o = o[o["geo"].str.len() == 5].assign(source="officiel")
    p = read_eurostat_tsv(ES / "tour_ce_oan3.tsv.gz", {"indic_to": "NGT_SP", "unit": "NR", "c_resid": "TOTAL"})
    p = p[p["geo"].str.len() == 5].assign(source="plateformes")
    df = pd.concat([o, p], ignore_index=True)
    df["year"] = df["time"].astype(int)
    return df.rename(columns={"value": "nights"})[["geo", "year", "source", "nights", "flag"]].dropna(subset=["nights"])


def origin_shares() -> pd.DataFrame:
    """Nuitées annuelles par pays d'origine (national) — tour_occ_ninraw, I551-I553."""
    df = read_eurostat_tsv(ES / "tour_occ_ninraw.tsv.gz", {"unit": "NR", "nace_r2": "I551-I553"})
    df["year"] = df["time"].astype(int)
    df = df[df["geo"].str.len() == 2]
    return df.rename(columns={"value": "nights", "c_resid": "origin"})[["geo", "year", "origin", "nights"]].dropna()


def ssb_12894() -> pd.DataFrame:
    """SSB 12894 (JSON-stat2) → kommune, nom, année, mois, origine (TOTAL/DOM/FOR), nuitées.

    Les deux types d'hébergement sont additionnés ; si l'un est masqué (valeur nulle), la somme
    est marquée `partiel`.
    """
    js = json.loads((RAW / "ssb" / "12894.json").read_text(encoding="utf-8"))
    ids, size = js["id"], js["size"]
    cats = [js["dimension"][d]["category"] for d in ids]
    index = [sorted(c["index"], key=c["index"].get) for c in cats]
    labels = cats[ids.index("Region")]["label"]
    vals = js["value"]
    rows = []
    for flat, v in enumerate(vals):
        pos, rem = [], flat
        for s_ in reversed(size):
            pos.append(rem % s_)
            rem //= s_
        pos = pos[::-1]
        key = {d: index[i][pos[i]] for i, d in enumerate(ids)}
        rows.append((key["Region"], key["InnKvartering1"], key["Landkoder2"], key["Tid"], v))
    df = pd.DataFrame(rows, columns=["kommune", "type", "origin", "tid", "nights"])
    df["origin"] = df["origin"].map({"00000": "TOTAL", "000": "DOM", "ccc": "FOR"})
    g = df.groupby(["kommune", "origin", "tid"]).agg(
        nights=("nights", lambda s: s.sum(min_count=1)), n_null=("nights", lambda s: s.isna().sum())
    ).reset_index()
    g["partiel"] = g["n_null"] > 0
    g["year"] = g["tid"].str[:4].astype(int)
    g["month"] = g["tid"].str[5:7].astype(int)
    g["nom"] = g["kommune"].map(labels)
    return g[["kommune", "nom", "year", "month", "origin", "nights", "partiel", "n_null"]]


def lau_attributes() -> pd.DataFrame:
    """Attributs des communes LAU 2024 (population 2024, surface) depuis le GeoPackage GISCO."""
    con = sqlite3.connect(RAW / "gisco" / "LAU_RG_01M_2024_4326.gpkg")
    df = pd.read_sql(
        "select GISCO_ID as lau, CNTR_CODE as cc, LAU_NAME as nom, POP_2024 as pop, AREA_KM2 as km2 "
        "from 'LAU_RG_01M_2024_4326.gpkg'", con)
    con.close()
    df.loc[df["pop"] <= 0, "pop"] = float("nan")  # 0 = population non renseignée dans GISCO
    return df


# ---------------------------------------------------------------- sources communales (phase 2b)
def _norm(s: str) -> str:
    import re
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _istat_province_to_nuts3() -> dict:
    """Province ISTAT (nom) → NUTS 3 2024, par appariement de noms (partie avant « / » ou « - »)."""
    import csv
    nuts = {}
    with open(RAW / "gisco" / "NUTS_AT_2024.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["CNTR_CODE"] == "IT" and len(r["NUTS_ID"]) == 5:
                for part in str(r["NAME_LATN"]).replace("’", "'").replace("-", "/").split("/"):
                    nuts[_norm(part)] = r["NUTS_ID"]
    return nuts


def communes() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Nuitées mensuelles par commune (IT, IS, FI, CH) et annuelles (IT, repli niveau C).

    Colonnes mensuelles : lau, cc, nom, nuts3, year, month, nights, source, hotels_seulement.
    """
    import openpyxl
    import zipfile

    from pipeline.common import read_jsonstat2
    rows, ann = [], []
    # --- ISTAT
    z = zipfile.ZipFile(RAW / "istat" / "DCSC_Occupancy_in_collective_accommodation.zip")
    wb = openpyxl.load_workbook(z.open("2_dati_comunali.xlsx"), read_only=True)
    prov = _istat_province_to_nuts3()

    def p2n(name):
        for part in str(name).replace("-", "/").split("/"):
            if _norm(part) in prov:
                return prov[_norm(part)]
        return None
    for r in list(wb["Comunali Mensili | Monthly data"].iter_rows(values_only=True))[4:]:
        if not isinstance(r[0], int) or not r[6]:
            continue
        for m in range(12):
            v = r[20 + m]
            rows.append(("IT_" + str(r[6]), "IT", r[5], p2n(r[4]), r[0], m + 1,
                         float(v) if isinstance(v, (int, float)) else np.nan, "ISTAT", False))
    for r in list(wb["Comunali annuali | Annual data"].iter_rows(values_only=True))[6:]:
        if not isinstance(r[0], int) or not r[6]:
            continue
        v = r[19]
        ann.append(("IT_" + str(r[6]), "IT", r[5], p2n(r[4]), r[0], float(v) if isinstance(v, (int, float)) else np.nan))
    # --- Islande (tous hébergements)
    lau = lau_attributes()
    is_names = {_norm(n): l for n, l in zip(lau[lau["cc"] == "IS"]["nom"], lau[lau["cc"] == "IS"]["lau"])}
    d = read_jsonstat2(RAW / "hagstofa" / "SAM01603.json")
    d = d[(d["Mánuður"] != "0") & (d["Sveitarfélag"] != "0")]
    for _, r in d.iterrows():
        # communes sans équivalent LAU (noms différents, ex. Reykjavík/Reykjavíkurborg) : conservées sous un code
        # provisoire pour que les totaux restent complets (non utilisées par les zones)
        rows.append((is_names.get(_norm(r["Sveitarfélag_label"]), "IS_nom:" + r["Sveitarfélag_label"]), "IS", r["Sveitarfélag_label"], None,
                     int(r["Ár"]), int(r["Mánuður"]), r["value"], "Hagstofa", False))
    # --- Finlande (hôtels seulement)
    d = read_jsonstat2(RAW / "statfin" / "11lm.json")
    for _, r in d.iterrows():
        t = r["timeperiod_m"]
        rows.append(("FI_" + r["kunta_86_20190101"], "FI", r["kunta_86_20190101_label"], None,
                     int(t[:4]), int(t[5:]), r["value"], "Statistics Finland", True))
    # --- Suisse (hôtels seulement)
    d = read_jsonstat2(RAW / "ofs" / "hesta_communes.json")
    for _, r in d.iterrows():
        rows.append((f"CH_CH{int(r['Gemeinde']):04d}", "CH", r["Gemeinde_label"], None,
                     int(r["Jahr"]), int(r["Monat"]), r["value"], "OFS HESTA", True))
    cm = pd.DataFrame(rows, columns=["lau", "cc", "nom", "nuts3", "year", "month", "nights", "source", "hotels_seulement"])
    cm["nights"] = pd.to_numeric(cm["nights"], errors="coerce")
    ca = pd.DataFrame(ann, columns=["lau", "cc", "nom", "nuts3", "year", "nights"])
    return cm.dropna(subset=["lau"]), ca


def iceland_population() -> pd.DataFrame:
    from pipeline.common import read_jsonstat2
    d = read_jsonstat2(RAW / "hagstofa" / "MAN02005.json")
    d = d[d["Sveitarfélag"] != "9999"]
    d = d.groupby("Sveitarfélag")["value"].mean().reset_index()
    return pd.DataFrame({"lau": "IS_" + d["Sveitarfélag"].astype(str).str.lstrip("0").replace("", "0"),
                         "pop_is": d["value"].astype(float)})


# ---------------------------------------------------------------- France : clé de capacité (INSEE)
FR_DEP_REG = {
    "84": "01 03 07 15 26 38 42 43 63 69 73 74", "27": "21 25 39 58 70 71 89 90", "53": "22 29 35 56",
    "24": "18 28 36 37 41 45", "94": "2A 2B", "44": "08 10 51 52 54 55 57 67 68 88", "32": "02 59 60 62 80",
    "11": "75 77 78 91 92 93 94 95", "28": "14 27 50 61 76", "75": "16 17 19 23 24 33 40 47 64 79 86 87",
    "76": "09 11 12 30 31 32 34 46 48 65 66 81 82", "52": "44 49 53 72 85", "93": "04 05 06 13 83 84",
    "01": "971", "02": "972", "03": "973", "04": "974",
}
DEP2REG = {d: r for r, ds in FR_DEP_REG.items() for d in ds.split()}


def france_communes() -> pd.DataFrame:
    """Nuitées mensuelles estimées par commune française (niveau B, clé de capacité).

    nuitées(commune, m) = Σ_type nuitées(type, territoire, m) × capacité(commune, type) / capacité(territoire, type)
    - hôtels (I551) : nuitées mensuelles du département (repli : région), clé = chambres ;
    - campings (I553) : nuitées mensuelles de la région, clé = emplacements de passage ;
    - autres hébergements collectifs (I552) : nuitées mensuelles de la région, clé = lits.
    Hypothèse : taux d'occupation uniforme dans le territoire pour un type donné (validée sur l'Italie).
    """
    cap = pd.read_parquet(RAW / "insee" / "DS_TOUR_CAP.parquet")
    cap = cap[(cap["UNIT_LOC_RANKING"] == "_T")]
    key = {"I551": ("PLACE", "_T"), "I553": ("PLACE", "SHORT"), "I552": ("BEDPLACE", "_T")}
    caps = []
    for act, (meas, stay) in key.items():
        c = cap[(cap["ACTIVITY"] == act) & (cap["TOUR_MEASURE"] == meas) & (cap["L_STAY"] == stay)]
        c = c[c["GEO_OBJECT"].isin(["COM", "DEP", "REG"])][["GEO", "GEO_OBJECT", "OBS_VALUE"]].astype({"GEO": str, "GEO_OBJECT": str})
        caps.append(c.assign(act=act))
    cap = pd.concat(caps)
    obs = json.loads((RAW / "insee" / "DS_TOUR_FREQ_mensuel.json").read_text(encoding="utf-8"))
    fr = pd.DataFrame([{
        "act": o["dimensions"]["ACTIVITY"], "geo_type": o["dimensions"]["GEO"].split("-")[1],
        "geo": o["dimensions"]["GEO"].split("-", 2)[2], "tp": o["dimensions"]["TIME_PERIOD"],
        "v": (o.get("measures", {}).get("OBS_VALUE_NIVEAU", {}) or {}).get("value"),
        "mult": int(o.get("attributes", {}).get("UNIT_MULT", "0") or 0),
    } for o in obs])
    fr = fr[fr["act"].isin(key) & fr["geo_type"].isin(["DEP", "REG"]) & fr["v"].notna()]
    fr["nights"] = fr["v"] * 10 ** fr["mult"]
    fr["year"] = fr["tp"].str[:4].astype(int)
    fr["month"] = fr["tp"].str[5:7].astype(int)
    com = cap[cap["GEO_OBJECT"] == "COM"].rename(columns={"GEO": "com", "OBS_VALUE": "cap_c"})
    com["dep"] = np.where(com["com"].str.startswith("97"), com["com"].str[:3], com["com"].str[:2])
    com["reg"] = com["dep"].map(DEP2REG)
    terr = cap[cap["GEO_OBJECT"].isin(["DEP", "REG"])].rename(columns={"GEO": "geo", "OBS_VALUE": "cap_t", "GEO_OBJECT": "geo_type"})
    out = []
    for act in key:
        c = com[(com["act"] == act) & (com["cap_c"] > 0)]
        f = fr[fr["act"] == act]
        t = terr[terr["act"] == act]
        # département si disponible pour ce mois, sinon région
        dep = c.merge(f[f["geo_type"] == "DEP"], left_on="dep", right_on="geo").merge(
            t[t["geo_type"] == "DEP"][["geo", "cap_t"]], on="geo")
        reg = c.merge(f[f["geo_type"] == "REG"], left_on="reg", right_on="geo").merge(
            t[t["geo_type"] == "REG"][["geo", "cap_t"]], on="geo")
        dep["src"], reg["src"] = 0, 1
        both = pd.concat([dep, reg]).sort_values("src").drop_duplicates(["com", "year", "month"])
        both["nights"] = both["nights"] * both["cap_c"] / both["cap_t"]
        out.append(both[["com", "year", "month", "nights"]])
    est = pd.concat(out).groupby(["com", "year", "month"])["nights"].sum().reset_index()
    est["lau"] = "FR_" + est["com"]
    est["cc"], est["nom"], est["nuts3"] = "FR", est["com"], None
    est["source"], est["hotels_seulement"] = "INSEE (clé de capacité)", False
    return est[["lau", "cc", "nom", "nuts3", "year", "month", "nights", "source", "hotels_seulement"]]


def istat_capacity() -> pd.DataFrame:
    """Capacité ISTAT par commune (lits), 2024-2025 — sert à valider la clé de capacité sur l'Italie."""
    import openpyxl
    import zipfile
    z = zipfile.ZipFile(RAW / "istat" / "DCSC_Capacity_municipal.zip")
    ws = openpyxl.load_workbook(z.open(z.infolist()[0].filename), read_only=True).worksheets[0]
    rows = [(r[0], "IT_" + str(r[7]), r[33], r[37], r[53], r[55]) for r in ws.iter_rows(min_row=7, values_only=True)
            if r[0] in (2024, 2025) and r[7]]
    d = pd.DataFrame(rows, columns=["year", "lau", "lits_hotels", "lits_campings", "lits_extra", "lits_total"])
    for c in d.columns[2:]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    return d



def france_population() -> pd.DataFrame:
    """Population municipale 2023 (INSEE) par commune → identifiants LAU « FR_xxxxx »."""
    obs = json.loads((RAW / "insee" / "populations_reference_2023.json").read_text(encoding="utf-8"))["observations"]
    rows = [(o["dimensions"]["GEO"].split("-", 2)[2], o["measures"]["OBS_VALUE_NIVEAU"]["value"])
            for o in obs if "-COM-" in o["dimensions"]["GEO"]]
    return pd.DataFrame({"lau": ["FR_" + c for c, _ in rows], "pop_is": [float(v) for _, v in rows]})


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    monthly, annual = official()
    tables = {
        "official_monthly": monthly,
        "official_annual": annual,
        "national_monthly": national_monthly(),
        "platforms_monthly": platforms(),
        "population": population(),
        "area": area(),
        "nuts3_annual": nuts3_annual(),
        "origin_shares": origin_shares(),
        "ssb_monthly": ssb_12894(),
        "lau": lau_attributes(),
    }
    cm, ca = communes()
    cm = pd.concat([cm, france_communes()], ignore_index=True)
    tables["istat_capacity"] = istat_capacity()
    tables["communes_monthly"], tables["communes_annual"] = cm, ca
    isp = pd.concat([iceland_population(), france_population()])
    lau = tables["lau"].merge(isp, on="lau", how="left")
    lau["pop"] = lau["pop"].fillna(lau.pop("pop_is"))
    tables["lau"] = lau
    for name, df in tables.items():
        df.to_parquet(PROCESSED / f"{name}.parquet", index=False)
        print(f"[harmonize] {name:18s} {len(df):>8d} lignes")


if __name__ == "__main__":
    main()
