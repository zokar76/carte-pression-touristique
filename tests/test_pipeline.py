"""Tests unitaires (fonctions pures) et de cohérence (données produites par `make build`)."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from pipeline.common import PROCESSED, WEB_DATA, days_in_month
from pipeline.geometry import geom_area_km2
from pipeline.indices import pct_rank


# ---------- unitaires ----------
def test_days_in_month():
    assert days_in_month(2024, 2) == 29
    assert days_in_month(2023, 2) == 28
    assert days_in_month(2025, 12) == 31


def test_pct_rank_bounds_and_nan():
    s = pd.Series([3.0, 1.0, np.nan, 2.0])
    r = pct_rank(s)
    assert r[1] == 0 and r[0] == 100 and r[3] == 50 and np.isnan(r[2])


def test_spherical_area_one_degree_square_at_equator():
    sq = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}
    # aire théorique ≈ 12 364 km² (R = 6 371 km)
    assert geom_area_km2(sq) == pytest.approx(12364, rel=0.01)


# ---------- cohérence des données produites ----------
needs_data = pytest.mark.skipif(not (PROCESSED / "indices.parquet").exists(), reason="lancer `make build` d'abord")


@pytest.fixture(scope="module")
def validation():
    return json.loads((PROCESSED / "validation.json").read_text(encoding="utf-8"))


@needs_data
def test_sum_months_equals_annual(validation):
    assert validation["mois_vs_annuel"]["hors_tolerance"] == []
    assert validation["mois_vs_annuel"]["ecart_max"] < 0.02


@needs_data
def test_nuts2_sum_matches_country(validation):
    assert validation["nuts2_vs_pays"]["pays_hors_tolerance"] == []


@needs_data
def test_no_negative_and_no_unexplained_intensity(validation):
    assert validation["negatives"] == 0
    assert validation["intensite_sup_500"] == []


@needs_data
@pytest.mark.parametrize("name", [
    "Croatie adriatique (HR03) parmi les 10 % les plus saisonnières, pic juillet-août",
    "Régions capitales (FR10, DE30) : saisonnalité faible (amplitude max S < 1,3)",
    "Dolomites (ITH1, ITH2) bimodales : pic hiver (jan-mars) > creux (avr-mai, nov) et pic été",
    "Nord-Norge (NO07, proxy Lofoten) : pic estival + pic secondaire fév-mars > nov-janv",
    "Baléares (ES53) : été classe ≥ 6, hiver ≥ 3 classes plus bas, S hiver < 0,5",
])
def test_plausibility(validation, name):
    assert validation["vraisemblance"][name] is True


@needs_data
def test_all_nuts2_regions_have_monthly_reference():
    regions = json.loads((WEB_DATA / "geo_regions.geojson").read_text(encoding="utf-8"))
    data = json.loads((WEB_DATA / "data_regions_ref.json").read_text(encoding="utf-8"))["units"]
    missing = [f["properties"]["geo"] for f in regions["features"] if f["properties"]["geo"] not in data]
    assert missing == []
    no_month = [g for g, u in data.items() if any(v is None for v in u["N"])]
    assert no_month == []


@needs_data
def test_index_in_range():
    df = pd.read_parquet(PROCESSED / "indices.parquet")
    assert df["IP"].dropna().between(0, 100).all()
    assert set(df["niveau_source"]) <= {"A", "B", "C", "D", "n.d."}


@needs_data
def test_initial_web_payload_under_3mb():
    files = ["geo_regions.geojson", "data_regions_ref.json", "meta.json"]
    assert sum((WEB_DATA / f).stat().st_size for f in files) < 3e6


# ---------- phase 2 ----------
from pipeline.geometry import _dp_any, _read_wkb  # noqa: E402


def test_dp_keeps_closed_ring():
    ring = [[0, 0], [1, 0], [1, 1], [0.5, 1.0001], [0, 1], [0, 0]]
    out = _dp_any(ring, 0.01)
    assert out[0] == out[-1] and len(out) >= 5


def test_wkb_polygon():
    import struct
    pts = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 0.0)]
    buf = struct.pack("<BII", 1, 3, 1) + struct.pack("<I", len(pts)) + b"".join(struct.pack("<dd", *p) for p in pts)
    g, _ = _read_wkb(buf)
    assert g["type"] == "Polygon" and g["coordinates"][0][1] == [1.0, 0.0]


def test_zones_count_and_required():
    import yaml
    from pipeline.common import CONFIG
    zones = yaml.safe_load((CONFIG / "zones.yaml").read_text(encoding="utf-8"))
    ids = {z["id"] for z in zones}
    assert len(zones) >= 150 and len(ids) == len(zones)
    required = {"lofoten", "vesteralen", "senja", "tromso", "laponie-suedoise", "laponie-finlandaise", "geirangerfjord",
                "naeroyfjord", "hardanger", "islande-hors-capitale", "feroe", "skye", "dolomites", "picos-de-europa",
                "acores", "madere", "cinque-terre", "cote-amalfitaine", "dubrovnik", "cyclades", "hallstatt",
                "mont-saint-michel", "cercle-dor", "pouilles", "bretagne"}
    assert required <= ids
    assert all(isinstance(z["pays"], str) for z in zones)  # « NO » non converti en booléen


@needs_data
def test_zones_resolved_and_covered(validation):
    cov = validation["zones_couverture"]
    assert cov["total"] >= 150
    # seules les zones sans source branchée (communes hors Norvège, Royaume-Uni, Féroé) sont n.d.
    assert set(cov["nd"]) <= {"cairngorms", "feroe", "hallstatt", "hebrides", "highlands-nord", "mont-saint-michel",
                              "orcades-shetland", "skye"}


@needs_data
def test_zone_plausibility(validation):
    assert all(validation["vraisemblance_zones"].values())


@needs_data
def test_nuts3_sum_matches_nuts2_recent_years(validation):
    # Écarts > 5 % seulement avant 2024 (changements NUTS 2021→2024 : NL, NO, LV ; LT documenté)
    assert all(year < 2024 for _, year, _ in validation["nuts3_vs_nuts2"]["hors_tolerance"])


@needs_data
def test_level_b_better_than_c(validation):
    c = validation["cascade_nuts3"]
    assert c["B_vs_A"]["erreur_mediane_pct"] < c["C_vs_A"]["erreur_mediane_pct"]


@needs_data
def test_nuts3_and_zones_files():
    for layer in ("nuts3", "zones"):
        data = json.loads((WEB_DATA / f"data_{layer}_ref.json").read_text(encoding="utf-8"))
        geo = json.loads((WEB_DATA / f"geo_{layer}.geojson").read_text(encoding="utf-8"))
        assert {f["properties"]["geo"] for f in geo["features"]} == set(data["units"])
        assert all(f["geometry"]["coordinates"] for f in geo["features"])


@needs_data
def test_commune_zone_plausibility(validation):
    assert all(validation["vraisemblance_zones_communales"].values())


@needs_data
def test_commune_sources_consistent_with_eurostat(validation):
    # Communes publiées ≤ total provincial (secret statistique) ; Islande : somme ≈ national
    assert 0.5 < validation["istat_communes_vs_eurostat_nuts3"]["ratio_median"] <= 1.05
    assert 0.9 < validation["hagstofa_communes_vs_eurostat_IS00"]["ratio_median"] < 1.1


@needs_data
def test_zones_with_nights_have_index():
    df = pd.read_parquet(PROCESSED / "indices.parquet")
    z = df[(df["layer"] == "zones") & (df["period"] == "ref") & df["N"].notna()]
    missing = sorted(set(z[z["IP"].isna()]["geo"]))
    assert missing in ([], ["svalbard"])  # Svalbard : pas de population Eurostat (NO0B2)


def test_zone_yaml_keys_clean():
    """Une virgule non protégée dans un nom crée une clé parasite en YAML « flow »."""
    import yaml
    from pipeline.common import CONFIG
    allowed = {"id", "nom", "pays", "type", "communes", "nuts", "nuts2021", "cntr", "contexte", "approx",
               "sous_estimation", "geom_nuts"}
    zones = yaml.safe_load((CONFIG / "zones.yaml").read_text(encoding="utf-8"))
    assert [z["id"] for z in zones if set(z) - allowed] == []
