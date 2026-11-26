# Rapport de défaut — `POST /api/v1/communes/detect` sur une trace bouclée

**Serveur** : `hermes API 0.1.0` — `http://100.118.62.10:9000/api/v1`
**Dataset** : `EB-Menton` (`/serving` → `active`, zones `["ma-zone-eb-menton"]`)
**Route** : `POST /api/v1/communes/detect`
**Tests effectués** : lecture seule (`GET /ping`, `GET /serving`, `POST /communes/detect`), aucune écriture.

## Résumé

Sur une trace **dont le départ et l'arrivée sont proches** (boucle), la réponse contient parfois un passage de la commune de départ qui s'étend jusqu'à la fin de la ligne. Il englobe alors tous les autres passages, et la règle d'ambiguïté marque **tous** les passages `ambiguous: true`. Sur une autre boucle, la route ne renvoie **aucun** passage. Les tracés ouverts et tous les tronçons testés isolément sont corrects : le défaut vient de l'assemblage des passages sur une ligne multi-segments, pas de la géométrie du dataset.

## 1. Symptôme sur une trace réelle

Trace utilisateur « Stage Émotion Bike. Menton : J5 » : 10 696 points, **62,249 km** (haversine 2D), départ `[7.498104, 43.776354]`, arrivée `[7.498852, 43.775844]` (≈ 50 m — boucle).

Réponse obtenue : **26 passages, 26 `ambiguous`**, dont :

```
0.000   Menton                    60.848   passage 1/1   ambiguous = true
1.902   Roquebrune-Cap-Martin      8.807   passage 1/3   ambiguous = true
8.807   Monaco                     8.846   ...
```

Le premier passage couvre 60,848 km sur 62,249 : il **contient** les 25 autres. La somme des longueurs fait 118,282 km (supérieure au trajet), la réunion réelle 60,848 km. Le résultat attendu (fourni un temps par un autre moteur) comportait deux passages Menton : `0 → 1,870` et `60,091 → 61,913`.

## 2. Repro minimale — 4 points

```bash
curl -s -X POST http://100.118.62.10:9000/api/v1/communes/detect \
  -H 'Content-Type: application/json' -d '{
  "traceId": "loop-4pts",
  "datasetId": "EB-Menton",
  "points": [
    [7.498066, 43.776352],
    [7.432815, 43.746993],
    [7.321165, 43.716576],
    [7.499135, 43.775601]
  ]
}' | jq
```

- **Observé** (2 exécutions identiques) : ligne de 31,492 km → `Menton 0.000 → 31.492` (`passage 1/1`), 12 passages, **12 `ambiguous`**.
- **Attendu** : deux passages Menton (`0 → ~1.7` et `~29.7 → 31.49`), aucun chevauchement, aucun `ambiguous`.

**Les trois mêmes points sans le dernier** (ligne non refermée) :

```bash
  "points": [[7.498066,43.776352],[7.321165,43.716576],[7.499135,43.775601]]
```

- **Observé** : `Menton 0.000 → 1.701` (1/2) et `29.659 → 31.418` (2/2), 13 passages, **0 `ambiguous`**. Correct.

## 3. Repro minimale — boucle sans aucun passage

```bash
curl -s -X POST http://100.118.62.10:9000/api/v1/communes/detect \
  -H 'Content-Type: application/json' -d '{
  "traceId": "nice-loop", "datasetId": "EB-Menton",
  "points": [[7.26,43.70],[7.276,43.705],[7.265,43.714],[7.26,43.70]]
}' | jq
```

- **Observé** : `{"passages": []}` sur une ligne de **4,34 km entièrement dans Nice**.
- **Attendu** : `Nice 0 → ~4.34` (un ou deux passages).

## 4. Ce qui n'est pas en cause

- **Les polygones du dataset sont sains.** Lignes à 2 points, toutes correctes : Nice (2 passages, 0 ambigu), Villefranche, Cap-d'Ail/Èze, Èze Grande Corniche, Monaco, La Turbie, La Trinité, Menton village. En mer (3 sondes) : `passages: []` — normal. Arrière-pays : `Rigaud`/`Lieuche`, `Villars-sur-Var`/`Massoins`/`Tournefort` — corrects. Italie : `Ventimiglia` — correct.
- **Chaque segment de la trace fautive, pris isolément, est correct** (41 segments testés un par un : Menton n'apparaît que là où il doit).
- **Le défaut est intermittent** : une autre trace du client (128,56 km) donne 12 passages, 0 `ambiguous`, union = somme. Tout n'est pas cassé ; ce sont certaines topologies qui déclenchent.
- Les paramètres n'y changent rien : identique sans `params`, avec `{"adminLevel":"8","minSegmentKm":0.015}` (ce que le client envoie) et avec `{"minSegmentKm":0.005,"gapMaxM":50}`.

## 5. Ce qui distingue les cas qui échouent

Tous les cas fautifs ont un **départ et une arrivée dans la même commune**, avec un segment de fermeture. Trois formes observées :

| Cas | Résultat |
|---|---|
| 4 points réels (ci-dessus) | 1er passage = `0 → longueur totale`, tout `ambiguous` |
| Boucle Monaco `[7.4160,43.7300] [7.4270,43.7360] [7.4210,43.7450] [7.4160,43.7300]` (3,93 km) | `Monaco 0 → 3.924` + `Beausoleil 1.923 → 3.005` + `Monaco 3.005 → 3.924` ; 2 `ambiguous` |
| Boucle Monaco à 3 points (2,21 km) | un seul `Monaco 0 → 1.107` : **le segment de retour est perdu** |
| Même ligne ouverte (dernier point `[7.4350,43.7350]`) | correct : `Monaco 0→1.793`, `Beausoleil →2.718`, `Monaco →3.213` ; 0 `ambiguous` |

Le segment de fermeture semble traité à part : parfois il est absorbé dans le premier passage (borne de fin recopiée depuis la fin de la ligne), parfois il disparaît, parfois tout disparaît. La tolérance de fermeture n'est pas une simple distance (testé de 12 m à 1,5 km : le déclenchement dépend de la géométrie rencontrée, pas de l'écart).

## 6. Pistes de lecture côté code

Sans présumer de l'implémentation, les points qui expliquent le plus probablement ces trois formes :

1. **Intersections en plusieurs morceaux** : quand une commune est rencontrée en plusieurs parties disjointes, `LineString.intersection(polygon)` renvoie un `MultiLineString`. Comment les parties sont-elles converties en passages ? Une borne calculée sur l'ensemble (`min(entrées)` / `max(sorties)`) au lieu de chaque partie donnerait exactement un passage `0 → fin de ligne`.
2. **Fermeture de boucle** : y a-t-il un traitement particulier du raccord entre le dernier et le premier point (trace « fermée ») ? Les symptômes — segment de fermeture perdu, ou première sortie recopiée depuis la fin — évoquent une fusion du passage de tête et du passage de queue.
3. **Conversion en abscisses curvilignes** : si les points d'intersection sont projetés avec `line.project()`, sur un tracé quasi fermé un même lieu a **deux** abscisses très voisines ; une projection sur la première occurrence expliquerait une borne de fin décalée vers le début de la ligne.
4. **Ordre des étapes** : filtre `minSegmentKm` → tri → fusion `gapMaxM` → `ambiguous` → renumérotation. Un passage devenu `[0, total]` à l'étape 1 ou 2 est ensuite marqué `ambiguous` avec **tous** les autres (règle « chevauchement > 1 m ») : le champ est alors un symptôme, pas une seconde anomalie.

## 7. Contournement observé (preuve supplémentaire)

Couper la trace **au point le plus éloigné du départ** (km 30,97), deux appels, puis recoller :

| | passages | `ambiguous` | Menton |
|---|---|---|---|
| réponse actuelle | 26 | **26** | 0 → 60,848 |
| moitié 1 (0–30,97 km) | 15 | **0** | 0 → 1,893 |
| moitié 2 (30,97–62,25 km) | 11 | **0** | 60,350 → 62,249 |

Idem sur la boucle de Nice vide : deux moitiés → `Nice 0→2,737` + `Nice 0→1,608` = 4,345 km, la longueur exacte. Les polygones sont donc bien bons ; c'est le traitement de la ligne complète qui décroche.

## 8. Ce qui serait utile de votre côté

1. **Confirmer le comportement attendu pour une trace fermée** : la réponse doit rester une liste d'intervalles **linéaires** `[kmEntree, kmSortie]` mesurés depuis le premier point, sans fusion « circulaire » du début et de la fin. C'est ce que le client stocke et affiche.
2. **Corriger l'extraction** : un passage ne doit jamais contenir l'intervalle d'un autre passage, et aucun passage ne doit être perdu sur une ligne refermée.
3. **Garde-fou serveur** (défensif, même après correction) : si un passage contient l'intervalle d'un autre, ou dépasse une forte proportion de la ligne alors que d'autres passages existent, le signaler dans les logs ou l'écarter — cela aurait évité la donnée corrompue en production.
4. Confirmer que `ambiguous` reste réservé au chevauchement réel (> 1 m) et n'est pas un marqueur « à vérifier ».

**Impact** : toute trace en boucle — cas très courant en vélo — peut produire un résultat silencieusement faux (totaux doublés, communes fausses, `ambiguous` généralisé), et une boucle peut ne rien renvoyer du tout. Le client n'a aucun moyen de distinguer ces réponses d'un résultat correct si ce n'est l'incohérence des intervalles.
