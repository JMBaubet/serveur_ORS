# Guide de réinstallation `hermes` from scratch

> Document de référence opérationnel — 4 novembre 2026
> Objet : reconstruire intégralement le serveur `hermes` (Mac mini 2012, Ubuntu 24.04.5, ORS natif) à partir d'une installation vierge.
> Consolidation de : `hermes-reference.md` v1.1, `Plan d'action.md` v1.1, `hermes.md` v1.0, et des clarifications apportées dans la conversation (cycle de build, activation des datasets, D5).
> Toutes les commandes sont préfixées `sudo` sauf indication contraire. Le compte admin est `jmbaubet` (membre de `sudo`, accès SSH par clé).

---

## 0. Prérequis et hypothèses

| Élément | Valeur |
|---|---|
| Matériel | Mac mini 2012, i5 2.5 GHz, 8 Go RAM, SSD 512 Go |
| OS | Ubuntu 24.04.5 Server, sans interface graphique |
| Partitionnement | sans LVM |
| Swap | 8 Go, persisté `/etc/fstab` |
| Nom d'hôte | `hermes` |
| Compte admin | `jmbaubet` (sudo, SSH par clé) |
| Comptes de service | `ors` (phase 0), `hermes-api` (phase 2) |
| root | verrouillé, SSH bloqué |
| Accès distant | ZeroTier uniquement (phase 3) |
| ORS | v9.9.0, port 8002, contexte `/ors` |
| Contrôleur | FastAPI + Uvicorn, port 9000, préfixe `/api/v1` (décision de la conversation, remplace D5) |

**Ordre d'exécution impératif** : phases 0 → 1 → 2 → 3 → 4. Chaque phase est autonome et testable avant de passer à la suivante.

---

## 1. Phase 0 — Socle système

### 1.1 Mise à jour initiale

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y curl wget gnupg lsb-release ca-certificates
```

### 1.2 Créer le compte de service `ors`

Compte système, sans home, sans shell interactif, sans sudo.

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin ors
# Vérification
getent passwd ors
# attendu : ors:x:999:999::/home/ors:/usr/sbin/nologin (UID/GID variables)
```

### 1.3 Créer l'arborescence `/srv/hermes/`

```bash
sudo mkdir -p /srv/hermes/{pbf,datasets,logs}
sudo chown -R ors:ors /srv/hermes
sudo chmod 750 /srv/hermes /srv/hermes/pbf /srv/hermes/datasets /srv/hermes/logs
```

### 1.4 Swap 8 Go (si non fait à l'installation)

Ubuntu Server propose le swap à l'installation. Si absent :

```bash
sudo fallocate -l 8G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
# Persistance
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
# Ajustement swappiness (valeur recommandée pour serveur avec ORS)
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-hermes.conf
sudo sysctl --system
# Vérification
free -h
swapon --show
```

### 1.5 `mbpfan` (contrôle du ventilateur Mac mini)

```bash
sudo apt install -y mbpfan
sudo systemctl enable --now mbpfan
systemctl status mbpfan --no-pager
```

### 1.6 Clavier Bluetooth Apple

Nécessite le firmware Broadcom pour le Wi-Fi (déjà inclus dans Ubuntu 24.04 pour b43), mais le Bluetooth doit être activé.

```bash
sudo systemctl enable --now bluetooth
# Appairage (interactif)
bluetoothctl
# Dans le shell bluetoothctl :
#   power on
#   agent KeyboardDisplay
#   default-agent
#   scan on
#   pair <MAC>
#   trust <MAC>
#   connect <MAC>
#   exit
```

**Point de vigilance** : ne fonctionne pas en veille S3 (cf. §8.4 de la réf.).

### 1.7 Wrappers d'extinction (`shutdown`, `poweroff`, `halt`)

Objectif : éviter une extinction accidentelle du serveur (qui ne peut pas être rallumé sans WoL depuis la box, WoL fonctionnant en S3 uniquement).

Créer `/usr/local/sbin/shutdown`, `/usr/local/sbin/poweroff`, `/usr/local/sbin/halt` :

```bash
sudo tee /usr/local/sbin/shutdown >/dev/null <<'EOF'
#!/bin/bash
echo "Wrapper hermes : extinction désactivée. Utilisez 'sudo /bin/systemctl poweroff' pour une extinction réelle."
exec /bin/systemctl suspend
EOF
sudo tee /usr/local/sbin/poweroff >/dev/null <<'EOF'
#!/bin/bash
echo "Wrapper hermes : extinction désactivée. Utilisez 'sudo /bin/systemctl poweroff' pour une extinction réelle."
exec /bin/systemctl suspend
EOF
sudo tee /usr/local/sbin/halt >/dev/null <<'EOF'
#!/bin/bash
echo "Wrapper hermes : extinction désactivée. Utilisez 'sudo /bin/systemctl poweroff' pour une extinction réelle."
exec /bin/systemctl suspend
EOF
sudo chmod 755 /usr/local/sbin/{shutdown,poweroff,halt}
```

### 1.8 `secure_path` dans `/etc/sudoers`

S'assurer que `/usr/local/sbin` est **avant** `/usr/sbin` dans le `secure_path`, pour que les wrappers soient prioritaires.

```bash
sudo visudo
# Vérifier la ligne :
# Defaults secure_path="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
sudo visudo -c  # syntaxe OK
```

### 1.9 Notes sous `jmbaubet`

Les comptes de service (`ors`, `hermes-api`) n'ont pas de home. Seul `jmbaubet` peut héberger les notes.

```bash
mkdir -p /home/jmbaubet/notes
chmod 700 /home/jmbaubet/notes
touch /home/jmbaubet/notes/hermes.md
chmod 600 /home/jmbaubet/notes/hermes.md
```

Contenu à recopier : voir `hermes.md` v1.0 (réseau, ZeroTier, services, datasets, commandes, contrat M1↔ORS, mesures, décisions).

### 1.10 Wake-on-LAN (service systemd)

Le WoL fonctionne en S3 uniquement, sur `eth0`.

```bash
sudo tee /etc/systemd/system/wol.service >/dev/null <<'EOF'
[Unit]
Description=Enable Wake-on-LAN on eth0
After=network.target

[Service]
Type=oneshot
ExecStart=/sbin/ethtool -s eth0 wol g
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now wol.service
# Vérification
sudo ethtool eth0 | grep -i wake-on
# attendu : Wake-on: g
```

---

## 2. Phase 1 — Java + ORS

### 2.1 Installer Java 17

ORS v9.x exige Java 17 minimum. Ne **pas** prendre la v10 (Java 25 requis).

```bash
sudo apt install -y openjdk-17-jre-headless
java -version
# attendu : openjdk version "17.0.20.1" (ou plus récent dans la branche 17)
update-alternatives --display java
# attendu : /usr/bin/java → /usr/lib/jvm/java-17-openjdk-amd64/bin/java
```

### 2.2 Télécharger `ors.jar` v9.9.0

```bash
cd /tmp
curl -L -o ors.jar \
  https://github.com/GIScience/openrouteservice/releases/download/v9.9.0/ors.jar
# Vérifier la taille (~87 Mo)
ls -lh ors.jar
sudo mv /tmp/ors.jar /srv/hermes/ors.jar
sudo chown ors:ors /srv/hermes/ors.jar
sudo chmod 750 /srv/hermes/ors.jar
```

### 2.3 Télécharger le PBF PACA

```bash
sudo -u ors curl -L -o /srv/hermes/pbf/paca.osm.pbf \
  https://download.geofabrik.de/europe/france/provence-alpes-cote-d-azur-latest.osm.pbf
ls -lh /srv/hermes/pbf/paca.osm.pbf
# attendu : ~374 Mo
```

### 2.4 Créer le dataset PACA

Arborescence cible :

```
/srv/hermes/datasets/paca/
├── ors-config.yml
├── graphs/              (vide → déclenche le build)
├── elevation_cache/     (vide au départ, peuplé par SRTM au build)
└── manifest.json        (à créer en phase 2)
```

```bash
sudo mkdir -p /srv/hermes/datasets/paca/{graphs,elevation_cache}
sudo chown -R ors:ors /srv/hermes/datasets/paca
sudo chmod 750 /srv/hermes/datasets/paca
```

### 2.5 `ors-config.yml`

**Points d'attention** :
- `server.port: 8002` est à la **racine** (Spring Boot), pas sous `ors:`.
- Les chemins sont **absolus** (le service a `WorkingDirectory=/srv/hermes/datasets/paca`).
- `REBUILD_GRAPHS` **absent** (T2 : sans objet en mode `ors.jar`).

```bash
sudo tee /srv/hermes/datasets/paca/ors-config.yml >/dev/null <<'EOF'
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

### 2.6 Service systemd `ors@paca.service`

Template `%i` = nom du dataset. Utilisable pour tout dataset futur (`ors@ds-xxx.service`).

```bash
sudo tee /etc/systemd/system/ors@paca.service >/dev/null <<'EOF'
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
sudo chmod 644 /etc/systemd/system/ors@paca.service
sudo systemctl daemon-reload
sudo systemctl enable ors@paca.service
```

**Note** : `%i` fonctionne pour `WorkingDirectory` et `ExecStart`, mais le nom du fichier doit être `ors@<dataset>.service`. Pour PACA, on crée un fichier **dédié** `ors@paca.service` (le template `ors@.service` fonctionnerait aussi, mais la doc utilise un fichier par dataset).

### 2.7 Premier build du graphe

Le build dure ~698 s pour PACA (~11 min 38 s). Le port 8002 est **occupé en mode build** par cette instance, mais ne répond pas encore sur `/ors/v2/health`.

```bash
sudo systemctl start ors@paca.service
# Suivi
sudo journalctl -u ors@paca.service -f
# Attendre "Graphs built successfully" (ou équivalent), Ctrl+C
```

**Résultats mesurés** (à comparer en cas de réinstallation) :

| Mesure | Valeur |
|---|---|
| `graphs/` final | 922 Mo |
| `elevation_cache/` (SRTM) | 704 Mo |
| Profil car | 234 Mo |
| Profil cycling-regular | 324 Mo |
| Profil cycling-road | 322 Mo |
| Tas Java après GC | 1,83 Go (sur `-Xmx3g`) |
| Durée build | 698 s |

```bash
sudo du -sh /srv/hermes/datasets/paca/graphs/ \
             /srv/hermes/datasets/paca/elevation_cache/
```

### 2.8 Validation

```bash
# Health check (attendre que le build soit fini)
curl -s http://127.0.0.1:8002/ors/v2/health
# attendu : {"status":"ready"}

# Routage cycling-road avec altimétrie
curl -s http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
  -H 'Content-Type: application/json' \
  -d '{"coordinates":[[5.42,43.61],[5.20,43.95]],"elevation":true}' \
  | head -c 800
# attendu : GeoJSON avec ascent/descent, coordonnées 3D [lon,lat,ele]

# Routage avec waypoints intermédiaires
curl -s http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
  -H 'Content-Type: application/json' \
  -d '{"coordinates":[[5.42,43.61],[5.30,43.80],[5.20,43.95]],
       "elevation":true,"instructions":true,"geometry_simplify":false}'
```

### 2.9 Redémarrage (rechargement, pas rebuild)

```bash
sudo systemctl restart ors@paca.service
# Attendre ~30-60 s (reload du graphe existant, pas de reconstruction)
sudo journalctl -u ors@paca.service -n 30 --no-pager | grep -i "loaded\|ready"
curl -s http://127.0.0.1:8002/ors/v2/health
```

**Différence clé** : `graphs/` vide → build (~698 s). `graphs/` peuplé → reload (~30-60 s). Cf. T2.

---

## 3. Phase 2 — Contrôleur API `hermes-api` (FastAPI)

**Décision D5 (prise dans la conversation)** : **FastAPI + Uvicorn**, pour la validation automatique (Pydantic), la doc OpenAPI générée, et l'async natif (appels Osmium + systemctl + ORS).

### 3.1 Créer le compte `hermes-api`

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin hermes-api
getent passwd hermes-api
```

### 3.2 Sudoers restrictif

Autorise uniquement `systemctl start|stop|status|restart ors@*`. Pas de shell, pas d'autre commande.

```bash
sudo tee /etc/sudoers.d/hermes-api >/dev/null <<'EOF'
hermes-api ALL=(root) NOPASSWD: /bin/systemctl start ors@*, /bin/systemctl stop ors@*, /bin/systemctl status ors@*, /bin/systemctl restart ors@*
EOF
sudo chmod 440 /etc/sudoers.d/hermes-api
sudo visudo -c
# Test (en tant que jmbaubet, pour vérifier la règle)
sudo -u hermes-api sudo systemctl status ors@paca.service --no-pager
```

### 3.3 Installer Python + venv + dépendances

```bash
sudo apt install -y python3 python3-pip python3-venv
sudo mkdir -p /opt/hermes-api
sudo chown hermes-api:hermes-api /opt/hermes-api
sudo -u hermes-api python3 -m venv /opt/hermes-api/venv
sudo -u hermes-api /opt/hermes-api/venv/bin/pip install --upgrade pip
sudo -u hermes-api /opt/hermes-api/venv/bin/pip install fastapi "uvicorn[standard]" pydantic
# Optionnel : httpx pour les appels vers ORS
sudo -u hermes-api /opt/hermes-api/venv/bin/pip install httpx
```

### 3.4 Squelette de l'application

Arborescence cible :

```
/opt/hermes-api/
├── venv/
└── app/
    ├── main.py
    ├── config.py
    ├── models.py
    ├── services/
    │   ├── datasets.py
    │   ├── instances.py
    │   └── osmium.py
    └── __init__.py
```

Exemple minimal de `main.py` (à compléter en développement) :

```python
# /opt/hermes-api/app/main.py
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="hermes-api", version="0.1.0")

@app.get("/api/v1/health")
def health():
    return {"status": "ok"}
```

Lancement manuel pour test :

```bash
sudo -u hermes-api /opt/hermes-api/venv/bin/uvicorn \
  app.main:app --host 127.0.0.1 --port 9000
# Dans un autre shell :
curl -s http://127.0.0.1:9000/api/v1/health
# attendu : {"status":"ok"}
```

### 3.5 Service systemd `hermes-api.service`

**Important** : écoute sur l'IP ZeroTier uniquement (phase 3), **pas** `0.0.0.0`. En attendant ZeroTier, bind sur `127.0.0.1` pour les tests locaux.

```bash
sudo tee /etc/systemd/system/hermes-api.service >/dev/null <<'EOF'
[Unit]
Description=hermes-api (contrôleur datasets + instances ORS)
After=network.target

[Service]
Type=simple
User=hermes-api
Group=hermes-api
WorkingDirectory=/opt/hermes-api
ExecStart=/opt/hermes-api/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 9000
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
sudo chmod 644 /etc/systemd/system/hermes-api.service
sudo systemctl daemon-reload
sudo systemctl enable --now hermes-api.service
systemctl status hermes-api --no-pager
```

**En phase 3**, remplacer `--host 127.0.0.1` par `--host <IP ZeroTier>` (et `--port 9000`).

### 3.6 Routes à implémenter

| Méthode | Route | Rôle |
|---|---|---|
| POST | `/api/v1/datasets` | Crée un dataset (bbox ou régions). Réponse 202 + `{id, status: "preparing"}` |
| GET | `/api/v1/datasets` | Liste les datasets (scan disque + manifest) |
| GET | `/api/v1/datasets/{id}` | Statut + `last_log_tail` si échec |
| DELETE | `/api/v1/datasets/{id}` | Supprime le dataset (fichiers + manifest) |
| POST | `/api/v1/instances/{id}/start` | `systemctl start ors@<id>` (reload si graphe existant) |
| POST | `/api/v1/instances/{id}/stop` | `systemctl stop ors@<id>` (libère RAM + port 8002) |
| GET | `/api/v1/instances` | Liste instances + statut + dataset chargé |

### 3.7 Structure d'un dataset ad hoc

```
/srv/hermes/datasets/<id>/
├── ors-config.yml
├── graphs/              (vide → déclenche le build)
├── elevation_cache/     (vide au départ)
└── manifest.json
```

`manifest.json` (cf. §9.3 de la réf.) :

```json
{
  "id": "ds-20261104-paca-italie",
  "regions": ["paca", "italie-nord"],
  "created_at": "2026-11-04T14:32:00Z",
  "status": "ready",
  "size_bytes": 1234567890,
  "ors_version": "9.9.0"
}
```

`status` : `preparing` | `ready` | `failed`.

### 3.8 Cycle de build d'un nouveau dataset (décision de la conversation)

**Clarifications importantes** :
- ORS **est** l'outil de build : c'est le même `ors.jar` qui construit (si `graphs/` vide) ou charge (si peuplé).
- Le port 8002 est **occupé pendant le build** (par l'instance qui construit), il ne répond pas sur `/ors/v2/health` mais écoute.
- **Une seule instance ORS à la fois** (contrainte RAM, §4.3).
- À la fin du build, ORS **bascule automatiquement** en mode service (pas de redémarrage nécessaire).
- **L'instance reste active après le build** (décision de la conversation) : le dataset est déjà chargé, M1 route directement dessus. Pas de `stop` post-build dans le chemin nominal.
- La route `POST /instances/{id}/start` reste utile pour les cas de bascule manuelle ou après échec.

Séquence nominale implémentée par `POST /api/v1/datasets` :

```
1. M1 POST /api/v1/datasets {bbox | regions}
   → Contrôleur répond 202 Accepted + {id, status: "preparing"}

2. systemctl stop ors@<ancien>          ← libère RAM + port 8002

3. osmium merge / osmium extract        ← prépare le PBF du nouveau dataset
   (osmium n'occupe pas le port 8002)

4. mkdir /srv/hermes/datasets/<new-id>/
   écrit ors-config.yml (server.port: 8002, source_file: <new-id>.osm.pbf)
   mkdir graphs/ (VIDE → déclenche build)
   écrit manifest.json {status: "preparing"}

5. systemctl start ors@<new-id>         ← déclenche le build
   (port 8002 occupé, mode BUILD, /ors/v2/health ne répond pas encore)

6. Contrôleur poll /ors/v2/health jusqu'à {"status":"ready"}
   (timeout à définir, ex. 30 min > 698 s)

7. manifest.json {status: "ready"}
   Instance DÉJÀ active, sert le routage du nouveau dataset

8. M1 GET /api/v1/datasets/<new-id>     ← voit "ready"
   M1 route directement sur ORS (:8002)
```

**Bascule manuelle** entre deux datasets déjà buildés :

```
POST /instances/<A>/stop → systemctl stop ors@<A>   (port 8002 libre)
POST /instances/<B>/start → systemctl start ors@<B> (reload ~30-60 s, PAS rebuild)
```

### 3.9 Osmium (à installer en phase 2)

```bash
sudo apt install -y osmium-tool
osmium --version
```

Exemples de commandes utilisées par le contrôleur :

```bash
# Fusion de deux régions
sudo -u ors osmium merge \
  /srv/hermes/pbf/paca.osm.pbf \
  /srv/hermes/pbf/italie-nord.osm.pbf \
  -o /srv/hermes/pbf/ds-20261104-paca-italie.osm.pbf

# Extraction d'une bbox (lon_min,lat_min,lon_max,lat_max)
sudo -u ors osmium extract \
  --bbox 6.0,43.0,7.0,44.0 \
  -o /srv/hermes/pbf/ds-frejus-100km.osm.pbf \
  /srv/hermes/pbf/paca.osm.pbf

# Extraction des tunnels (post-traitement, phase 6)
sudo -u ors osmium tags-filter \
  /srv/hermes/pbf/paca.osm.pbf \
  w/tunnel=yes \
  -o /srv/hermes/datasets/paca/tunnels.osm.pbf
```

---

## 4. Phase 3 — ZeroTier et accès distant

### 4.1 Installer ZeroTier

```bash
curl -s https://install.zerotier.com | sudo bash
sudo systemctl enable --now zerotier-one
sudo zerotier-cli info
# attendu : 200 info <node-id> <version> ONLINE
```

### 4.2 Rejoindre le réseau

```bash
sudo zerotier-cli join <NETWORK_ID>
# Puis autoriser le nœud dans ZeroTier Central
sudo zerotier-cli listnetworks
# attendu : 200 listnetworks <nwid> <name> <mac> <status> <type> <dev> <ZT assigned ips>
```

### 4.3 Brique DNS (D6, à trancher)

Options documentées : `zeronsd`, `zerotier-systemd-manager`, `zerotier-resolved`, ou fallback IP directe. À trancher après la mise en place du réseau.

### 4.4 Rebind du contrôleur sur l'interface ZeroTier

Une fois l'IP ZeroTier connue (ex. `10.147.x.x`) :

```bash
sudo sed -i 's/--host 127.0.0.1/--host 10.147.x.x/' /etc/systemd/system/hermes-api.service
sudo systemctl daemon-reload
sudo systemctl restart hermes-api.service
sudo ss -tlnp | grep 9000
# attendu : écoute sur 10.147.x.x:9000 (pas 0.0.0.0)
```

**ORS** reste sur `127.0.0.1:8002` (appelé par le contrôleur), OU peut être exposé sur ZeroTier si M1 doit router en direct (cf. §6.8 : c'est le cas — M1 route directement sur ORS). Dans ce cas, ORS doit écouter sur l'IP ZeroTier également. Vérifier la configuration Spring Boot (bind address) — par défaut ORS écoute sur `0.0.0.0:8002`, donc accessible via ZeroTier sans modification si le réseau ZeroTier est routé.

### 4.5 Tests depuis 4G

```bash
# Depuis un appareil connecté au réseau ZeroTier, hors LAN
curl -s http://hermes:8002/ors/v2/health
curl -s http://hermes:9000/api/v1/health
# Fallback IP directe
curl -s http://10.147.x.x:8002/ors/v2/health
```

---

## 5. Phase 4 — Veille et réveil

### 5.1 Veille manuelle

```bash
systemctl suspend
```

### 5.2 Veille automatique (D1, à trancher)

Détection d'inactivité : `ActiveConnection` sur 8002 et/ou 9000, ou script + timer systemd. Délai : 20 min / 30 min / 1 h. À décider.

Exemple de timer systemd (à adapter) :

```bash
sudo tee /etc/systemd/system/hermes-suspend.service >/dev/null <<'EOF'
[Unit]
Description=Suspend hermes after inactivity

[Service]
Type=oneshot
ExecStart=/bin/systemctl suspend
EOF

sudo tee /etc/systemd/system/hermes-suspend.timer >/dev/null <<'EOF'
[Unit]
Description=Trigger hermes suspend after inactivity

[Timer]
OnBootSec=30min
OnUnitActiveSec=30min
Unit=hermes-suspend.service

[Install]
WantedBy=timers.target
EOF
```

**Ne pas activer** sans logique d'inactivité (sinon le serveur se met en veille toutes les 30 min même en usage).

### 5.3 Réveil depuis la box FAI

Déjà opérationnel. Test :

```bash
# Depuis un autre appareil du LAN, envoyer un magic packet
wakeonlan <MAC_eth0>
# Le serveur doit sortir de S3 en quelques secondes
```

### 5.4 Redémarrage des services après réveil

`systemd` relance automatiquement ORS (`Restart=on-failure`) et `hermes-api` (`Restart=on-failure`). Vérifier :

```bash
systemctl is-active ors@paca.service
systemctl is-active hermes-api.service
curl -s http://127.0.0.1:8002/ors/v2/health
curl -s http://127.0.0.1:9000/api/v1/health
```

**Mesure réelle** : ORS redémarre en ~30-60 s (reload), contrôleur en quelques secondes.

---

## 6. Phase 5 — Tests de charge et validation

### 6.1 Test mémoire

```bash
free -h
# attendu au repos : ~4 Go used, ~3.7 Go available
sudo du -sh /srv/hermes/datasets/paca/graphs/ \
             /srv/hermes/datasets/paca/elevation_cache/
```

### 6.2 Test dataset ad hoc (fusion PACA + Italie Nord)

```bash
# 1. Télécharger le PBF Italie Nord
sudo -u ors curl -L -o /srv/hermes/pbf/italie-nord.osm.pbf \
  https://download.geofabrik.de/europe/italy/nord-ovest-latest.osm.pbf

# 2. Fusion Osmium
sudo -u ors osmium merge \
  /srv/hermes/pbf/paca.osm.pbf \
  /srv/hermes/pbf/italie-nord.osm.pbf \
  -o /srv/hermes/pbf/ds-paca-italie.osm.pbf

# 3. Créer le dataset
sudo mkdir -p /srv/hermes/datasets/ds-paca-italie/{graphs,elevation_cache}
sudo chown -R ors:ors /srv/hermes/datasets/ds-paca-italie
# Adapter ors-config.yml (source_file → ds-paca-italie.osm.pbf)
sudo cp /srv/hermes/datasets/paca/ors-config.yml \
        /srv/hermes/datasets/ds-paca-italie/ors-config.yml
sudo sed -i 's|paca.osm.pbf|ds-paca-italie.osm.pbf|' \
        /srv/hermes/datasets/ds-paca-italie/ors-config.yml

# 4. Build
sudo systemctl stop ors@paca.service
sudo systemctl start ors@ds-paca-italie.service
# (créer le fichier service correspondant, ou utiliser un template ors@.service)

# 5. Test
curl -s http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
  -H 'Content-Type: application/json' \
  -d '{"coordinates":[[5.42,43.61],[7.20,44.30]],"elevation":true}'
```

### 6.3 Test cycle complet depuis M1

1. M1 `POST /api/v1/datasets` → 202
2. M1 poll `GET /api/v1/datasets/{id}` → `preparing` puis `ready`
3. M1 `POST /ors/v2/directions/{profile}/geojson` → GeoJSON
4. M1 construit le GPX (cf. §6 de `hermes.md`)

---

## 7. Phase 6 — Post-traitement (optionnel, D3/D4)

Non implémenté. Si décidé :

- **Map-matching** : `POST /ors/v2/match/{profile}` (déjà disponible sur ORS local)
- **Communes** : PostGIS (`ST_Intersection`) ou Shapely
- **Tunnels** : croisement `osmid` ORS ↔ `ways tunnel=yes` (Osmium + script ou PostGIS)

À trancher : déporté sur `hermes` (`POST /api/v1/analyze`) ou reste côté M1.

---

## 8. Décisions techniques prises (récapitulatif)

| Code | Décision | Impact réinstallation |
|---|---|---|
| T1 | Port ORS = 8002 (surcharge du défaut 8082 via `server.port`) | `ors-config.yml` racine |
| T2 | `REBUILD_GRAPHS` sans objet en `ors.jar` (build = `graphs/` vide, reload = peuplé) | Ne pas chercher la clé |
| T3 | Contrat M1↔ORS basé sur GeoJSON (`/geojson`) | M1 appelle directement ORS |
| T4 | Construction GPX côté M1 (`<trk>/<trkseg>/<trkpt>`) | — |
| T5 | `<time>` dans `<metadata>` uniquement | — |
| T6 | Waypoints intermédiaires supportés (2 à 50) | `coordinates` ORS |
| T7 | `instructions=true` + `geometry_simplify=false` | Requête M1 |
| T8 | `~/notes/hermes.md` sous `jmbaubet` (600, dossier 700) | §1.9 |
| D5 (tranché) | FastAPI + Uvicorn pour le contrôleur | §3 |
| Conversation | Le dataset reste **actif** après build (pas de stop post-build) | §3.8 |
| Conversation | Port 8002 occupé pendant le build (par l'instance qui construit) | §3.8 |
| Conversation | Une seule instance ORS à la fois (contrainte RAM) | §3.8 |
| Conversation | Bascule entre datasets = `stop` + `start` (reload ~30-60 s) | §3.8 |

**Décisions encore différées** : D1 (inactivité), D2 (SRTM vs Copernicus — SRTM retenu), D3 (pipeline GPX), D4 (PostGIS), D6 (DNS ZeroTier), D7 (rétention PBF).

---

## 9. Checklist de réinstallation complète

```
Phase 0 — Socle
[ ] apt update && full-upgrade
[ ] Compte ors (system, no home, nologin)
[ ] /srv/hermes/{pbf,datasets,logs} ors:ors 750
[ ] Swap 8 Go + swappiness=10
[ ] mbpfan installé et activé
[ ] Clavier Bluetooth appairé (trust)
[ ] Wrappers shutdown/poweroff/halt → suspend
[ ] secure_path avec /usr/local/sbin en premier
[ ] ~jmbaubet/notes/hermes.md (600, dossier 700)
[ ] wol.service (ethtool -s eth0 wol g)

Phase 1 — ORS
[ ] openjdk-17-jre-headless installé
[ ] ors.jar v9.9.0 → /srv/hermes/ors.jar (ors:ors 750)
[ ] paca.osm.pbf → /srv/hermes/pbf/ (374 Mo)
[ ] /srv/hermes/datasets/paca/{graphs,elevation_cache} (ors:ors 750)
[ ] ors-config.yml (server.port: 8002, 3 profils, chemins absolus)
[ ] ors@paca.service (enabled)
[ ] Premier build (~698 s, graphs/ 922 Mo, elevation_cache/ 704 Mo)
[ ] Health check {"status":"ready"}
[ ] Routage cycling-road + elevation OK
[ ] Redémarrage = reload (~30-60 s, pas rebuild)

Phase 2 — Contrôleur FastAPI
[ ] Compte hermes-api (system, no home, nologin)
[ ] /etc/sudoers.d/hermes-api (systemctl start/stop/status/restart ors@*)
[ ] /opt/hermes-api/venv + fastapi + uvicorn + httpx
[ ] app/main.py + models.py + services/
[ ] osmium-tool installé
[ ] hermes-api.service (enabled, bind 127.0.0.1 puis ZeroTier)
[ ] Routes /api/v1/datasets et /instances implémentées
[ ] Scan disque + manifest.json
[ ] Cycle POST /datasets testé (arrêt ancien, osmium, build, poll, ready)

Phase 3 — ZeroTier
[ ] zerotier-one installé et activé
[ ] join <NETWORK_ID> + autorisation Central
[ ] Brique DNS tranchée (D6) ou fallback IP
[ ] hermes-api rebind sur IP ZeroTier
[ ] ORS accessible via ZeroTier
[ ] Tests depuis 4G

Phase 4 — Veille/WoL
[ ] wol.service actif (déjà phase 0)
[ ] Réveil depuis box FAI OK
[ ] Veille manuelle systemctl suspend OK
[ ] D1 tranché (détection inactivité)
[ ] Redémarrage services après réveil OK

Phase 5 — Validation
[ ] free -h au repos (~3.7 Go available)
[ ] Test dataset ad hoc (fusion PACA+Italie)
[ ] Test cycle complet M1 (POST → poll → route → GPX)

Phase 6 — Post-traitement (si décidé)
[ ] D3 tranché (pipeline GPX)
[ ] D4 tranché (PostGIS)
[ ] Protocole M1↔hermes défini
[ ] Test sur trace réelle PACA (~140 km)
```

---

## 10. Annexes — Commandes utiles

```bash
# ORS
sudo systemctl start|stop|restart|status ors@paca.service
sudo journalctl -u ors@paca.service -f
sudo journalctl -u ors@paca.service -p err
curl -s http://127.0.0.1:8002/ors/v2/health
sudo ss -tlnp | grep 8002

# Contrôleur
sudo systemctl start|stop|restart|status hermes-api.service
sudo journalctl -u hermes-api.service -f
curl -s http://127.0.0.1:9000/api/v1/health
sudo ss -tlnp | grep 9000

# Mémoire et disque
free -h
sudo du -sh /srv/hermes/datasets/*/graphs/ /srv/hermes/datasets/*/elevation_cache/

# Datasets
ls -1 /srv/hermes/datasets/
cat /srv/hermes/datasets/<id>/manifest.json
tail -n 100 /srv/hermes/logs/<id>.log

# Osmium
osmium merge <pbf1> <pbf2> -o <merged.pbf>
osmium extract --bbox lon_min,lat_min,lon_max,lat_max -o <out.pbf> <src.pbf>
osmium tags-filter <pbf> w/tunnel=yes -o <tunnels.pbf>

# ZeroTier
sudo zerotier-cli info
sudo zerotier-cli listnetworks
sudo zerotier-cli join <NETWORK_ID>

# WoL / veille
wakeonlan <MAC_eth0>
systemctl suspend
sudo /bin/systemctl poweroff    # extinction réelle (contourne le wrapper)

# Extinction réelle (chemin absolu, non intercepté)
sudo /bin/systemctl poweroff
```

---

## 11. Synthèse

> La réinstallation complète de `hermes` se fait en **4 phases exécutables** (0→4) : socle système (comptes, arborescence, swap, WoL, wrappers), ORS natif (Java 17 + `ors.jar` + PBF PACA + build ~698 s + service systemd), contrôleur FastAPI (compte `hermes-api`, sudoers restrictif, venv, routes `/datasets` et `/instances`), ZeroTier (accès distant privé). Les phases 5 et 6 valident la chaîne et optionnellement le post-traitement. Les décisions structurantes (T1-T8, D5=FastAPI, activation post-build) sont figées ; D1, D2, D3, D4, D6, D7 restent à trancher selon l'usage.

**Version** : 1.0 — 4 novembre 2026 — à ajuster après chaque réinstallation.