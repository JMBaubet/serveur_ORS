# Chronologie — Création d'un nouveau dataset sur `hermes`

> Document de travail — 4 novembre 2026
> Complément à `hermes-reference.md` v1.1, §5.4, §9.2 et annexe C.
> Objet : décrire pas à pas le cycle de vie d'une requête `POST /api/v1/datasets`,
> avec l'état d'ORS, du port 8002, du manifest et des fichiers à chaque instant.

---

## 1. Acteurs et ressources

| Acteur | Rôle |
|---|---|
| **M1** | App cliente. Envoie la demande, poll, puis route. |
| **Contrôleur** (`hermes-api`, :9000) | Orchestrateur. Prend la requête, exécute les commandes système, met à jour le manifest. |
| **systemd** | Gère le cycle de vie des `ors@<dataset>.service`. |
| **ORS** (`ors.jar`, :8002) | Construit le graphe si `graphs/` vide, sinon charge et sert. |
| **Osmium** | Fusionne ou extrait les `.osm.pbf`. |
| **Filesystem** (`/srv/hermes/datasets/<id>/`) | Config, `graphs/`, `elevation_cache/`, `manifest.json`, logs. |

**Contraintes invariantes**
- Une seule instance ORS active à la fois (RAM 8 Go, §4.3).
- Un seul processus sur le port 8002 à tout instant (T1).
- Le build ORS dure ~698 s pour PACA ; le reload ~30–60 s.

---

## 2. Vue d'ensemble — séquence nominale

```mermaid
sequenceDiagram
    autonumber
    participant M1 as App M1
    participant C as Contrôleur<br/>(:9000)
    participant SD as systemd
    participant O as ORS<br/>(:8002)
    participant OS as Osmium
    participant FS as Filesystem<br/>/srv/hermes/datasets/

    Note over O,FS: État initial : ors@paca ACTIVE<br/>port 8002 occupé (mode service)<br/>dataset paca = "ready"

    M1->>C: POST /api/v1/datasets<br/>{bbox | regions}
    C-->>M1: 202 Accepted<br/>{id: "ds-xxx", status: "preparing"}

    Note over C,SD: Étape A — libérer la RAM et le port
    C->>SD: systemctl stop ors@paca
    SD->>O: SIGTERM
    O-->>SD: arrêt propre
    Note over O: port 8002 LIBRE

    Note over C,OS: Étape B — préparer le PBF source
    C->>OS: osmium merge / extract
    OS->>FS: écrit <new-id>.osm.pbf
    Note over O: port 8002 toujours LIBRE

    Note over C,FS: Étape C — créer le dossier dataset
    C->>FS: mkdir datasets/<new-id>/
    C->>FS: écrit ors-config.yml<br/>(server.port: 8002,<br/>source_file: <new-id>.osm.pbf)
    C->>FS: mkdir graphs/   (VIDE → déclenche build)
    C->>FS: écrit manifest.json<br/>{status: "preparing"}

    Note over C,O: Étape D — déclencher le build
    C->>SD: systemctl start ors@<new-id>
    SD->>O: java -jar ors.jar ...<br/>(graphs/ vide → mode build)
    Note over O: port 8002 OCCUPÉ<br/>mode BUILD (ne route pas)<br/>durée ~698 s

    Note over M1: Étape E — M1 poll en parallèle
    loop polling
        M1->>C: GET /api/v1/datasets/<new-id>
        C-->>M1: status: "preparing"
    end

    Note over O: Fin du build
    O->>O: bascule AUTO en mode service
    O-->>O: /ors/v2/health → {"status":"ready"}
    Note over O: port 8002 OCCUPÉ<br/>mode SERVICE (route)<br/>graphe chargé en RAM

    Note over C,FS: Étape F — finaliser le manifest
    C->>FS: manifest.json<br/>{status: "ready"}

    M1->>C: GET /api/v1/datasets/<new-id>
    C-->>M1: status: "ready"

    Note over M1,O: Étape G — routage direct
    M1->>O: POST /ors/v2/directions/{profile}/geojson
    O-->>M1: GeoJSON (avec altimétrie)

    Note over O,FS: État final : ors@<new-id> ACTIVE<br/>paca reste ARRÊTÉE<br/>dataset <new-id> = "ready" + chargé
```

---

## 3. État du port 8002 à chaque instant

```mermaid
stateDiagram-v2
    [*] --> Libre : démarrage serveur
    Libre --> Service_paca : systemctl start ors@paca
    Service_paca --> Libre : systemctl stop ors@paca<br/>(étape A)
    Libre --> Libre_osmium : osmium merge/extract<br/>(étape B, ne touche pas 8002)
    Libre_osmium --> Libre : PBF prêt
    Libre --> Build : systemctl start ors@<new-id><br/>(étape D, graphs/ vide)
    Build --> Service_new : build terminé (~698 s)<br/>bascule auto
    Service_new --> Libre : systemctl stop ors@<new-id><br/>(seulement si bascule manuelle<br/>ou échec — PAS dans le nominal)
    Service_new --> [*] : usage normal

    state Libre {
        [*] : connexion refusée sur :8002
    }
    state Service_paca {
        [*] : /ors/v2/health → ready<br/>routage actif (dataset paca)
    }
    state Build {
        [*] : /ors/v2/health → pas de réponse<br/>routage indisponible
    }
    state Service_new {
        [*] : /ors/v2/health → ready<br/>routage actif (nouveau dataset)
    }
```

---

## 4. Cycle de vie du `manifest.json`

```mermaid
stateDiagram-v2
    [*] --> Absent : pas de dossier
    Absent --> Preparing : mkdir + écriture manifest<br/>(étape C)
    Preparing --> Ready : build OK + health ready<br/>(étape F)
    Preparing --> Failed : build échoue<br/>ou timeout
    Ready --> [*] : DELETE /datasets/<id>
    Failed --> [*] : DELETE /datasets/<id>
    Ready --> Preparing : rebuild forcé<br/>(graphs/ vidé manuellement)

    state Preparing {
        [*] : status: "preparing"<br/>GET renvoie "preparing"
    }
    state Ready {
        [*] : status: "ready"<br/>GET renvoie "ready"<br/>instance chargée en RAM
    }
    state Failed {
        [*] : status: "failed"<br/>GET renvoie "failed"<br/>+ last_log_tail
    }
```

---

## 5. Logique du contrôleur (flowchart)

```mermaid
flowchart TD
    Start([POST /api/v1/datasets]) --> Parse[Valider entrée<br/>bbox ou régions]
    Parse -->|invalide| Err400[422 Unprocessable<br/>validation Pydantic]
    Parse -->|valide| GenID[Générer id<br/>ds-YYYYMMDD-regions]
    GenID --> Reply202[202 Accepted<br/>status: preparing]

    Reply202 --> StopOld{Instance active ?}
    StopOld -->|oui| CmdStop[systemctl stop ors@<actuel>]
    StopOld -->|non| Prep
    CmdStop --> Prep[osmium merge/extract<br/>→ PBF du nouveau dataset]

    Prep --> CreateFS[Créer datasets/<id>/<br/>config + graphs/ vide + manifest]
    CreateFS --> CmdStart[systemctl start ors@<id>]

    CmdStart --> PollLoop{Poller<br/>/ors/v2/health}
    PollLoop -->|pas ready| Wait[attendre 5-10 s]
    Wait --> TimeoutCheck{timeout<br/>dépassé ?}
    TimeoutCheck -->|non| PollLoop
    TimeoutCheck -->|oui| Fail[manifest: failed<br/>+ last_log_tail<br/>systemctl stop ors@<id>]

    PollLoop -->|ready| MarkReady[manifest: ready<br/>instance DÉJÀ active<br/>sert le routage]

    MarkReady --> End([fin nominale<br/>M1 route directement])
    Fail --> EndFail([fin en échec<br/>M1 peut DELETE et retenter])

    Err400 --> EndErr([fin en erreur])
```

---

## 6. Chronologie détaillée avec valeurs mesurées

| # | Instant | Action | État port 8002 | État ORS | État manifest |
|---|---|---|---|---|---|
| 0 | T+0 s | État initial | Occupé (paca) | `ors@paca` actif, sert | `paca` = ready |
| 1 | T+0 s | `POST /datasets` reçu | Occupé (paca) | inchangé | — |
| 2 | T+0 s | `202 Accepted` renvoyé à M1 | Occupé (paca) | inchangé | — |
| 3 | T+0 s | `systemctl stop ors@paca` | **Libre** | arrêté | `paca` = ready (mais instance arrêtée) |
| 4 | T+1 s | `osmium merge/extract` | Libre | — | — |
| 5 | T+~30 s* | PBF prêt | Libre | — | — |
| 6 | T+~31 s | `mkdir datasets/<id>/` + config + graphs/ vide | Libre | — | `preparing` |
| 7 | T+~31 s | `systemctl start ors@<id>` | **Occupé (build)** | `ors@<id>` en mode build | `preparing` |
| 8 | T+~31 s | build en cours | Occupé (build) | build, ne route pas | `preparing` |
| … | … | (polling M1 toutes les 5–10 s) | Occupé (build) | build | `preparing` |
| 9 | T+~729 s** | build terminé, bascule auto | **Occupé (service)** | `ors@<id>` sert le nouveau dataset | `preparing` |
| 10 | T+~730 s | contrôleur détecte `ready` | Occupé (service) | sert | **`ready`** |
| 11 | T+~730 s | M1 poll → `ready` | Occupé (service) | sert | `ready` |
| 12 | T+~731 s | M1 route | Occupé (service) | sert | `ready` |

\* durée `osmium merge`/`extract` pour PACA+Italie du Nord : **à mesurer en phase 5**.
\** durée build PACA mesurée : 698 s. Pour un dataset plus gros (PACA+Italie), à mesurer.

**Total nominal** : ~12 min (≈ 30 s Osmium + ~700 s build) — d'où le `202 Accepted` + polling obligatoire.

---

## 7. Cas d'échec et comportements attendus

```mermaid
flowchart TD
    subgraph Échec_A["Échec A — Osmium échoue"]
        A1[osmium merge/extract] -->|exit code ≠ 0| A2[manifest: failed]
        A2 --> A3[log complet dans /srv/hermes/logs/<id>.log]
        A3 --> A4[pas de systemctl start]
        A4 --> A5[M1 peut DELETE et retenter]
    end

    subgraph Échec_B["Échec B — ORS crash au build"]
        B1[systemctl start ors@<id>] -->|build crash| B2[Restart=on-failure<br/>relance auto<br/>RestartSec=10]
        B2 -->|échec répété| B3[manifest: failed]
        B3 --> B4[systemctl stop ors@<id>]
        B4 --> B5[port 8002 LIBRE]
    end

    subgraph Échec_C["Échec C — timeout de polling"]
        C1[polling /ors/v2/health] -->|timeout 30 min| C2[manifest: failed]
        C2 --> C3[systemctl stop ors@<id>]
        C3 --> C4[port 8002 LIBRE]
    end

    subgraph Échec_D["Échec D — M1 annule"]
        D1[DELETE /datasets/<id><br/>pendant preparing] --> D2[systemctl stop ors@<id>]
        D2 --> D3[rm -rf datasets/<id>/]
        D3 --> D4[port 8002 LIBRE]
    end
```

**Point à valider en phase 2** : que fait ORS si le build échoue ?
- Si ORS **sort en erreur** → `Restart=on-failure` le relance ; après N échecs, systemd le marque `failed` → le contrôleur voit `systemctl is-active` = `failed` et peut conclure.
- Si ORS **reste en vie** avec un graphe invalide → `/ors/v2/health` ne renverra jamais `ready` → seul le **timeout** de polling permet de conclure.

La doc ne tranche pas (§10 D1–D7 ne couvre pas ce point). **À tester empiriquement en phase 2** avant de figer le code du contrôleur.

---

## 8. Transition entre deux datasets (bascule manuelle)

Cas où M1 veut revenir à `paca` après avoir construit `ds-xxx` (les deux sont `ready` au sens manifest, mais un seul est chargé) :

```mermaid
sequenceDiagram
    autonumber
    participant M1
    participant C as Contrôleur
    participant SD as systemd
    participant O as ORS

    Note over O: ors@ds-xxx ACTIVE (charge ds-xxx)

    M1->>C: POST /api/v1/instances/ds-xxx/stop
    C->>SD: systemctl stop ors@ds-xxx
    Note over O: port 8002 LIBRE

    M1->>C: POST /api/v1/instances/paca/start
    C->>SD: systemctl start ors@paca
    SD->>O: java -jar (graphs/ peuplé → reload)
    Note over O: ~30-60 s de reload
    O-->>C: /ors/v2/health → ready
    C-->>M1: {status: "active", dataset: "paca"}

    M1->>O: routage sur paca
```

**Note** : `paca` n'a pas été reconstruit — son `graphs/` était déjà peuplé. Seul le **chargement en RAM** a eu lieu (~30–60 s), pas le build (698 s).

---

## 9. Ce qui reste à trancher (phase 2)

| Point | Impact | Réf. |
|---|---|---|
| ORS sort-il en erreur si le build échoue ? | Détermine si le contrôleur se base sur `systemctl is-active` ou sur un timeout de polling | §6 (à compléter) |
| Timeout de polling à retenir | Sécurité anti-blocage (ex. 30 min > 698 s) | à définir |
| Nettoyage auto en cas d'échec | `systemctl stop` + conserver le dossier pour diagnostic ? ou supprimer ? | à définir |
| `POST /instances/{id}/start` après build | No-op (instance déjà active) ou bascule si un autre dataset tourne | à définir |
| Fréquence de polling côté M1 | 5 s ? 10 s ? impact UX | côté M1 |
| Logs d'échec exposés | `last_log_tail` (déjà prévu §6.3) — combien de lignes ? | à définir |

---

## 10. Synthèse en une phrase

> Une requête `POST /api/v1/datasets` déclenche **un cycle en trois temps** : (A) arrêt de l'instance ORS en cours pour libérer RAM et port 8002, (B) préparation du PBF source par Osmium, (C) création du dossier dataset avec `graphs/` vide puis `systemctl start` — ORS construit alors le graphe (~700 s), bascule **automatiquement** en mode service à la fin, et le contrôleur marque le manifest `ready`. **L'instance reste active** : M1 route directement dessus sans étape supplémentaire. La seule bascule manuelle (`stop` puis `start` d'un autre dataset) coûte ~30–60 s de reload, pas un rebuild.