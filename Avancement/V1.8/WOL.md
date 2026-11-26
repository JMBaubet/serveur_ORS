# Options Wake-on-LAN pour l'IHM `hermes admin`

> Date : 8 novembre 2026
> Contexte : ajouter un bouton « Réveiller hermes » dans l'IHM admin.
> Problème : le navigateur ne peut pas envoyer de paquet UDP directement.

---

## 1. Rappel — comment marche WoL

Un paquet WoL est un **paquet UDP sur le port 9**, contenant :

- **6 octets `0xFF`** (préambule)
- **16 répétitions de la MAC cible** (6 octets chacune)

Il est envoyé vers l'adresse de **broadcast** du réseau local, ou vers
l'IP publique de la box FAI (qui relaie vers le LAN). La carte réseau
de la machine en veille reste alimentée, écoute en permanence, et
réveille la machine dès qu'elle voit sa propre MAC.

### Serveur hermes — rappel

- MAC : `68:5b:35:a8:5c:65` (interface `enp1s0f0`)
- IP publique (Box Bouygues) : `87.91.31.205`, port 9/UDP
- État veille : S3 (deep sleep), carte réseau alimentée

---

## 2. Le problème fondamental — pas de socket dans le navigateur

Le sandbox JavaScript d'un navigateur (Safari, Chrome, Firefox)
n'expose **aucune API de socket brut**. On a :

- `fetch` → HTTP (TCP)
- `WebSocket` → TCP
- `WebRTC` → UDP mais pas de port arbitraire
- **Pas d'`UDP.send()` générique** → décision de sécurité des éditeurs

```mermaid
flowchart LR
    A["Page /admin/"]:::page
    B["Navigateur<br/>HTTPS / HTTP"]:::nav
    C["Serveur hermes<br/>IP 10.15.58.131:9000"]:::srv

    A -->|"fetch()"| B
    B -->|"HTTP/TCP"| C

    A -.->|"UDP/9 ?"| D["BLOQUÉ<br/>par sandbox JS"]:::blocked

    classDef page fill:#e3f0fb,stroke:#0060b0
    classDef nav fill:#fff3c4,stroke:#8a6d00
    classDef srv fill:#d4f4dd,stroke:#0a7a3b
    classDef blocked fill:#fde2e2,stroke:#b00020,stroke-dasharray: 4 4
```

**Conséquence** : la page `/admin/` ne peut **jamais** envoyer la
trame elle-même. Il faut un **relais** entre la page et la machine
cible. Trois options de relais, expliquées ci-dessous.

---

## 3. Les 3 options de relais

### Option A — Relais = hermes lui-même

Her­mes expose un endpoint `POST /api/v1/wake` qui envoie la trame.
La page appelle cet endpoint.

**Fonctionne seulement si `hermes-api` tourne déjà.**
Si le serveur est en veille S3, l'API est morte → l'endpoint répond
timeout → on ne peut pas réveiller. **Utile seulement pour réveiller
l'ORS** quand les services tournent encore mais que l'instance ORS
est arrêtée.

```mermaid
sequenceDiagram
    participant User as Admin
    participant Page as /admin/
    participant API as hermes-api
    participant Card as Carte réseau

    User->>Page: Clic « Réveiller »
    Page->>API: POST /api/v1/wake
    alt hermes-api UP
        API->>Card: UDP/9 vers MAC
        Card-->>API: OK
        API-->>Page: 200
    else hermes-api DOWN (veille S3)
        Page--xAPI: timeout
        Note over Page,API: Échec — le serveur dort
    end
```

**Verdict** : insuffisant seul, mais prépare l'app M1 future qui
pourra l'utiliser.

### Option B — Relais = un autre appareil du réseau

La page ne fait aucun envoi réseau. Elle affiche une **modale d'aide**
qui :

- Détecte que hermes est KO (ping `GET /api/v1/ping` en boucle, timeout 3 min)
- Affiche la MAC (saisie + sauvegarde `localStorage`)
- Propose un bouton **Copier** la MAC
- Rappelle la procédure pour l'app *Wake Me Up* (iPhone) ou un
  script WoL sur Mac M1 / PC Win

**Fonctionne toujours**, mais demande une action manuelle sur un
second appareil.

```mermaid
sequenceDiagram
    participant User as Admin (iPhone ou Mac)
    participant Page as /admin/
    participant Hermes as hermes (en veille S3)
    participant WakeApp as App Wake Me Up

    User->>Page: Clic « Réveiller »
    Page->>Page: ping × 3 (timeout 3 min)
    Page-->>User: Modale « hermes ne répond pas »
    Note over Page: Affiche MAC + bouton Copier
    User->>Page: Copier MAC
    User->>WakeApp: Coller MAC + Clic Réveiller
    WakeApp->>Hermes: UDP/9 broadcast
    Hermes->>Hermes: Réveil S3 → actif
    Page->>Hermes: ping en boucle
    Hermes-->>Page: 200 OK
    Page-->>User: hermes répond
```

**Verdict** : seul mécanisme qui marche quand hermes dort vraiment.

### Option C — Combiner A et B

La page tente d'abord **A** (endpoint `/wake`). Si timeout → bascule
automatique en **B** (modale d'aide).

```mermaid
sequenceDiagram
    participant User as Admin
    participant Page as /admin/
    participant API as hermes-api
    participant Card as Carte réseau
    participant WakeApp as App externe

    User->>Page: Clic « Réveiller »
    Page->>API: POST /api/v1/wake (timeout 2 s)
    alt hermes-api UP
        API->>Card: UDP/9
        Card-->>API: OK
        API-->>Page: 200
        Page-->>User: Réveil envoyé
    else hermes-api DOWN
        Page->>Page: bascule B
        Page-->>User: Modale aide + MAC
        User->>WakeApp: Réveil manuel
        WakeApp->>Card: UDP/9
        Card->>Card: Réveil S3
    end
```

**Verdict** : meilleure UX, prépare l'app M1, couvre tous les cas.

---

## 4. Les 3 options de stockage de la MAC

### A — `localStorage` seul

```mermaid
flowchart LR
    User["Admin saisit MAC"] --> LS["localStorage<br/>hermes_wol_mac"]
    LS --> Page["Page /admin/"]
```

- **Avantage** : zéro changement backend
- **Inconvénient** : à ressaisir si `localStorage` effacé / navigateur changé

### B — `hermes.conf` seul

```mermaid
flowchart LR
    Conf["/etc/hermes/hermes.conf<br/>WOL_MAC=68:5b:..."] --> API["hermes-api"]
    API --> Endpoint["POST /api/v1/wake"]
    Endpoint --> Card["Carte réseau"]
```

- **Avantage** : centralisé, une seule saisie pour tous
- **Inconvénient** : besoin de `sudo` + restart pour changer

### C — Les deux (défaut serveur + override navigateur)

```mermaid
flowchart LR
    Conf["hermes.conf<br/>WOL_MAC par défaut"] --> API["hermes-api"]
    API --> Endpoint["GET /api/v1/wol-config"]
    Endpoint --> Page["Page /admin/"]
    Page --> LS{"localStorage<br/>override ?"}
    LS -->|"Non"| Default["Utilise WOL_MAC serveur"]
    LS -->|"Oui"| Custom["Utilise MAC locale"]
```

- **Avantage** : fonctionne out-of-the-box (serveur configuré), modifiable localement
- **Inconvénient** : un peu plus de logique front

---

## 5. Récapitulatif

| Combinaison | Complexité | Marche quand hermes dort | Prêt pour app M1 future |
|---|---|---|---|
| A + `localStorage` | faible | ❌ | ✅ |
| B + `localStorage` | faible | ✅ | ❌ |
| **C + `hermes.conf` + `localStorage`** | moyenne | ✅ | ✅ |

**Recommandation** : **C + C** (combinaison la plus complète).

---

## 6. Ce que ça implique concrètement

Si **C + C** retenu, il faut :

1. `hermes.conf` : ajouter `WOL_MAC=68:5b:35:a8:5c:65` (1 ligne)
2. `config.py` : lire `WOL_MAC` (3 lignes)
3. `main.py` :
   - `GET /api/v1/wol-config` → renvoie `{mac: "..."}` (5 lignes)
   - `POST /api/v1/wake` → envoie UDP/9 (15 lignes)
4. `index.html` :
   - Bouton « Réveiller » dans la toolbar
   - Modale paramètres WoL (MAC + save localStorage)
   - Modale aide (instructions + bouton copier)
   - Détection ping KO → bascule B (20 lignes JS)
5. Doc : `hermes-api-contract.md` §1.8 nouveau (endpoints WoL)

Temps total estimé : ~1 h.