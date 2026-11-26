#!/bin/bash
# hermes-idle-check.sh
# Vérifie l'inactivité de hermes et déclenche la veille si nécessaire.

CONF="/etc/hermes/hermes.conf"
STATE_DIR="/run/hermes-api"
LAST_ACTIVITY="$STATE_DIR/last-activity"
BUILD_LOCK="$STATE_DIR/build.lock"
AUX_LOCK="$STATE_DIR/aux-prepare.lock"   # ← AJOUT (Phase E)
DOWNLOAD_LOCK="$STATE_DIR/download.lock" # ← AJOUT (T58 : téléchargement Geofabrik)
DRY_RUN=0
IGNORE_SSH=0
IGNORE_CONN=0
IGNORE_AUX=0                             # ← AJOUT (Phase E)
IGNORE_DOWNLOAD=0                        # ← AJOUT (T58)

# Analyse des arguments
for arg in "$@"; do
    case $arg in
        --dry-run) DRY_RUN=1 ;;
        --ignore-ssh) IGNORE_SSH=1 ;;
        --ignore-conn) IGNORE_CONN=1 ;;
        --ignore-aux) IGNORE_AUX=1 ;;     # ← AJOUT (Phase E)
        --ignore-download) IGNORE_DOWNLOAD=1 ;;  # ← AJOUT (T58)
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
CAUSE=""

# Signal 1a: Build ORS en cours ?
if [ -f "$BUILD_LOCK" ]; then
    ACTIVITY=1
    CAUSE="build-lock"
fi

# Signal 1b: Préparation aux en cours ? (Phase E)
# Un map_matching_2 --prepare peut durer 5-15 min. Sans ce signal,
# la veille se déclencherait en plein --prepare et corromprait mm/.
if [ "$IGNORE_AUX" -eq 0 ] && [ -f "$AUX_LOCK" ]; then
    ACTIVITY=1
    [ -z "$CAUSE" ] && CAUSE="aux-prepare-lock"
fi

# Signal 1c: Téléchargement Geofabrik en cours ? (T58)
# Un PBF de plusieurs centaines de Mo peut durer > IDLE_GRACE_MINUTES.
# Sans ce verrou, l'hôte se suspendrait au milieu du transfert.
if [ "$IGNORE_DOWNLOAD" -eq 0 ] && [ -f "$DOWNLOAD_LOCK" ]; then
    ACTIVITY=1
    [ -z "$CAUSE" ] && CAUSE="download-lock"
fi

# Signal 2: Sessions SSH actives ?
if [ "$IGNORE_SSH" -eq 0 ] && [ -n "$(who -s)" ]; then
    ACTIVITY=1
    [ -z "$CAUSE" ] && CAUSE="ssh"
fi

# Signal 3: Connexions établies sur ORS (8002) ou API (9000) ?
if [ "$IGNORE_CONN" -eq 0 ] && [ -n "$(ss -Htn state established '( sport = :8002 or sport = :9000 )' 2>/dev/null)" ]; then
    ACTIVITY=1
    [ -z "$CAUSE" ] && CAUSE="connection"
fi

# Si une activité "temps réel" est détectée, mettre à jour le timestamp
if [ "$ACTIVITY" -eq 1 ]; then
    touch "$LAST_ACTIVITY"
    if [ "$DRY_RUN" -eq 1 ]; then
        echo "[DRY-RUN] Activité détectée (cause: ${CAUSE:-inconnue}). last-activity mis à jour."
    else
        logger -t hermes-idle "Activité détectée (cause: ${CAUSE:-inconnue}). Skip veille."
    fi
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
        logger -t hermes-idle "Inactivité dépassée ($DIFF s). Mise en veille."
        systemctl suspend
    fi
else
    [ "$DRY_RUN" -eq 1 ] && echo "[DRY-RUN] Actif. Inactif depuis $DIFF s (seuil: $GRACE_SECONDS s). Pas de veille."
fi

# T43 : forcer exit 0 pour éviter un "failed" cosmétique quand
# la dernière expression est fausse (DRY_RUN=0 et pas de veille).
exit 0

