================================================================================
RÉFÉRENCE TECHNIQUE — SERVEUR `hermes`
Serveur OSM local, Mac mini 2012 — Ubuntu 24.04.5, ORS natif, sans Docker
Version 1.6 — 5 novembre 2026
================================================================================

Changements v1.6 (par rapport à v1.5) :
  - Phase 5 réalisée et validée le 5 novembre 2026 : tests de charge,
    build multi-régions, routage transfrontalier, cycle client M1 simulé,
    tests dégradés.
  - Configuration unifiée : /etc/hermes/idle.conf → /etc/hermes/hermes.conf
    (T35). Trois paramètres : IDLE_GRACE_MINUTES, BUILD_TIMEOUT_S, ORS_JAVA_XMX.
  - ORS : heap porté à -Xmx4g (T39), profils réduits à driving-car +
    cycling-road (T36), logs/ dans le dataset (T38).
  - ors@.service : EnvironmentFile, SuccessExitStatus=143 (T41),
    StartLimitBurst=5 / StartLimitIntervalSec=300 (T42).
  - hermes-idle-check.sh : logger la cause du skip (T33), logger la
    décision de veille + exit 0 explicite (T43).
  - hermes-api : _wait_ready robuste (3 confirmations, T37), validation
    PBF en amont dans create_dataset (T44).
  - Décisions T29–T49 ajoutées.
  - regions.json étendu (italy-nord-ovest), champ `poly` prévu (T34).

Changements v1.5 (par rapport à v1.4) :
  - Phase 4 réalisée et validée le 5 novembre 2026.
  - Correction des noms d'interfaces réseau : enp1s0f0, wlp2s0b1.
  - Timer systemd, script idle-check, /etc/hermes/idle.conf.
  - Middleware FastAPI et endpoint /ping.
  - Décisions T23–T28.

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
  - Génération de datasets ad hoc (mono- ou multi-régions)
  - Gestion des instances ORS
  - Mise en veille automatique et réveil WoL (Phase 4)
  - Validation charge / robustesse (Phase 5)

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
  Python           : python3 + python3-venv (3.12.3)
  Autres           : osmium-tool, acl, logrotate, zerotier-one 1.16.2,
                     psutil 7.2.2 (dans le venv hermes-api), jq

2.3 Comptes et groupes
  Compte admin     : jmbaubet
  Compte service   : ors, hermes-api
  Groupes          : hermes-datasets, systemd-journal

2.4 Configuration unifiée (T35)
  Fichier          : /etc/hermes/hermes.conf
  Format           : KEY=VALUE (shell-compatible)
  Variables        :
    IDLE_GRACE_MINUTES = 15
    BUILD_TIMEOUT_S    = 2700   (45 min)
    ORS_JAVA_XMX       = -Xmx4g
  Consommateurs    :
    - hermes-idle-check.sh (source)
    - hermes-api/app/config.py (parseur)
    - ors@.service (EnvironmentFile)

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
  État             : Fonctionnel (S3), testé en Phase 5 (5.4)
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
(Inchangé v1.5)

  Java heap        : -Xmx4g (T39)
  Profils actifs   : driving-car, cycling-road (T36)
                     (cycling-regular retiré : inutile pour le cas d'usage)
  maximum_distance : limite ORS par défaut 100 km (code 2004 au-delà)
                   Conservée telle quelle (T40 fermée, sans objet).
                   M1 découpe en segments ≤ 50 km (T47).

================================================================================
5. DATASETS ET RÉGIONS
================================================================================

5.1 regions.json
  Chemin           : /srv/hermes/pbf/regions.json
  Format           : { "<clé>": { "bbox": [minLon, minLat, maxLon, maxLat],
                                  "pbf": "<fichier local>",
                                  "poly": "<fichier .poly> (optionnel, T34)" } }
  Régions indexées : provence-alpes-cote-dazur (avec poly),
                     italy-nord-ovest (avec poly)
  Rôle             : résolution bbox → liste de régions (mode bbox de POST /datasets),
                     contours GeoJSON (GET /api/v1/regions, T48)
  Note             : les builds avec `regions: [...]` ne lisent PAS regions.json,
                     seuls les PBF sur disque sont vérifiés.

5.2 Contours de région (T34 + T48, réalisés le 5 nov. 2026)
  Champ            : "poly": "<fichier .poly>" (optionnel)
  Source           : Geofabrik publie un .poly à côté de chaque .osm.pbf
                     (sauf PACA : pas publié → fallback bbox, T49)
  Usage            : affichage des régions sur carte dans l'app M1
  Endpoint         : GET /api/v1/regions (T48) → GeoJSON Polygon
  État actuel      : italy-nord-ovest.poly (16 Ko, contour réel)
                     provence-alpes-cote-d-azur.poly (15 Ko, contour réel)

5.3 Datasets de production
  provence-alpes-cote-dazur  : 1,7 Go, ready
  test-paca-italy-nord-ovest : 3,76 Go, ready (multi-régions, Phase 5)

================================================================================
6. CONTRÔLEUR API
================================================================================

6.1 Rôle et mode de déclenchement
  FastAPI, orchestrateur des datasets. Utilise systemctl pour ORS.

6.2 Port, préfixe et bind
  Port contrôleur  : 9000
  Bind             : 10.15.58.131:9000 (override systemd, T21)
  Préfixe          : /api/v1
  Port ORS         : 8002

6.3 Routes
  - GET  /api/v1/ping                          (T26)
  - GET  /api/v1/datasets
  - GET  /api/v1/datasets/{id}
  - POST /api/v1/datasets
  - DELETE /api/v1/datasets/{id}
  - GET  /api/v1/regions                       (T48)
  - GET  /api/v1/instances
  - POST /api/v1/instances/{id}/start
  - POST /api/v1/instances/{id}/stop

6.4 Technologie
  Python 3.12 + FastAPI + uvicorn (venv /opt/hermes-api/venv)

6.5 Comportement POST /datasets
  1. Validation payload (regions XOR bbox)        → 400 si invalide
  2. Résolution régions (resolve_regions)
  3. Validation présence PBF (T44)                → 400 si manquant
  4. Vérification build en cours (409)
  5. Création manifest + tâche de fond
  6. Retour 202 {id, status: preparing}

6.6 Comportement build (prepare_dataset)
  1. stop_all_ors()
  2. osmium merge (timeout OSMIUM_MERGE_TIMEOUT_S = 10 min)
  3. Écriture ors-config.yml (port 8002, 2 profils, T36)
  4. Création graphs/, elevation_cache/, logs/ (T38, chmod 2770)
  5. systemctl start ors@{id}
  6. _wait_ready (T37) : 3 confirmations @3 s + abandon si is-failed
  7. status=ready (ou failed + last_log_tail)

6.7 Build lock (T25)
  Fichier          : /run/hermes-api/build.lock
  Posé par         : _run_prepare (main.py), try/finally
  Rôle             : empêche la mise en veille pendant un build
  Preuve Phase 5   : 4 ticks `cause: build-lock` journalisés

6.8 Middleware /ping
  Touche /run/hermes-api/last-activity à chaque requête HTTP.
  Permet le keep-alive client (30 s côté app M1).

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

7.7.2 ors@.service (v1.6)
  [Unit]
  Description=OpenRouteService (dataset %i)
  After=network.target
  StartLimitIntervalSec=300          # T42
  StartLimitBurst=5                  # T42

  [Service]
  Type=simple
  User=ors
  Group=ors
  WorkingDirectory=/srv/hermes/datasets/%i
  EnvironmentFile=/etc/hermes/hermes.conf   # T35
  ExecStart=/usr/bin/java $ORS_JAVA_XMX -jar /srv/hermes/ors.jar /srv/hermes/datasets/%i/ors-config.yml
  Restart=on-failure
  RestartSec=10
  SuccessExitStatus=143              # T41

  # Durcissement
  NoNewPrivileges=yes
  ProtectSystem=strict
  ProtectHome=yes
  PrivateTmp=yes
  ReadWritePaths=/srv/hermes/datasets/%i/graphs \
                 /srv/hermes/datasets/%i/elevation_cache \
                 /srv/hermes/datasets/%i/logs   # T38
  ProtectKernelTunables=yes
  ProtectKernelModules=yes
  ProtectControlGroups=yes
  RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
  RestrictNamespaces=yes
  LockPersonality=yes
  RestrictRealtime=yes
  RestrictSUIDSGID=yes
  SystemCallArchitectures=native
  CapabilityBoundingSet=

  # MemoryDenyWriteExecute laissé à no (défaut) : JIT JVM.

7.7.3 logrotate
  (Inchangé v1.5)

================================================================================
8. VEILLE, RÉVEIL, DISPONIBILITÉ (Phase 4 + Phase 5)
================================================================================

8.1 Mécanisme de veille automatique
  Timer            : hermes-idle.timer (toutes les 5 min)
  Script           : /opt/hermes-api/scripts/hermes-idle-check.sh
  Config           : /etc/hermes/hermes.conf (T35, ex-idle.conf)
  Variables        : IDLE_GRACE_MINUTES=15

8.2 Signaux d'activité (multi-signaux, T23)
  - Ping API (GET /api/v1/ping, 30s côté client)
  - Sessions SSH actives (who -s)
  - Connexions établies (8002, 9000)
  - Build lock (/run/hermes-api/build.lock)

8.3 Journalisation du script idle (T33, T43)
  - Cause du skip : logger -t hermes-idle "Activité détectée (cause: <X>)"
                    X ∈ {build-lock, ssh, connection}
  - Décision veille : logger -t hermes-idle "Inactivité dépassée (Ns). Mise en veille."
  - exit 0 explicite en fin de script (T43) → évite failed cosmétique
  - Consultable via : journalctl -t hermes-idle

8.4 Réveil et Reprise
  WoL              : Box FAI (Bouygues) relaie la trame (port 9).
  Drop-in Reçue    : /etc/systemd/system/systemd-suspend.service.d/hermes-resume.conf
                     (ExecStartPost=/bin/sh -c 'touch /run/hermes-api/last-activity')
  Temps de reprise : ~50 s (Phase 4), ~1min52s mesuré en 5.4
  ORS après réveil : pas de redémarrage auto (S3 préserve l'état).
                     Si instance stoppée avant veille → reste stoppée.
                     C'est au client M1 de faire POST /instances/{id}/start.

8.5 Restart ORS (T46, post-Phase 5)
  PACA (2 profils) : ~70 s avant ready après systemctl restart.
  À prévoir côté app M1 : patience 1-2 min ou bouton « rechargement en cours ».

================================================================================
9. CONVENTIONS AVEC L'APP M1
================================================================================
  Document d'interface : ~/notes/hermes-api-contract.md
  URLs : http://10.15.58.131:8002/... et :9000/api/v1/...
  WoL  : UDP port 9 vers 87.91.31.205 (MAC 68:5b:35:a8:5c:65)

9.1 Découpage côté M1 (T47)
  - maximum_distance = 100 km par défaut (inchangé)
  - M1 découpe en segments ≤ 50 km entre waypoints
  - Concaténation (distance, durée, ascent/descent, coords) côté M1
  - Garde-fou : un segment > 100 km (bug de découpage) renvoie
    code 2004, ce qui rend le bug visible immédiatement.
  
9.2 Cycle de vie typique
  1. GET  /api/v1/ping (toutes les 30s, keep-alive)
  2. POST /api/v1/datasets {name, regions}    → 202
  3. GET  /api/v1/datasets/{id} (polling)     → status=ready
  4. POST /api/v1/instances/{id}/start        → 200 starting
  5. Attente santé ORS ~15-70 s selon dataset
  6. POST /ors/v2/directions/{profile}
  7. POST /api/v1/instances/{id}/stop         → 200 stopped
  8. (optionnel) inactivité → veille auto après 15 min
  9. (réveil) WoL UDP/9 vers box FAI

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
Phase 0 ✅
Phase 1 ✅
Phase 2 ✅
Phase 3 ✅
Phase 4 ✅ (5 nov. 2026)
Phase 5 ✅ (5 nov. 2026) — tests de charge et validation
Phase 6 ⏸️ (post-traitement, si décidé)

================================================================================
12. ANNEXES
================================================================================
A. Commandes utiles (hermes.conf, hermes-idle, WoL, journalctl -t hermes-idle).

================================================================================
13. DÉCISIONS TECHNIQUES PRISES
================================================================================
(T1 à T28 identiques v1.5)

T29. Test 5.3 : PACA + Italie Nord-Ouest, route transfrontalière.
T30. Seuils Phase 5 : swap ≤ 200 Mo, MemAvailable ≥ 1 Go (ORS chargé),
     p95 routage ≤ 3 s, reprise WoL ≤ 60 s.
T31. Tests dégradés : région inconnue, PBF invalide, restart ORS,
     absence de lock résiduel.
T32. Charge ORS : 3 clients × 30 requêtes directions (amendée).
T33. Logger la cause du skip idle (build-lock / ssh / connection).
T34. Champ `poly` optionnel dans regions.json (contours réels Geofabrik),
     pour affichage cartographique côté app M1. ✅ Réalisée (T48).
T35. Configuration unifiée /etc/hermes/hermes.conf
     (IDLE_GRACE_MINUTES, BUILD_TIMEOUT_S, ORS_JAVA_XMX).
     Lue par bash (source), Python (parseur), systemd (EnvironmentFile).
T36. Profils ORS = driving-car + cycling-road uniquement.
     cycling-regular retiré (inutile pour le cas d'usage, coûteux en RAM).
T37. _wait_ready : 3 confirmations consécutives @3 s de (health ready
     + systemd is-active), abandon immédiat si is-failed.
     Corrige le faux positif ready observé en 5.3 V1.
T38. Création de logs/ dans le dataset root + ajout à ReadWritePaths
     avant start ORS. Élimine les erreurs Log4j2 « Unable to create file ».
T39. ORS_JAVA_XMX = -Xmx4g (au lieu de -Xmx3g).
     Nécessaire pour 2 profils vélo sur dataset multi-régions (943 Mo PBF).
T40. ❌ Fermée (sans objet) le 5 nov. 2026 — voir T47.
T41. SuccessExitStatus=143 dans ors@.service.
     SIGTERM (arrêt volontaire) ne doit pas être vu comme failed.
T42. StartLimitBurst=5 / StartLimitIntervalSec=300 dans ors@.service.
     Borne les boucles de crash (observé 5.3 V1).
T43. logger + exit 0 explicite dans hermes-idle-check.sh.
     Trace la décision de veille + évite failed cosmétique.
T44. Validation présence PBF dans create_dataset (main.py).
     Retourne 400 immédiat au lieu de 202 + failed en arrière-plan.
T45. Correction du script client test_cycle_m1.py (bug last_alive).
     ⏸ post-Phase 5 (test seulement, cycle validé manuellement).
T46. Documentation de la reprise ORS post-restart (~70 s) pour app M1.
     ⏸ doc.
T47. Découpage côté M1 : segments ≤ 50 km, ORS maximum_distance
     conservé à 100 km (garde-fou). Ferme T40 (sans objet).
T48. Endpoint GET /api/v1/regions (GeoJSON Polygon par région).
     Convertit .poly → GeoJSON (module poly.py), fallback bbox.
T49. ✅ Fermée le 5 nov. 2026 — .poly PACA trouvé sur Geofabrik
     (URL avec "d-" : provence-alpes-cote-d-azur.poly). Les deux
     régions ont maintenant un contour réel (T48).

================================================================================
FIN DU DOCUMENT
Version 1.6 — 5 novembre 2026
================================================================================