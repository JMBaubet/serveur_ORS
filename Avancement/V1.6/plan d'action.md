# Plan d'installation, de configuration et de développement — Serveur `hermes`

> **Version** 1.6 — 5 novembre 2026
> **Objet** : plan d'action pour finaliser `hermes`. Phases 0 à 5 réalisées ;
> phase 6 à venir.
> **Référence** : `ref_tech.md` v1.6
> **Périmètre** : installation d'ORS (fait), contrôleur API (fait),
> accès distant (fait), veille (fait), tests de charge et validation (fait).
> **Changements v1.6** : phase 5 intégralement réalisée (5.0–5.6). Ajout
> des décisions T29–T46. Configuration unifiée `/etc/hermes/hermes.conf`
> (T35). ORS porté à `-Xmx4g` (T39), profils réduits à driving-car +
> cycling-road (T36). `ors@.service` durci (T41, T42). `_wait_ready`
> robuste (T37). Validation PBF en amont (T44).
> **Changements v1.5** : phase 4 réalisée (veille auto, réveil WoL,
> reprise). Décisions T23–T28.
> **Changements v1.4** : phase 3 réalisée et validée (ZeroTier 1.16.2).
> D6 différée. Décisions T21–T22.

---

## Table des matières
1. Phase 0 — Finalisation du socle système
2. Phase 1 — Installation d'ORS sous le compte de service
3. Phase 2 — Développement du contrôleur API
4. Phase 3 — ZeroTier et accès distant
5. Phase 4 — Veille et réveil
6. Phase 5 — Tests de charge et validation
7. Phase 6 — Post-traitement (si décidé)
8. Récapitulatif des éléments sensibles
9. Notes de suivi

---

## Phase 0 — Finalisation du socle système
**Statut global** : ✅ Réalisé le 4 novembre 2026.

---

## Phase 1 — Installation d'ORS sous le compte de service
**Statut global** : ✅ Réalisée le 4 novembre 2026.

---

## Phase 2 — Développement du contrôleur API
**Statut global** : ✅ Réalisée et validée le 5 novembre 2026.
(Intègre l'ajout du RuntimeDirectory pour la phase 4)

---

## Phase 3 — ZeroTier et accès distant
**Statut** : ✅ Réalisée et validée le 5 novembre 2026.

---

## Phase 4 — Veille et réveil

**Statut** : ✅ **Réalisée et validée le 5 novembre 2026.**

**Objectif** : mettre en place la mise en veille automatique après
inactivité, configurer le réveil WoL, et garantir la reprise des services.

### 4.1 Trancher D1 et le périmètre de la veille
✅ **Réalisé.** Méthode multi-signaux (T23), grâce de 15 min (T24),
build lock (T25), ping (T26), document d'interface (T27), reprise (T28).

### 4.2 Vérifier le réveil depuis la box FAI
✅ **Réalisé.** WoL actif (`Wake-on: g`). Testé via app *Wake Me Up* en 4G.

### 4.3 Implémenter le mécanisme de veille automatique
✅ **Réalisé.** `/etc/hermes/idle.conf`, script `hermes-idle-check.sh`,
unités `hermes-idle.service` et `.timer`, drop-in `hermes-resume.conf`,
middleware FastAPI (`/ping`, `build.lock`).

### 4.4 Vérifier le redémarrage des services après réveil
✅ **Réalisé.** Test réel de veille et réveil. ORS et API `active` en
moins de 50 s. Cycle validé.

### 4.5 Documenter et clore la phase 4
✅ **Réalisé.** `~/notes/hermes-api-contract.md` créé. Mise à jour v1.5.
Correction `eth0` → `enp1s0f0`.

---

## Phase 5 — Tests de charge et validation

**Statut** : ✅ **Réalisée et validée le 5 novembre 2026.**

**Objectif** : valider la mémoire (baseline / ORS chargé / charge),
le build multi-régions, le routage transfrontalier, le cycle client M1
simulé, la veille + WoL, et la robustesse sur tests dégradés.

### 5.0 — Cadrage et préparation
✅ **Réalisé.**
- Diagnostic environnement : disque, outils, code relu
- T33 appliquée (log cause skip idle)
- Dossier de travail : `~/hermes-phase5/`
- Checklist 10/10 validée

### 5.1 — Baseline mémoire (ORS arrêté)
✅ **Réalisé.** RAM 632 Mo used, swap 0, Java absent.

### 5.2 — ORS chargé PACA + charge 3×30
✅ **Réalisé.** RAM 2047 Mo, Java RSS 1601 Mo max, **90/90 HTTP 200**,
**p95 = 50 ms** (seuil 3 s), throughput 90 req/s, swap 4 Ko.
**Découverte** : ORS rejette les routes > 100 km (code 2004) → T40.

### 5.3 — Dataset multi-régions PACA + Italie Nord-Ouest + build.lock
✅ **Réalisé (V2).**
- **V1 (3 profils, Xmx3g)** : échec documenté — OOM Java heap sur
  `cycling-road` (3,2 Go cumulés > 3 Go heap), boucle de crash systemd,
  `ready` prématuré. → Décisions correctives T35–T39.
- **V2 (2 profils, Xmx4g)** : succès. Build 26 min, 3,76 Go, Java RSS
  stable 4,65 Go, 2 profils chargés (driving-car 707 Mo + cycling-road
  874 Mo = 1,54 Go heap).
- **Preuve build.lock** : 4 ticks `cause: build-lock` journalisés.
- **Routage transfrontalier** : Menton→Ventimiglia (2 profils) et
  Sospel→Pigna (90 km, cols FR/IT) OK.

### 5.4 — Cycle client M1 simulé + veille + WoL
✅ **Réalisé (mode manuel).**
- Script `test_cycle_m1.py` sur Mac M1 (pas de SSH vers hermes)
- Ping, POST /datasets, polling (~26 min), start, route (31,2 km / 82 min),
  stop
- **Veille auto** : ~17 min après stop (grâce 15 + tick 5), S3 deep sleep,
  uptime préservé
- **WoL manuel** (app Wake Me Up) : réveil en ~1min52s
- Post-réveil : API OK, instances `[]` (conforme), ORS non redémarré
- Bug script (`last_alive`) : WoL non auto → T45 post-Phase 5

### 5.5 — Tests dégradés (T31)
✅ **Réalisé (4/4).**
- **5.5.1** Région inconnue → `failed` + lock nettoyé. Bug corrigé
  par **T44** (400 en amont au lieu de 202+failed)
- **5.5.2** Double build → 409 « build déjà en cours »
- **5.5.3** PBF tronqué → `failed` + osmium error, lock nettoyé
- **5.5.4** Restart ORS → ready ~70 s, routage OK

### 5.6 — Synthèse et clôture
✅ **Réalisé.** Rapport consolidé `~/hermes-phase5/RAPPORT.md` (~
210 lignes). Seuils T30 tous respectés. Décisions T29–T46 actées.

**Bugs corrigés pendant Phase 5** : T35, T36, T37, T38, T39, T41, T42,
T43, T44.

**Reportés post-Phase 5** : T34, T45, T46.

---

## Phase 6 — Post-traitement (si décidé)
**Statut** : ⏸️ Non démarrée. D3 et D4 à trancher.

---

## Récapitulatif des éléments sensibles

| Élément                                   | Phase | Statut          |     |
| ----------------------------------------- | ----- | --------------- | --- |
| Socle système (comptes, swap, WoL)        | 0     | ✅ Fait          |     |
| ORS installé + dataset PACA               | 1     | ✅ Fait          |     |
| Contrôleur FastAPI (`/api/v1/*`)          | 2     | ✅ Fait          |     |
| ZeroTier (10.15.58.131)                   | 3     | ✅ Fait          |     |
| Timer de veille (`hermes-idle`)           | 4.3   | ✅ Fait          |     |
| Réveil WoL (Box FAI)                      | 4.2   | ✅ Fait          |     |
| Script `hermes-idle-check.sh`             | 4.3   | ✅ Fait          |     |
| Endpoint `/ping`                          | 4.3   | ✅ Fait          |     |
| Build lock (`/run/hermes-api/build.lock`) | 4.3   | ✅ Fait          |     |
| Drop-in reprise (`hermes-resume.conf`)    | 4.3   | ✅ Fait          |     |
| Test cycle réel veille/réveil             | 4.4   | ✅ Fait          |     |
| Contrat d'interface client                | 4.5   | ✅ Fait          |     |
| Détection d'inactivité (D1)               | 4.1   | ✅ Résolue       |     |
| **Baseline mémoire (ORS arrêté)**         | 5.1   | ✅ Fait          |     |
| **Charge 3×30 (ORS PACA)**                | 5.2   | ✅ Fait          |     |
| **Dataset multi-régions PACA + IT**       | 5.3   | ✅ Fait          |     |
| **Routage transfrontalier**               | 5.3   | ✅ Fait          |     |
| **Cycle client M1 simulé**                | 5.4   | ✅ Fait (manuel) |     |
| **Tests dégradés T31**                    | 5.5   | ✅ Fait (4/4)    |     |
| **`/etc/hermes/hermes.conf` unifié**      | T35   | ✅ Fait          |     |
| **ORS 2 profils (car + road)**            | T36   | ✅ Fait          |     |
| **`_wait_ready` robuste**                 | T37   | ✅ Fait          |     |
| **`logs/` dataset + ReadWritePaths**      | T38   | ✅ Fait          |     |
| **`-Xmx4g`**                              | T39   | ✅ Fait          |     |
| **`SuccessExitStatus=143`**               | T41   | ✅ Fait          |     |
| **`StartLimitBurst=5`**                   | T42   | ✅ Fait          |     |
| **`logger` + `exit 0` idle**              | T43   | ✅ Fait          |     |
| **Validation PBF en amont**               | T44   | ✅ Fait          |     |
| **Champ `poly` (contours)**               | T34   | ⏸ post-Phase 5  |     |
| **`maximum_distance` (100 km)**           | T40   | ✅ Fermée (T47)  |     |
| **Fix script M1 (`last_alive`)**          | T45   | ⏸ post-Phase 5  |     |
| **Doc reprise ORS ~70 s**                 | T46   | ⏸ doc           |     |

---

## Notes de suivi (v1.6)

- **Chemin systemctl** : utiliser `/usr/bin/systemctl` partout.
- **Ordre de création des dossiers datasets** : `graphs/`,
  `elevation_cache/`, **`logs/`** avant le `systemctl start` (T38).
- **Pas de `sudo journalctl`** : lecture des logs via le groupe
  `systemd-journal`.
- **Noms d'interfaces** : `enp1s0f0` (Ethernet) et `wlp2s0b1` (Wi-Fi).
- **Veille automatique** : si le serveur ne doit pas s'endormir (build
  très long), un fichier `build.lock` est posé par l'API.
- **Réveil WoL** : nécessite la box Bouygues et l'app *Wake Me Up*
  (ou future intégration dans l'app M1).
- **Configuration unifiée** : `/etc/hermes/hermes.conf` lu par bash
  (source), Python (parseur), systemd (EnvironmentFile). Ne PAS éditer
  `idle.conf` (supprimé, backup `.bak-2026-11-05-1517`).
- **ORS multi-régions** : 2 profils max sur 943 Mo PBF avec `-Xmx4g`.
  Swap commence à bouger (~15 Mo) — surveiller si on ajoute une région.
- **Limite ORS 100 km** : conservée comme garde-fou. L'app M1
  découpe en segments ≤ 50 km et concatène (T47).
- **Restart ORS** : ~70 s avant `ready` sur PACA (2 profils). Prévoir
  côté app M1 (T46).
- **Journal idle** : `journalctl -t hermes-idle` pour la cause des
  skips (`build-lock`, `ssh`, `connection`) et des décisions de veille.
- **À reporter dans `ref_tech.md` v1.6** : fait.

---

*Plan v1.6 généré le 5 novembre 2026 — Phase 5 clôturée.*