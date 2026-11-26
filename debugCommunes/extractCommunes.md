# Spécification — Génération de `communes.geojson` : découper les polygones, pas les relations

**Destinataire** : agent de développement du serveur `hermes-api`
**Périmètre** : script de préparation des artefacts aux (`scripts/hermes-prepare-aux.sh` et le module `app/aux.py` / `app/communes.py`)
**Contrat public** : inchangé (même fichier, même format, même endpoint)

---

## 1. Résumé

L'artefact `communes.geojson` d'un dataset est aujourd'hui généré **à partir du PBF déjà découpé à la zone**. Cette découpe sélectionne des objets OSM (nœuds, ways, relations) et **tronque les ways qui franchissent la frontière de zone** ; les relations de limite communale qui les utilisent ne sont plus assemblables, et **la commune est perdue en entier** — y compris sa partie située dans la zone.

Correction demandée : générer `communes.geojson` **depuis le PBF de région complet (non découpé)**, construire les polygones complets des limites administratives, **puis** découper ces polygones par intersection géométrique (shapely) avec la zone du dataset. Le PBF servi à ORS reste découpé : il n'est pas concerné.

---

## 2. Problème constaté (preuves)

Dataset `EB-Pyrenees` (zone `ma-zone-eb-pyrennees`), trace « 2022 LUZ 130 » (131,55 km) :

- 28 passages détectés, 11 communes, **112,66 km couverts sur 131,55** ;
- deux trous de 9,06 km aux mêmes coordonnées `[0.18301, 42.9111]` (La Mongie / col du Tourmalet) ;
- `POST /communes/detect` renvoie `passages: []` sur La Mongie **et** sur le centre de Bagnères-de-Bigorre `[0.150, 43.060]` ;
- ces points sont **dans la zone** ; les autres points de la trace (Luz-Saint-Sauveur, Sers, Campan, Ancizan, Barèges) répondent correctement ;
- le centre de Bagnères est à ~400 m du bord nord de la zone, et la commune s'étend au-delà : **la commune franchit la frontière de zone**.

Même cas déjà corrigé sur `EB-Menton` en **étendant la zone** (révision 6, bbox nord passée de 44,129 à 44,228) : Saint-Martin-Vésubie, Valdeblore, Saint-Sauveur-sur-Tinée, Roure et Roubion étaient absentes pour la même raison (trace « Etape TdF 2024 » : 92,55 km couverts sur 138,70 avant correction). L'extension de zone fonctionne, mais **le défaut reviendra** dès qu'une trace longera un nouveau bord.

---

## 3. Cause racine

Une commune OSM est une **relation** (`type=boundary`, `boundary=administrative`) dont les membres sont des **ways** (`outer`/`inner`). L'anneau extérieur n'est dessinable que si **tous** les ways sont présents.

`osmium extract` découpe en **filtrant des objets** :

- `complete_ways` (défaut) : les ways sont complets, **les relations ne le sont pas** ;
- `smart` : complète les relations `type=multipolygon` uniquement — les limites françaises sont surtout `type=boundary`, donc non complétées sauf option explicite ;
- dans tous les cas, un way coupé à la frontière de zone produit une relation incomplète, et l'export ignore la commune entière.

**Conséquence** : ce n'est pas un clip « trop agressif » ; c'est un objet devenu indessinable. La partie de la commune située dans la zone est perdue avec le reste.

---

## 4. Objectif / non-objectifs

**Objectif**

1. Aucune commune dont le polygone intersecte la zone ne doit être absente de `communes.geojson`.
2. Chaque polygone écrit doit être **rogné à la zone** (rien hors zone).
3. Format et contrat inchangés : même chemin, même `FeatureCollection`, mêmes propriétés, même filtre de niveau au chargement.

**Non-objectifs**

- Ne pas modifier le PBF servi à ORS ni le graphe de routage.
- Ne pas changer l'API ni les endpoints.
- Ne pas changer la sémantique de sélection du niveau administratif (`_accept`, mapping par pays, repli `"8"`).

---

## 5. Solution retenue : découper les polygones

```
PBF région (non découpé)
   └─ filtrer les relations de limite administrative (objets complets)
        └─ exporter les polygones complets (GeoJSON)
             └─ intersection shapely avec le polygone de la zone du dataset
                  └─ communes.geojson (polygones rognés, tous présents)
```

La commune de bord n'est plus cassée : elle est **rognée**. C'est la différence entre couper les pièces du plan (les ways : le plan ne se referme plus) et dessiner l'objet puis découper la feuille au gabarit (le polygone reste valide).

---

## 6. Détails d'implémentation

### 6.1 Fichier source

Utiliser le **PBF de région Geofabrik non découpé** que le build télécharge déjà pour ce dataset (avant clippage). S'il est supprimé après le build, le conserver en cache ou le re-télécharger le temps de générer `communes.geojson`.

- Un dataset en zones peut recouvrir **plusieurs** régions Geofabrik : utiliser toutes les régions nécessaires, fusionner les `FeatureCollection` et dédoublonner les communes (clé : `ref:INSEE` si présent, sinon `(name, admin_level)`).
- Ne **pas** utiliser `datasets/<id>/*.osm.pbf` : c'est le PBF découpé, c'est précisément ce qui casse les relations.

### 6.2 Étape A — filtrer les relations de limite administrative

Reprendre **exactement le filtre de niveaux de l'extraction actuelle** (aujourd'hui : `admin_level` 4, 6 et 8 — vérifier dans le script). `osmium tags-filter` conserve par défaut les objets référencés, donc les ways et nœuds membres.

```bash
osmium tags-filter region.pbf \
  r/boundary=administrative \
  r/admin_level=4,6,8 \
  -o /tmp/admin.osm.pbf --overwrite
```

Si le filtre actuel retient aussi d'autres niveaux, les ajouter ici. Ne pas élargir aux niveaux 2/3 (limites nationales) : ces relations sont souvent incomplètes dans un PBF de région et inutiles au chargement.

### 6.3 Étape B — exporter des polygones complets

```bash
osmium export /tmp/admin.osm.pbf \
  -f geojson \
  --geometry-types=polygon,multipolygon \
  -o /tmp/communes_full.geojson --overwrite
```

Conserver les propriétés OSM telles quelles (`name`, `admin_level`, `ISO3166-1:alpha2`, `ref:INSEE`, `boundary`, …) : le serveur les utilise au chargement et pour le mapping par pays.

### 6.4 Étape C — découper par intersection

Géométrie de découpe = **la même que celle utilisée pour découper le PBF du dataset** : union des polygones de la zone (`unary_union` si plusieurs secteurs), ou contour(s) de région si le dataset est en mode `regions`. Ne pas inventer un buffer différent de celui de l'extraction ; si l'extraction applique un buffer, appliquer le même.

```python
import json
from shapely.geometry import shape, mapping
from shapely.ops import unary_union
from shapely.validation import make_valid

zone = unary_union([shape(g) for g in zone_geometries])  # Polygon ou MultiPolygon
zone = make_valid(zone) if not zone.is_valid else zone

source = json.load(open('/tmp/communes_full.geojson'))
features = []
for feature in source['features']:
    geometry = shape(feature['geometry'])
    if not geometry.is_valid:
        geometry = make_valid(geometry)
    if geometry.is_empty or not geometry.intersects(zone):
        continue

    clipped = geometry.intersection(zone)
    if clipped.is_empty:
        continue

    # L'intersection peut produire une GeometryCollection : ne garder que le polygonal.
    parts = list(getattr(clipped, 'geoms', [clipped]))
    parts = [g for g in parts
             if g.geom_type in ('Polygon', 'MultiPolygon') and not g.is_empty]
    if not parts:
        continue
    clipped = unary_union(parts)
    if clipped.is_empty or clipped.area <= 0:
        continue  # contact ponctuel ou linéaire : pas une surface

    features.append({
        'type': 'Feature',
        'properties': feature.get('properties', {}),
        'geometry': mapping(clipped),
    })

output = {'type': 'FeatureCollection', 'features': features}
```

Écriture : **atomique** (fichier temporaire puis `rename`), permissions **640**, même chemin que l'artefact actuel. Le pipeline aux existant gère les marqueurs d'état (`pending` → `ready`) : ne remplacer que la production du fichier.

### 6.5 Cas limites à traiter

- géométrie invalide (auto-intersection) → `make_valid` ;
- `GeometryCollection` → ne garder que `Polygon`/`MultiPolygon` ;
- intersection de surface nulle (la commune touche la zone en un point ou une ligne) → écarter ;
- commune entièrement hors zone → écarter ;
- doublons entre régions → dédoublonner avant découpe ;
- MultiPolygon (communes à enclaves) → conserver tel quel, les trous aussi.

---

## 7. Ce qui ne change pas

- Chemin et nom : `datasets/<id>/communes.geojson` ;
- structure : `FeatureCollection` de `Feature` avec `properties` ;
- filtre de niveau au chargement (`_accept`, mapping par pays, repli `"8"`) ;
- endpoint `POST /api/v1/communes/detect` et ses réponses ;
- PBF servi à ORS et graphe de routage.

Le client VisuGPS2 n'a **rien** à modifier : après régénération, un simple « Recalculer » suffit.

---

## 8. Validation (à intégrer au script de build)

### 8.1 Invariant principal — aucune commune perdue

Avant d'écrire le fichier :

```python
expected = {f['properties'].get('name')
            for f in source['features']
            if shape(f['geometry']).intersects(zone) and shape(f['geometry']).area > 0}
actual = {f['properties'].get('name') for f in features}
missing = expected - actual
if missing:
    raise RuntimeError(f"communes perdues à la découpe : {sorted(missing)}")
```

Journaliser `len(full) → len(clipped)` et les noms perdus. Un écart inattendu doit faire **échouer** la génération (l'artefact précédent reste en place), pas publier un fichier incomplet.

### 8.2 Tests unitaires

Avec une zone synthétique qui traverse volontairement un polygone factice (carré dont un côté sort de la zone) :

- la commune doit être **présente** et rognée ;
- aucune géométrie vide ;
- les propriétés sont conservées ;
- une commune entièrement hors zone est absente ;
- une commune touchant la zone en un point est absente.

### 8.3 Test fumée après build (par dataset)

```bash
# Centre de Bagnères-de-Bigorre — doit renvoyer Bagnères-de-Bigorre
curl -s -X POST http://127.0.0.1:9000/api/v1/communes/detect \
  -H 'Content-Type: application/json' -d '{
  "traceId":"smoke-bagneres","datasetId":"EB-Pyrenees",
  "points":[[0.1500,43.0600],[0.1510,43.0608]]
}' | jq

# La Mongie / Tourmalet — doit renvoyer Bagnères-de-Bigorre
curl -s -X POST http://127.0.0.1:9000/api/v1/communes/detect \
  -H 'Content-Type: application/json' -d '{
  "traceId":"smoke-mongie","datasetId":"EB-Pyrenees",
  "points":[[0.18301,42.9111],[0.18350,42.9116]]
}' | jq
```

Pour `EB-Menton`, sondes équivalentes sur Saint-Martin-Vésubie, Valdeblore, Saint-Sauveur-sur-Tinée, Roure, Roubion.

### 8.4 Régressions de référence

- « Etape TdF 2024 » (dataset `EB-Menton`) : couverture attendue **138,70 km** ;
- « 2022 LUZ 130 » (dataset `EB-Pyrenees`) : couverture attendue **≈ 131,5 km**, plus aucun trou ;
- les traces ne doivent plus produire de passages `ambiguous` anormaux.

---

## 9. Régénération des datasets existants

Le format ne change pas, mais l'artefact doit être **régénéré** pour chaque dataset existant :

```bash
POST /api/v1/datasets/<id>/aux/prepare   {"force": true}
```

Puis vérifier `GET /api/v1/datasets/<id>/aux` (`communes.state == "ready"`) et rejouer les sondes du §8.3. Datasets à reprendre a minima : `EB-Pyrenees`, `EB-Menton`, `EB-Calp-Altea`, `Test`.

---

## 10. Alternatives écartées

- **Étendre la zone à chaque cas** : fonctionne (fait pour `EB-Menton`, révision 6) mais ne corrige pas la cause ; tout nouveau bord reproduit le défaut, et il faut re-découper le PBF à chaque fois.
- **`osmium extract --strategy=smart` seul** : ne complète que `type=multipolygon`, or les limites françaises sont surtout `type=boundary`.
- **`--strategy=smart -S types=multipolygon,boundary`** : complète les relations mais peut tirer des relations très lourdes (« boundary relations can be huge »), et une commune qui dépasse le buffer reste incomplète. Utilisable en repli si le PBF de région complet est indisponible, **avec** un buffer de 5–10 km et `-S complete-partial-relations=95`, puis **la même découpe shapely** pour rester exact.

---

## 11. Critères d'acceptation

- [ ] La génération lit le **PBF de région non découpé**, jamais le PBF du dataset.
- [ ] L'invariant « aucune commune intersectant la zone n'est perdue » est vérifié au build et fait échouer la génération sinon.
- [ ] `communes.geojson` ne contient aucune géométrie vide ni aucun polygone hors zone.
- [ ] Propriétés OSM conservées (`name`, `admin_level`, `ISO3166-1:alpha2`, `ref:INSEE`) et format `FeatureCollection` inchangé.
- [ ] Écriture atomique et permissions 640 conservées ; marqueurs d'état aux inchangés.
- [ ] `EB-Pyrenees` : Bagnères-de-Bigorre présente ; sondes centre et La Mongie non vides ; trace « 2022 LUZ 130 » ≈ 131,5 km couverts.
- [ ] `EB-Menton` : les cinq communes de la vallée présentes ; trace « Etape TdF 2024 » 138,70 km couverts.
- [ ] Tests unitaires et test fumée ajoutés au pipeline ; documentation du script mise à jour (procédure, cache du PBF région, régénération `force`).
- [ ] Durée de génération et mémoire bornées (export des seules limites administratives ; intersection shapely sur quelques centaines de polygones).

