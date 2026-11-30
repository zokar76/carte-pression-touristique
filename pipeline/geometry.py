"""Géométries : GISCO → GeoJSON allégés pour le web, surfaces de repli, résolution des zones.

Sorties
- data/processed/geometry_area.parquet : geo, km2_geom (surface sphérique, R = 6 371,0088 km)
- data/processed/zones_resolved.json   : définition des zones avec codes résolus (communes, NUTS)
- web/data/geo_pays.geojson            : pays du monde (GISCO CNTR 2024, 1:20M)
- web/data/geo_regions.geojson         : NUTS 2 (2024, 1:20M) + types dérivés
- web/data/geo_nuts3.geojson           : NUTS 3 (2024, 1:20M) + types GISCO
- web/data/geo_zones.geojson           : zones touristiques (polygones des membres)
- web/data/geo_zones_contour.geojson   : contour dissous de chaque zone (arêtes non partagées)

Pas de dépendance SIG compilée : lecture du GeoPackage LAU par sqlite3 + WKB, simplification
Douglas-Peucker et dissolution par comptage d'arêtes, en Python pur (voir DECISIONS D-016).
"""
from __future__ import annotations

import csv
import json
import math
import re
import sqlite3
import struct
from collections import Counter, defaultdict

import pandas as pd

from pipeline.common import PROCESSED, RAW, WEB_DATA, load_yaml

R_KM = 6371.0088
EXCLUDE_NUTS = ("TR", "BA", "XK")  # présents dans NUTS 2024 mais sans données tourisme Eurostat
LAU_TABLE = "LAU_RG_01M_2024_4326.gpkg"
SIMPLIFY_LAU = 0.0015   # ~150 m : communes à 1:1M → affichage web
NO_FYLKE_NUTS3 = {  # 2 premiers chiffres du kommunenummer (2024) → NUTS 3 2024
    "03": "NO081", "31": "NO083", "32": "NO084", "33": "NO085", "34": "NO020", "39": "NO093",
    "40": "NO094", "42": "NO092", "11": "NO0A1", "46": "NO0A2", "15": "NO0A3", "50": "NO060",
    "18": "NO071", "55": "NO072", "56": "NO073", "21": "NO0B2",
}


# ---------- géodésie ----------
def ring_area_km2(ring: list[list[float]]) -> float:
    """Aire d'un anneau lon/lat sur la sphère (Chamberlain & Duquette, JPL 2007)."""
    total = 0.0
    for (lon1, lat1), (lon2, lat2) in zip(ring, ring[1:] + ring[:1]):
        total += math.radians(lon2 - lon1) * (2 + math.sin(math.radians(lat1)) + math.sin(math.radians(lat2)))
    return abs(total) * R_KM**2 / 2


def polys_of(geom: dict) -> list:
    return [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]


def geom_area_km2(geom: dict) -> float:
    return sum(ring_area_km2(p[0]) - sum(ring_area_km2(h) for h in p[1:]) for p in polys_of(geom))


# ---------- simplification et arrondi ----------
def _dp(points: list, tol: float) -> list:
    """Douglas-Peucker itératif."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        (x1, y1), (x2, y2) = points[i], points[j]
        dx, dy = x2 - x1, y2 - y1
        norm = math.hypot(dx, dy) or 1e-12
        best, idx = -1.0, -1
        for k in range(i + 1, j):
            x0, y0 = points[k]
            d = abs(dy * x0 - dx * y0 + x2 * y1 - y2 * x1) / norm
            if d > best:
                best, idx = d, k
        if best > tol:
            keep[idx] = True
            stack += [(i, idx), (idx, j)]
    return [p for p, k in zip(points, keep) if k]


def _dp_any(points: list, tol: float) -> list:
    """Douglas-Peucker aussi pour les lignes fermées (coupées en deux moitiés)."""
    if len(points) > 3 and points[0] == points[-1]:
        mid = len(points) // 2
        return _dp(points[:mid + 1], tol)[:-1] + _dp(points[mid:], tol)
    return _dp(points, tol)


def _clean_ring(ring: list, nd: int = 3, tol: float = 0.0) -> list | None:
    pts = _dp_any(ring, tol) if tol else ring
    out = []
    for x, y in pts:
        p = [round(x, nd), round(y, nd)]
        if not out or p != out[-1]:
            out.append(p)
    if out and out[0] != out[-1]:
        out.append(out[0])
    return out if len(out) >= 4 else None


def clean_geom(geom: dict, nd: int = 3, tol: float = 0.0) -> dict | None:
    polys = []
    for p in polys_of(geom):
        outer = _clean_ring(p[0], nd, tol)
        if not outer:
            continue
        holes = [h for h in (_clean_ring(r, nd, tol) for r in p[1:]) if h]
        polys.append([outer, *holes])
    if not polys:
        return None
    return {"type": "MultiPolygon", "coordinates": polys}


# ---------- dissolution : contour = arêtes non partagées ----------
def outline(geoms: list[dict], nd: int = 4, tol: float = 0.0) -> dict | None:
    count: Counter = Counter()
    for g in geoms:
        for p in polys_of(g):
            for ring in p:
                pts = [(round(x, nd), round(y, nd)) for x, y in ring]
                for a, b in zip(pts, pts[1:]):
                    if a != b:
                        count[(a, b) if a < b else (b, a)] += 1
    edges = [e for e, c in count.items() if c == 1]
    adj = defaultdict(list)
    for a, b in edges:
        adj[a].append(b)
        adj[b].append(a)
    used, lines = set(), []
    for a, b in edges:
        if (a, b) in used:
            continue
        used.add((a, b))
        line = [a, b]
        for direction in (0, 1):  # prolonge dans les deux sens
            while True:
                end = line[-1]
                nxt = next((n for n in adj[end] if ((end, n) if end < n else (n, end)) not in used), None)
                if nxt is None:
                    break
                used.add((end, nxt) if end < nxt else (nxt, end))
                line.append(nxt)
            line.reverse()
        line = _dp_any([list(p) for p in line], tol) if tol else [list(p) for p in line]
        if len(line) >= 2:
            lines.append([[round(x, 3), round(y, 3)] for x, y in line])
    return {"type": "MultiLineString", "coordinates": lines} if lines else None


# ---------- lecture GeoPackage (WKB) ----------
def _read_wkb(buf: bytes, off: int = 0):
    bo = "<" if buf[off] == 1 else ">"
    gtype = struct.unpack_from(bo + "I", buf, off + 1)[0] % 1000
    off += 5
    if gtype == 3:  # Polygon
        nrings = struct.unpack_from(bo + "I", buf, off)[0]; off += 4
        rings = []
        for _ in range(nrings):
            n = struct.unpack_from(bo + "I", buf, off)[0]; off += 4
            xy = struct.unpack_from(bo + "%dd" % (2 * n), buf, off); off += 16 * n
            rings.append([[xy[2 * i], xy[2 * i + 1]] for i in range(n)])
        return {"type": "Polygon", "coordinates": rings}, off
    if gtype == 6:  # MultiPolygon
        n = struct.unpack_from(bo + "I", buf, off)[0]; off += 4
        polys = []
        for _ in range(n):
            g, off = _read_wkb(buf, off)
            polys.append(g["coordinates"])
        return {"type": "MultiPolygon", "coordinates": polys}, off
    raise ValueError(f"type WKB non géré : {gtype}")


def gpkg_geom(blob: bytes) -> dict:
    flags = blob[3]
    env = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(flags >> 1) & 7]
    return _read_wkb(blob, 8 + env)[0]


def read_lau(ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    con = sqlite3.connect(RAW / "gisco" / LAU_TABLE)
    q = f"select GISCO_ID, geom from '{LAU_TABLE}' where GISCO_ID in ({','.join('?' * len(ids))})"
    out = {gid: gpkg_geom(blob) for gid, blob in con.execute(q, ids)}
    con.close()
    return out


# ---------- typologies ----------
def nuts_types() -> dict[str, list[str]]:
    """Types (littoral, montagne, ville, nature) des NUTS 3 (GISCO) et NUTS 2 (majorité des NUTS 3)."""
    t3 = {}
    with open(RAW / "gisco" / "NUTS_AT_2024.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if len(r["NUTS_ID"]) != 5:
                continue
            m, u, c = (int(r[k] or 0) for k in ("MOUNT_TYPE", "URBN_TYPE", "COAST_TYPE"))
            t = []
            if c in (1, 2):
                t.append("littoral")
            if m in (1, 2, 3):
                t.append("montagne")
            if u == 1:
                t.append("ville")
            if u == 3:
                t.append("nature")
            t3[r["NUTS_ID"]] = t
    children = defaultdict(list)
    for code, t in t3.items():
        children[code[:4]].append(t)
    t2 = {}
    for code, lst in children.items():
        n = len(lst)
        t2[code] = [k for k in ("littoral", "montagne", "ville", "nature") if sum(k in t for t in lst) / n >= 0.5]
    return {**t3, **t2}


# ---------- zones ----------
def resolve_zones(n2: dict, n3: dict, n3_2021: dict, cntr: dict) -> tuple[list[dict], list[str]]:
    zones = load_yaml("zones.yaml")
    ssb = json.loads((RAW / "ssb" / "12894.json").read_text(encoding="utf-8"))
    ssb_labels = ssb["dimension"]["Region"]["category"]["label"]
    ssb_by_name = {v: k for k, v in ssb_labels.items()}
    con = sqlite3.connect(RAW / "gisco" / LAU_TABLE)
    lau_names = defaultdict(list)
    for gid, cc, name in con.execute(f"select GISCO_ID, CNTR_CODE, LAU_NAME from '{LAU_TABLE}'"):
        lau_names[(cc, name)].append(gid)
    con.close()
    errors, out = [], []
    for z in zones:
        r = {k: z.get(k) for k in ("id", "nom", "pays", "type", "contexte", "approx", "sous_estimation")}
        r["type"] = r["type"] or []
        r["sous_estimation"] = r["sous_estimation"] or []
        if "communes" in z:
            r["mode"] = "communes_ssb" if z["pays"] == "NO" else "communes"
            r["communes"], r["lau"] = [], []
            for name in z["communes"]:
                if z["pays"] == "NO":
                    code = ssb_by_name.get(name)
                    if not code:
                        errors.append(f"{z['id']}: commune SSB introuvable « {name} »")
                        continue
                    r["communes"].append({"code": code, "nom": name, "nuts3": NO_FYLKE_NUTS3.get(code[:2])})
                    if code != "2111":
                        r["lau"].append(f"NO_{code}")
                else:
                    gids = [name] if re.match(r"^[A-Z]{2}_", name) else lau_names.get((z["pays"], name), [])
                    if not gids:  # noms bilingues « Ortisei/St. Ulrich », « Inari - Anár »
                        gids = [g for (cc, n), ids_ in lau_names.items() if cc == z["pays"]
                                and re.split(r"/| - ", n)[0].strip() == name for g in ids_]
                    if len(gids) != 1:
                        errors.append(f"{z['id']}: commune LAU « {name} » → {len(gids)} correspondance(s)")
                        continue
                    r["communes"].append({"code": gids[0], "nom": name})
                    r["lau"].append(gids[0])
            r["geom_nuts"] = z.get("geom_nuts", [])
        elif "nuts" in z:
            r["mode"] = "nuts"
            r["nuts"] = z["nuts"]
            for c in z["nuts"]:
                if c not in n2 and c not in n3:
                    errors.append(f"{z['id']}: code NUTS 2024 inconnu {c}")
        elif "nuts2021" in z:
            r["mode"] = "geom_only"
            r["nuts2021"] = z["nuts2021"]
            for c in z["nuts2021"]:
                if c not in n3_2021:
                    errors.append(f"{z['id']}: code NUTS 2021 inconnu {c}")
        elif "cntr" in z:
            r["mode"] = "geom_only"
            r["cntr"] = z["cntr"]
            if z["cntr"] not in cntr:
                errors.append(f"{z['id']}: pays inconnu {z['cntr']}")
        if r.get("contexte") and r["contexte"] not in n3 and r["contexte"] not in n2:
            errors.append(f"{z['id']}: contexte inconnu {r['contexte']}")
        out.append(r)
    return out, errors


def _feature(i, props, geom):
    return {"type": "Feature", "id": i, "properties": props, "geometry": geom}


def _write(features: list[dict], name: str) -> None:
    WEB_DATA.mkdir(parents=True, exist_ok=True)
    path = WEB_DATA / name
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features},
                               ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[geometry] {name:26s} {len(features):4d} entités  {path.stat().st_size/1e6:.2f} Mo")


def _load(name):
    return json.loads((RAW / "gisco" / name).read_text(encoding="utf-8"))["features"]


def main() -> None:
    types = nuts_types()
    n2 = {f["properties"]["NUTS_ID"]: f for f in _load("NUTS_RG_20M_2024_4326_LEVL_2.geojson")
          if f["properties"]["CNTR_CODE"] not in EXCLUDE_NUTS}
    n3 = {f["properties"]["NUTS_ID"]: f for f in _load("NUTS_RG_20M_2024_4326_LEVL_3.geojson")
          if f["properties"]["CNTR_CODE"] not in EXCLUDE_NUTS}
    n3_2021 = {f["properties"]["NUTS_ID"]: f for f in _load("NUTS_RG_20M_2021_4326_LEVL_3.geojson")}
    cntr = {f["properties"]["CNTR_ID"]: f for f in _load("CNTR_RG_20M_2024_4326.geojson")}

    areas = []
    layers = {"regions": [], "nuts3": [], "pays": []}
    for layer, src in (("regions", n2), ("nuts3", n3)):
        for code, f in src.items():
            p = f["properties"]
            areas.append((code, geom_area_km2(f["geometry"])))
            layers[layer].append(_feature(len(layers[layer]),
                                          {"geo": code, "nom": p["NAME_LATN"], "pays": p["CNTR_CODE"],
                                           "types": types.get(code, [])},
                                          clean_geom(f["geometry"])))
    for code, f in cntr.items():
        p = f["properties"]
        areas.append((code, geom_area_km2(f["geometry"])))
        layers["pays"].append(_feature(len(layers["pays"]),
                                       {"geo": code, "nom": p.get("NAME_FREN") or p.get("NAME_ENGL") or code,
                                        "pays": code, "types": []},
                                       clean_geom(f["geometry"])))

    zones, errors = resolve_zones(n2, n3, n3_2021, cntr)
    if errors:
        raise SystemExit("Zones non résolues :\n  " + "\n  ".join(errors))
    lau_geoms = read_lau(sorted({g for z in zones for g in z.get("lau", [])}))
    zfeat, zline = [], []
    for z in sorted(zones, key=lambda z: z["id"]):
        if z["mode"] in ("communes", "communes_ssb"):
            members = [lau_geoms[g] for g in z["lau"] if g in lau_geoms] + [n3[c]["geometry"] for c in z["geom_nuts"]]
            tol = SIMPLIFY_LAU
        elif z["mode"] == "nuts":
            members = [(n2.get(c) or n3[c])["geometry"] for c in z["nuts"]]
            tol = 0.0
        elif "nuts2021" in z:
            members = [n3_2021[c]["geometry"] for c in z["nuts2021"]]
            tol = 0.0
        else:
            members = [cntr[z["cntr"]]["geometry"]]
            tol = 0.0
        z["km2_geom"] = sum(geom_area_km2(g) for g in members)
        polys = []
        for g in members:
            cg = clean_geom(g, nd=3, tol=tol)
            if cg:
                polys += cg["coordinates"]
        props = {"geo": z["id"], "nom": z["nom"], "pays": z["pays"], "types": z["type"]}
        zfeat.append(_feature(len(zfeat), props, {"type": "MultiPolygon", "coordinates": polys}))
        ol = outline(members, nd=4 if tol else 3, tol=tol)
        if ol:
            zline.append(_feature(len(zline), {"geo": z["id"]}, ol))
    # grandes zones dessous, petites dessus
    zfeat.sort(key=lambda f: -geom_area_km2(f["geometry"]))
    for i, f in enumerate(zfeat):
        f["id"] = i

    PROCESSED.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(areas, columns=["geo", "km2_geom"]).drop_duplicates("geo").to_parquet(
        PROCESSED / "geometry_area.parquet", index=False)
    (PROCESSED / "zones_resolved.json").write_text(json.dumps(zones, ensure_ascii=False, indent=1), encoding="utf-8")
    _write(layers["regions"], "geo_regions.geojson")
    _write(layers["nuts3"], "geo_nuts3.geojson")
    _write(layers["pays"], "geo_pays.geojson")
    _write(zfeat, "geo_zones.geojson")
    _write(zline, "geo_zones_contour.geojson")
    print(f"[geometry] {len(zones)} zones résolues ({Counter(z['mode'] for z in zones)})")


if __name__ == "__main__":
    main()
