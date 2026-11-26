================================================================================
RÉFÉRENCE TECHNIQUE — SERVEUR `hermes`
Serveur OSM local, Mac mini 2012 — Ubuntu 24.04.5, ORS natif, sans Docker
Version 1.5 — 5 novembre 2026
================================================================================

Changements v1.5 (par rapport à v1.4) :
  - Phase 4 réalisée et validée le 5 novembre 2026 : mise en veille
    automatique, réveil WoL et reprise des services.
  - Correction des noms d'interfaces réseau : enp1s0f0, wlp2s0b1.
  - Ajout du timer systemd, du script idle-check, du fichier /etc/hermes/idle.conf.
  - Ajout du middleware FastAPI et de l'endpoint /ping.
  - Ajout des décisions T23–T28.
  - Plan d'action porté en v1.5.

Changements v1.4 (par rapport à v1.3) :
  - Phase 3 réalisée et validée : ZeroTier, accès distant.
  - Bascule du bind de hermes-api sur 10.15.58.131:9000 (T21).
  - D6 différée (T22).

================================================================================
1. CONTEXTE ET OBJECTIFS
================================================================================

`hermes` est un serveur backend dédié au traitement de traces GPX et au
routage vélo/automobile. Il fonctionne en réseau local et est accessible à
distance via un réseau ZeroTier privé, sans exposition publique sur Internet.

1.1 Ce que fait `hermes`
  - Routage vélo de route et automobile via ORS
  - Map-matching de traces GPS
  - Altimétrie native ORS
  - Génération de datasets ad hoc
  - Gestion des instances ORS
  - Mise en veille automatique et réveil WoL (Phase 4)

1.2 Ce que `hermes` ne fait pas
  - Aucune interface web (app M1 est le client)
  - Aucun post-traitement des communes/tunnels (D3)
  - Aucune exposition publique (ZeroTier)
  - Aucun conteneur Docker

================================================================================
2. MATÉRIEL ET SYSTÈME
================================================================================

2.1 Matériel
  Modèle           : Mac mini 2012, Intel Core i5 2,5 GHz
  RAM              : 8 Go
  Réseau           : Ethernet (enp1s0f0) + Wi-Fi (wlp2s0b1)

2.2 Système d'exploitation
  OS               : Ubuntu 24.04.5 Server
  Java             : openjdk 17.0.20.1
  Python           : python3 + python3-venv
  Autres           : osmium-tool, acl, logrotate, zerotier-one 1.16.2

2.3 Comptes et groupes
  Compte admin     : jmbaubet
  Compte service   : ors, hermes-api
  Groupes          : hermes-datasets, systemd-journal

================================================================================
3. RÉSEAU ET ACCÈS
================================================================================

3.1 Interfaces réseau
  enp1s0f0         : 192.168.1.210/24 (WoL, MAC 68:5b:35:a8:5c:65)
  wlp2s0b1         : 192.168.1.211/24 (Route par défaut)
  ZeroTier         : 10.15.58.131/24

3.2 Wake-on-LAN
  Interface        : enp1s0f0
  MAC              : 68:5b:35:a8:5c:65
  État             : Fonctionnel (S3)
  Mécanisme        : Box FAI Bouygues (IP publique 87.91.31.205)
                     Service WoL natif activé. Relais vers le LAN.
                     App M1 peut utiliser ce mécanisme (port UDP 9).

3.3 Accès distant (ZeroTier)
  Network ID       : 08752e18b13fb847
  IP hermes        : 10.15.58.131
  IP Mac M1        : 10.15.58.56
  IP PC Win        : 10.15.58.162

3.4 Pare-feu
  Aucun pare-feu local. Services sur ZeroTier ou 127.0.0.1.

================================================================================
4. MOTEUR DE ROUTAGE ORS
================================================================================
(Identique v1.4)

================================================================================
5. DATASETS ET RÉGIONS
================================================================================
(Identique v1.4)

================================================================================
6. CONTRÔLEUR API
================================================================================

6.1 Rôle et mode de déclenchement
  FastAPI, orchestrateur des datasets. Utilise systemctl pour ORS.

6.2 Port, préfixe et bind
  Port contrôleur  : 9000
  Bind             : 10.15.58.131:9000 (override systemd, T21)
  Port ORS         : 8002

6.3 Routes
  - GET /api/v1/ping (Nouveau, Phase 4, T26)
  - POST/GET/DELETE /api/v1/datasets
  - POST/GET /api/v1/instances

6.4 Technologie
  Python 3 + FastAPI + uvicorn.

6.9 Cycle de préparation
  Le contrôleur pose un lock (`/run/hermes-api/build.lock`) pendant le build
  pour empêcher la mise en veille automatique (T25).

================================================================================
7. SÉCURITÉ SYSTÈME
================================================================================

7.1 SSH : clés uniquement
7.2 Pare-feu : aucun
7.3 Mises à jour : manuelles
7.4 Comptes : root verrouillé
7.5 Clavier : Bluetooth
7.6 Permissions : groupe hermes-datasets + setgid
7.7 Durcissement systemd

7.7.1 hermes-api.service
  [Service]
  ...
  RuntimeDirectory=hermes-api
  ...
  Override (T21) : --host 10.15.58.131
  Middleware FastAPI : touche /run/hermes-api/last-activity à chaque requête.

7.7.2 ors@.service
  (Identique v1.4)
7.7.3 logrotate
  (Identique v1.4)

================================================================================
8. VEILLE, RÉVEIL, DISPONIBILITÉ (Phase 4)
================================================================================

8.1 Mécanisme de veille automatique
  Timer            : hermes-idle.timer (toutes les 5 min)
  Script           : /opt/hermes-api/scripts/hermes-idle-check.sh
  Config           : /etc/hermes/idle.conf (IDLE_GRACE_MINUTES=15)

8.2 Signaux d'activité
  - Ping API (GET /api/v1/ping, 30s)
  - Sessions SSH actives
  - Connexions établies (8002, 9000)
  - Build lock (/run/hermes-api/build.lock)

8.3 Réveil et Reprise
  WoL              : Box FAI (Bouygues) relaie la trame (port 9).
  Drop-in Reçue    : /etc/systemd/system/systemd-suspend.service.d/hermes-resume.conf
                     (ExecStartPost=/bin/sh -c 'touch /run/hermes-api/last-activity')
  Temps de reprise : ~50 secondes.
  ORS après réveil : `ready` en 10-30s (déjà chargé).

================================================================================
9. CONVENTIONS AVEC L'APP M1
================================================================================
  Document d'interface : ~/notes/hermes-api-contract.md
  URLs : http://10.15.58.131:8002/... et :9000/...
  WoL  : UDP port 9 vers 87.91.31.205 (MAC 68:5b:35:a8:5c:65)

================================================================================
10. DÉCISIONS DIFFÉRÉES
================================================================================
D1. ✅ Résolue le 5 nov. 2026 (Phase 4).
D2. Élévation (SRTM vs Copernicus).
D3. Pipeline GPX.
D4. PostGIS.
D5. ✅ Résolue (FastAPI).
D6. ⚠️ Différée (Fallback IP, T22).
D7. Rétention .osm.pbf.

================================================================================
11. PLAN D'INSTALLATION
================================================================================
Phase 0 ✅, Phase 1 ✅, Phase 2 ✅, Phase 3 ✅, Phase 4 ✅ (5 nov. 2026).
Phase 5 ⏸️, Phase 6 ⏸️.

================================================================================
12. ANNEXES
================================================================================
A. Commandes utiles (Ajout de hermes-idle et WoL).

================================================================================
13. DÉCISIONS TECHNIQUES PRISES
================================================================================
(T1 à T22 identiques)
T23. Méthode de détection d'inactivité (v1.5)
T24. Période de grâce paramétrable (v1.5)
T25. Build lock via RuntimeDirectory (v1.5)
T26. Ping applicatif trivial (v1.5)
T27. Document d'interface client (v1.5)
T28. Gestion du réveil et de la reprise (v1.5)

================================================================================
FIN DU DOCUMENT
Version 1.5 — 5 novembre 2026