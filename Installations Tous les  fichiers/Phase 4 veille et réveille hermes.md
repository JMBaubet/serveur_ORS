# Guide de réinstallation — Serveur `hermes` (Phase 4 & Accès)

Ce document détaille l'ensemble des configurations mises en place lors de cette session (Phase 4 : veille automatique, correction des interfaces réseau, accès local sécurisé via tunnel SSH, et automatisation Mac). 

Il suppose que les Phases 0 à 3 ont déjà été réalisées (ORS installé, contrôleur FastAPI opérationnel, ZeroTier configuré).

---

## 1. Vérification et correction des interfaces réseau

Les documents précédents mentionnaient `eth0` et `wlan0`. Sur Ubuntu 24.04 (noms prédictibles), les interfaces réelles sont `enp1s0f0` (Ethernet) et `wlp2s0b1` (Wi-Fi).

**Commandes de diagnostic :**
```bash
# Lister les interfaces et leurs adresses MAC
ip -br link show

# Vérifier que le Wake-on-LAN est bien supporté et activé sur l'Ethernet
sudo ethtool enp1s0f0 | grep -i wake-on
# Attendu : Supports Wake-on: pumbg / Wake-on: g
```

**Correction du service WoL (si nécessaire) :**
```bash
sudo tee /etc/systemd/system/wol.service > /dev/null << 'EOF'
[Unit]
Description=Enable Wake On Lan
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/sbin/ethtool --change enp1s0f0 wol g

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now wol.service
```

---

## 2. Mise en place de la veille automatique (Phase 4)

### 2.1. Fichier de configuration
Création du fichier qui définit le délai de grâce avant mise en veille.

```bash
sudo mkdir -p /etc/hermes
sudo tee /etc/hermes/idle.conf > /dev/null << 'EOF'
# Configuration du service de veille automatique de hermes
# Période de grâce avant mise en veille (en minutes, entre 1 et 120)
# Défaut : 15
IDLE_GRACE_MINUTES=15
EOF

sudo chown root:root /etc/hermes/idle.conf
sudo chmod 644 /etc/hermes/idle.conf
```

### 2.2. Script de détection d'inactivité
Ce script vérifie 4 signaux (SSH, connexions actives, lock de build, requêtes API) et suspend le serveur si aucune activité n'est détectée depuis le délai de grâce.

```bash
sudo mkdir -p /opt/hermes-api/scripts
sudo tee /opt/hermes-api/scripts/hermes-idle-check.sh > /dev/null << 'EOF'
#!/bin/bash
# hermes-idle-check.sh
# Vérifie l'inactivité de hermes et déclenche la veille si nécessaire.

CONF="/etc/hermes/idle.conf"
STATE_DIR="/run/hermes-api"
LAST_ACTIVITY="$STATE_DIR/last-activity"
BUILD_LOCK="$STATE_DIR/build.lock"
DRY_RUN=0
IGNORE_SSH=0
IGNORE_CONN=0

# Analyse des arguments
for arg in "$@"; do
    case $arg in
        --dry-run) DRY_RUN=1 ;;
        --ignore-ssh) IGNORE_SSH=1 ;;
        --ignore-conn) IGNORE_CONN=1 ;;
    esac
done

# 1. Charger la configuration
if [ -f "$CONF" ]; then
    source "$CONF"
fi

# Validation de la période de grâce
if ! [[ "$IDLE_GRACE_MINUTES" =~ ^[0-9]+$ ]] || [ "$IDLE_GRACE_MINUTES" -lt 1 ] || [ "$IDLE_GRACE_MINUTES" -gt 120 ]; then
    echo "ATTENTION: IDLE_GRACE_MINUTES invalide ('$IDLE_GRACE_MINUTES'). Utilisation de 15."
    IDLE_GRACE_MINUTES=15
fi
GRACE_SECONDS=$((IDLE_GRACE_MINUTES * 60))

# 2. S'assurer que le dossier d'état existe
mkdir -p "$STATE_DIR"

# 3. Vérifier les signaux d'activité
ACTIVITY=0

# Signal 1: Build en cours ?
if [ -f "$BUILD_LOCK" ]; then
    ACTIVITY=1
fi

# Signal 2: Sessions SSH actives ?
if [ "$IGNORE_SSH" -eq 0 ] && [ -n "$(who -s)" ]; then
    ACTIVITY=1
fi

# Signal 3: Connexions établies sur ORS (8002) ou API (9000) ?
if [ "$IGNORE_CONN" -eq 0 ] && [ -n "$(ss -Htn state established '( sport = :8002 or sport = :9000 )' 2>/dev/null)" ]; then
    ACTIVITY=1
fi

# Si une activité "temps réel" est détectée, mettre à jour le timestamp
if [ "$ACTIVITY" -eq 1 ]; then
    touch "$LAST_ACTIVITY"
    [ "$DRY_RUN" -eq 1 ] && echo "[DRY-RUN] Activité détectée (SSH, connexion ou build). last-activity mis à jour."
    exit 0
fi

# 4. Vérifier le timestamp de dernière activité (Signal 4: ping/requêtes API)
if [ ! -f "$LAST_ACTIVITY" ]; then
    touch "$LAST_ACTIVITY"
    echo "Création initiale de $LAST_ACTIVITY"
    exit 0
fi

NOW=$(date +%s)
LAST_MOD=$(stat -c %Y "$LAST_ACTIVITY")
DIFF=$((NOW - LAST_MOD))

# 5. Mise en veille si inactif
if [ "$DIFF" -ge "$GRACE_SECONDS" ]; then
    if [ "$DRY_RUN" -eq 1 ]; then
        echo "[DRY-RUN] Inactif depuis $DIFF s (seuil: $GRACE_SECONDS s). systemctl suspend SERAIT exécuté."
    else
        echo "Inactivité dépassée ($DIFF s). Mise en veille..."
        systemctl suspend
    fi
else
    [ "$DRY_RUN" -eq 1 ] && echo "[DRY-RUN] Actif. Inactif depuis $DIFF s (seuil: $GRACE_SECONDS s). Pas de veille."
fi
EOF

sudo chmod 755 /opt/hermes-api/scripts/hermes-idle-check.sh
```

### 2.3. Unités systemd (Service et Timer)
Le timer exécute le script toutes les 5 minutes.

```bash
# Service
sudo tee /etc/systemd/system/hermes-idle.service > /dev/null << 'EOF'
[Unit]
Description=Hermes Idle Check
After=network.target

[Service]
Type=oneshot
ExecStart=/opt/hermes-api/scripts/hermes-idle-check.sh
EOF

# Timer
sudo tee /etc/systemd/system/hermes-idle.timer > /dev/null << 'EOF'
[Unit]
Description=Run Hermes Idle Check every 5 minutes

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min
AccuracySec=1s
Unit=hermes-idle.service

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now hermes-idle.timer
```

### 2.4. Drop-in de réveil (T28)
Empêche le serveur de se remettre en veille immédiatement après un réveil, en mettant à jour le fichier `last-activity`.

```bash
sudo mkdir -p /etc/systemd/system/systemd-suspend.service.d
sudo tee /etc/systemd/system/systemd-suspend.service.d/hermes-resume.conf > /dev/null << 'EOF'
[Service]
ExecStartPost=/bin/sh -c 'mkdir -p /run/hermes-api && touch /run/hermes-api/last-activity'
EOF

sudo systemctl daemon-reload
```

---

## 3. Modification du contrôleur FastAPI (Backend)

### 3.1. Mise à jour de l'override systemd
Ajout de `RuntimeDirectory` pour que l'API puisse créer `/run/hermes-api/` et y stocker `last-activity` et `build.lock`. L'API reste en écoute stricte sur ZeroTier (`10.15.58.131`).

```bash
sudo tee /etc/systemd/system/hermes-api.service.d/override.conf > /dev/null << 'EOF'
[Service]
ExecStart=
ExecStart=/opt/hermes-api/venv/bin/uvicorn app.main:app --host 10.15.58.131 --port 9000
RuntimeDirectory=hermes-api
EOF

sudo systemctl daemon-reload
sudo systemctl restart hermes-api
```

### 3.2. Modification du code Python (`main.py`)
Le fichier `/opt/hermes-api/app/main.py` doit être mis à jour pour intégrer :
1. Le middleware qui "touche" `last-activity` à chaque requête.
2. L'endpoint `/ping`.
3. Le verrou (`build.lock`) pendant les tâches de fond (build de datasets).

**Code complet de `main.py` à réinstaller :**
```python
"""Application FastAPI — routes /api/v1 (reference §6.3/6.4)."""
import asyncio
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request

from . import config, datasets, systemd
from .models import DatasetCreate

app = FastAPI(title="hermes API", version="0.1.0")

# Fichiers d'état pour le service de veille automatique (phase 4).
STATE_DIR = Path("/run/hermes-api")
LAST_ACTIVITY = STATE_DIR / "last-activity"
BUILD_LOCK = STATE_DIR / "build.lock"

# Tâches de fond du POST /datasets : références conservées pour éviter le GC.
_bg_tasks: set[asyncio.Task] = set()

@app.middleware("http")
async def update_last_activity(request: Request, call_next):
    """Met à jour /run/hermes-api/last-activity à chaque requête (phase 4)."""
    try:
        LAST_ACTIVITY.touch(exist_ok=True)
    except OSError:
        pass  # ne bloque jamais une requête pour ça
    return await call_next(request)

@app.get("/api/v1/ping")
async def ping():
    """Endpoint trivial pour le keep-alive côté client (phase 4)."""
    return {"status": "ok"}

async def _run_prepare(dataset_id: str, regions: list[str]) -> None:
    """Prépare un dataset en arrière-plan.
    Pose /run/hermes-api/build.lock pendant toute la durée du build pour
    que le script de veille ne suspende pas le serveur.
    """
    try:
        BUILD_LOCK.touch(exist_ok=True)
        await datasets.prepare_dataset(dataset_id, regions)
    except Exception:
        pass # déjà loggé + manifest mis à jour
    finally:
        try:
            BUILD_LOCK.unlink()
        except FileNotFoundError:
            pass

# --- Datasets ----------------------------------------------------------------
@app.get("/api/v1/datasets")
async def list_datasets():
    out = []
    if not config.DATASETS_DIR.exists():
        return out
    try:
        entries = sorted(config.DATASETS_DIR.iterdir())
    except PermissionError:
        return out
    for d in entries:
        try:
            if not d.is_dir():
                continue
            m = d / "manifest.json"
            if not m.exists():
                continue
            out.append(json.loads(m.read_text()))
        except (PermissionError, json.JSONDecodeError):
            continue
    return out

@app.get("/api/v1/datasets/{dataset_id}")
async def get_dataset(dataset_id: str):
    m = config.DATASETS_DIR / dataset_id / "manifest.json"
    try:
        if not m.exists():
            raise HTTPException(404, "dataset introuvable")
        data = json.loads(m.read_text())
    except PermissionError:
        raise HTTPException(403, "permissions insuffisantes sur ce dataset")
    if data.get("status") == "failed" and not data.get("last_log_tail"):
        data["last_log_tail"] = systemd.log_tail(dataset_id)
    return data

@app.post("/api/v1/datasets", status_code=202)
async def create_dataset(payload: DatasetCreate):
    in_progress = datasets.any_build_in_progress()
    if in_progress:
        raise HTTPException(409, f"build déjà en cours: {in_progress}")

    try:
        regions = datasets.resolve_regions(payload.regions, payload.bbox)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    slug = "-".join(regions)[:40]
    dataset_id = payload.name or f"ds-{ts}-{slug}"
    dataset_dir = config.DATASETS_DIR / dataset_id

    if dataset_dir.exists():
        raise HTTPException(409, f"dataset existe déjà: {dataset_id}")

    dataset_dir.mkdir(parents=True)
    manifest = {
        "id": dataset_id,
        "regions": regions,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "preparing",
        "size_bytes": 0,
        "ors_version": "9.9.0",
    }
    (dataset_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))

    task = asyncio.create_task(_run_prepare(dataset_id, regions))
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)

    return {"id": dataset_id, "status": "preparing"}

@app.delete("/api/v1/datasets/{dataset_id}", status_code=204)
async def delete_dataset(dataset_id: str):
    d = config.DATASETS_DIR / dataset_id
    if not d.exists():
        raise HTTPException(404, "dataset introuvable")
    if await systemd.is_running(dataset_id):
        await systemd.stop(dataset_id)
    shutil.rmtree(d)
    return None

# --- Instances ---------------------------------------------------------------
@app.get("/api/v1/instances")
async def list_instances():
    running = await systemd.list_running_ors()
    return [{"id": r, "status": "active"} for r in running]

@app.post("/api/v1/instances/{dataset_id}/start")
async def start_instance(dataset_id: str):
    d = config.DATASETS_DIR / dataset_id
    if not d.exists():
        raise HTTPException(404, "dataset introuvable")
    if not (d / "ors-config.yml").exists():
        raise HTTPException(409, "ors-config.yml manquant")
    await systemd.start(dataset_id)
    return {"id": dataset_id, "status": "starting"}

@app.post("/api/v1/instances/{dataset_id}/stop")
async def stop_instance(dataset_id: str):
    d = config.DATASETS_DIR / dataset_id
    if not d.exists():
        raise HTTPException(404, "dataset introuvable")
    await systemd.stop(dataset_id)
    return {"id": dataset_id, "status": "stopped"}
```
*(Après avoir modifié ce fichier, exécutez `sudo systemctl restart hermes-api`)*.

---

## 4. Accès local sécurisé (Depuis le Mac M1)

L'API n'écoute que sur l'IP ZeroTier (`10.15.58.131`). Pour des raisons de sécurité (aucun port exposé sur le LAN), l'accès local depuis le Mac se fait via un **tunnel SSH**.

**Depuis le terminal du Mac :**
```bash
ssh -L 9000:10.15.58.131:9000 jmbaubet@192.168.1.210
```
*(Laissez ce terminal ouvert en arrière-plan)*.
Ensuite, dans un autre terminal Mac (ou dans Safari) :
```bash
curl -s http://localhost:9000/api/v1/ping
# Attendu : {"status":"ok"}
```

---

## 5. Automatisation Mac (AppleScript)

Script complet pour créer une icône applicative qui réveille `hermes` via WoL, attend le démarrage, ouvre le tunnel SSH et lance Safari.

### 5.1. Prérequis (Clé SSH)
Pour que le script ne demande pas de mot de passe, configurez la clé SSH depuis le Mac :
```bash
ssh-keygen -t ed25519 -C "mac-m1"
ssh-copy-id jmbaubet@192.168.1.210
```

### 5.2. Le script AppleScript
Ouvrez **Script Editor**, collez ce code et exportez-le en tant qu'Application (`Hermes.app`).

```applescript
-- Configuration
set macAddress to "68:5b:35:a8:5c:65"
set wolIP to "87.91.31.205"
set hermesLAN to "192.168.1.210"
set remoteHost to "10.15.58.131"
set sshUser to "jmbaubet"
set localPort to "9000"
set tunnelCheck to "ssh -f -N -L " & localPort & ":" & remoteHost & ":" & localPort

-- Vérifier si le tunnel SSH est déjà actif
try
	do shell script "pgrep -f '" & tunnelCheck & "'"
	set tunnelIsOpen to true
on error
	set tunnelIsOpen to false
end try

if tunnelIsOpen then
	-- Si le tunnel est ouvert, on le ferme
	do shell script "pkill -f '" & tunnelCheck & "'"
	display notification "Tunnel SSH fermé." with title "Hermes"
else
	-- Si le tunnel est fermé, on lance la séquence complète
	
	-- 1. Envoi de la trame WOL (via Ruby, natif sur macOS)
	display notification "Envoi de la trame WOL..." with title "Hermes"
	try
		do shell script "ruby -e 'require \"socket\"; mac = ARGV[0].split(\":\").map(&:hex); packet = (\"\\xff\" * 6) + (mac.pack(\"C*\") * 16); udp = UDPSocket.new; udp.setsockopt(Socket::SOL_SOCKET, Socket::SO_BROADCAST, true); udp.send(packet, 0, ARGV[1], 9); udp.close' " & macAddress & " " & wolIP
	on error errMsg
		display dialog "Erreur WOL : " & errMsg
		return
	end try
	
	-- 2. Attente du réveil (Ping)
	display notification "Attente du réveil du serveur..." with title "Hermes"
	set maxAttempts to 30
	set serverUp to false
	repeat with i from 1 to maxAttempts
		try
			do shell script "ping -c 1 -W 1000 " & hermesLAN & " > /dev/null"
			set serverUp to true
			exit repeat
		on error
			delay 2
		end try
	end repeat
	
	if not serverUp then
		display dialog "Le serveur hermes n'a pas répondu au réveil après 60 secondes." buttons {"OK"} default button "OK" with icon stop
		return
	end if
	
	-- 3. Création du tunnel SSH en arrière-plan
	display notification "Création du tunnel SSH..." with title "Hermes"
	do shell script "ssh -f -N -L " & localPort & ":" & remoteHost & ":" & localPort & " " & sshUser & "@" & hermesLAN
	
	-- 4. Ouverture de Safari
	delay 2 -- Petit délai pour laisser le tunnel s'initialiser
	tell application "Safari"
		activate
		make new document with properties {URL:"http://localhost:" & localPort & "/docs"}
	end tell
end if
```