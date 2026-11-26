# Bundle d'installation — Serveur Hermes V3.3

Ce bundle contient la documentation et les scripts pour réinstaller
**from scratch** le serveur `hermes` : Ubuntu Server 24.04.5, ORS 9.9.0,
contrôleur FastAPI `hermes-api`, IHM admin, accès privé Tailscale, veille
automatique, Wake-on-LAN et reprise après coupure secteur.

## Contenu

| Fichier | Rôle |
|---|---|
| `INSTALLATION_HERMES_V3.3.md` | Documentation complète V3.3 (phases, schémas Mermaid, annexes, résultats attendus) |
| `hermes-api-contract.md` | Contrat d’interface API v1.11 pour M1 et l’orchestrateur |
| `hermes-api-evolutions.md` | Évolutions v1.11 demandées par l’IHM et leur statut |
| `sequencement.md` | États des datasets, dataset servi, séquencement API et processus requis |
| `PROCEDURE_REPRISE_COUPURE.md` | Procédure de reprise électrique et test après coupure |
| `config/hermes.env.example` | Paramètres du site à copier vers `/etc/hermes/hermes.env` |
| `config/hermes.conf.template` | Configuration API/ORS/veille |
| `config/autoinstall.yaml.example` | `user-data` de la clé USB |
| `config/netplan.yaml.example` | Exemple de configuration réseau |
| `config/sshd_config.d/99-hermes-hardening.conf` | Durcissement SSH |
| `payload/README.md` | Mode d'emploi des payloads et de la clé USB |
| `payload/hermes-api-code.tar.gz` | Code applicatif propre (sans caches ni sauvegardes) |
| `payload/opt-hermes-api.tar.gz` | Snapshot `/opt/hermes-api` (sans `venv`) |
| `payload/etc-hermes.tar.gz` | `/etc/hermes` (généré avec sudo) |
| `payload/srv-hermes-config.tar.gz` | `/srv/hermes` sans artefacts (sudo) |
| `payload/system-extras.tar.gz` | Unités, sudoers, SSH, Netplan (sudo) |
| `payload/ors-jar.tar.gz`, `payload/map-matching-2.tar.gz` | Binaires hors ligne (sudo) |
| `payload/requirements.txt` | Dépendances Python figées |
| `scripts/00_preflight.sh` | Inventaire et vérifications (lecture seule) |
| `scripts/00b_mount_cidata.sh` | Monte la clé USB (`CIDATA` + sauvegarde) |
| `scripts/01_base_system.sh` | Base Ubuntu Server, paquets, sysctl, journald |
| `scripts/02_ssh_keyauth.sh` | Clé SSH, durcissement, suppression du mot de passe |
| `scripts/02b_power_recovery.sh` | Démarrage après retour secteur et `fsck.repair=yes` |
| `scripts/03_network_tailscale.sh` | Netplan, Wi-Fi optionnel, Tailscale |
| `scripts/04_users_permissions.sh` | Comptes de service, groupes, ACL, sudoers |
| `scripts/05_ors_service.sh` | `ors.jar` + template `ors@.service` |
| `scripts/06_hermes_api_admin.sh` | API, IHM admin, token, `map_matching_2` |
| `scripts/07_idle_wol.sh` | Veille, wrappers d'extinction, WoL |
| `scripts/08_datasets_monaco.sh` | Dataset Monaco de bout en bout |
| `scripts/09_validation.sh` | Validation finale et rapport |
| `scripts/10_backup.sh` | Sauvegarde minimale reproductible |
| `scripts/11_export_payloads.sh` | **Développement** : génère les `.tar` et met à jour le bundle |
| `scripts/12_restore_payloads.sh` | **Production** : restaure les `.tar` après la phase 4 |
| `scripts/lib/common.sh` | Fonctions partagées |

## Démarrage rapide

```bash
# 0. Sur le poste client : clé SSH + hash du mot de passe
ssh-keygen -t ed25519 -C "mac-hermes"
openssl passwd -6

# 1. Remplir config/autoinstall.yaml.example puis préparer la clé USB
#    (voir INSTALLATION_HERMES_V3.3.md §6)

# 2. Après le premier boot, se connecter en SSH (clé injectée)
ssh jmbaubet@192.168.1.210
# Si un mot de passe est demandé :
# ssh-copy-id -i ~/.ssh/id_ed25519.pub jmbaubet@192.168.1.210

# 3. Monter la clé USB, puis :
sudo mkdir -p /mnt/cidata
lsblk
sudo mount /dev/sdb4 /mnt/cidata
sudo mount /dev/sdb5 /mnt/cidata/backup
cd /mnt/cidata/backup/installation_v3/scripts
sudo ./00b_mount_cidata.sh --backup-device /dev/sdb5   # vérifie / complète
sudo ./00_preflight.sh
sudo ./01_base_system.sh          # crée hermes.env puis s'arrête
sudo vi /etc/hermes/hermes.env    # adapter le site
sudo ./01_base_system.sh          # crée aussi le squelette hermes.conf
sudo ./02_ssh_keyauth.sh
sudo ./02b_power_recovery.sh
sudo ./03_network_tailscale.sh
sudo ./04_users_permissions.sh
# Optionnel : restaurer les payloads transportés par clé USB
# (ne restaure PAS /srv/hermes ; --with-srv pour une reprise après sinistre)
# sudo ./12_restore_payloads.sh --payload-dir /mnt/cidata/backup/installation_v3/payload
sudo ./05_ors_service.sh
sudo ./06_hermes_api_admin.sh
sudo ./07_idle_wol.sh
# Si le PBF Monaco a été téléchargé via /admin/ : ajouter --skip-region
sudo ./08_datasets_monaco.sh
sudo ./09_validation.sh
sudo ./10_backup.sh
```

## Transport par clé USB

Sur le serveur de **développement**, générer les archives avec `sudo`
(`hermes.conf` et `/srv/hermes` ne sont pas lisibles par `jmbaubet`) :

```bash
cd installation_v3/scripts
sudo ./11_export_payloads.sh
```

Le script crée `payload/etc-hermes.tar.gz`, `srv-hermes-config.tar.gz`,
`system-extras.tar.gz`, `ors-jar.tar.gz`, `map-matching-2.tar.gz`, puis
reconstruit `installation_v3.tar.gz`. Copier ensuite le bundle et les
tarballs sur la partition `CIDATA` de la clé USB (voir
`payload/README.md`). Sur la production, après la phase 4 :

```bash
sudo ./12_restore_payloads.sh --payload-dir /mnt/cidata/hermes/payload
```

`12` ne restaure pas `hermes.env`, Netplan ni `/srv/hermes` par défaut :
la production a ses propres adresses, et les datasets sont reconstruits.
`--with-srv` est réservé à une reprise après sinistre (confirmation
interactive). Voir `INSTALLATION_HERMES_V3.3.md` §16.4 à §16.9.

## Points d'attention

- **Production** : Mac mini mi-2012, 8 Go, Ubuntu Server **sans bureau**,
  noyau GA 6.8, `WITH_WIFI=0`, `WITH_BLUETOOTH=0`, `WITH_MBPFAN=1`,
  `STRICT_ETHERNET=1` recommandé.
- **Développement** : la machine de bureau peut conserver son interface
  graphique et ses outils d'IA ; ce ne sont pas des prérequis.
- **Secrets** : `hermes.conf` contient `ADMIN_TOKEN` ; `hermes.env`
  contient le mot de passe Wi-Fi. Une auth key Tailscale n'est utilisée
  que dans l'environnement de la commande et n'est pas persistée.
- **Tailscale** : le nœud de production est `hermes`
  (`100.118.62.10`). Supprimer ou renommer un ancien nœud du même nom
  avant le réenregistrement, puis désactiver l'expiration de clé.
- **Permissions** : ne jamais faire `chown -R ors:ors /srv/hermes`.
  Cela casse `hermes-api` et provoque des erreurs 500 sur `/admin/`.
- **ORS** : une instance par dataset via le template `ors@.service`.
  `Group=hermes-datasets`, pas `Group=ors`.
- **Exposition** : l'API écoute sur l'IP Tailscale uniquement ; ORS sur
  `127.0.0.1:8002`. Aucun port sur le LAN.
- **Tailscale** : vérifier `ip route show default` → `dev enp1s0f0` et
  `ip route show 100.64.0.0/10` → `dev tailscale0`. `03` neutralise les
  autres fichiers Netplan et avertit si le trafic sort par le Wi-Fi.
- **Sandbox API** : `hermes-api.service` autorise `AF_NETLINK` pour
  `/usr/local/sbin/hermes-tailscale-ready` ; sans cette famille,
  `ip -br addr` échoue dans le sandbox et l'API ne démarre pas.
- **Coupure secteur** : `02b` accepte les Mac mini mi-2012 `Macmini6,1`
  et `Macmini6,2`. `fsck.repair=yes` répare au besoin, sans forcer un
  contrôle complet à chaque démarrage.
- **Datasets** : aucun jeu de données n'est fourni. Monaco sert de test ;
  PACA est le cas dimensionnant. Les graphes ne sont pas sauvegardés.
- **Ordonnancement** : chaque script vérifie ses prérequis avec
  `require_paths` ; aucun script ne modifie un fichier créé par une phase
  ultérieure. La matrice et l'audit sont en §5.2 et §5.3.

## Validation

```bash
sudo ./09_validation.sh
# Rapport : /var/log/hermes/validation-<date>.txt
```

Critères : aucun échec critique, Tailscale connecté sur
`100.118.62.10`, dataset `Monaco` `ready`, `communes/detect` et
`tunnels/detect` en 200, SSH par clé uniquement, `/admin/` accessible,
`hermes-idle.timer` actif, WoL `g`, registre LPC à `08` et
`fsck.repair=yes` actif.

## Documentation de référence

- `INSTALLATION_HERMES_V3.3.md` — procédure complète V3.3, schémas, annexes, résultats attendus.
- `hermes-api-contract.md` — contrat API v1.11, états, artefacts et routes aux.
- `hermes-api-evolutions.md` — traçabilité des évolutions demandées pour l’IHM.
- `sequencement.md` — états individuels des datasets, état servi par Hermes,
  séquences de construction, artefacts auxiliaires et contrats API.
- `PROCEDURE_REPRISE_COUPURE.md` — reprise après coupure et validation physique.
- `INSTALLATION_HERMES_V3.2.md` — version historique ZeroTier.
- `notes/serveur_ORS/installation/MINST V1.2.md` — version précédente
  (conservée pour historique).
- `notes/Problèmes post install/` — incidents du 18/11/2026 et cause
  racine.
