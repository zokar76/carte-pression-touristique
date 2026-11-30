# Carte de pression touristique par région et par mois

Application web statique qui montre, mois par mois, la pression touristique relative (touristes rapportés aux habitants et à la surface) des pays, régions NUTS 2, NUTS 3 et 307 zones touristiques d'Europe, du bleu (calme) au rouge (saturé).

## Démarrage rapide

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py all     # ingestion + calcul + tests (≈ 2 min)
.\.venv\Scripts\python.exe run.py web     # http://localhost:8765
```

Avec `make` : `make all`, `make web`. Reconstruction complète depuis zéro : `python run.py fresh`.
Mise à jour annuelle : `python run.py ingest --force` puis `python run.py build`.

## Structure

```
config/      sources.yaml, poids.yaml, zones.yaml (307 zones touristiques)
pipeline/    ingest_eurostat.py, ingest_gisco.py, ingest_ssb.py, ingest_holidays.py, ingest_communes.py, ingest_osm.py, harmonize.py,
             geometry.py, proxy_osm.py, estimate.py, holidays.py, indices.py, export.py, validate.py
data/raw/    téléchargements bruts + .meta.json (URL, date, licence, sha256)
data/processed/  tables Parquet intermédiaires, validation.json
web/         index.html, app.js, style.css, methodologie.html, data/ (JSON/GeoJSON générés)
tests/       tests unitaires et de cohérence (pytest)
```

## Déploiement

Site publié sur GitHub Pages depuis la branche `gh-pages`, qui contient uniquement le dossier `web/`.
Après un `run.py build` et un commit sur `main` : `python run.py deploy`.

## Documentation

- [METHODOLOGIE.md](METHODOLOGIE.md) — formules, sources, limites
- [DATA_INVENTORY.md](DATA_INVENTORY.md) — sources vérifiées et à venir
- [DECISIONS.md](DECISIONS.md) — choix et alternatives
- [VALIDATION.md](VALIDATION.md) — contrôles, sensibilité, vraisemblance
- [PROGRESS.md](PROGRESS.md) — avancement par phase

## Licences des données

Eurostat (réutilisation avec mention de la source) · Statistisk sentralbyrå (CC BY 4.0) · ISTAT · Hagstofa Íslands · Statistics Finland · OFS · OpenHolidays (ODbL) · © EuroGeographics pour les limites administratives (GISCO) · fond de carte OpenFreeMap / OpenMapTiles, © contributeurs OpenStreetMap (ODbL).
