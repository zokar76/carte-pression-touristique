# Avancement

## Phase 0 — Inventaire ✅ (2026-11-30)
- `DATA_INVENTORY.md` : tous les codes Eurostat cités vérifiés dans le catalogue ; 2 codes inexistants corrigés (`tour_occ_nin2c/d` → `tour_occ_nin2dc`).
- API nationales nordiques testées : SSB 12894 (communes, mensuel depuis 2024-01) et 14175 (hôtels, mensuel depuis 2016-01), Statistics Finland 11lm, SCB (série arrêtée fin 2021 → Tillväxtverket). Statistics Iceland : limite de débit, à réessayer.
- OpenHolidays API et Wikimedia pageviews opérationnelles.

## Phase 1 — MVP Europe ✅ (local) (2026-11-30)
**Fonctionne**
- Pipeline rejouable `python run.py all` (ou `make all`) : ingestion Eurostat + GISCO avec `.meta.json` (URL, date, licence, sha256) → harmonisation Parquet → estimation (cascade A/C) → indices → export web → validation → 14 tests pytest verts.
- Carte MapLibre : curseur 12 mois + animation + flèches clavier, saisons DJF/MAM/JJA/SON, vue année ; couches régions NUTS 2 / pays ; 5 indicateurs ; années 2022-2025 ou référence 2023-2025 ; pondérations réglables ; filtre « calme » ; recherche ; fiche au clic (indicateurs, histogramme 12 mois, 3 mois calmes / chargés, composition des nuitées, niveau de source, confiance, avertissements, sources avec liens) ; comparateur 2-4 unités ; page Méthodologie.
- Chargement initial ≈ 0,6 Mo de données (+ fond de carte) ; changement de mois ≈ 10 ms côté JS.

**Couverture** : 269/269 régions NUTS 2 Eurostat (100 %, niveau A, 12 mois) ; 35 pays européens ; autres pays n.d.

**5 principales limites**
1. **Biais de taille** : NUTS 2 trop grand pour les sites emblématiques (Lofoten, Cinque Terre…) → couche zones indispensable.
2. **Recouvrement plateformes** fixé à 0,5 faute de coefficient par pays (8-11 % des cellules sensibles).
3. **Flux non captés** (excursionnistes, croisières, camping-cars, résidences secondaires) non corrigés.
4. **Pas de Royaume-Uni** ni hors Europe ; surface « utile » (hors glaciers, montagnes inaccessibles) non calculée.
5. **Pas encore déployé** en ligne : fonctionne en local (`python run.py web`), prêt pour GitHub Pages (dossier `web/` statique) — nécessite un dépôt GitHub de l'utilisateur.

**Manque pour la phase 1 au sens strict** : le déploiement public.

## Phase 2 — Finesse ✅ (local) (2026-11-30)
**Fonctionne**
- **Couche NUTS 3** (1 257 unités) : niveau A pour 416 unités publiées en mensuel (2024-2025), B ailleurs ; validé contre A (erreur médiane 12 % pour B, 19 % pour C).
- **Couche zones** : 240 zones (`config/zones.yaml`), dont 35 norvégiennes par communes à partir de la table SSB 12894, avec correction du secret statistique ; 228 avec données.
- **Vacances scolaires** (OpenHolidays, 33 pays émetteurs) → indice de calendrier par quinzaine, pics expliqués par marché et subdivision dans la fiche.
- **Alternatives plus calmes** (≥ 2 classes de moins, même type, même pays ou voisin), contexte NUTS 3 pour les zones n.d., zones « probablement sous-estimées », confiance enrichie.
- 22 tests pytest verts ; build complet en ≈ 50 s.

**5 principales limites**
1. Hors Norvège, pas encore de sources communales : Cinque Terre, Amalfi, Hallstatt, Mont-Saint-Michel et Cortina restent n.d. Il faudra brancher ISTAT/ASTAT/ISPAT, Statistik Austria et INSEE.
2. Royaume-Uni et Féroé n.d. (VisitScotland, Hagstova à intégrer).
3. Marchés émetteurs nordiques, britannique et grec absents d'OpenHolidays : l'indice de calendrier des zones nordiques ne couvre que ~35 % des nuitées.
4. Zones norvégiennes en niveau B : le secret statistique est réparti à parts égales, et les plateformes sont réparties au prorata des nuitées officielles.
5. Restent à faire : Suède (Tillväxtverket), Finlande (11lm, communes), Islande (Hagstofa), Danemark, Suisse (HESTA) et Autriche (communes) ; coefficients de recouvrement plateformes par pays ; validation de la palette par script.

## Phase 2b — Sources communales ✅ (local) (2026-11-30)
- **Italie (ISTAT)** : nuitées mensuelles de 2 470 communes, repli annuel en niveau C → Cinque Terre, Côte amalfitaine et Cortina sortent de n.d. ; 18 nouvelles zones (Val Gardena, Alta Badia, Braies, Tre Cime, Val di Fassa, Campiglio, Livigno, Courmayeur, Cervinia, lac de Garde, Sirmione, Bellagio, Capri, Sorrente, Portofino, Venise, Florence, San Gimignano, Taormina).
- **Islande (Hagstofa)** : nuitées mensuelles par commune, tous hébergements → Cercle d'or + 6 zones (Vík, Skaftárhreppur, Jökulsárlón, Mývatn, Snæfellsnes, côte sud).
- **Finlande (hôtels)** : Levi, Saariselkä, Rovaniemi, Pyhä-Luosto, Ruka.
- **Suisse (hôtels)** : Zermatt, Saas, Verbier, Crans-Montana, Jungfrau, Interlaken, Gstaad, Engelberg, Haute-Engadine, Davos, Lucerne.
- 282 zones, 274 avec données ; 24 tests verts.

**Pas de source communale ouverte** : Suède (série SCB arrêtée en 2021), Autriche (STATcube sur inscription), France (INSEE), Danemark (landsdele seulement).

## Finesse locale et comparaisons ✅ (local) (2026-11-30)
- **Couches comparables** : régions, NUTS 3 et zones partagent le même panel de rangs et les mêmes seuils de couleur.
- **Comparateur multi-couches** (2 à 4 lieux, toutes couches) avec indice, touristes/100 hab., touristes/km², nuitées, confiance et surface.
- **France communale** (clé de capacité INSEE, niveau B, confiance faible) : 23 zones dont Pyrénées béarnaises, vallées d'Ossau et d'Aspe, Pays Toy, Cauterets, Aure-Louron, La Mongie, Lourdes, côte basque, Chamonix, Annecy, Trois Vallées, Verdon, Ré, Belle-Île. Mont-Saint-Michel sort de n.d.
- **Proxy OSM (niveau D)** calibré sur la Norvège pour la Suède (Bohuslän) et l'Autriche (Hallstatt).

## Reste à faire
1. Féroé (Hagstova GIST02010 + population) ; Royaume-Uni (VisitScotland) ; Statistik Austria si un accès STATcube est fourni.
2. Calendriers officiels NO, SE, DK, FI, IS, UK, EL (CSV `config/vacances_complement.csv`).
3. Coefficients de recouvrement plateformes par pays ; validation de la palette par script.
4. Déploiement public (GitHub Pages).
