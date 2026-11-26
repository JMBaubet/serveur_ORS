# Correctif serveur hermes — index des tunnels

**Date** : 2026-11-25
**Dataset concerné** : `EB-Pyrenees`
**Trace de référence** : `2022 LUZ 130` (`85736c82-cba4-40aa-8cf7-68c20b91aa70`)
**Symptôme** : le client reçoit `tunnels: []` alors que la trace traverse des galeries
paravalanche OSM. Le moteur local historique en détectait 6 (4 ways traversées deux fois).

---

## 1. Cause racine

Le script de préparation des artefacts auxiliaires construit
`tunnels-logiques.json` avec le filtre suivant :

```bash
osmium tags-filter "$PBF" w/tunnel=yes,highway -f opl ...
```

Or `w/tunnel=yes,highway` est interprété par osmium comme « la clé `tunnel` vaut
`yes` ou `highway` ». Il ne sélectionne donc **que** les ways `tunnel=yes` et
exclut toutes les autres valeurs, notamment :

- `tunnel=avalanche_protector` (cas de la trace LUZ) ;
- `tunnel=building_passage` ;
- `tunnel=culvert` ;
- `tunnel=goods`, `tunnel=refuge`, etc.

Preuve sur un fichier OSM minimal contenant une way
`tunnel=avalanche_protector` + `highway=secondary` :

```text
$ osmium tags-filter test.osm w/tunnel=yes,highway -f opl
(aucune sortie)

$ osmium tags-filter test.osm w/tunnel=yes -f opl
(aucune sortie)

$ osmium tags-filter test.osm w/tunnel -f opl
w100 ... Ttunnel=avalanche_protector,highway=secondary ...
```

Les 4 ways de la trace LUZ sont :

```text
153784143  51 m   tunnel=avalanche_protector  highway=secondary
153784144 115 m   tunnel=avalanche_protector  highway=secondary
153784146 107 m   tunnel=avalanche_protector  highway=secondary
153833872 256 m   tunnel=avalanche_protector  highway=secondary
```

La trace passe deux fois au même endroit : cela explique les 6 cartes observées
(49 m ≈ 51 m, 222 m ≈ 115+107 m, 258 m ≈ 256 m, deux fois).

L'index `EB-Pyrenees` contient 161 tunnels logiques, mais aucun de ces 4 ways.
Le map matching les connaît (ce sont des routes `highway=secondary`), c'est le
lookup `wayId → tunnel` qui échoue dans l'état initial.

### 1.1 Cause secondaire confirmée après régénération

Après correction du filtre, l'index contient bien les quatre ways, mais la
détection renvoie encore `tunnels: []`. `map_matching_2` écrit dans
`candidates.csv` :

```text
id,edge_id,projection,is_result
...,153784143,"POINT (...)",1
```

Le code ne comparait `is_result` qu'à la chaîne `"true"` et éliminait donc les
13 candidats, tous marqués `1`. `app/tunnels.py` accepte désormais `true` et
`1`, sans tenir compte de la casse ni des espaces.

### 1.2 Cause tertiaire confirmée : projection WKT

Après correction de `is_result`, tous les candidats étaient encore éliminés.
`map_matching_2` fournit en réalité :

```text
projection = LINESTRING(0.188112 42.9163754,0.188112 42.9163754)
```

Le parseur ne reconnaissait que la forme `POINT(...)`. Il décode maintenant le
WKT avec Shapely et accepte `POINT` comme `LINESTRING`. Pour une ligne, un point
représentatif de la géométrie est utilisé, ce qui convient aux projections
dégénérées observées.

### 1.3 Positions faussées sur une trace qui se recoupe

La projection de chaque candidat sur la `LineString` complète est ambiguë au
retour : Shapely peut renvoyer la distance du passage aller pour un point
géométriquement identique. C'est pourquoi les kilomètres affichés étaient
incohérents et que le retour pouvait être confondu avec l'aller.

`map_matching_2` expose `set_index`, qui identifie le point de trace utilisé pour
chaque candidat. `app/tunnels.py` demande maintenant cette colonne, désactive la
simplification de trajectoire pour conserver l'alignement avec les points
d'origine, puis calcule les kilomètres avec les offsets cumulés de la trace.
Chaque passage successif conserve ainsi son propre intervalle.

---

## 2. Fichiers à modifier

Sur la machine hermes :

```text
/opt/hermes-api/scripts/hermes-prepare-aux.sh
/opt/hermes-api/scripts/group_tunnels.py
/opt/hermes-api/app/tunnels.py
```

Les deux scripts corrigent la cause racine de l'index vide. `app/tunnels.py`
est également modifié pour distinguer plusieurs passages d'un même tunnel
logique : le calcul global `min(km)/max(km)` produisait une longueur couvrant
l'aller-retour entre deux traversées.

Aucun changement n'est nécessaire dans `app/aux.py` ni `app/main.py`.

Les modifications sont d'abord appliquées dans les sources de travail :

```text
hermes-api-work/scripts/hermes-prepare-aux.sh
hermes-api-work/scripts/group_tunnels.py
hermes-api-work/app/tunnels.py
hermes-api-work/tests/test_group_tunnels.py
hermes-api-work/tests/test_tunnels.py
```

Le format `tunnels-logiques.json` reste inchangé : liste de groupes
`{groupId, name, wayIds}`, avec des `wayIds` **sans préfixe `w`**.

---

## 3. Modification 1 — filtre osmium

### Fichier

`/opt/hermes-api/scripts/hermes-prepare-aux.sh`, étape « Tunnels » (environ
ligne 200).

### Avant

```bash
osmium tags-filter "$PBF" w/tunnel=yes,highway -f opl \
    -o "$DATASET/_tunnels.opl" --overwrite
```

### Après

```bash
osmium tags-filter "$PBF" w/tunnel -f opl \
    -o "$DATASET/_tunnels.opl" --overwrite
```

`w/tunnel` sélectionne **toutes** les valeurs du tag `tunnel`. Le filtrage des
tunnels non routiers et des `tunnel=no` est fait à l'étape suivante, dans
`group_tunnels.py`.

### Commande de patch

```bash
sudo sed -i 's|w/tunnel=yes,highway|w/tunnel|' \
    /opt/hermes-api/scripts/hermes-prepare-aux.sh
```

Vérifier ensuite :

```bash
grep -n 'osmium tags-filter.*tunnel' \
    /opt/hermes-api/scripts/hermes-prepare-aux.sh
```

Attendu :

```text
osmium tags-filter "$PBF" w/tunnel -f opl \
```

---

## 4. Modification 2 — group_tunnels.py

### Fichier

`/opt/hermes-api/scripts/group_tunnels.py`

### Objectif

Ne conserver que les **tunnels routiers** :

- une way doit avoir `highway` ;
- une way doit avoir un tag `tunnel` autre que `no`.

Cela évite d'ajouter au JSON :

- les tunnels ferroviaires ou fluviaux sans `highway` ;
- les ways marquées explicitement `tunnel=no`.

### Modification

Dans `group_tunnels()`, boucle de lecture du fichier OPL :

```python
    with opl_in.open() as f:
        for line in f:
            parsed = parse_opl(line)
            if not parsed:
                continue
            way_id, nodes, tags = parsed
            # Ne garder que les tunnels routiers : le filtre osmium `w/tunnel`
            # sélectionne toutes les valeurs (avalanche_protector, culvert…),
            # et l'on écarte ici les tunnels ferroviaires/fluviaux et
            # `tunnel=no`.
            if "highway" not in tags or tags.get("tunnel") in (None, "no"):
                continue
            ways[way_id] = {"nodes": nodes, "tags": tags}
            for n in nodes:
                node_to_ways.setdefault(n, []).append(way_id)
```

### Mise à jour de la docstring / usage

Remplacer dans le haut du fichier :

```text
osmium tags-filter <pbf> w/tunnel=yes,highway -f opl -o /tmp/tunnels.opl
```

par :

```text
osmium tags-filter <pbf> w/tunnel -f opl -o /tmp/tunnels.opl
```

---

## 5. Régénération des artefacts

Le patch du script ne suffit pas : `tunnels-logiques.json` doit être régénéré
pour `EB-Pyrenees`.

### Méthode recommandée : via l'API hermes

L'API exécute le script en tâche de fond **et** invalide l'index en mémoire à la
fin. C'est la méthode à privilégier.

```bash
curl -sS -X POST \
  http://100.118.62.10:9000/api/v1/datasets/EB-Pyrenees/aux/prepare \
  -H 'Content-Type: application/json' \
  -d '{"force": true}'
```

Suivre ensuite :

```bash
curl -sS \
  http://100.118.62.10:9000/api/v1/datasets/EB-Pyrenees/aux | python3 -m json.tool
```

Critères de fin :

```text
preparing == false
lastError == null
communes.state == "ready"
tunnels.state == "ready"
mm.state == "ready"
```

Le script reconstruit `communes.geojson`, `tunnels-logiques.json` et `mm/`.
La reconstruction de `mm/` est rapide sur ce dataset (quelques secondes).

### Méthode manuelle (si l'API n'est pas utilisable)

```bash
sudo -u hermes-api bash -c '
  DATASET=/srv/hermes/datasets/EB-Pyrenees
  PBF="$DATASET/merged.osm.pbf"
  osmium tags-filter "$PBF" w/tunnel -f opl \
      -o "$DATASET/_tunnels.opl" --overwrite
  python3 /opt/hermes-api/scripts/group_tunnels.py \
      "$DATASET/_tunnels.opl" "$DATASET/tunnels-logiques.json.tmp"
  mv "$DATASET/tunnels-logiques.json.tmp" \
     "$DATASET/tunnels-logiques.json"
  chmod 640 "$DATASET/tunnels-logiques.json"
  rm -f "$DATASET/_tunnels.opl"
'
```

Attention : un remplacement manuel du fichier ne vide **pas** l'index en mémoire
de `hermes-api`. Il faut ensuite :

- soit redémarrer `hermes-api` ;
- soit passer par `POST /datasets/EB-Pyrenees/aux/prepare` pour déclencher
  l'invalidation.

---

## 6. Vérifications

### 6.1 Test unitaire de `group_tunnels.py`

Créer un OPL de test :

```text
w1 v1 dV c0 t i0 Ttunnel=avalanche_protector,highway=secondary Nn1,n2
w2 v1 dV c0 t i0 Ttunnel=yes,highway=primary Nn3,n4
w3 v1 dV c0 t i0 Ttunnel=yes,railway=rail Nn5,n6
w4 v1 dV c0 t i0 Ttunnel=no,highway=secondary Nn7,n8
w5 v1 dV c0 t i0 Thighway=secondary Nn9,n10
```

Exécuter :

```bash
python3 /opt/hermes-api/scripts/group_tunnels.py \
    /tmp/test-tunnels.opl /tmp/test-tunnels.json
cat /tmp/test-tunnels.json
```

Attendu :

- `w1` et `w2` présents ;
- `w3` absent (pas de `highway`) ;
- `w4` absent (`tunnel=no`) ;
- `w5` absent (pas de `tunnel`) ;
- `wayIds` sans préfixe `w`.

### 6.2 Vérification de l'index `EB-Pyrenees`

Après régénération, vérifier la présence des 4 ways :

```bash
sudo -u hermes-api python3 - <<'PY'
import json

path = "/srv/hermes/datasets/EB-Pyrenees/tunnels-logiques.json"
data = json.load(open(path))
wanted = {"153784143", "153784144", "153784146", "153833872"}

for group in data:
    if wanted & set(group.get("wayIds", [])):
        print(json.dumps(group, ensure_ascii=False, indent=2))
PY
```

Attendu : au moins un groupe contenant les 4 `wayIds` (ou plusieurs groupes s'ils
ne partagent pas de nœuds).

Vérifier aussi la croissance de l'index dans les logs :

```bash
journalctl -u hermes-api --no-pager | grep group_tunnels | tail -5
```

Avant correction, `EB-Pyrenees` avait 161 tunnels logiques. Après correction, le
nombre doit augmenter.

### 6.3 Test de bout en bout sur la trace LUZ

Depuis l'application :

1. Régler `Tunnels.Detection.minLength` à **25 m** (la galerie de 49 m serait
   filtrée avec la valeur actuelle de 50).
2. Ouvrir `2022 LUZ 130` → onglet Tunnels → « Relancer la détection ».
3. Vérifier que `tunnels.json` est recréé et que les galeries apparaissent.

Attendu :

- avec `minLengthM = 25`, les passages de 49 m / 222 m / 258 m sont détectés ;
- avec `minLengthM = 50`, la galerie de 49 m peut être absente, mais les 222 m
  et 258 m restent ;
- les ways adjacentes restent fusionnées par union-find, mais deux traversées
  séparées du même groupe produisent maintenant deux résultats distincts ;
- chaque résultat doit avoir un `startKm/endKm` limité au passage concerné, et
  non une plage couvrant tout le trajet entre deux traversées.

Résultat mesuré le 2026-11-25 avec le GPX complet (3 390 points,
`minLengthM=25`) : **8 détections**, soit les quatre groupes présents à l'aller
(24,947 à 26,197 km) et les quatre mêmes groupes au retour (104,472 à
105,751 km). Les groupes `153784144` et `153784146` restent distincts ; c'est
pourquoi le total est 8 et non 6.

### 6.4 Non-régression

Tester un dataset déjà connu, par exemple `EB-Menton` :

- `GET /datasets/EB-Menton/aux` reste `ready` ;
- une détection tunnels connue ne renvoie pas d'erreur 500 ;
- l'index contient toujours ses tunnels `tunnel=yes`.

---

## 7. Rollback

Avant régénération, sauvegarder l'index actuel :

```bash
sudo -u hermes-api cp -a \
  /srv/hermes/datasets/EB-Pyrenees/tunnels-logiques.json \
  /srv/hermes/datasets/EB-Pyrenees/tunnels-logiques.json.bak
```

En cas de problème :

1. restaurer le `.bak` ;
2. redémarrer `hermes-api` ou appeler `POST /aux/prepare` pour vider le cache ;
3. revenir aux deux scripts précédents si nécessaire.

Le dossier `mm/` n'est pas modifié par le filtre osmium. Un `--force` complet le
reconstruit, sans risque particulier sur ce dataset.

---

## 8. Hors périmètre serveur

Ces points sont côté client VisuGPS2 et ne font pas partie de ce correctif :

- relancer le rattrapage quand le dataset servi change ;
- afficher l'état `not_configured` / `missing_pbf` dans l'onglet Tunnels ;
- protéger un `tunnels.json` non vide d'un résultat hermes vide ;
- mettre à jour les libellés « support OSM » devenus obsolètes.

Le client transmet déjà correctement :

```text
traceId, datasetId, points [lon, lat], minLengthM
```

et le contrôle de couverture n'est pas en cause : la trace est entièrement dans
la zone `ma-zone-eb-pyrennees`.

---

## 9. Documentation à aligner

Les copies locales de la spécification dans le dépôt VisuGPS2 citent le même
filtre erroné :

```text
features/Serveur OSM/hermes.md:450
features/Serveur OSM/Spec communes et tunels.md:242
features/Serveur OSM/Spec communes et tunels.md:445
```

Les spécifications locales sont alignées sur `w/tunnel`, les `wayIds` sans
préfixe `w` et le découpage des passages répétés.
