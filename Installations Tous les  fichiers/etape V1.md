# Guide de réinstallation complète — Serveur `hermes`

> **Version** 1.0 — 11 novembre 2026
> **Objet** : permettre de reconstruire `hermes` from scratch (Ubuntu 24.04.5 → ORS fonctionnel → contrôleur API).
> **Cible** : Mac mini 2012, 8 Go RAM, SSD 512 Go, IP `192.168.1.210` (eth0) / `192.168.1.211` (wlan0).
> **Durée estimée** : ~1 h (dont ~12 min de build ORS).

---

## Prérequis (avant ce document)

Les éléments suivants sont supposés déjà en place et ne sont **pas** couverts ici :

- Ubuntu 24.04.5 Server installé (sans interface graphique)
- Nom d'hôte configuré : `hermes`
- Compte admin `jmbaubet` créé, membre de `sudo`, accès SSH par clé
- `root` verrouillé, connexion SSH `root` bloquée
- Réseau configuré : `eth0` = 192.168.1.210/24 (sans route par défaut), `wlan0` = 192.168.1.211/24 (route par défaut via wlan0, metric 100), passerelle 192.168.1.254, DNS 192.168.1.254 + 1.1.1.1
- Pilote Wi-Fi `firmware-b43-installer` installé
- WoL activé sur `eth0` via service systemd `wol.service` (`ethtool -s eth0 wol g`)
- Swap 8 Go configuré et persisté dans `/etc/fstab`

Toutes les commandes ci-dessous sont exécutées **en tant que `jmbaubet`** avec `sudo`, sauf mention contraire.

---

## PHASE 0 — Socle système

### 0.1 Créer le compte de service `ors`

ORS ne doit **jamais** tourner sous `root` ni sous le compte admin.

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin ors
```

**Vérifications :**

```bash
id ors
groups ors
sudo grep -i ors /etc/passwd /etc/shadow
```

Attendu : UID système (< 1000), groupe `ors` seul, shell `/usr/sbin/nologin`.

### 0.2 Créer l'arborescence `/srv/hermes/` et attribuer à `ors`

```bash
sudo mkdir -p /srv/hermes/{pbf,datasets,logs}
sudo chown -R ors:ors /srv/hermes
sudo chmod 750 /srv/hermes
sudo chmod 750 /srv/hermes/pbf /srv/hermes/datasets /srv/hermes/logs
```

**Vérification :**

```bash
sudo ls -ld /srv/hermes /srv/hermes/pbf /srv/hermes/datasets /srv/hermes/logs
```

Attendu : `drwxr-x--- ors ors` sur les quatre dossiers.

### 0.3 Installer `mbpfan` (contrôle ventilateur)

```bash
sudo apt update
sudo apt install -y mbpfan lm-sensors
sudo systemctl enable --now mbpfan
```

**Vérifications :**

```bash
systemctl status mbpfan --no-pager
sensors
```

### 0.4 Vérifier swap et `swappiness`

```bash
swapon --show
cat /proc/sys/vm/swappiness
```

Attendu : 8 Go de swap actif, `swappiness` entre 10 et 20. Si la valeur est à 60 (défaut) :

```bash
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-swappiness.conf
sudo sysctl --system
```

### 0.5 Vérifier la connexion automatique du clavier Bluetooth

Le clavier est appairé manuellement via `bluetoothctl`. Vérification :

```bash
bluetoothctl info <MAC_DU_CLAVIER>
```

Attendu : `Paired: yes`, `Bonded: yes`, `Trusted: yes`.

Si la reconnexion automatique au démarrage n'est pas garantie :

```bash
sudo systemctl enable bluetooth
sudo systemctl status bluetooth --no-pager
```

Tester après un redémarrage complet. Le clavier ne fonctionne **pas** en veille S3 — c'est une limite matérielle connue, pas un bug.

### 0.6 Protection contre l'arrêt accidentel (wrappers)

Le WoL ne fonctionne **qu'en S3**, pas en S5. Un `shutdown` accidentel rend `hermes` injoignable. On redirige donc `shutdown`, `poweroff` et `halt` vers `systemctl suspend`.

**Créer les trois wrappers :**

```bash
sudo tee /usr/local/sbin/shutdown > /dev/null <<'EOF'
#!/bin/bash
logger -t shutdown-wrapper "shutdown appelé — redirection vers systemctl suspend"
/bin/systemctl suspend
EOF

sudo tee /usr/local/sbin/poweroff > /dev/null <<'EOF'
#!/bin/bash
logger -t poweroff-wrapper "poweroff appelé — redirection vers systemctl suspend"
/bin/systemctl suspend
EOF

sudo tee /usr/local/sbin/halt > /dev/null <<'EOF'
#!/bin/bash
logger -t halt-wrapper "halt appelé — redirection vers systemctl suspend"
/bin/systemctl suspend
EOF

sudo chmod 755 /usr/local/sbin/shutdown /usr/local/sbin/poweroff /usr/local/sbin/halt
```

**Vérifier que `/usr/local/sbin` est en tête du `PATH` :**

```bash
echo $PATH
```

Si nécessaire, éditer `/etc/environment` pour placer `/usr/local/sbin` en tête.

**Ajuster `secure_path` dans `/etc/sudoers`** (pour que `sudo shutdown` utilise le wrapper) :

```bash
sudo visudo
```

Modifier la ligne `Defaults secure_path=` pour placer `/usr/local/sbin` **en premier**. Exemple :

```
Defaults secure_path="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
```

**Documentation de l'extinction réelle** (pour maintenance) : utiliser le chemin absolu, non intercepté par le wrapper :

```bash
sudo /bin/systemctl poweroff
```

### 0.7 Créer le fichier de notes `~/notes/hermes.md`

Sous le compte `jmbaubet` (les comptes `ors` et `hermes-api` n'ont pas de home) :

```bash
mkdir -p ~/notes
chmod 700 ~/notes
touch ~/notes/hermes.md
chmod 600 ~/notes/hermes.md
```

Le contenu complet de `hermes.md` est fourni dans un document séparé. Les champs suivants restent à compléter après la phase 3 (ZeroTier) : Network ID, IP ZeroTier, nom DNS.

---

## PHASE 1 — Installation d'ORS

### 1.1 Installer Java 17

```bash
sudo apt update
sudo apt install -y openjdk-17-jre-headless
```

**Vérifications :**

```bash
java -version
which java
readlink -f /usr/bin/java
```

Attendu : `openjdk version "17.x"`, `/usr/bin/java`, et `/usr/lib/jvm/java-17-openjdk-amd64/bin/java`.

> **Note** : Java 17 est le minimum requis par ORS 9.x. ORS v10 (Amalthea) requiert Java 25 — non retenue.

### 1.2 Télécharger `ors.jar` (version 9.9.0)

Télécharger depuis GitHub : `https://github.com/GIScience/openrouteservice/releases/download/v9.9.0/ors.jar`

En ligne de commande :

```bash
cd /tmp
wget https://github.com/GIScience/openrouteservice/releases/download/v9.9.0/ors.jar
sudo mv ors.jar /srv/hermes/ors.jar
sudo chown ors:ors /srv/hermes/ors.jar
sudo chmod 750 /srv/hermes/ors.jar
```

**Vérification :**

```bash
sudo ls -l /srv/hermes/ors.jar
```

Attendu : `-rwxr-x--- ors ors`, ~87 Mo.

### 1.3 Télécharger le PBF PACA

Depuis Geofabrik : `https://download.geofabrik.de/europe/france/provence-alpes-cote-d-azur-latest.osm.pbf`

```bash
sudo -u ors wget -O /srv/hermes/pbf/paca.osm.pbf \
  https://download.geofabrik.de/europe/france/provence-alpes-cote-d-azur-latest.osm.pbf
sudo -u ors ls -lh /srv/hermes/pbf/
```

Attendu : `paca.osm.pbf`, ~374 Mo, `ors:ors`.

### 1.4 Créer la configuration ORS

**Point critique** : `server.port: 8002` est au niveau **racine** (Spring Boot), pas sous `ors:`. Sans ce bloc, ORS écoute sur 8082 (défaut v9).

**Créer les sous-dossiers du dataset :**

```bash
sudo -u ors mkdir -p /srv/hermes/datasets/paca/graphs
sudo -u ors mkdir -p /srv/hermes/datasets/paca/elevation_cache
sudo chmod 750 /srv/hermes/datasets/paca /srv/hermes/datasets/paca/graphs /srv/hermes/datasets/paca/elevation_cache
```

**Écrire le fichier `ors-config.yml` :**

```bash
sudo -u ors tee /srv/hermes/datasets/paca/ors-config.yml > /dev/null <<'EOF'
server:
  port: 8002
ors:
  engine:
    profile_default:
      build:
        source_file: /srv/hermes/pbf/paca.osm.pbf
    elevation:
      cache_path: /srv/hermes/datasets/paca/elevation_cache
    profiles:
      driving-car:
        enabled: true
      cycling-regular:
        enabled: true
      cycling-road:
        enabled: true
EOF

sudo chown ors:ors /srv/hermes/datasets/paca/ors-config.yml
sudo chmod 640 /srv/hermes/datasets/paca/ors-config.yml
```

**Vérification :**

```bash
sudo ls -l /srv/hermes/datasets/paca/ors-config.yml
sudo cat /srv/hermes/datasets/paca/ors-config.yml
```

Attendu : `-rw-r----- ors ors` et le YAML exact avec `server.port: 8002` en premier bloc.

> **Note** : `REBUILD_GRAPHS` est **absent** — c'est volontaire. Cette clé est spécifique au déploiement Docker. En mode `ors.jar`, la reconstruction est déclenchée par un dossier `graphs/` vide.

### 1.5 Créer le service systemd `ors@paca.service`

```bash
sudo tee /etc/systemd/system/ors@paca.service > /dev/null <<'EOF'
[Unit]
Description=OpenRouteService (dataset %i)
After=network.target

[Service]
Type=simple
User=ors
Group=ors
WorkingDirectory=/srv/hermes/datasets/%i
ExecStart=/usr/bin/java -Xmx3g -jar /srv/hermes/ors.jar /srv/hermes/datasets/%i/ors-config.yml
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

sudo chown root:root /etc/systemd/system/ors@paca.service
sudo chmod 644 /etc/systemd/system/ors@paca.service
```

**Recharger systemd et activer :**

```bash
sudo systemctl daemon-reload
sudo systemctl enable ors@paca.service
```

**Vérification :**

```bash
systemctl status ors@paca.service --no-pager
```

Attendu : `Loaded: loaded (...)`, `enabled`, `Active: inactive (dead)` (pas encore démarré).

### 1.6 Premier build du graphe

**Vérifier que `graphs/` est vide** (condition pour forcer la reconstruction) :

```bash
sudo ls -la /srv/hermes/datasets/paca/graphs/
```

Attendu : uniquement `.` et `..`.

**Lancer le service et suivre les logs :**

```bash
sudo systemctl start ors@paca.service
sudo journalctl -u ors@paca.service -f
```

**Durée attendue** : ~11 min 38 s pour PACA (build initial, avec téléchargement SRTM).

**Surveillance de la progression** (dans un second terminal) :

```bash
sudo du -sh /srv/hermes/datasets/paca/graphs/ /srv/hermes/datasets/paca/elevation_cache/
free -h
```

**Repères :**

- `elevation_cache/` grossit d'abord (téléchargement SRTM, jusqu'à ~700 Mo)
- Puis `graphs/` grossit (construction, jusqu'à ~922 Mo)
- Mémoire : pic vers 2,5 Go de tas Java, redescend à ~1,83 Go après GC

**Messages de fin dans les logs :**

- `Profile: 'cycling-road' ... Total time: X.XXX s` (dernier profil construit)
- `RoutingProfileManager — Total time: XXX.XXX s`
- `Recycling garbage...` puis `Used: 1,83 GB`
- `Started Application in X.XXX seconds`
- `Tomcat started on port(s): 8002`

Faire `Ctrl+C` pour quitter `journalctl -f`.

### 1.7 Vérifier que le graphe est rechargé au redémarrage

**Note** : l'étape 1.7 du plan v1.0 (« repasser `REBUILD_GRAPHS=False` ») est **sans objet** en mode `ors.jar`. La config actuelle est déjà en mode « normal ».

**Vérification** (si besoin de redémarrer) :

```bash
sudo systemctl restart ors@paca.service
sudo journalctl -u ors@paca.service -n 30 --no-pager
```

Attendu : `Loading graph` (et non `Building graph`), durée ~30–60 s.

### 1.8 Validation complète

**État du service :**

```bash
systemctl status ors@paca.service --no-pager
```

**Port d'écoute :**

```bash
sudo ss -tlnp | grep 8002
```

Attendu : `LISTEN ... java ... *:8002`.

**Health check :**

```bash
curl -s http://127.0.0.1:8002/ors/v2/health
```

Attendu : `{"status":"ready"}`.

**Test de routage avec altimétrie (GeoJSON) :**

```bash
curl -s http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
  -H 'Content-Type: application/json' \
  -d '{"coordinates":[[5.42,43.61],[5.20,43.95]],"elevation":true}' | head -c 1200
```

Attendu : JSON contenant `"type":"FeatureCollection"`, `"ascent":2033.0`, `"descent":1863.0`, `"distance":57212.8`, coordonnées 3D dans `geometry.coordinates`.

**Test avec waypoints intermédiaires (contrat M1) :**

```bash
curl -s http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
  -H 'Content-Type: application/json' \
  -d '{
    "coordinates": [[5.42,43.61],[5.30,43.80],[5.20,43.95]],
    "elevation": true,
    "instructions": true,
    "geometry_simplify": false
  }' | head -c 500
```

Attendu : réponse valide avec `segments` (un par paire de waypoints).

---

## PHASE 2 — Contrôleur API (en cours)

**Décision D5 tranchée** : FastAPI + Python 3.12.3.

### 2.2 Créer le compte de service `hermes-api`

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin hermes-api
```

**Vérifications :**

```bash
id hermes-api
groups hermes-api
sudo grep hermes-api /etc/passwd
```

Attendu : UID système, groupe `hermes-api` seul, shell `/usr/sbin/nologin`.

### 2.2bis Créer l'arborescence du contrôleur

```bash
sudo mkdir -p /srv/hermes/controller
sudo chown hermes-api:hermes-api /srv/hermes/controller
sudo chmod 750 /srv/hermes/controller
```

**Vérification :**

```bash
sudo ls -ld /srv/hermes/controller
```

Attendu : `drwxr-x--- hermes-api hermes-api`.

### 2.3 Règle `sudoers` restrictive (à créer en même temps que le service)

Le contrôleur doit pouvoir démarrer/arrêter ORS via `systemctl`, sans mot de passe, mais **uniquement** sur les services `ors@*` :

```bash
sudo tee /etc/sudoers.d/hermes-api > /dev/null <<'EOF'
hermes-api ALL=(root) NOPASSWD: /bin/systemctl start ors@*, /bin/systemctl stop ors@*, /bin/systemctl status ors@*, /bin/systemctl restart ors@*
EOF

sudo chmod 440 /etc/sudoers.d/hermes-api
sudo visudo -c
```

**Vérification :**

```bash
sudo -u hermes-api sudo systemctl status ors@paca.service --no-pager
```

Attendu : la commande fonctionne sans demander de mot de passe.

---

## Récapitulatif des fichiers créés

| Fichier | Propriétaire | Permissions | Rôle |
|---|---|---|---|
| `/srv/hermes/` | `ors:ors` | `750` | Racine ORS |
| `/srv/hermes/ors.jar` | `ors:ors` | `750` | Binaire ORS v9.9.0 |
| `/srv/hermes/pbf/paca.osm.pbf` | `ors:ors` | `644` (héritée) | Source OSM |
| `/srv/hermes/datasets/paca/ors-config.yml` | `ors:ors` | `640` | Config ORS |
| `/srv/hermes/datasets/paca/graphs/` | `ors:ors` | `750` | Graphes construits |
| `/srv/hermes/datasets/paca/elevation_cache/` | `ors:ors` | `750` | Cache SRTM |
| `/etc/systemd/system/ors@paca.service` | `root:root` | `644` | Service ORS |
| `/usr/local/sbin/shutdown` | `root:root` | `755` | Wrapper → suspend |
| `/usr/local/sbin/poweroff` | `root:root` | `755` | Wrapper → suspend |
| `/usr/local/sbin/halt` | `root:root` | `755` | Wrapper → suspend |
| `/etc/sysctl.d/99-swappiness.conf` | `root:root` | `644` | `vm.swappiness=10` |
| `/etc/sudoers.d/hermes-api` | `root:root` | `440` | Droits `systemctl ors@*` |
| `/srv/hermes/controller/` | `hermes-api:hermes-api` | `750` | Code contrôleur |
| `~/notes/hermes.md` (jmbaubet) | `jmbaubet:jmbaubet` | `600` | Notes admin |
| `~/notes/` (jmbaubet) | `jmbaubet:jmbaubet` | `700` | Dossier notes |

---

## Checklist de validation finale

Une fois la phase 1 terminée, ces commandes doivent toutes réussir :

```bash
# 1. Comptes de service
id ors && id hermes-api

# 2. Permissions /srv/hermes
sudo ls -ld /srv/hermes /srv/hermes/{pbf,datasets,logs}

# 3. Java
java -version 2>&1 | grep "17\."

# 4. ors.jar
sudo ls -l /srv/hermes/ors.jar

# 5. PBF
sudo ls -lh /srv/hermes/pbf/paca.osm.pbf

# 6. Config ORS (doit contenir server.port: 8002)
sudo grep "port: 8002" /srv/hermes/datasets/paca/ors-config.yml

# 7. Service ORS actif
systemctl is-active ors@paca.service
systemctl is-enabled ors@paca.service

# 8. Port 8002 en écoute
sudo ss -tlnp | grep 8002

# 9. Health check
curl -s http://127.0.0.1:8002/ors/v2/health | grep ready

# 10. Routage avec altimétrie
curl -s http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
  -H 'Content-Type: application/json' \
  -d '{"coordinates":[[5.42,43.61],[5.20,43.95]],"elevation":true}' \
  | grep -o '"ascent":[0-9.]*'

# 11. Graphe peuplé
sudo du -sh /srv/hermes/datasets/paca/graphs/

# 12. Wrappers shutdown
ls -l /usr/local/sbin/{shutdown,poweroff,halt}
```

Tous les points doivent passer avant de considérer la réinstallation terminée.

---

## Points d'attention / pièges connus

1. **Port ORS** : le défaut v9 est **8082**, pas 8002. Sans `server.port: 8002` dans le YAML, ORS écoutera sur 8082 et le contrôleur/M1 ne le trouveront pas.
2. **`REBUILD_GRAPHS`** : ne pas chercher cette clé dans le YAML. En mode `ors.jar`, la reconstruction est déclenchée par un `graphs/` vide.
3. **`%i` systemd** : `ors@paca.service` utilise `%i` (= `paca`). Le service est réutilisable pour d'autres datasets (`ors@italie-nord.service`, etc.) sans dupliquer le fichier.
4. **`~/.notes/hermes.md`** : à créer sous `jmbaubet`, pas sous `ors` ni `hermes-api` (ces comptes n'ont pas de home).
5. **Wrappers shutdown** : après modification de `secure_path`, tester avec `sudo shutdown -h now` — la machine doit se mettre en **veille S3**, pas s'éteindre.
6. **Extinction réelle** : `sudo /bin/systemctl poweroff` (chemin absolu, non intercepté).
7. **Premier build** : ~12 min, ne pas couper le processus. Surveiller `elevation_cache/` puis `graphs/`.
8. **Bluetooth en veille S3** : ne fonctionne pas (limite matérielle). Le clavier ne peut pas réveiller `hermes`.

---

## Décisions techniques de référence

| # | Décision | Valeur |
|---|---|---|
| T1 | Port ORS | `8002` (surcharge du défaut 8082) |
| T2 | `REBUILD_GRAPHS` | Sans objet en mode `ors.jar` |
| T3 | Contrat M1 ↔ ORS | GeoJSON (pas GPX) |
| T4 | Construction GPX | Côté M1 |
| T5 | Timestamps GPX | `<time>` dans `<metadata>` uniquement |
| T6 | Waypoints | 2 à 50, routés dans l'ordre |
| T7 | Payload ORS | `instructions: true` + `geometry_simplify: false` |
| T8 | `hermes.md` | Sous `jmbaubet`, `600`, dossier `700` |
| D5 | Techno contrôleur | FastAPI + Python 3.12.3 |

---

## Phases restantes (non couvertes par ce guide)

- **Phase 2 (suite)** : code FastAPI, service `hermes-api.service`, routes `/api/v1/datasets` et `/api/v1/instances`
- **Phase 3** : ZeroTier + brique DNS (D6 à trancher)
- **Phase 4** : veille automatique + WoL (D1 à trancher)
- **Phase 5** : tests de charge mémoire et datasets ad hoc
- **Phase 6** : post-traitement communes + tunnels (D3, D4 à trancher)

Ces phases feront l'objet d'une mise à jour de ce document une fois réalisées.