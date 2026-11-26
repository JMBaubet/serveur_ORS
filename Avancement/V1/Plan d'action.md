# Plan d'installation, de configuration et de développement — Serveur `hermes`

> **Version** 1.0 — 4 novembre 2026
> **Objet** : plan d'action pour finaliser `hermes` après la phase de préparation système déjà réalisée (Ubuntu 24.04.5, réseau, WoL, clavier Bluetooth).
> **Référence** : `hermes-reference.md` v1.0 — document de référence technique.
> **Périmètre** : installation d'ORS, création du compte de service, protection contre l'arrêt accidentel, développement du contrôleur API, accès distant, veille, tests.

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

**Objectif** : sécuriser le système et préparer l'environnement avant l'installation d'ORS.

### 0.1 Créer le compte de service dédié à ORS

ORS ne doit **jamais** tourner sous `root` ni sous le compte administrateur. Un compte système dédié, sans shell interactif et sans privilèges, est créé pour l'occasion.

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin ors
```

Vérifications :

```bash
id ors                                    # doit montrer un compte système
groups ors                                # ne doit PAS contenir sudo, adm, etc.
sudo grep -i ors /etc/passwd /etc/shadow  # shell = /usr/sbin/nologin
```

Le compte `ors` :
- n'a **pas** de home,
- n'a **pas** de shell interactif,
- n'est **pas** membre de `sudo`,
- n'a **pas** d'accès SSH (déjà bloqué par le `sshd_config` global).

### 0.2 Attribuer la propriété des fichiers à `ors`

Tout ce qui concerne ORS (binaire, configs, graphes, caches, logs) appartient à `ors:ors`.

```bash
sudo mkdir -p /srv/hermes/{pbf,datasets,logs}
sudo chown -R ors:ors /srv/hermes
sudo chmod 750 /srv/hermes
sudo chmod 750 /srv/hermes/{pbf,datasets,logs}
```

Le compte administrateur conserve l'accès via `sudo` si nécessaire.

### 0.3 Installer `mbpfan` (contrôle ventilateur)

Le Mac mini 2012 chauffe facilement ; `mbpfan` régule les ventilateurs selon la température réelle du CPU.

```bash
sudo apt install mbpfan
sudo systemctl enable --now mbpfan
```

Vérifications :

```bash
systemctl status mbpfan
sensors                                    # si lm-sensors est installé
```

### 0.4 Vérifier le swap et `swappiness`

Le swap de 8 Go doit être actif et persistant. `swappiness` bas pour éviter de swapper inutilement.

```bash
swapon --show                              # doit montrer 8 Go
cat /proc/sys/vm/swappiness                # 10–20 recommandé
```

Si `swappiness` est à la valeur par défaut (60), ajuster :

```bash
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-swappiness.conf
sudo sysctl --system
```

### 0.5 Solidifier la connexion automatique du clavier Bluetooth

Le clavier est déjà appairé, mais la reconnexion au démarrage n'est pas garantie. Vérifier :

```bash
bluetoothctl info <MAC_DU_CLAVIER>         # Paired: yes, Bonded: yes, Trusted: yes
```

Tester après un redémarrage complet : le clavier doit se reconnecter sans intervention.

Si ce n'est pas le cas, vérifier que `bluetooth.service` est activé et que le module `btusb` est chargé au démarrage.

### 0.6 Mettre en place la protection contre l'arrêt accidentel

Le WoL ne fonctionne **qu'en S3**, pas en S5. Un `shutdown` ou `poweroff` accidentel rend `hermes` injoignable jusqu'à une intervention physique. Il faut donc rediriger les commandes d'extinction vers une mise en veille.

#### 0.6.1 Créer le wrapper `shutdown`

```bash
sudo tee /usr/local/sbin/shutdown > /dev/null <<'EOF'
#!/bin/bash
logger -t shutdown-wrapper "shutdown appelé — redirection vers systemctl suspend"
/bin/systemctl suspend
EOF
sudo chmod 755 /usr/local/sbin/shutdown
```

#### 0.6.2 Créer les wrappers `poweroff` et `halt`

```bash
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

sudo chmod 755 /usr/local/sbin/poweroff /usr/local/sbin/halt
```

#### 0.6.3 S'assurer que `/usr/local/sbin` est prioritaire dans le `PATH`

Vérifier le `PATH` par défaut du compte admin :

```bash
echo $PATH                                 # /usr/local/sbin doit apparaître avant /usr/sbin
```

Si ce n'est pas le cas, éditer `/etc/environment` ou `~/.bashrc` pour placer `/usr/local/sbin` en tête.

#### 0.6.4 Ajuster `secure_path` dans `/etc/sudoers`

Le compte admin utilise `sudo`, qui réinitialise le `PATH` avec `secure_path`. Pour que le wrapper soit pris en compte dans les commandes `sudo shutdown`, ajouter `/usr/local/sbin` en tête :

```bash
sudo visudo
```

Modifier la ligne `Defaults secure_path=` pour placer `/usr/local/sbin` en premier.

#### 0.6.5 Documenter l'extinction réelle

Pour une extinction véritable (maintenance, arrêt prolongé), utiliser explicitement :

```bash
sudo /bin/systemctl poweroff
```

Cette commande n'est **pas** interceptée par le wrapper (chemin absolu), elle éteint réellement la machine.

À noter dans `~/notes/hermes.md`.

### 0.7 Documenter les URLs et IP

Créer `~/notes/hermes.md` avec :

```markdown
# hermes — notes d'accès

## Réseau local
- eth0 (WoL)       : 192.168.1.210/24
- wlan0 (principal): 192.168.1.211/24
- Passerelle       : 192.168.1.254
- DNS              : 192.168.1.254, 1.1.1.1

## ZeroTier
- Network ID       : <à compléter>
- IP ZeroTier      : <à compléter>
- Nom DNS          : hermes (si brique DNS installée)

## Services
- ORS              : http://hermes:8002/ors/v2/...
- Contrôleur API   : http://hermes:9000/api/v1/...

## Réveil
- WoL depuis la box FAI : <procédure>
- Extinction réelle      : sudo /bin/systemctl poweroff
```

---

## Phase 1 — Installation d'ORS sous le compte de service

**Objectif** : ORS fonctionnel, tournant sous le compte `ors`, pour la région PACA.

### 1.1 Installer Java 17

```bash
sudo apt update
sudo apt install openjdk-17-jre-headless
java -version                              # doit afficher 17.x
```

### 1.2 Télécharger `ors.jar`

Récupérer la dernière release stable depuis GitHub (page `GIScience/openrouteservice`), puis :

```bash
sudo mv ors.jar /srv/hermes/ors.jar
sudo chown ors:ors /srv/hermes/ors.jar
sudo chmod 750 /srv/hermes/ors.jar
```

### 1.3 Télécharger un premier PBF (PACA)

Depuis Geofabrik (extrait régional), placer le fichier dans `/srv/hermes/pbf/` :

```bash
sudo -u ors wget -O /srv/hermes/pbf/paca.osm.pbf <URL_Geofabrik_PACA>
sudo -u ors ls -lh /srv/hermes/pbf/
```

### 1.4 Créer la configuration ORS

Créer `/srv/hermes/datasets/paca/ors-config.yml` en s'appuyant sur le modèle officiel ORS, avec au minimum :

- les 3 profils : `driving-car`, `cycling-regular`, `cycling-road` ;
- `elevation: true` ;
- le chemin vers `elevation_cache` ;
- le chemin vers le `.osm.pbf` ;
- `REBUILD_GRAPHS=True` pour le premier lancement.

Propriétaire : `ors:ors`, permissions `640`.

### 1.5 Créer le service systemd pour ORS

Un service systemd par dataset régional, pour permettre au contrôleur de piloter ORS via `systemctl`.

Fichier `/etc/systemd/system/ors@paca.service` :

```ini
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
```

Activation :

```bash
sudo systemctl daemon-reload
sudo systemctl enable ors@paca.service
```

### 1.6 Première préparation du graphe

Lancer une première fois avec `REBUILD_GRAPHS=True` (via le service ou manuellement sous `ors`) :

```bash
sudo systemctl start ors@paca.service
sudo journalctl -u ors@paca.service -f
```

Surveiller les logs jusqu'à la confirmation de construction du graphe (`Graphs built successfully` ou équivalent).

### 1.7 Repasser `REBUILD_GRAPHS=False`

Éditer `ors-config.yml`, repasser `REBUILD_GRAPHS=False`, puis :

```bash
sudo systemctl restart ors@paca.service
```

### 1.8 Validation

Tester un routage simple avec altimétrie :

```bash
curl http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
  -H 'Content-Type: application/json' \
  -d '{"coordinates":[[5.42,43.61],[5.20,43.95]],"elevation":true}'
```

Vérifier la présence du profil altimétrique dans la réponse.

---

## Phase 2 — Développement du contrôleur API

**Objectif** : l'app M1 peut piloter ORS et les datasets via une API HTTP.

### 2.1 Choisir la technologie (Décision D5)

Trancher entre Python/FastAPI, Flask, Node/Express, selon la familiarité avec l'écosystème de l'app M1.

### 2.2 Créer un compte de service pour le contrôleur

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin hermes-api
```

Le contrôleur tourne sous `hermes-api`, pas sous `root`.

### 2.3 Accorder au contrôleur les droits minimaux sur `systemctl`

Le contrôleur doit pouvoir démarrer et arrêter ORS. Une règle `sudoers` restrictive est nécessaire.

Fichier `/etc/sudoers.d/hermes-api` :

```
hermes-api ALL=(root) NOPASSWD: /bin/systemctl start ors@*, /bin/systemctl stop ors@*, /bin/systemctl status ors@*, /bin/systemctl restart ors@*
```

Vérifier :

```bash
sudo visudo -c
sudo -u hermes-api sudo systemctl status ors@paca.service
```

Alternative plus propre (mais plus complexe) : piloter systemd via D-Bus, sans `sudo`.

### 2.4 Implémenter les routes

Routes à implémenter (spécification détaillée en section 6.3 et 6.4 de `hermes-reference.md`) :

**Datasets :**
- `POST /api/v1/datasets`
- `GET /api/v1/datasets`
- `GET /api/v1/datasets/{id}`
- `DELETE /api/v1/datasets/{id}`

**Instances :**
- `POST /api/v1/instances/{id}/start`
- `POST /api/v1/instances/{id}/stop`
- `GET /api/v1/instances`

### 2.5 Créer le service systemd pour le contrôleur

Fichier `/etc/systemd/system/hermes-api.service` :

```ini
[Unit]
Description=hermes — contrôleur API
After=network.target

[Service]
Type=simple
User=hermes-api
Group=hermes-api
WorkingDirectory=/srv/hermes/controller
ExecStart=/usr/bin/python3 /srv/hermes/controller/main.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Activer :

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now hermes-api.service
```

### 2.6 Écoute sur l'interface ZeroTier uniquement

Le contrôleur doit écouter sur l'IP ZeroTier (et non `0.0.0.0`), pour ne pas être accessible depuis le LAN en clair.

---

## Phase 3 — ZeroTier et accès distant

**Objectif** : `hermes` accessible depuis l'extérieur via ZeroTier uniquement.

### 3.1 Installer ZeroTier

```bash
curl -s https://install.zerotier.com | sudo bash
```

### 3.2 Rejoindre le réseau

```bash
sudo zerotier-cli join <NETWORK_ID>
```

### 3.3 Autoriser le nœud dans ZeroTier Central

Depuis l'interface web ZeroTier Central : autoriser le nœud de `hermes`.

### 3.4 Activer la gestion du DNS

```bash
sudo zerotier-cli set <NETWORK_ID> allowDNS=1
```

### 3.5 Installer la brique DNS (Décision D6)

Le DNS managé ZeroTier n'est pas natif sur Linux. Choisir :

- `zerotier-systemd-manager` (recommandé, simple)
- `zeronsd` (serveur DNS dédié)
- `zerotier-resolved` (script Python)
- Fallback : IP ZeroTier directe (pas de DNS)

### 3.6 Vérifier que les services n'écoutent pas sur `0.0.0.0`

```bash
sudo ss -tlnp | grep -E '8002|9000'
```

Les services doivent écouter sur l'IP ZeroTier et/ou `127.0.0.1`, jamais sur `0.0.0.0` sauf décision explicite.

### 3.7 Tester depuis 4G

Depuis un appareil mobile connecté au réseau ZeroTier, en 4G :

```bash
curl http://hermes:8002/ors/v2/health
curl http://hermes:9000/api/v1/datasets
```

### 3.8 Compléter `~/notes/hermes.md`

Ajouter les URLs testées et les procédures d'invitation/révocation des membres ZeroTier.

---

## Phase 4 — Veille et réveil

**Objectif** : `hermes` s'endort après inactivité et se réveille depuis la box FAI.

### 4.1 Configurer la mise en veille automatique (Décision D1)

Trancher :
- le délai d'inactivité (20 min, 30 min, 1 h) ;
- la méthode de détection (`ActiveConnection` sur 8002 + 9000, ou script personnalisé).

Mettre en place un timer systemd ou un script `autosuspend` selon le choix.

### 4.2 Vérifier le wrapper `shutdown` → `suspend`

Tester :

```bash
shutdown -h now
```

La machine doit se mettre en veille S3, pas s'éteindre.

### 4.3 Tester le réveil WoL depuis la box FAI

Depuis l'interface de la box, envoyer le magic packet. Vérifier que `hermes` sort de veille en ~10 s.

### 4.4 Vérifier le redémarrage automatique des services

Après réveil, `ors@paca.service` et `hermes-api.service` doivent être actifs (grâce à `systemctl enable`).

```bash
systemctl status ors@paca.service hermes-api.service
```

---

## Phase 5 — Tests de charge et validation

**Objectif** : valider que la chaîne tient en mémoire et que les cycles de vie fonctionnent.

### 5.1 Test mémoire au repos

```bash
free -h
htop                                       # surveiller la consommation
```

Vérifier qu'on reste sous ~2 Go utilisés (Ubuntu + contrôleur, ORS non chargé).

### 5.2 Test mémoire avec ORS chargé

Démarrer ORS, lancer une requête, surveiller :

```bash
systemctl start ors@paca.service
htop
```

ORS doit rester sous `-Xmx3g` (~3 Go max), le système sous ~6 Go utilisés.

### 5.3 Test dataset ad hoc

1. Arrêter ORS.
2. Fusionner PACA + Italie Nord via Osmium.
3. Préparer le graphe du dataset fusionné.
4. Redémarrer ORS sur ce dataset.
5. Tester une requête transfrontalière.

### 5.4 Test de cycle complet depuis l'app M1

Depuis l'app M1 :
- demander la création d'un dataset ad hoc ;
- suivre `GET /api/v1/datasets/{id}` jusqu'à `status="ready"` ;
- lancer `POST /api/v1/instances/{id}/start` ;
- exécuter une requête de routage.

---

## Phase 6 — Post-traitement (si décidé)

**Objectif** : implémenter le protocole communes + tunnels, une fois D3 et D4 tranchées.

### 6.1 Trancher D3 (pipeline GPX) et D4 (PostGIS)

Voir section 10 de `hermes-reference.md`.

### 6.2 Implémenter le protocole avec l'app M1

Deux options :
- **Reste côté M1** : l'app M1 reçoit les `osmid` d'ORS et croise localement.
- **Déporté sur `hermes`** : un endpoint `POST /api/v1/analyze` reçoit une trace GPX et renvoie communes + tunnels.

### 6.3 Tester sur une trace réelle

Trace de ~140 km en PACA, avec au moins un tunnel. Valider :
- la liste des communes traversées ;
- la liste des tunnels empruntés ;
- le profil altimétrique.

---

## Récapitulatif des éléments sensibles

| Élément | Phase | Statut |
|---|---|---|
| Compte de service `ors` (sans sudo, sans SSH) | 0.1 | À faire |
| Propriété des fichiers `/srv/hermes/` | 0.2 | À faire |
| `mbpfan` (ventilateur) | 0.3 | À faire |
| Swap / `swappiness` | 0.4 | À vérifier |
| Connexion auto clavier Bluetooth | 0.5 | À vérifier |
| Wrapper `shutdown` → `suspend` | 0.6 | À faire |
| Wrappers `poweroff` / `halt` → `suspend` | 0.6 | À faire |
| `secure_path` dans `/etc/sudoers` | 0.6 | À faire |
| Documentation `~/notes/hermes.md` | 0.7 + 3.8 | À faire |
| Service systemd `ors@paca.service` | 1.5 | À faire |
| Compte de service `hermes-api` | 2.2 | À faire |
| Règle `sudoers` restrictive pour `hermes-api` | 2.3 | À faire |
| Service systemd `hermes-api.service` | 2.5 | À faire |
| Écoute sur interface ZeroTier uniquement | 2.6 + 3.6 | À faire |
| Brique DNS ZeroTier (D6) | 3.5 | À trancher |
| Détection d'inactivité (D1) | 4.1 | À trancher |
| Tests de charge mémoire | 5.1 + 5.2 | À faire |
| Test dataset ad hoc | 5.3 | À faire |
| Post-traitement communes + tunnels (D3, D4) | 6 | À trancher |

---

*Plan généré le 4 novembre 2026 — à ajuster après chaque phase selon les mesures réelles du matériel.*