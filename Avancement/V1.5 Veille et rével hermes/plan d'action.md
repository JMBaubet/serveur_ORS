# Plan d'installation, de configuration et de développement — Serveur `hermes`

> **Version** 1.5 — 5 novembre 2026
> **Objet** : plan d'action pour finaliser `hermes`. Phases 0, 1, 2, 3 et 4
> réalisées ; phase 5 à venir.
> **Référence** : `ref_tech.md` v1.5
> **Périmètre** : installation d'ORS (fait), contrôleur API (fait),
> accès distant (fait), veille (fait), tests.
> **Changements v1.5** : phase 4 intégralement réalisée (veille auto,
> réveil WoL, reprise). Ajout des décisions T23–T28. Correction des noms
> d'interfaces réseau (`enp1s0f0`, `wlp2s0b1`).
> **Changements v1.4** : phase 3 intégralement réalisée et validée
> (ZeroTier 1.16.2). D6 différée. Décisions T21–T22.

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
✅ **Réalisé.** Méthode multi-signaux (T23), grâce de 15 min (T24), build lock (T25), ping (T26), document d'interface (T27), reprise (T28).

### 4.2 Vérifier le réveil depuis la box FAI
✅ **Réalisé.** Diagnostic de l'interface `enp1s0f0`. WoL actif (`Wake-on: g`). Réveil testé et validé via l'application *Wake Me Up* en 4G (Box Bouygues).

### 4.3 Implémenter le mécanisme de veille automatique
✅ **Réalisé.** 
- Fichier `/etc/hermes/idle.conf` (grâce 15 min).
- Script `/opt/hermes-api/scripts/hermes-idle-check.sh` (4 signaux).
- Unités `hermes-idle.service` et `.timer`.
- Drop-in `hermes-resume.conf` pour le réveil.
- Code FastAPI modifié (`RuntimeDirectory`, `/ping`, `build.lock`).

### 4.4 Vérifier le redémarrage des services après réveil
✅ **Réalisé.** Test réel de mise en veille (SSH coupé) et de réveil. Le drop-in a touché `last-activity` à 13:13:38. ORS et l'API étaient `active` en moins de 50 s. Cycle validé.

### 4.5 Documenter et clore la phase 4
✅ **Réalisé.** Création de `~/notes/hermes-api-contract.md`. Mise à jour des documents v1.5. Correction `eth0` → `enp1s0f0`.

---

## Phase 5 — Tests de charge et validation
**Statut** : ⏸️ Non démarrée.

*(Étapes 5.1 à 5.4 inchangées.)*

**Note v1.5** : les tests de cycle complet `test-paca` (2.9), `DELETE`
+ rename (2.10 + 2.18), accès distant ZeroTier (3.4) et le cycle de veille/réveil (4.4) couvrent déjà une partie des validations prévues. Restent à faire : tests mémoire en charge, test dataset ad hoc multi-régions, test cycle complet depuis l'app M1.

---

## Phase 6 — Post-traitement (si décidé)
**Statut** : ⏸️ Non démarrée. D3 et D4 à trancher.

---

## Récapitulatif des éléments sensibles

| Élément | Phase | Statut |
|---|---|---|
| ... (Phases 0, 1, 2, 3 inchangées) ... | | |
| Timer de veille (hermes-idle) | 4.3 | ✅ Fait |
| Réveil WoL (Box FAI) | 4.2 | ✅ Fait |
| Script /opt/hermes-api/scripts/... | 4.3 | ✅ Fait |
| Endpoint /ping | 4.3 | ✅ Fait |
| Build lock | 4.3 | ✅ Fait |
| Drop-in reprise | 4.3 | ✅ Fait |
| Test cycle réel veille/réveil | 4.4 | ✅ Fait |
| Contrat d'interface client | 4.5 | ✅ Fait |
| Détection d'inactivité (D1) | 4.1 | ✅ Résolue |
| Tests de charge mémoire | 5.1 + 5.2 | ⏸️ À faire |
| Test dataset ad hoc multi-régions | 5.3 | ⏸️ À faire |

---

## Notes de suivi (v1.5)

- **Chemin systemctl** : utiliser `/usr/bin/systemctl` partout.
- **Ordre de création des dossiers datasets** : `graphs/` et `elevation_cache/` avant le `systemctl start`.
- **Pas de `sudo journalctl`** : lecture des logs via le groupe `systemd-journal`.
- **Noms d'interfaces** : `enp1s0f0` (Ethernet) et `wlp2s0b1` (Wi-Fi). Mettre à jour partout où `eth0`/`wlan0` étaient utilisés.
- **Veille automatique** : si le serveur ne doit pas s'endormir (ex: build très long), un fichier `build.lock` est posé par l'API.
- **Réveil WoL** : nécessite la box Bouygues et l'app *Wake Me Up* (ou future intégration dans l'app M1).
- **À reporter dans `ref_tech.md` v1.5** : fait.

---

*Plan v1.5 généré le 5 novembre 2026 — à ajuster après chaque phase.*