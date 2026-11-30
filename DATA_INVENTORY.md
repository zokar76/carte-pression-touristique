# Inventaire des données (phase 0)

Vérifications faites le **2026-11-30** : catalogue Eurostat (API *table of contents*) et appels directs aux API.
Statut : **✔ vérifié** (code présent, structure inspectée) · **✔ API** (l'API répond, titre conforme, structure non encore exploitée) · **? à vérifier** (pas encore interrogé) · **✘ corrigé** (code du cahier des charges inexistant, remplacé).

## 1. Europe — socle Eurostat (priorité 1)

| Code | Contenu | Géo | Fréquence | Années | Format / API | Statut | Utilisé en |
|---|---|---|---|---|---|---|---|
| `tour_occ_nin2m` | Nuitées, hébergements touristiques (NACE I55.1-55.3), par mois, résidents/non-résidents | Pays + NUTS 2 + **416 NUTS 3 en mensuel depuis 2024** (IT, EL, BE, PT, RS, SE, HR, HU, FI, NO, CZ, SI, LT, SK, MK, EE, LV, LU, LI) | Mensuel (transmis 1×/an) | 2020-2025 | SDMX TSV / JSON-stat | ✔ vérifié | Phase 1 (niveau A) |
| `tour_occ_nin3` | Nuitées par NUTS 3, annuel, par type d'hébergement (I551, I552, I553) | NUTS 3 (1 257/1 257 couverts) | Annuel | 2020-2025 | idem | ✔ utilisé | Phase 2 (clé niveau B) |
| `tour_occ_nim` | Nuitées mensuelles nationales | Pays | Mensuel | 1990-01 → 2026-09 | idem | ✔ vérifié | Phase 1 (profil de repli C, contrôle) |
| `tour_occ_nin2` | Nuitées par NUTS 2 (titre Eurostat « par NUTS 3 ») | NUTS 2 | Annuel | 1990-2025 | idem | ✔ vérifié | Phase 2 (séries longues) |
| `tour_ce_omn12` | Plateformes (Airbnb, Booking, Expedia, Tripadvisor) : séjours, nuitées, durée — par mois et résidence du client | Pays, NUTS 1, NUTS 2 | Mensuel | 2018-2026 | idem (`indic_to` = STY, NGT_SP, LSTY) | ✔ vérifié | Phase 1 (niveau A) |
| `tour_ce_omr` | Plateformes, national, par mois | Pays | Mensuel | 2018-2026 | idem | ✔ vérifié | Phase 1 |
| `tour_ce_oan3` | Plateformes, nuitées NUTS 3 | NUTS 3 (1 209/1 257 ; manquent RS, AL, MK, ME, NO0B) | Annuel | 2018-2025 | idem | ✔ utilisé | Phase 2 (clé B plateformes) |
| `tour_ce_oaw` | Plateformes, nuitées par grande région d'origine | NUTS 2 | Annuel | 2018-2025 | idem | ✔ vérifié | Phase 2 (marchés émetteurs) |
| ~~`tour_occ_nin2c`~~, ~~`tour_occ_nin2d`~~ | — | — | — | — | — | ✘ corrigé | → `tour_occ_nin2dc` (littoral/non-littoral × degré d'urbanisation, NUTS 2, annuel 2012-2025) |
| `tour_occ_ninraw` | Nuitées par pays d'origine (63 origines) | Pays | Annuel | 1990-2025 | idem | ✔ utilisé | Phase 2 (poids des marchés émetteurs) |
| `demo_r_pjanaggr3` | Population au 1er janvier, grands groupes d'âge | Pays, NUTS 1-3 | Annuel | 1990-2025 | idem | ✔ vérifié | Phase 1 |
| `reg_area3` | Superficie totale et surface terrestre (L0008) | Pays, NUTS 1-3 | Annuel | 2013-2026 | idem | ✔ vérifié | Phase 1 |

**Licence** : réutilisation libre avec mention « Source : Eurostat » ([politique de droits d'auteur](https://ec.europa.eu/eurostat/about-us/policies/copyright)). Les statistiques plateformes sont **expérimentales**.

**Limites constatées**
- `tour_occ_nin2m` : NUTS 2024. Avant 2023, NL et PT sont publiés en NUTS 2021 (NL31/NL33, PT16-18) → les régions NUTS 2024 correspondantes sont n.d. pour 2022. IS manque en 2024 ; MK manque une année de la période de référence. Pas de Royaume-Uni (hors Eurostat depuis 2020), ni Turquie, Bosnie-Herzégovine, Kosovo.
- Pas de drapeau de confidentialité dans `tour_occ_nin2m` au moment de l'extraction ; `tour_ce_*` porte des drapeaux `e` (estimé) et `u` (peu fiable).
- Plateformes : pas de données pour AL, ME, MK, RS, NO0B (Svalbard). Recouvrement avec NACE 55.2 non publié par pays (voir DECISIONS D-004).
- Surface `reg_area3` absente pour la Serbie → surface calculée sur la géométrie (sphère).

## 2. Géométries

| Source | Contenu | Statut | Licence |
|---|---|---|---|
| GISCO `NUTS_RG_20M_2024_4326_LEVL_{0,2,3}` | NUTS 2024, 1:20M, WGS84, GeoJSON | ✔ vérifié | © EuroGeographics (mention obligatoire) |
| GISCO `CNTR_RG_20M_2024_4326` | Pays du monde, 1:20M | ✔ vérifié | © EuroGeographics / UN-FAO pour hors UE |
| GISCO `LAU_RG_01M_2024_4326.gpkg` | 97 987 communes LAU 2024, 1:1M, population 2024 et surface (population absente pour FR et IS) | ✔ utilisé (lecture sqlite + WKB) | idem |
| GISCO `NUTS_AT_2024.csv` | Typologies NUTS 3 (montagne, littoral, urbain/rural) | ✔ utilisé (types pour les alternatives) | idem |
| GISCO `NUTS_RG_20M_2021_4326_LEVL_3` | NUTS 2021 (contient encore le Royaume-Uni) | ✔ utilisé (géométrie des zones écossaises) | idem |
| GADM / Natural Earth admin-1 | Hors Europe | ? à vérifier (phase 3) | GADM : non commercial ; Natural Earth : domaine public |

## 3. Sources nationales (priorité 2 — couche zones)

| Pays | Source / table | Géo | Fréquence | Années | Statut | Remarques |
|---|---|---|---|---|---|---|
| Norvège | SSB **12894** « Overnattingar, etter region, innkvarteringstype, bustadland… » | 358 communes | Mensuel | 2024M01 → 2026M09 | ✔ **utilisé** (35 zones) | 2 types : hôtels / campings+hyttegrender+auberges ; total, Norvège, étranger. Pas d'Airbnb. **79 % des cellules commune × mois ont au moins un type masqué (« : » secret statistique)** → complété par le résidu NUTS 3 Eurostat. Licence CC BY 4.0 |
| Norvège | SSB **14175** « Hotell. Overnattingar, etter region, formål… » | 83 régions (fylker + régions touristiques) | Mensuel | 2016M01 → 2026M09 | ✔ API | Hôtels seulement, par motif (loisirs / affaires) |
| Suède | SCB `NV1701` (PxWeb) | Län | Mensuel | 1978 → **2021M12** | ✔ API | Série SCB arrêtée en 2021 ; Tillväxtverket ne propose pas d'API ouverte trouvée (statistik.tillvaxtverket.se ne répond pas) → zones suédoises restent en NUTS 3 |
| Finlande | Statistics Finland **11lm** (hôtels, mensuel) | **20 communes** seulement (dont Inari, Kittilä, Kuusamo, Rovaniemi, Sodankylä) | Mensuel | 1995M01 → 2026M10 | ✔ **utilisé** (5 zones) | **Hôtels seulement** : chalets/cottages non comptés → zones marquées sous-estimées |
| Islande | Hagstofa **SAM01603** (tous hébergements, par commune et par mois) ; **MAN02005** (population par commune) | 62 communes | Mensuel | 2008 → 2025 | ✔ **utilisé** (7 zones) | Somme des communes = total national (contrôlé). 9 communes au nom différent de GISCO LAU (Reykjavík, Akureyri…) conservées pour les totaux |
| Danemark | Statistics Denmark **TURIST** | Landsdele (= NUTS 3) seulement | Mensuel | — | ✔ API | Pas de niveau communal → zones danoises en NUTS 3 |
| Féroé | Hagstova **GIST02010** (hôtels par région et mois) | Régions | Mensuel | 2013M01 → 2026M10 | ✔ API (non encore branché) | Population à prendre chez Hagstova ; zone Féroé encore n.d. |
| France | INSEE Melodi **DS_TOUR_FREQ** (nuitées mensuelles : hôtels par département, campings et autres hébergements collectifs par région) | Département / région | Mensuel | 2022 → 2025 | ✔ **utilisé** | Total réparti sur les communes par la capacité (ci-dessous) ; bilans CRT/ADT (Flux Vision) : PDF publics, non utilisés |
| France | INSEE Melodi **DS_TOUR_CAP** (capacité d'hébergement par commune : chambres, emplacements, lits) | Commune | Annuel (2026) | 2026 | ✔ **utilisé** | Clé de répartition (niveau B, confiance faible) |
| France | INSEE Melodi **DS_POPULATIONS_REFERENCE** (population municipale 2023) | Commune | Annuel | 2023 | ✔ **utilisé** | GISCO LAU sans population pour la France |
| Italie | ISTAT, fichier « DCSC Capacity of tourist accommodation municipal.zip » (lits par commune, 2002-2025) | Commune | Annuel | 2002 → 2025 | ✔ utilisé | Validation de la clé de capacité (VALIDATION §17) |
| Italie | ISTAT, fichier « DCSC_Occupancy_in_collective_accommodation.zip » (feuilles *Comunali Mensili* et *Comunali annuali*) | **2 470 communes en mensuel** (y compris Bolzano et Trente) ; ~7 300 en annuel | Mensuel + annuel | 2022 → 2025 | ✔ **utilisé** (21 zones) | Communes absentes = secret statistique ; repli niveau C (annuel communal × profil mensuel du NUTS 3) |
| Espagne | INE, EOH « puntos / zonas turísticas » ; indicateurs téléphonie mobile | Points/zones touristiques | Mensuel | ? | ? à vérifier | |
| Autriche | Statistik Austria OGD (`OGD_touextsai_Tour_UA_1`, `_HKL_1`) | **Land seulement** en données ouvertes | Mensuel | 1973 → | ✔ API | Communes uniquement dans STATcube (inscription) → Hallstatt reste n.d. |
| Suisse | OFS HESTA **px-x-1003020000_201** (hôtellerie par commune et mois) | 186 communes touristiques | Mensuel | 2013 → 2026 | ✔ **utilisé** (11 zones) | **Hôtels seulement** (parahôtellerie non comptée) → zones marquées sous-estimées |
| Allemagne | Regionaldatenbank **45412** | Kreis / Gemeinde | Mensuel | ? | ✔ (page de table GENESIS répond) | API GENESIS : compte gratuit requis → **identifiants** : demander à l'utilisateur |
| Croatie | eVisitor / HTZ | Commune | Mensuel | ? | ? à vérifier | |
| Grèce | ELSTAT | Région / département | Mensuel | ? | ? à vérifier | |
| Portugal | INE | Commune | Mensuel | ? | ? à vérifier | |
| Royaume-Uni | VisitBritain (GBTS/IPS), VisitScotland | Régions | Trimestriel/annuel | ? | ? à vérifier | Hors Eurostat |

## 4. Hors Europe (priorité 3)

| Source | Contenu | Statut |
|---|---|---|
| UN Tourism (ex-OMT) | Arrivées / nuitées par pays, annuel (parfois mensuel) | ? à vérifier (accès aux séries : partiellement payant) |
| Japon (JNTO / MLIT « Shukuhaku ryokō tōkei ») | Nuitées par préfecture, mensuel | ? |
| Nouvelle-Zélande (Stats NZ, Accommodation survey / ADS) | Régions, mensuel | ? |
| Canada, Chili, Australie | Instituts nationaux | ? |
| US National Park Service — IRMA Stats | Visites mensuelles par parc | ✔ (site répond ; export CSV à vérifier) |
| Parcs Canada, DOC NZ | Fréquentation des parcs | ? |

## 5. Proxys et calendriers

| Source | Statut | Remarque |
|---|---|---|
| Wikimedia pageviews API (`/metrics/pageviews/per-article/.../monthly`) | ✔ API | Gratuit, mensuel, par langue |
| Wikimedia Commons (photos géolocalisées) | ? | |
| Flickr API | ? | Clé API requise → identifiants à demander |
| Inside Airbnb | ? | CC BY 4.0, couverture par ville |
| **OpenStreetMap** via Overpass (`tourism=hotel|guest_house|hostel|motel|camp_site|caravan_site|chalet|apartment|alpine_hut`) | ✔ utilisé (proxy D : Norvège pour calibration, Västra Götaland, Haute-Autriche) | ODbL ; instance publique saturée par moments, requêtes mises en cache |
| Google Trends | ? | Pas d'API officielle stable ; à éviter ou utiliser avec prudence |
| OSM `tourism=*` (Overpass) | ? | ODbL |
| **OpenHolidays API** (`/Countries`, `/Subdivisions`, `/SchoolHolidays`) | ✔ utilisé | ODbL ; 2023-2025 en un appel par pays. **36 pays listés, mais aucune donnée pour NO, SE (0 période), DK, FI, IS, UK, EL, CY** — à compléter par les calendriers officiels |
| fcal.ch | ? | Complément pays non couverts |

## 6. Sources payantes (interface d'import prévue, non achetées)

| Source | Apport |
|---|---|
| AirDNA | Occupation et nuitées Airbnb/Vrbo à l'échelle infra-communale, mensuel |
| Mabrian | Indicateurs de saturation, prix, sentiment par destination |
| Orange Flux Vision | Présences (dont excursionnistes) par zone et par jour, France |
| ForwardKeys | Réservations aériennes, marchés émetteurs |
| Chiffres directs d'OT | Comptages locaux (navettes, parkings, sentiers) |

Format d'import prévu (phase 4) : CSV `zone_id,annee,mois,indicateur,valeur,unite,source,licence,url`.
