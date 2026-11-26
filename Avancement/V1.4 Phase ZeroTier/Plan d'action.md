# Plan d'installation, de configuration et de développement — Serveur `hermes`

> **Version** 1.4 — 5 novembre 2026
> **Objet** : plan d'action pour finaliser `hermes`. Phases 0, 1, 2 et 3
> réalisées ; phase 4 cadrée.
> **Référence** : `ref_tech.md` v1.3 (à mettre à jour en v1.4 — voir note
> en fin de document).
> **Périmètre** : installation d'ORS (fait), contrôleur API (fait),
> accès distant (fait), veille, tests.
> **Changements v1.4** : phase 3 intégralement réalisée et validée
> (ZeroTier 1.16.2, réseau `08752e18b13fb847`, 3 nœuds autorisés,
> accès distant validé en fallback IP, test 4G hotspot iPhone avec
> « Maximize Compatibility »). Bascule du bind `hermes-api` sur
> `10.15.58.131:9000` via override systemd (étape 2.14 réalisée).
> D6 différée (fallback IP retenu, pas de brique DNS). Décisions
> T21–T22. `~/notes/hermes.md` v1.3.
> **Changements v1.3** : phase 2 intégralement réalisée et validée
> (build test-paca en 707 s, routage identique phase 1, durcissement
> systemd actif). Rename `paca` → `provence-alpes-cote-dazur` et
> bascule sur template durci. Sous-étapes ajoutées pendant
> l'implémentation : ACL `x` sur `/srv/hermes`, permissions `pbf/`,
> patch défensif contrôleur, `su` logrotate. Décisions T14–T20.
> **Changements v1.2** : D5 tranchée (FastAPI), phase 2 éclatée en
> sous-étapes, sudoers corrigé sur `/usr/bin/systemctl`.
> **Changements v1.1** : mesures réelles phase 1, ajout `server.port: 8002`,
> reformulation de l'étape 1.7 (sans objet en mode `ors.jar`), section contrat
> M1 ↔ ORS, statuts mis à jour.

---

## Table des matières

1. [Phase 0 — Finalisation du socle système](#phase-0--finalisation-du-socle-système)
2. [Phase 1 — Installation d'ORS sous le compte de service](#phase-1--installation-dors-sous-le-compte-de-service)
3. [Phase 2 — Développement du contrôleur API](#phase-2--développement-du-contrôleur-api)
4. [Phase 3 — ZeroTier et accès distant](#phase-3--zerotier-et-accès-distant)
5. [Phase 4 — Veille et réveil](#phase-4--veille-et-réveil)
6. [Phase 5 — Tests de charge et validation](#phase-5--tests-de-charge-et-validation)
7. [Phase 6 — Post-traitement (si décidé)](#phase-6--post-traitement-si-décidé)
8. [Récapitulatif des éléments sensibles](#récapitulatif-des-éléments-sensibles)

---

## Phase 0 — Finalisation du socle système

**Statut global** : ✅ Réalisé le 4 novembre 2026 (étapes 0.1 à 0.7).

### 0.1 Créer le compte de service dédié à ORS

✅ **Réalisé.** Compte `ors` créé (`--system --no-create-home --shell /usr/sbin/nologin`).

### 0.2 Attribuer la propriété des fichiers à `ors`

✅ **Réalisé.** `/srv/hermes`, `pbf/`, `datasets/`, `logs/` en `750 ors:ors`.
*(Permissions affinées en phase 2 : voir 2.6 et 2.15.)*

### 0.3 Installer `mbpfan`

✅ **Réalisé** (déclaré).

### 0.4 Vérifier le swap et `swappiness`

✅ **Réalisé** (déclaré). Swap 8 Go actif, `swappiness` ajusté.

### 0.5 Solidifier la connexion automatique du clavier Bluetooth

✅ **Réalisé** (déclaré).

### 0.6 Mettre en place la protection contre l'arrêt accidentel

✅ **Réalisé.** Wrappers `shutdown`, `poweroff`, `halt` installés dans `/usr/local/sbin/`,
`secure_path` ajusté dans `/etc/sudoers`.

**Rappel** : pour une extinction réelle, utiliser `sudo /bin/systemctl poweroff`.

### 0.7 Documenter les URLs et IP

✅ **Réalisé.** `/home/jmbaubet/notes/hermes.md` (600, dossier 700).
Contenu : `hermes.md` v1.2 (réseau, ZeroTier, services, datasets,
commandes, contrat M1 ↔ ORS, mesures réelles, décisions).
*(Mis à jour en v1.3 en phase 3 — voir 3.5.)*

---

## Phase 1 — Installation d'ORS sous le compte de service

**Statut global** : ✅ Réalisée le 4 novembre 2026.

**Objectif** : ORS fonctionnel, tournant sous le compte `ors`, pour la région PACA
(renommée `provence-alpes-cote-dazur` en phase 2).

### 1.1 Installer Java 17

✅ **Réalisé.** `openjdk 17.0.20.1`, `/usr/bin/java`.

### 1.2 Télécharger `ors.jar`

✅ **Réalisé.** **v9.9.0**, 87 Mo, `/srv/hermes/ors.jar`, `-rwxr-x--- ors:ors`.

### 1.3 Télécharger un premier PBF

✅ **Réalisé.** `paca.osm.pbf`, 374 Mo.
*(Renommé `provence-alpes-cote-dazur.osm.pbf` en phase 2 — voir 2.16.)*

### 1.4 Créer la configuration ORS

✅ **Réalisé** avec `server.port: 8002` (défaut ORS v9 = 8082).

### 1.5 Créer le service systemd pour ORS

✅ **Réalisé** sous forme d'override `ors@paca.service`, `%i` pour
`WorkingDirectory` et `ExecStart`.
*(Remplacé en phase 2 par le template `ors@.service` durci — voir 2.12 et 2.16.)*

### 1.6 Première préparation du graphe

✅ **Réalisé.** 698 s. `graphs/` 922 Mo, `elevation_cache/` 704 Mo,
profils 880 Mo, tas 1,83 Go.

### 1.7 Repasser `REBUILD_GRAPHS=False`

⚠️ **Sans objet en mode `ors.jar`.**

### 1.8 Validation

✅ **Réalisé.** Health `{"status":"ready"}`, routage `cycling-road`
avec `ascent: 2033.0`, `descent: 1863.0`, coordonnées 3D.

### 1.9 Contrat M1 ↔ ORS

✅ **Figé.** GeoJSON, 2 à 50 waypoints, `elevation: true`,
`instructions: true`, `geometry_simplify: false`.
Détail : `~/notes/hermes.md` section 6.

---

## Phase 2 — Développement du contrôleur API

**Statut global** : ✅ **Réalisée et validée le 5 novembre 2026.**

**Objectif** : l'app M1 peut piloter ORS et les datasets via une API HTTP.
Code + venv sous `/opt/hermes-api/`, service `hermes-api.service` actif.

### 2.1 Trancher D5 — Technologie du contrôleur

✅ **Décidé le 4 novembre 2026 : Python 3 + FastAPI + uvicorn.**

### 2.2 Installer le prérequis `osmium-tool`

✅ **Réalisé.** `osmium-tool` + `acl` + `python3-venv` installés par le script.

### 2.3 Créer le compte de service `hermes-api`

✅ **Réalisé.** `--system --no-create-home --shell /usr/sbin/nologin`.

### 2.4 Créer le groupe `hermes-datasets` et y ajouter `ors` et `hermes-api`

✅ **Réalisé.** Groupe `--system hermes-datasets`, membres `ors` et
`hermes-api`.

### 2.5 Ajouter `hermes-api` au groupe `systemd-journal`

✅ **Réalisé.** `hermes-api` peut lire `journalctl -u ors@*` **sans sudo**
(évite l'évasion shell via le pager).

### 2.6 Appliquer les permissions sur `/srv/hermes/datasets/` et `logs/`

✅ **Réalisé.** `chgrp hermes-datasets`, `chmod 2770` (setgid),
`setfacl -d -m g:hermes-datasets:rwX` sur `datasets/` et `logs/`.

### 2.7 Écrire la règle `sudoers` restrictive

✅ **Réalisé.** `/etc/sudoers.d/hermes-api`, chemin résolu
`/usr/bin/systemctl` (T20). Validé par `visudo -c`.

### 2.8 Squelette FastAPI — routes de lecture

✅ **Réalisé.** `GET /datasets`, `GET /datasets/{id}`, `GET /instances`.
Patch défensif `PermissionError` (T17) appliqué lors du test 4bis.

### 2.9 Implémenter `POST /datasets` (cycle complet)

✅ **Réalisé.** Cycle complet validé sur `test-paca` :
arrêt ORS → `osmium merge` → création dossier + `ors-config.yml` +
`manifest.json` + `graphs/` vide → `systemctl start ors@<id>` →
polling santé → `status: ready` en 707 s.

### 2.10 Implémenter `DELETE /datasets/{id}` et routes d'instances

✅ **Réalisé.** `DELETE` → `HTTP 204`, service `ors@<id>` stoppé
avant suppression, dossier supprimé, `GET /datasets` → `[]`.

### 2.11 Durcir `hermes-api.service`

✅ **Réalisé.** `ProtectSystem=strict`, `ReadWritePaths=/srv/hermes/datasets /srv/hermes/logs /run/sudo /var/lib/sudo`,
`ProtectHome=read-only`, etc. Pas de `NoNewPrivileges` (incompatible sudo).

### 2.12 Durcir `ors@.service`

✅ **Réalisé.** Template durci appliqué à tous les datasets (via `%i`) :
`NoNewPrivileges=yes`, `ProtectSystem=strict`, `ReadWritePaths` ciblés
sur `graphs/` et `elevation_cache/`, `CapabilityBoundingSet=` vide.
**Validé empiriquement** sur `test-paca` (build 707 s, overhead +10 s vs
phase 1) puis sur `provence-alpes-cote-dazur` (rechargement ~15 s).
Score `systemd-analyze security` : 3.7.

### 2.13 Configurer `logrotate` pour `/srv/hermes/logs/`

✅ **Réalisé.** Directive `su hermes-api hermes-datasets` obligatoire
(logs en 2770 non-root). Bloc `postrotate` retiré (inutile — le code
Python ouvre/ferme à chaque écriture). `logrotate -d` → aucune erreur.

### 2.14 Écoute sur `127.0.0.1` puis bascule ZeroTier

✅ **Réalisé le 5 novembre 2026** (via l'étape 3.6). Le contrôleur
écoute désormais sur `10.15.58.131:9000` (IP ZeroTier), via un
override systemd. Un override est préféré à la modification du
fichier principal, pour préserver la commande d'origine (T21).

### 2.15 ACL `x` sur `/srv/hermes` (ajoutée à l'implémentation)

✅ **Réalisé.** `setfacl -m g:hermes-datasets:x /srv/hermes` — traversée
seule (pas de listage). Indispensable : sans ça, `hermes-api` ne peut pas
atteindre `datasets/`, `logs/`, `pbf/` (ni les parents ni les fichiers
n'auraient d'effet). Découverte pendant les tests.

### 2.16 Permissions `pbf/` (ajoutée à l'implémentation)

✅ **Réalisé.** `chgrp hermes-datasets`, `chmod 2750` sur le dossier ;
fichiers `.osm.pbf` et `regions.json` en `640 hermes-datasets`.
Sans ça, `osmium merge` échouait en `Permission denied`.

### 2.17 Patch défensif contrôleur (ajouté à l'implémentation)

✅ **Réalisé.** `list_datasets` et `get_dataset` attrapent
`PermissionError` (retour `[]` ou `HTTP 403`). Justifié par le cas réel
`paca/manifest.json` inaccessible (500 au lieu de 404/403).

### 2.18 Rename `paca` → `provence-alpes-cote-dazur` (ajoutée à l'implémentation)

✅ **Réalisé le 5 novembre 2026.** Conventions T14 (slug ASCII + nom
d'affichage). Renommage du dossier, du PBF source, de la clé
`regions.json`, du `source_file` et du `cache_path` dans
`ors-config.yml`. Suppression de l'override `ors@paca.service` →
bascule sur le template durci. Création d'un `manifest.json` avec
`name: "Provence-Alpes-Côte d'Azur"`. Rechargement ~15 s, routage
identique bit à bit.

---

## Phase 3 — ZeroTier et accès distant

**Statut** : ✅ Réalisée et validée le 5 novembre 2026.

**Objectif** : rendre `hermes` accessible à distance via ZeroTier, sans
exposition publique sur Internet.

### 3.1 Installer ZeroTier sur `hermes`

✅ **Réalisé.** Version 1.16.2, adresse ZeroTier `c3576faa43`, service
`zerotier-one` actif (`200 info c3576faa43 1.16.2 ONLINE`).

### 3.2 Créer le réseau et autoriser les nœuds

✅ **Réalisé.** Network ID `08752e18b13fb847`. Nœuds autorisés :
- `hermes` — IP ZeroTier `10.15.58.131`
- Mac M1
- PC Windows

Ping inter-appareils validé dans les deux sens. Accès ORS validé
depuis chaque appareil (`http://10.15.58.131:8002/ors/v2/health`).

### 3.3 Trancher D6 — brique DNS

⚠️ **Différée.** Aucune brique DNS installée à ce stade. Le **fallback
IP directe** est retenu pour l'instant (`http://10.15.58.131:...`).
D6 reste ouverte ; à réévaluer si l'usage du nom `hermes` devient
nécessaire (T22).

### 3.4 Tester l'accès depuis un réseau externe (4G)

✅ **Réalisé.** Test via hotspot iPhone. Le blocage initial (VPN
restreint sur le partage de connexion iOS) a été levé en activant
**« Maximize Compatibility »** (Réglages > Point d'accès personnel)
sur l'iPhone. Ping et accès ORS fonctionnels depuis le PC Windows en
4G.

### 3.5 Documenter les URLs et identifiants

✅ **Réalisé.** `~/notes/hermes.md` v1.3 : Network ID
`08752e18b13fb847`, IP ZeroTier `10.15.58.131`, URLs ORS et
contrôleur, procédure d'invitation d'un nouvel appareil.

### 3.6 Basculer le bind de `hermes-api` (étape 2.14)

✅ **Réalisé.** Override systemd
`/etc/systemd/system/hermes-api.service.d/override.conf` :
`ExecStart=... --host 10.15.58.131 --port 9000`. Écoute confirmée par
`ss -tlnp` : `LISTEN 10.15.58.131:9000`. L'étape 2.14 est donc close.

---

## Phase 4 — Veille et réveil

**Statut** : ⏸️ Non démarrée.

*(Étapes 4.1 à 4.4 inchangées. D1 à trancher.)*

---

## Phase 5 — Tests de charge et validation

**Statut** : ⏸️ Non démarrée.

*(Étapes 5.1 à 5.4 inchangées.)*

**Note v1.4** : les tests de cycle complet `test-paca` (2.9), `DELETE`
+ rename (2.10 + 2.18) et accès distant ZeroTier (3.4) couvrent déjà
une partie des validations prévues. Restent à faire : tests mémoire au
repos et en charge, test dataset ad hoc multi-régions (fusion PACA +
Italie Nord), test cycle complet depuis l'app M1.

---

## Phase 6 — Post-traitement (si décidé)

**Statut** : ⏸️ Non démarrée. D3 et D4 à trancher.

*(Étapes 6.1 à 6.3 inchangées.)*

---

## Récapitulatif des éléments sensibles

| Élément | Phase | Statut |
|---|---|---|
| Compte de service `ors` | 0.1 | ✅ Fait |
| Propriété des fichiers `/srv/hermes/` | 0.2 | ✅ Fait |
| `mbpfan` (ventilateur) | 0.3 | ✅ Fait |
| Swap / `swappiness` | 0.4 | ✅ Fait |
| Connexion auto clavier Bluetooth | 0.5 | ✅ Fait |
| Wrappers `shutdown`/`poweroff`/`halt` | 0.6 | ✅ Fait |
| `secure_path` dans `/etc/sudoers` | 0.6 | ✅ Fait |
| Documentation `~/notes/hermes.md` | 0.7 + 3.5 | ✅ Fait (v1.3) |
| Java 17 | 1.1 | ✅ Fait |
| `ors.jar` v9.9.0 | 1.2 | ✅ Fait |
| PBF PACA (→ `provence-alpes-cote-dazur.osm.pbf`) | 1.3 | ✅ Fait |
| `ors-config.yml` + `server.port: 8002` | 1.4 | ✅ Fait |
| Service `ors@paca.service` | 1.5 | ✅ Fait (→ template `ors@.service` en 2.18) |
| Build du graphe (698 s) | 1.6 | ✅ Fait |
| `REBUILD_GRAPHS=False` | 1.7 | ⚠️ Sans objet (`ors.jar`) |
| Validation routage + altimétrie | 1.8 | ✅ Fait |
| Contrat M1 ↔ ORS (GeoJSON) | 1.9 | ✅ Figé |
| Choix techno contrôleur (D5 = FastAPI) | 2.1 | ✅ Fait |
| Prérequis `osmium-tool` (+ `acl`, `python3-venv`) | 2.2 | ✅ Fait |
| Compte de service `hermes-api` | 2.3 | ✅ Fait |
| Groupe `hermes-datasets` | 2.4 | ✅ Fait |
| `hermes-api` ∈ groupe `systemd-journal` | 2.5 | ✅ Fait |
| Permissions `datasets/` + `logs/` (setgid + ACL) | 2.6 | ✅ Fait |
| Règle `sudoers` (`/usr/bin/systemctl`) | 2.7 | ✅ Fait |
| Squelette FastAPI — routes de lecture | 2.8 | ✅ Fait |
| `POST /datasets` (cycle complet) | 2.9 | ✅ Fait (test-paca 707 s) |
| `DELETE /datasets` + routes instances | 2.10 | ✅ Fait |
| Durcissement `hermes-api.service` | 2.11 | ✅ Fait |
| Durcissement `ors@.service` | 2.12 | ✅ Fait (validé empiriquement) |
| `logrotate` (avec `su`) | 2.13 | ✅ Fait |
| Bascule bind ZeroTier (contrôleur) | 2.14 + 3.6 | ✅ Fait (`10.15.58.131:9000`) |
| ACL `g:hermes-datasets:x` sur `/srv/hermes` | 2.15 | ✅ Fait |
| Permissions `pbf/` (2750 + 640) | 2.16 | ✅ Fait |
| Patch défensif `PermissionError` | 2.17 | ✅ Fait |
| Rename `paca` → `provence-alpes-cote-dazur` + template durci | 2.18 | ✅ Fait |
| ZeroTier installé sur `hermes` | 3.1 | ✅ Fait (v1.16.2) |
| Réseau ZeroTier + nœuds autorisés | 3.2 | ✅ Fait (`08752e18b13fb847`) |
| Brique DNS ZeroTier (D6) | 3.3 | ⚠️ Différée (fallback IP) |
| Test d'accès 4G | 3.4 | ✅ Fait (hotspot iPhone + Maximize Compatibility) |
| Documentation `~/notes/hermes.md` (v1.3) | 3.5 | ✅ Fait |
| Détection d'inactivité (D1) | 4.1 | ⏸️ À trancher |
| Tests de charge mémoire | 5.1 + 5.2 | ⏸️ À faire |
| Test dataset ad hoc multi-régions | 5.3 | ⏸️ À faire |
| Post-traitement (D3, D4) | 6 | ⏸️ À trancher |

---

## Notes de suivi (v1.4)

- **Chemin `systemctl`** : utiliser `/usr/bin/systemctl` partout (règle
  sudoers + appels FastAPI). `/bin` est un symlink sur Ubuntu 24.04.
- **Ordre de création des dossiers datasets** : `graphs/` et
  `elevation_cache/` doivent être créés par `hermes-api` **avant** le
  `systemctl start`, pour contrôler propriétaire/groupe.
- **Pas de `sudo journalctl`** : la lecture des logs passe exclusivement par
  le groupe `systemd-journal`.
- **ACL `x` sur `/srv/hermes`** : si un futur service tiers voit son accès
  réduit à cause de cette ACL, la retirer avec
  `setfacl -x g:hermes-datasets /srv/hermes`.
- **Amélioration future (polkit)** : remplacer `sudo systemctl` par une règle
  polkit ciblée permettrait d'activer `NoNewPrivileges=yes` et
  `CapabilityBoundingSet=` vide sur `hermes-api`.
- **Bind du contrôleur (T21)** : l'override systemd
  (`/etc/systemd/system/hermes-api.service.d/override.conf`) est préféré
  à la modification du fichier principal, pour préserver la commande
  d'origine et faciliter les retours arrière (`rm` de l'override).
- **DNS ZeroTier sur Linux (D6 / T22)** : le fallback IP directe est
  retenu pour l'instant (`http://10.15.58.131:...`). Aucune brique DNS
  installée. À réévaluer si l'usage du nom `hermes` devient
  contraignant. Les options restent celles documentées dans
  `ref_tech.md` §10 D6 (`zeronsd`, `zerotier-systemd-manager`,
  `zerotier-resolved`, fallback).
- **Hotspot iPhone et ZeroTier** : activer **« Maximize Compatibility »**
  (Réglages > Point d'accès personnel) sur l'iPhone pour permettre au
  PC Windows de joindre le réseau ZeroTier via le partage de connexion
  4G. Comportement documenté et validé en phase 3.
- **À reporter dans `ref_tech.md` v1.4** (étape suivante) : phase 3
  réalisée, D6 différée, décisions T21–T22, Network ID
  `08752e18b13fb847`, IP ZeroTier `10.15.58.131`, override systemd
  du contrôleur.

---

*Plan v1.4 généré le 5 novembre 2026 — à ajuster après chaque phase.*