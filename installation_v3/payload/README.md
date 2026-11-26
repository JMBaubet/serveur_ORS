# Payloads Hermes — mode d'emploi

Ce répertoire contient les archives de l'état du serveur de développement,
destinées à être transportées sur la clé USB puis restaurées sur le Mac mini
de production.

## Archives

| Archive | Contenu | Produite par |
|---|---|---|
| `etc-hermes.tar.gz` | `/etc/hermes` complet (`hermes.conf`, `idle.conf`, sauvegardes) | `11_export_payloads.sh` (root) |
| `srv-hermes-config.tar.gz` | `/srv/hermes` **sans** PBF, graphs, caches, mm, logs | `11_export_payloads.sh` (root) |
| `opt-hermes-api.tar.gz` | `/opt/hermes-api` sans `venv`, caches et fichiers `.bak` | déjà présent, ou `11_export_payloads.sh` |
| `system-extras.tar.gz` | unités systemd, sudoers, SSH, Netplan, sysctl, modprobe, hooks, wrappers | `11_export_payloads.sh` (root) |
| `ors-jar.tar.gz` | `/srv/hermes/ors.jar` | `11_export_payloads.sh` |
| `map-matching-2.tar.gz` | `/opt/map-matching-2` | `11_export_payloads.sh` |
| `hermes-api-code.tar.gz` | code applicatif propre utilisé par la phase 6 | `11_export_payloads.sh` (root) |
| `requirements.txt` | dépendances Python figées | bundle |

## Pourquoi certaines archives manquent au premier passage

`/etc/hermes/hermes.conf` est en `root:hermes-api 640` et `/srv/hermes` est
en `ors:ors 750`. Le compte `jmbaubet` ne peut donc pas les lire. Les
archives correspondantes doivent être créées avec `sudo` :

```bash
cd /home/jmbaubet/notes/serveur_ORS/installation_v3/scripts
sudo ./11_export_payloads.sh
```

Le script :

1. crée les sept archives dans `payload/` ;
2. calcule `payload/SHA256SUMS` ;
3. contrôle que chaque archive est lisible et ne dépasse pas 4 Go
   (limite FAT32) ;
4. reconstruit `installation_v3.tar.gz` et son empreinte.

> **Secrets.** `etc-hermes.tar.gz` contient `ADMIN_TOKEN` ;
> `system-extras.tar.gz` contient `/etc/netplan` (mot de passe Wi-Fi en
> clair) et `/etc/sudoers.d`. Ces archives ne doivent pas être diffusées.

## Volontairement exclus

Certains fichiers sont spécifiques au disque ou au réseau et ne sont pas
inclus dans `system-extras.tar.gz` :

- `/etc/fstab` (UUID de disque différents) ;
- `/etc/hosts` (la phase 1 ajoute l'entrée du hostname) ;
- `/etc/ssh/sshd_config` (configuration standard ; seul le drop-in
  `99-hermes-hardening.conf` est transporté) ;
- `/etc/apt/sources.list` (standard Ubuntu).
- `hermes-api.service` et ses éventuels drop-ins : ils sont toujours
  régénérés par `06_hermes_api_admin.sh`, avec l'IP Tailscale de la
  production.

## Transport sur la clé USB

Sur macOS, la partition `CIDATA` est en FAT32 :

```bash
diskutil list
# repérer la clé, par exemple /dev/disk4
mkdir -p /Volumes/CIDATA/hermes
cp -v /home/jmbaubet/notes/serveur_ORS/installation_v3.tar.gz /Volumes/CIDATA/hermes/
cp -v /home/jmbaubet/notes/serveur_ORS/installation_v3/payload/*.tar.gz /Volumes/CIDATA/hermes/
sync
diskutil unmountDisk /dev/disk4
```

> Toujours copier les **tarballs**, jamais un `cp -r` : FAT32 ne conserve
> ni les permissions ni les propriétaires.

## Restauration sur la production

Après l'installation Ubuntu et la phase 4 :

```bash
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT
sudo mkdir -p /mnt/cidata
sudo mount /dev/sdb4 /mnt/cidata          # adapter sdb4/sdc4

sudo mkdir -p /root/hermes-bundle
sudo tar -xzf /mnt/cidata/hermes/installation_v3.tar.gz -C /root/hermes-bundle
cd /root/hermes-bundle/installation_v3/scripts
sudo ./12_restore_payloads.sh \
     --payload-dir /root/hermes-bundle/installation_v3/payload
# /srv/hermes n'est PAS restauré. Pour une reprise après sinistre :
# sudo ./12_restore_payloads.sh --with-srv
```

Puis :

```bash
sudo ./05_ors_service.sh
sudo ./06_hermes_api_admin.sh
sudo ./07_idle_wol.sh
# Si le PBF Monaco a été téléchargé via /admin/ :
# sudo ./08_datasets_monaco.sh --skip-region
sudo ./08_datasets_monaco.sh
sudo ./09_validation.sh
```

Par défaut, `12_restore_payloads.sh` **ne restaure pas** :

- `/srv/hermes` (from scratch : phase 4 crée une structure vide, phase 8
  reconstruit les datasets ; `--with-srv` avec confirmation est réservé à
  une reprise après sinistre) ;
- `/etc/hermes/hermes.env` (valeurs du site de production) ;
- `/etc/netplan` (la phase 3 configure le réseau de production) ;
- `/etc/bluetooth/main.conf` (sauf `--with-bluetooth`).

Le `ADMIN_TOKEN` restauré est celui du développement. Pour un token
distinct en production, le régénérer après la phase 6 (voir
`INSTALLATION_HERMES_V3.3.md` §16.8).

Les graphes ORS, `elevation_cache/`, `merged.osm.pbf`, `communes.geojson`,
`tunnels-logiques.json`, `mm/` et les PBF ne sont pas dans les archives :
ils sont reconstruits from scratch par la phase 8.
