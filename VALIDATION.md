# Validation — phase 1

Résultats produits par `python -m pipeline.validate` (fichier machine : `data/processed/validation.json`), build du 2026-11-30. Les tests `pytest` (`tests/test_pipeline.py`) échouent si un contrôle bloquant ne passe plus.

## 1. Contrôles bloquants (§7)

| Contrôle | Résultat | Statut |
|---|---|---|
| Somme des 12 mois = total annuel publié (< 2 %) | 1 785 paires unité × année ; écart max 0,00004 % | ✅ |
| Somme des NUTS 2 = pays (< 5 %), années 2022-2025 | 1 632 cellules ; écart max 0,02 % | ✅ |
| — pays-années exclus du contrôle | NL-2022, PT-2022 : publiés en NUTS 2021, les régions NUTS 2024 sont n.d. cette année-là | documenté |
| Valeurs négatives | 0 | ✅ |
| Intensité > 500 touristes / 100 hab. | aucune (max : EL42 Notio Aigaio en août, 95) | ✅ |

## 2. Tests de vraisemblance

| Test | Résultat | Détail |
|---|---|---|
| Croatie adriatique (HR03) parmi les régions les plus saisonnières, pic juillet-août | ✅ | 8ᵉ amplitude saisonnière sur 269 régions ; pic en août (31,7 M nuitées) |
| Régions capitales peu saisonnières | ✅ | Île-de-France (FR10) : 268ᵉ/269 ; Berlin (DE30) : 258ᵉ/269 ; S max < 1,3 |
| Dolomites bimodales (hiver + été) | ✅ | Proxy NUTS 2 : Bolzano (ITH1) jan. 3,3 M / fév. 3,4 M → creux nov. 0,77 M → août 6,2 M ; Trento (ITH2) idem |
| Lofoten : pic estival + pic secondaire février-mars | ✅ (proxy) | Proxy NUTS 2 Nord-Norge (NO07) : mars 429 k > nov.-janv. (≤ 362 k), pic juillet 985 k. **À reconfirmer en phase 2 sur les communes des Lofoten (SSB 12894).** |
| Baléares très chargées en été, calmes en hiver | ✅ (relatif) | IP été en classe 7 ; hiver (DJF) 3 classes plus bas ; S hiver ≤ 0,11. En absolu, février reste en classe 5 (densité élevée) — voir DECISIONS D-013 |

## 3. Sensibilité aux pondérations (±0,15 sur chaque poids)

Part des cellules (unité × mois, période de référence) qui changent de classe (septiles) :

| Variation | Régions | Pays |
|---|---|---|
| Intensité −0,15 | 13,4 % | 12,4 % |
| Intensité +0,15 | 9,6 % | 10,5 % |
| Densité −0,15 | 16,0 % | 16,7 % |
| Densité +0,15 | 12,3 % | 12,9 % |
| Saisonnalité −0,15 | 24,2 % | 19,5 % |
| Saisonnalité +0,15 | 17,8 % | 17,1 % |

Lecture : 10 à 24 % des cellules changent de classe ; le poids de la saisonnalité est le plus influent. L'interface permet de régler les poids.

## 4. Sensibilité au recouvrement plateformes / statistiques officielles (ρ)

| ρ (défaut 0,5) | Régions | Pays |
|---|---|---|
| ρ = 0 (aucun recouvrement) | 8,0 % des cellules changent de classe | 6,7 % |
| ρ = 1 (recouvrement total) | 10,8 % | 11,0 % |

Ce choix pèse surtout là où les plateformes sont fortes (au moins un mois > 30 % des nuitées après dédoublonnage : FRY1, FRY2, FRY4 (Outre-mer, toute l'année), FRH0 Bretagne, FRJ1, FRJ2, FRK1, FRC2, FRD1, EL30 Attique, PT1D) : ces cellules sont marquées confiance « moyenne ».

## 5. Validation croisée de la cascade

| Niveau | Méthode de test | Erreur absolue moyenne | Médiane | P90 |
|---|---|---|---|---|
| A | référence | — | — | — |
| B | non disponible en phase 1 (NUTS 3) | — | — | — |
| **C** | total annuel régional × profil mensuel national, comparé au mensuel réel A, 269 régions × 36 mois (9 658 cellules) | **27,5 %** | 13,0 % | 56,4 % |
| D | non disponible (proxys : phase 3) | — | — | — |

Le niveau C se trompe le plus pour les régions dont la saisonnalité diffère de celle de leur pays (Corse FRM0, Baléares ES53, îles Ioniennes EL62, Sardaigne ITG2, Bulgarie du Sud-Est BG34) : le profil national lisse leur pic estival. **Conséquence** : le niveau C reste classé confiance « faible » et l'ajustement par l'indice de calendrier des vacances (§4.3) devra être évalué contre cette base (phase 2).

## 6. Couverture

- 269/269 régions NUTS 2 publiées par Eurostat : 12 mois de données sur 2023-2025 (niveau A).
- Période de référence, régions + pays (3 648 cellules) : confiance élevée 3 411, moyenne 237, faible 0.
- 35 pays européens. Les autres pays sont n.d. (phase 3).
- Absents : Royaume-Uni, Turquie, Bosnie-Herzégovine, Kosovo.

---

# Validation — phase 2 (NUTS 3, zones, vacances scolaires)

## 7. Validation croisée de la cascade sur les NUTS 3 publiés en mensuel (niveau A)

Eurostat publie le mensuel pour 416 NUTS 3 (2024-2025). Pour ces unités, on recalcule les nuitées en niveaux B et C et on compare au niveau A :

| Niveau | Méthode | Cellules | Erreur moyenne | Médiane | P90 |
|---|---|---|---|---|---|
| **B** | NUTS 2 mensuel × part annuelle du NUTS 3 | 9 564 | 27,1 % | **12,2 %** | 57,1 % |
| **C** | Total annuel du NUTS 3 × profil mensuel national | 9 564 | 44,9 % | 18,8 % | 86,8 % |
| D | proxys | — | non disponible (phase 3) | | |

**Sur les 20 NUTS 3 les plus fréquentés** (Rome, Venise, Bolzano, Dodécanèse, Istrie, Algarve, Trente, Milan, Lisbonne, Vérone, Prague, Split, Stockholm, Kvarner, Rimini, Naples, Florence, Héraklion, Cyclades, Brescia) : B = 15,5 % d'erreur moyenne (médiane 5,4 %), C = 43,4 % (médiane 22,7 %). B est exact quand le NUTS 3 est seul dans son NUTS 2 (Bolzano, Trente, Algarve, Lisbonne, Prague, Stockholm). Il se trompe le plus pour Brescia (63 %, lac de Garde vs ville), Rimini (44 %) et Florence (36 %) : la saisonnalité y diffère de celle de la région.

Erreurs élevées en valeur relative surtout sur les mois creux (petits volumes).

## 8. Ajustement du niveau C par l'indice de calendrier

Validation croisée en deux groupes de pays (16 pays avec NUTS 3 mensuels et calendrier couvert), 7 956 cellules : erreur moyenne **47,5 % → 46,7 %**, médiane 19,2 % → 18,9 %. Gain marginal : l'ajustement n'est pas appliqué en production (DECISIONS D-022).

## 9. Somme des NUTS 3 = NUTS 2 parent (annuel, < 5 %)

1 068 paires NUTS 2 × année (2022-2025) ; écart médian 0,0 %. 11 hors tolérance, **toutes en 2022-2023** :
- NL11, NL12, NL32, NL41 (2023), NO07, NO08, NO09 (2023), LV00 (2023) : passage à la nomenclature **NUTS 2024** (réforme des comtés norvégiens, redécoupage néerlandais et letton) ; les NUTS 3 2024 ne sont pas tous publiés pour 2023 ;
- LT01, LT02 (2022-2023, 6 à 9 %) : incohérence de publication Eurostat non expliquée, sans effet sur la période de référence affichée pour les années récentes.

Aucun écart en 2024-2025 (test bloquant `test_nuts3_sum_matches_nuts2_recent_years`).

## 10. Communes norvégiennes (SSB 12894) vs Eurostat NUTS 3

Avant correction, la somme des communes publiées ne représente que **75 %** (médiane ; P10 33 %) des nuitées Eurostat du comté : 79 % des cellules commune × mois ont un type d'hébergement masqué par le secret statistique. Le résidu est réparti à parts égales entre les cellules masquées (D-018) ; après correction, la somme des communes égale le total Eurostat par construction là où ce total existe.

## 11. Tests de vraisemblance sur les zones

| Test | Résultat | Profil (nuitées / mois, réf.) |
|---|---|---|
| Lofoten (6 communes SSB) : pic estival + pic secondaire février-mars | ✅ | jan. 27 k · fév. 51 k · **mars 65 k** · avr. 34 k … **juil. 161 k** · nov. 32 k |
| Dolomites (BZ + TN + BL) bimodales | ✅ | jan.-fév. 5,9-6,0 M · nov. 1,2 M · **août 11,1 M** |
| (constat) Tromsø plus chargée en hiver qu'en été | — | déc. 176 k, fév. 144 k, juil. 140 k (saison des aurores) |
| (constat) Geirangerfjord très estival | — | juil. 106 k, jan. 2 k |

## 12. Sensibilité (couches de phase 2)

Pondérations ±0,15 : 10 à 25 % des cellules changent de classe (NUTS 3 : 10,4-25,2 % ; zones, après phase 2b : 11,9-21,4 %). Recouvrement plateformes ρ = 0 ou 1 : NUTS 3 6,8 % / 8,9 % ; zones 7,5 % / 9,5 %.

## 13. Couverture phase 2

- **NUTS 3** : 1 257/1 257 unités avec 12 mois (niveau B pour la référence 2023-2025 ; A pour 2024-2025 dans 416 unités).
- **Zones** : 240 définies (≥ 150 exigées, toutes celles de la section 2 du cahier des charges présentes) ; **228 avec données**. n.d. : Cinque Terre, Côte amalfitaine, Hallstatt, Mont-Saint-Michel, Cortina, Cercle d'or (communes sans source branchée), Skye, Highlands, Cairngorms, Hébrides, Orcades-Shetland (Royaume-Uni), Féroé.
- **Calendrier** : 1 644 unités sur 1 795 ; non calculé quand les marchés couverts représentent < 30 % des nuitées (surtout Nord de l'Europe).
- Confiance (période de référence) : NUTS 3 100 % moyenne ; zones (après phase 2b) 156 cellules élevées, 3 096 moyennes, 36 faibles, 96 n.d.

---

# Validation — phase 2b (sources communales)

## 14. Cohérence des sources communales avec Eurostat

| Contrôle | Résultat | Lecture |
|---|---|---|
| Italie : somme des communes ISTAT publiées en mensuel / Eurostat NUTS 3 mensuel (2024-2025, 2 520 cellules province × mois) | médiane **0,94** (P10 0,66 ; P90 0,99) | < 1 : communes non diffusées (secret statistique) ; les zones ne prennent que leurs communes. |
| Islande : somme des 62 communes Hagstofa / Eurostat IS00 (36 mois) | médiane **1,00** (min 0,93 ; max 1,09) | Les deux sources concordent. |
| Finlande, Suisse | non comparable | Sources limitées aux hôtels et à une sélection de communes. |

## 15. Vraisemblance des zones communales

| Test | Résultat | Profil (nuitées / mois, réf.) |
|---|---|---|
| Val Gardena et Alta Badia bimodales (hiver et été > 5 × avril-mai) | ✅ | Val Gardena : fév. 425 k · avr. 28 k · août 417 k |
| Levi (Kittilä) : pic hivernal | ✅ | déc. 100 k · mai 7 k · juil. 26 k (hôtels seulement) |
| Cinque Terre : été > 10 × janvier | ✅ | janv. 7 k · août 142 k |
| (constat) Zermatt : profil quasi plat hiver/été | — | fév. 218 k · août 200 k · nov. 55 k |
| (constat) Lac de Braies | — | août 33 k nuitées pour 697 habitants (GISCO 2024) ; excursionnistes non comptés |

## 16. Couverture après phase 2b

- **282 zones** (42 ajoutées) ; **274 avec données**. n.d. : Hallstatt (Autriche, pas d'open data communal), Mont-Saint-Michel (France, idem), Skye, Highlands du Nord, Cairngorms, Hébrides, Orcades-Shetland (Royaume-Uni), Féroé.
- Niveaux (période de référence, zones) : A 742 cellules, B 2 510, C 36, n.d. 96.

**Correctif (phase 2b)** : les zones composées de plusieurs unités NUTS (Dolomites, Picos de Europa, lacs finlandais, Obwald-Nidwald, Riviera du Ponant) n'avaient pas de population agrégée en phase 2, donc pas d'indice (gris sur la carte). Corrigé et couvert par le test `test_zones_with_nights_have_index`. Seul Svalbard reste sans intensité : Eurostat ne publie pas sa population.

---

# Validation — finesse locale (clé de capacité, proxy OSM, panel commun)

## 17. Clé de capacité (méthode utilisée pour les communes françaises), testée sur l'Italie

Estimation = nuitées mensuelles du NUTS 3 × lits de la commune / lits du NUTS 3, comparée aux nuitées communales ISTAT réelles (2024-2025).

| Mesure | Résultat |
|---|---|
| Communes × mois comparés | 58 589 (2 443 communes) |
| Erreur médiane, volume mensuel | 52 % |
| Erreur médiane, volume annuel | 37 % |
| Corrélation médiane du profil saisonnier | 0,89 |
| Zones italiennes (erreur mensuelle médiane) | 15 % (Cortina, lac de Garde est) à 69 % (Venise) ; volume annuel souvent **sous-estimé** (−55 % Côte amalfitaine, −42 % Taormina) |

Lecture : la clé de capacité place bien les saisons mais se trompe sur le volume, surtout là où le taux d'occupation est supérieur à la moyenne du territoire (sites très prisés). Les zones françaises estimées ainsi sont en **confiance faible**. En France, le profil des hôtels est départemental : dans les Pyrénées-Atlantiques, la côte basque domine et **lisse probablement l'hiver des vallées béarnaises** ; les stations où dominent les meublés (Saint-Lary, Gourette) sont sous-estimées en hiver.

## 18. Proxy OpenStreetMap (niveau D), calibré sur la Norvège

| Mesure | Résultat |
|---|---|
| Communes norvégiennes de calibration | 242 |
| Poids retenus | hôtel 8 · chalet/refuge 4 · petit hébergement 1 · camping 1 |
| Corrélation des parts communales | 0,77 |
| Erreur médiane sur le volume annuel | 84 % (toutes communes) · **46 %** (quart supérieur, communes touristiques) |

Calibration sur l'échantillon même (pas de validation croisée) : l'erreur réelle hors Norvège est probablement plus forte.

## 19. Panel commun (régions, NUTS 3, zones)

Tests de vraisemblance inchangés (tous ✅). Sensibilité aux pondérations sur le panel commun : régions 9-26 %, zones 11-31 % de cellules changeant de classe.

## 20. Intensités > 500 touristes / 100 hab.

Une seule, expliquée : Mont-Saint-Michel (23 habitants, hôtels intra-muros), intensité maximale 4 135.

## 21. Couverture après finesse locale

- **307 zones**, **301 avec données** ; n.d. : Skye, Highlands du Nord, Cairngorms, Hébrides, Orcades-Shetland (Royaume-Uni), Féroé.
- Niveaux (période de référence, zones) : A 742 cellules, B 2 798 (dont 23 zones françaises par clé de capacité), C 36, D 36 (Bohuslän, Hallstatt, Salzkammergut-Dachstein), n.d. 72.
- Exemples (juillet, panel commun) : Lofoten 86, Senja 70, Bohuslän 89 (D), Valais 86, Hautes-Pyrénées 88, Pyrénées béarnaises 84, Hallstatt 90 (D).
