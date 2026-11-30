# Méthodologie

*Version phase 2 — données extraites le 30 novembre 2026. Reproductible avec `python run.py fresh`.*

## Ce que mesure la carte

La carte montre une **pression touristique relative** : combien de touristes sont présents chaque nuit, rapportés aux habitants et à la surface, et à quel point le mois est chargé par rapport au reste de l'année. Elle ne montre pas un volume brut : une grande région très visitée mais très peuplée peut être moins « sous pression » qu'une petite région rurale.

## Unités géographiques

| Couche | Unités | Données |
|---|---|---|
| Pays | 263 pays (géométries GISCO 2024) | 35 pays européens (Eurostat) ; les autres sont « n.d. » jusqu'à la phase 3 |
| Régions | 269 régions NUTS 2 (version 2024) | 12 mois de données sur 2023-2025 (niveau A) |
| NUTS 3 | 1 257 départements, provinces, comtés | Niveau A (416 unités, 2024-2025) ou B |
| Zones touristiques | 307 destinations définies dans `config/zones.yaml` | 301 avec données : 35 zones norvégiennes (SSB), 48 par communes italiennes, islandaises, finlandaises et suisses (ISTAT, Hagstofa, Statistics Finland, OFS), 23 françaises (clé de capacité INSEE), 3 suédoises et autrichiennes (proxy OSM), 193 par unités NUTS ; 6 n.d. (Royaume-Uni, Féroé) |

**Biais de taille** : une région NUTS 2 peut couvrir des dizaines de milliers de km². Un site saturé (un fjord, un col, un village) y est dilué. Les couches NUTS 3 et surtout « zones » réduisent ce biais ; une zone définie par des unités NUTS plus larges que la destination est signalée « périmètre approximatif ».

**Zones** : chaque zone a un `type` (littoral, montagne, ville, nature, île, culturel) qui sert aux alternatives plus calmes, et peut porter une liste de flux non captés (`sous_estimation`). Les zones communales utilisent les nuitées mensuelles publiées par les instituts nationaux (Norvège, Italie, Islande ; Finlande et Suisse pour les **hôtels seulement**, signalés « sous-estimés »). En France, les nuitées départementales et régionales INSEE sont réparties selon la capacité d'hébergement des communes (niveau B, confiance faible) ; en Suède et en Autriche, selon un proxy OpenStreetMap calibré sur la Norvège (niveau D, confiance faible). La fiche affiche aussi le NUTS 3 englobant comme contexte quand une zone est n.d.

## Données

1. **Nuitées dans les hébergements touristiques** (Eurostat `tour_occ_nin2m`) : hôtels, hébergements de courte durée et campings (NACE I55.1 à I55.3), par mois et par région NUTS 2, depuis 2020.
2. **Nuitées réservées via les plateformes** Airbnb, Booking, Expedia, Tripadvisor (Eurostat `tour_ce_omn12`, `tour_ce_omr`, statistiques expérimentales), par mois et NUTS 2.
3. **Population** au 1er janvier (Eurostat `demo_r_pjanaggr3`).
4. **Surface terrestre** (Eurostat `reg_area3`, hors eaux intérieures) ; à défaut, surface calculée sur la géométrie GISCO.
5. **Géométries** GISCO NUTS 2024 et pays, échelle 1:20 000 000, communes LAU 2024 au 1:1 000 000 (© EuroGeographics).
6. **Nuitées annuelles NUTS 3** officielles (`tour_occ_nin3`) et plateformes (`tour_ce_oan3`) : clés de répartition du niveau B.
7. **Nuitées mensuelles par commune** : Norvège (SSB 12894, depuis 2024), Italie (ISTAT, 2022-2025), Islande (Hagstofa SAM01603), Finlande (Statistics Finland 11lm, hôtels), Suisse (OFS HESTA, hôtels).
8. **Vacances scolaires** (OpenHolidays API, 2023-2025) et **origine des clients** (`tour_occ_ninraw`, `tour_occ_nin2m` résidents/non-résidents).

## Calcul, pour une unité r et un mois m

**1. Nuitées totales**

N[r,m] = N_officiel[r,m] + N_plateformes[r,m] × (1 − ρ)

ρ est la part des nuitées plateformes déjà comptées dans les statistiques officielles (les deux sources se recouvrent pour les meublés de tourisme, NACE 55.2). Faute de coefficient officiel par pays, **ρ = 0,5** (milieu de l'intervalle possible [0 ; 1]) ; ρ est paramétrable par pays. Chaque composante est conservée séparément.

**2. Touristes présents par nuit**  T[r,m] = N[r,m] / nombre de jours du mois

**3. Indicateurs**

| Indicateur | Formule | Lecture |
|---|---|---|
| Intensité I | T / population × 100 | Touristes pour 100 habitants (foule ressentie dans les villages) |
| Densité D | T / surface terrestre (km²) | Touristes par km² (foule ressentie sur le terrain) |
| Saisonnalité S | N[r,m] / moyenne des 12 mois de N[r] | > 1 : mois plus chargé que la moyenne de l'unité |

**4. Indice de pression IP (0-100)**

Pour chaque période, on prend toutes les cellules (unité × mois) et on calcule le **rang percentile** (0 = plus faible, 100 = plus forte valeur) de log(I), log(D) et S. Les rangs sont calculés **sur l'ensemble du panel** (pas mois par mois), pour que juillet puisse être rouge et janvier bleu dans la même région. Les régions NUTS 2, les NUTS 3 et les zones partagent **un même panel** (les pays ont le leur) : un indice de 80 signifie la même chose pour une zone, un département ou une région, et les couleurs sont comparables d'une couche à l'autre.

IP = 0,45 × rang(log I) + 0,35 × rang(log D) + 0,20 × rang(S)

Les pondérations sont modifiables dans l'interface (renormalisées à 1).

**5. Classes de couleur** : 7 classes à effectifs égaux (septiles du panel unités × 12 mois), du bleu (calme) au rouge (saturé). Les seuils sont affichés sous la légende. Les vues saison et année affichent la moyenne des valeurs mensuelles.

**6. Période de référence** : moyenne des années 2023, 2024 et 2025 (3 dernières années complètes hors Covid). Chaque année peut être affichée seule (2022-2025) ; elle a alors son propre panel de rangs.

## Niveau de source et confiance

| Niveau | Définition | Utilisé en phase 1 |
|---|---|---|
| A | Donnée officielle mensuelle au bon niveau géographique | Pays, NUTS 2 ; NUTS 3 publiés (2024-2025) ; communes SSB sans secret statistique |
| B | Total officiel d'un niveau supérieur réparti par une clé officielle | NUTS 3 (NUTS 2 mensuel × part annuelle `tour_occ_nin3`) ; communes SSB masquées (résidu du comté réparti à parts égales) ; plateformes NUTS 3 et communales |
| B (clé de capacité) | Nuitées mensuelles officielles d'un département ou d'une région × part de la commune dans la capacité d'hébergement (INSEE) | Communes françaises (confiance faible, cf. VALIDATION §17) |
| C | Total annuel officiel × profil mensuel du niveau supérieur | Communes italiennes publiées en annuel seulement |
| D | Proxys calibrés : hébergements OpenStreetMap par commune, poids calibrés sur la Norvège | Communes suédoises (Bohuslän) et autrichiennes (Hallstatt) |
| n.d. | Rien de fiable | Pays hors Europe ; NL/PT NUTS 2024 en 2022 |

Confiance **élevée** : niveau A, plateformes disponibles, période complète, aucun flux non capté signalé. **Moyenne** : niveau B, plateformes absentes, part plateformes (après dédoublonnage) > 30 % des nuitées, donnée plateformes peu fiable (`u`), période incomplète, zone « probablement sous-estimée » (excursionnistes, croisiéristes, camping-cars, résidences secondaires) ou périmètre NUTS plus large que la destination. **Faible** (hachures) : niveaux C ou D.

## Vacances scolaires : indice de calendrier

1. Pour chaque pays émetteur couvert par OpenHolidays, on calcule chaque jour la **part de la population en vacances scolaires**, pondérée par la population des subdivisions (Länder, régions, cantons…).
2. Pour chaque unité, on combine ces parts selon l'origine des clients : part des résidents (région NUTS 2 parente ou communes SSB) et répartition nationale des étrangers par pays (`tour_occ_ninraw`). Les marchés non couverts (Norvège, Suède, Danemark, Finlande, Islande, Royaume-Uni, Grèce…) sont exclus ; la **couverture** (part des nuitées représentée) est affichée, et l'indice n'est pas calculé sous 30 %.
3. La fiche montre l'indice par quinzaine et les **3 quinzaines de pic**, avec les marchés et subdivisions responsables (ex. « DE Nordrhein-Westfalen », « FR zone a + zone b + zone c »).
4. L'ajustement des profils mensuels du niveau C par cet indice a été testé ; il n'apporte qu'un gain marginal (VALIDATION §8) et n'est pas appliqué.

## Alternatives plus calmes

Pour l'unité et la période choisies : unités de la même couche, avec au moins un type commun, dans le même pays ou un pays voisin, dont l'indice de pression est **au moins 2 classes plus bas**. Elles sont triées par pays (même pays d'abord), puis par nombre de types communs, puis par distance. Si aucune ne convient à proximité, la recherche est élargie et l'élargissement est signalé.

## Ce qui n'est pas compté

- Excursionnistes à la journée (cols, villages, sites en bord de route) ;
- Croisiéristes ;
- Camping-cars et vanlife hors camping ;
- Résidences secondaires, hébergement chez des proches ;
- Hébergements de moins de 10 lits dans certains pays (seuils nationaux d'enquête).

Ces flux sont souvent les plus visibles sur les sites saturés : la carte **sous-estime** la pression des lieux concernés.

## Contrôles de qualité

Voir `VALIDATION.md` : somme des mois = total annuel, somme des régions = pays, valeurs aberrantes, sensibilité aux pondérations et au recouvrement plateformes, validation croisée du niveau C, tests de vraisemblance (Croatie, capitales, Dolomites, Nord de la Norvège, Baléares).

## Sources et licences

- Eurostat — réutilisation libre avec mention de la source.
- GISCO — © EuroGeographics pour les limites administratives.
- Fond de carte — OpenFreeMap, © OpenMapTiles, données © contributeurs OpenStreetMap (ODbL).
