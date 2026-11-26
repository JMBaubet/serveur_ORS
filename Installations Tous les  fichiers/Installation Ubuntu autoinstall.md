# Runbook de réinstallation — Serveur « hermes »

## Table des matières

1. [Vue d'ensemble](#1-vue-densemble)
2. [Informations de référence](#2-informations-de-référence)
3. [Prérequis matériels et logiciels](#3-prérequis-matériels-et-logiciels)
4. [Phase A — Préparation de la clé USB](#4-phase-a--préparation-de-la-clé-usb)
5. [Phase B — Installation d'Ubuntu Server 24.04.5](#5-phase-b--installation-dubuntu-server-24045)
6. [Phase C — Configuration post-installation](#6-phase-c--configuration-post-installation)
7. [Phase D — Sauvegarde du fichier autoinstall-user-data](#7-phase-d--sauvegarde-du-fichier-autoinstall-user-data)
8. [Phase E — Configuration Bluetooth (optionnelle, non implémentée)](#8-phase-e--configuration-bluetooth-optionnelle-non-implémentée)
9. [Vérifications finales](#9-vérifications-finales)
10. [Dépannage](#10-dépannage)
11. [Annexe — Script setup-hermes-network.sh](#11-annexe--script-setup-hermes-networksh)
12. [Annexe — Fichier autoinstall.yaml](#12-annexe--fichier-autoinstallyaml)
13. [Historique du document](#13-historique-du-document)

---

## 1. Vue d'ensemble

Ce document décrit la procédure complète de réinstallation « from scratch » du serveur **hermes**, depuis la préparation de la clé USB jusqu'aux vérifications finales. Il regroupe l'ensemble des commandes et configurations mises en œuvre lors de la première installation, afin de pouvoir rejouer l'opération à l'identique.

Deux méthodes d'installation sont documentées :

- **Méthode manuelle** (Phase B.1) — utilisée lors de la première installation, question par question.
- **Méthode automatique** (Phase B.2) — via une clé USB avec partition `CIDATA` et fichier `autoinstall.yaml`.

Les phases C (post-installation), D (sauvegarde) et E (Bluetooth) sont communes aux deux méthodes.

### Résultat attendu

| Élément | Valeur cible |
|---|---|
| Distribution | Ubuntu Server 24.04.5 LTS |
| Hostname | `hermes` |
| Partitionnement | GPT classique, **sans LVM** |
| Swap | 8 Go (partition physique dédiée) |
| Utilisateur sudo | `jmbaubet` |
| Utilisateur sans sudo | `ors` |
| Ethernet | `enp1s0f0` — `192.168.1.210/24` |
| Wi-Fi | `wlp2s0` — `192.168.1.211/24` |
| Passerelle | `192.168.1.254` |
| DNS | `223.5.5.5`, `8.8.8.8` |
| Pilote Wi-Fi | `broadcom-sta-dkms` (module `wl`) |
| Carte Wi-Fi | Broadcom BCM4331 |
| SSID Wi-Fi | `Bbox-322D70B6` |

---

## 2. Informations de référence

### 2.1 — Paramètres réseau

| Paramètre | Valeur |
|---|---|
| Interface Ethernet | `enp1s0f0` |
| Interface Wi-Fi | `wlp2s0` |
| IP Ethernet | `192.168.1.210/24` |
| IP Wi-Fi | `192.168.1.211/24` |
| Passerelle | `192.168.1.254` |
| DNS primaire | `223.5.5.5` |
| DNS secondaire | `8.8.8.8` |
| SSID Wi-Fi | `Bbox-322D70B6` |
| Mot de passe Wi-Fi | *(variable privée — voir coffre ou ce document)* |
| Métrique Ethernet | `100` (prioritaire) |
| Métrique Wi-Fi | `600` (secours) |

### 2.2 — Utilisateurs

| Utilisateur | Droits | Création |
|---|---|---|
| `jmbaubet` | `sudo` | Pendant l'installation (Phase B) |
| `ors` | sans `sudo` | Après installation (Phase C.1) |

### 2.3 — Partitionnement cible

| Partition | Taille | Format | Point de montage |
|---|---|---|---|
| `sda1` | 1 Go | `fat32` | `/boot/efi` |
| `sda2` | 8 Go | `swap` | *(swap)* |
| `sda3` | reste | `ext4` | `/` |

> **Pas de LVM.** Aucune structure `ubuntu-vg` / `ubuntu-lv`.

---

## 3. Prérequis matériels et logiciels

### 3.1 — Matériel

- Machine avec carte Wi-Fi Broadcom **BCM4331**.
- Clé USB ≥ 16 Go.
- Connexion Ethernet active (indispensable pour `apt` lors de l'installation du pilote Wi-Fi).

### 3.2 — Logiciels

- Image ISO **Ubuntu Server 24.04.5 LTS** :
  ```bash
  wget https://releases.ubuntu.com/24.04/ubuntu-24.04.5-live-server-amd64.iso
  ```
- Outils sur la machine de préparation (Linux) : `dd`, `sgdisk`, `mkfs.vfat`, `parted`.

### 3.3 — Informations à réunir avant de commencer

- SSID et mot de passe du réseau Wi-Fi.
- Adresse IP de la passerelle (`192.168.1.254`).
- Mots de passe des utilisateurs `jmbaubet` et `ors`.
- Nom exact de l'interface Ethernet (visible via `ip link` depuis un Live USB).

---

## 4. Phase A — Préparation de la clé USB

### A.1 — Identifier la clé USB

```bash
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT
```

Repérer la clé (par exemple `/dev/sdb`). **Vérifier deux fois** avant toute opération destructive.

### A.2 — Graver l'ISO sur la clé

```bash
sudo dd if=ubuntu-24.04.5-live-server-amd64.iso of=/dev/sdb bs=4M status=progress oflag=sync
sudo sync
```

### A.3 — Créer la partition CIDATA

Après gravure, la clé a la structure typique suivante :

```
sdb     14,4G iso9660 Ubuntu-Server 24.04.5 LTS amd64
├─sdb1   3,8G iso9660 Ubuntu-Server 24.04.5 LTS amd64
├─sdb2     5M vfat    ESP
├─sdb3   300K
└─sdb4  10,6G ext4    writable
```

La partition `sdb4` (`writable`) ne contient rien d'utile. On la supprime et on la remplace par une partition `CIDATA` de 64 Mo :

```bash
# 1. Vérifier que rien n'est monté
sudo umount /dev/sdb1 2>/dev/null || true
sudo umount /dev/sdb2 2>/dev/null || true
sudo umount /dev/sdb4 2>/dev/null || true

# 2. Supprimer la partition 4
sudo sgdisk -d 4 /dev/sdb

# 3. Créer CIDATA (64 Mo) dans l'espace libéré
sudo sgdisk -n 4:3892MiB:+64MiB -t 4:0700 -c 4:CIDATA /dev/sdb

# 4. Formater en vfat avec label CIDATA
sudo mkfs.vfat -F 32 -n CIDATA /dev/sdb4

# 5. Vérifier
sudo blkid /dev/sdb4
# Attendu : LABEL="CIDATA" ... TYPE="vfat"
```

### A.4 — Copier le fichier autoinstall.yaml (méthode automatique uniquement)

Si vous utilisez la méthode automatique (Phase B.2) :

```bash
sudo mkdir -p /mnt/cidata
sudo mount /dev/sdb4 /mnt/cidata
sudo cp autoinstall.yaml /mnt/cidata/user-data
sudo touch /mnt/cidata/meta-data
sudo sync
sudo umount /mnt/cidata
```

> **Important** : les fichiers doivent s'appeler `user-data` et `meta-data` (format cloud-init NoCloud), **pas** `autoinstall.yaml`. Le label de la partition doit être exactement `CIDATA` (majuscules).

### A.5 — Vérification finale de la clé

```bash
sudo parted /dev/sdb unit MiB print free
lsblk -f /dev/sdb
```

Structure attendue :

```
Number  Start     End       Size      File system  Name       Flags
 1      0,03MiB   3886MiB   3886MiB                ISO9660    hidden, msftdata
 2      3886MiB   3891MiB   4,96MiB                Appended2  boot, esp
 3      3891MiB   3891MiB   0,29MiB                Gap1       hidden, msftdata
 4      3892MiB   3956MiB   64MiB     fat32        CIDATA
```

---

## 5. Phase B — Installation d'Ubuntu Server 24.04.5

### B.1 — Méthode manuelle (utilisée lors de la première installation)

#### B.1.1 — Démarrage

1. Brancher la clé USB.
2. Démarrer sur la clé (F12 / F2 / Del selon le BIOS).
3. Dans GRUB, sélectionner **« Try or Install Ubuntu Server »** (ne pas ajouter `autoinstall` à la ligne noyau).
4. Choisir **Français** pour la langue.
5. Choisir **French / French (AZERTY)** pour le clavier.
6. Sélectionner **Ubuntu Server** (pas minimized).

#### B.1.2 — Configuration réseau (Ethernet uniquement)

L'installateur détecte les interfaces et propose DHCP. On configure l'Ethernet en statique :

- Sélectionner `enp1s0f0` (ou `en*` réel).
- `Edit IPv4` → `Manual`.
- **Subnet** : `192.168.1.0/24`
- **Address** : `192.168.1.210`
- **Gateway** : `192.168.1.254`
- **Name servers** : `223.5.5.5, 8.8.8.8`
- `Save` puis `Done`.

> **Ne pas configurer le Wi-Fi ici** — il n'apparaît pas encore (pilote non installé) et sera configuré en Phase C.5.

#### B.1.3 — Proxy et miroir

- Proxy : laisser vide, `Done`.
- Miroir : conserver par défaut, `Done` (test de connectivité).

#### B.1.4 — Partitionnement (custom storage layout)

- Sélectionner **`Custom storage layout`**, `Done`.
- **Ne pas** choisir « Use an entire disk » (active LVM par défaut).

Sur le disque `/dev/sda` (ou `nvme0n1`) :

| Action | Taille | Format | Mount |
|---|---|---|---|
| `Add GPT Partition` | `1G` | `fat32` | `/boot/efi` |
| `Add GPT Partition` | `8G` | `swap` | *(vide)* |
| `Add GPT Partition` | *(vide = reste)* | `ext4` | `/` |

`Done` puis `Continue`.

**Vérification** : dans la liste des partitions, aucune mention de « LVM » ou « volume group ». Seules des partitions physiques.

#### B.1.5 — Profil utilisateur et SSH

- **Your name** : Jean-Marc Baubet
- **Your server's name** : **`hermes`**
- **Pick a username** : **`jmbaubet`**
- Mot de passe : définir (noter)
- Cocher **Install OpenSSH server**
- Ne rien sélectionner dans les Snaps
- Attendre la fin, puis **Reboot Now** (retirer la clé USB)

### B.2 — Méthode automatique (via autoinstall.yaml)

#### B.2.1 — Fournir le fichier à l'installateur

Le fichier `autoinstall.yaml` (voir §12) doit être présent dans `/mnt/cidata/user-data` (Phase A.4).

#### B.2.2 — Démarrer avec le paramètre `autoinstall`

Pour éviter le prompt de confirmation `Continue with autoinstall?` :

1. Dans GRUB, sélectionner **« Try or Install Ubuntu Server »**.
2. Appuyer sur **`e`** pour éditer.
3. Sur la ligne `linux /casper/vmlinuz ... ---`, ajouter **`autoinstall`** :
   ```
   linux /casper/vmlinuz quiet --- autoinstall
   ```
4. **`F10`** ou **`Ctrl+X`** pour démarrer.

L'installation se déroule sans aucune question.

> **Alternative permanente** : repackager l'ISO avec `xorriso` après modification de `boot/grub/grub.cfg` sur la partition ISO. Complexe, non nécessaire si l'on accepte l'édition GRUB à chaque boot.

---

## 6. Phase C — Configuration post-installation

Ces opérations s'appliquent **dans les deux méthodes** (B.1 et B.2).

### C.1 — Créer l'utilisateur `ors` (sans sudo)

Se connecter en console (ou SSH sur `192.168.1.210`) avec `jmbaubet`, puis :

```bash
sudo adduser ors
```

Suivre les instructions (mot de passe et informations optionnelles).

#### Vérification

```bash
# ors NE doit PAS être dans sudo
groups ors

# jmbaubet DOIT être dans sudo
groups jmbaubet
```

Si `ors` est par erreur dans sudo :

```bash
sudo deluser ors sudo
```

Si `jmbaubet` n'est pas dans sudo :

```bash
sudo usermod -aG sudo jmbaubet
```

### C.2 — Vérifier que le swap est actif

```bash
swapon --show
free -h
```

Attendu : une partition d'environ 8 Go active.

Si le swap n'est pas activé, vérifier `/etc/fstab` :

```bash
grep swap /etc/fstab
```

### C.3 — Confirmer l'absence de LVM

```bash
lsblk
```

Attendu :

```
sda
├─sda1  /boot/efi
├─sda2  [SWAP]
└─sda3  /
```

**Aucune** structure `ubuntu--vg-ubuntu--lv`. Vérification supplémentaire :

```bash
sudo pvs   # doit renvoyer "No physical volume found"
sudo vgs   # doit renvoyer "No volume group found"
sudo lvs   # doit renvoyer "No logical volume found"
```

### C.4 — Installation du pilote Wi-Fi Broadcom BCM4331

La carte Broadcom BCM4331 n'est pas reconnue par défaut sur Ubuntu Server 24.04 : aucune interface `wl*` n'apparaît. Il faut installer le pilote propriétaire `wl` via `broadcom-sta-dkms`.

> **Prérequis** : Secure Boot doit être désactivé (ou le module signé manuellement). Vérifier avec `mokutil --sb-state`.

#### C.4.1 — Installation du paquet

```bash
sudo apt update
sudo apt install broadcom-sta-dkms
```

#### C.4.2 — Vérification DKMS

```bash
dkms status
```

Attendu (une ligne avec `installed`) :

```
broadcom-sta/6.30.223.271, 6.8.0-147-generic, x86_64: installed
```

Si le module n'est **pas** compilé, vérifier les headers :

```bash
sudo apt install linux-headers-$(uname -r)
sudo dkms autoinstall
```

#### C.4.3 — Blacklist des modules concurrents (CRITIQUE)

Sur Ubuntu 24.04.5, le module open-source `b43` prend la carte **avant** `wl`, ce qui empêche ce dernier de fonctionner. Il faut blacklister explicitement les modules concurrents :

```bash
sudo tee /etc/modprobe.d/broadcom-wl.conf >/dev/null <<'EOF'
blacklist b43
blacklist b43legacy
blacklist ssb
blacklist bcma
blacklist brcmfmac
blacklist brcmsmac
EOF

sudo update-initramfs -u
```

#### C.4.4 — Décharger les modules concurrents et charger `wl`

```bash
# Décharger les concurrents
sudo modprobe -r b43 ssb bcma 2>/dev/null || true

# Recharger wl
sudo modprobe -r wl 2>/dev/null || true
sudo modprobe wl
```

#### C.4.5 — Vérifier l'apparition de l'interface

```bash
ip link show | grep wl
lsmod | grep -E "^wl|^b43|^ssb|^bcma"
```

Attendu :
- Une interface `wlp2s0` (ou `wl0`) apparaît.
- `wl` est chargé, `b43`, `ssb`, `bcma` sont **absents**.

### C.5 — Configuration Netplan (Ethernet + Wi-Fi statique)

#### C.5.1 — Localiser le fichier Netplan

```bash
ls /etc/netplan/
```

Fichier typique : `/etc/netplan/50-cloud-init.yaml`.

#### C.5.2 — Sauvegarder l'existant

```bash
sudo cp /etc/netplan/50-cloud-init.yaml /etc/netplan/50-cloud-init.yaml.bak
```

#### C.5.3 — Écrire la nouvelle configuration

```bash
sudo nano /etc/netplan/50-cloud-init.yaml
```

Contenu cible :

```yaml
network:
  version: 2
  ethernets:
    enp1s0f0:
      addresses:
      - "192.168.1.210/24"
      nameservers:
        addresses:
        - 223.5.5.5
        - 8.8.8.8
        search: []
      routes:
      - to: "default"
        via: "192.168.1.254"
        metric: 100
  wifis:
    wlp2s0:
      dhcp4: false
      dhcp6: false
      addresses:
      - "192.168.1.211/24"
      nameservers:
        addresses:
        - 223.5.5.5
        - 8.8.8.8
        search: []
      routes:
      - to: "default"
        via: "192.168.1.254"
        metric: 600
      access-points:
        "Bbox-322D70B6":
          password: "nVqiD2sv1yV9Yw4M"
```

> **Important** : les **métriques** sont indispensables. Sans elles, Netplan renvoie :
> ```
> Error: Conflicting default route declarations for IPv4 (table: main, metric: default)
> ```

#### C.5.4 — Permissions strictes

Netplan exige des permissions `600` (le mot de passe Wi-Fi est en clair dans le fichier) :

```bash
sudo chmod 600 /etc/netplan/50-cloud-init.yaml
```

#### C.5.5 — Valider et appliquer

```bash
# Validation sans application
sudo netplan generate

# Application (peut couper SSH si connecté sur l'interface reconfigurée)
sudo netplan apply
```

#### C.5.6 — Vérifier

```bash
ip addr show enp1s0f0    # 192.168.1.210/24
ip addr show wlp2s0      # 192.168.1.211/24
ip route show default    # deux lignes, metrics 100 et 600
ping -c 3 192.168.1.254
ping -c 3 8.8.8.8
```

### C.6 — Script setup-hermes-network.sh (automatisation)

Le script (voir §11) regroupe les étapes C.4 et C.5. Il est **idempotent** et peut être rejoué sans risque.

#### C.6.1 — Créer le script

```bash
nano ~/setup-hermes-network.sh
# Coller le contenu (§11), puis :
chmod +x ~/setup-hermes-network.sh
```

#### C.6.2 — Tester à blanc

```bash
sudo ~/setup-hermes-network.sh --dry-run
```

#### C.6.3 — Exécuter

```bash
sudo ~/setup-hermes-network.sh
```

Options disponibles :

| Option | Effet |
|---|---|
| *(aucune)* | Pilote + Netplan |
| `--no-driver` | Netplan uniquement (pilote déjà installé) |
| `--no-netplan` | Pilote uniquement |
| `--dry-run` | Simulation |
| `-h`, `--help` | Aide |

#### C.6.4 — Copier le script dans un emplacement standard

```bash
sudo cp ~/setup-hermes-network.sh /usr/local/sbin/
```

---

## 7. Phase D — Sauvegarde du fichier autoinstall-user-data

Même en installation manuelle, l'installateur Ubuntu Server génère un fichier `autoinstall-user-data` rejouable, à l'emplacement :

```
/var/log/installer/autoinstall-user-data
```

### D.1 — Vérifier sa présence

```bash
sudo ls -l /var/log/installer/autoinstall-user-data
sudo head -n 20 /var/log/installer/autoinstall-user-data
```

### D.2 — Copier sur la partition CIDATA de la clé USB

```bash
# Identifier la clé
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT

# Monter la partition CIDATA (adapter /dev/sdb4)
sudo mkdir -p /mnt/cidata
sudo mount /dev/sdb4 /mnt/cidata

# Copier avec les noms attendus par l'installateur
sudo cp /var/log/installer/autoinstall-user-data /mnt/cidata/user-data
sudo touch /mnt/cidata/meta-data
sudo cp /var/log/installer/autoinstall-user-data /mnt/cidata/autoinstall-user-data

# Vérifier et démonter
ls -l /mnt/cidata
sudo sync
sudo umount /mnt/cidata
```

### D.3 — Copie locale de secours (recommandé)

```bash
sudo cp /var/log/installer/autoinstall-user-data ~/autoinstall-user-data
sudo chown jmbaubet:jmbaubet ~/autoinstall-user-data
```

> **Remarque** : ce fichier est une **reconstitution** des choix effectués. Il peut nécessiter des ajustements (UUID de disque, mots de passe hachés, section `network` avec les noms d'interfaces réels) avant d'être réellement réutilisable en automatique. Voir §12 pour une version nettoyée.

---

## 8. Phase E — Configuration Bluetooth (optionnelle, non implémentée)

Cette phase **n'a pas été exécutée** lors de la première installation. Elle est documentée pour référence, dans l'objectif de connecter un clavier Mac sans fil.

### E.1 — Installation des paquets

```bash
sudo apt install bluetooth bluez -y
sudo systemctl enable --now bluetooth
```

### E.2 — Activer la reconnexion automatique au boot

```bash
sudo sed -i 's/#AutoEnable=false/AutoEnable=true/' /etc/bluetooth/main.conf
sudo systemctl restart bluetooth
```

### E.3 — Couplage d'un clavier Mac (manuel, interactif)

```bash
sudo bluetoothctl
```

Dans l'invite `[bluetooth]#` :

```
power on
agent on
default-agent
scan on
```

Mettre le clavier en mode appairage, repérer son adresse MAC, puis :

```
scan off
pair AA:BB:CC:DD:EE:FF
trust AA:BB:CC:DD:EE:FF
connect AA:BB:CC:DD:EE:FF
info AA:BB:CC:DD:EE:FF
quit
```

À l'étape `pair`, un code PIN s'affiche : le taper sur le clavier Mac puis Entrée.

### E.4 — Intégration dans autoinstall.yaml (pour automatiser le maximum)

```yaml
late-commands:
  - curtin in-target -- apt-get install -y bluetooth bluez
  - curtin in-target -- systemctl enable bluetooth
  - curtin in-target -- sed -i 's/#AutoEnable=false/AutoEnable=true/' /etc/bluetooth/main.conf
```

Le couplage lui-même reste **manuel** (il faut physiquement interagir avec le clavier).

---

## 9. Vérifications finales

### 9.1 — Tableau récapitulatif

| Élément | Commande | Résultat attendu |
|---|---|---|
| Hostname | `hostname` | `hermes` |
| `jmbaubet` avec sudo | `groups jmbaubet` | contient `sudo` |
| `ors` sans sudo | `groups ors` | ne contient pas `sudo` |
| Swap 8 Go | `swapon --show` | ~8G |
| Absence LVM | `sudo pvs` | `No physical volume found` |
| Pilote `wl` chargé | `lsmod \| grep "^wl"` | ligne présente |
| `b43` absent | `lsmod \| grep "^b43"` | vide |
| Interface Wi-Fi | `ip link show \| grep wl` | `wlp2s0` |
| IP Ethernet | `ip addr show enp1s0f0` | `192.168.1.210/24` |
| IP Wi-Fi | `ip addr show wlp2s0` | `192.168.1.211/24` |
| Route Ethernet | `ip route show default` | metric 100 |
| Route Wi-Fi | `ip route show default` | metric 600 |
| Association Wi-Fi | `iw dev wlp2s0 link` | SSID + MAC AP |
| Connectivité | `ping -c 3 8.8.8.8` | 0% loss |

### 9.2 — Script de vérification complet

```bash
echo "── Hostname ────────────────"
hostname

echo "── Groupes ─────────────────"
groups jmbaubet
groups ors

echo "── Swap ────────────────────"
swapon --show

echo "── LVM ─────────────────────"
sudo pvs 2>&1 | head -n1

echo "── Modules ─────────────────"
lsmod | grep -E "^wl|^b43|^ssb|^bcma" || echo "aucun module chargé"

echo "── Interfaces ──────────────"
ip -br addr show

echo "── Routes ──────────────────"
ip route show default

echo "── Wi-Fi ───────────────────"
iw dev wlp2s0 link 2>/dev/null || echo "wlp2s0 non connectée"

echo "── Connectivité ────────────"
ping -c 2 -W 2 192.168.1.254 && echo "passerelle OK"
ping -c 2 -W 2 8.8.8.8 && echo "internet OK"
```

---

## 10. Dépannage

### 10.1 — Aucune interface `wl*` après installation du pilote

**Symptôme** : `ip link show` ne montre pas `wlp2s0`, bien que `broadcom-sta-dkms` soit installé.

**Diagnostic** :

```bash
dkms status
lsmod | grep -E "wl|b43|ssb|bcma"
dmesg | grep -i -E "wl|b43|brcm" | tail -30
```

**Causes possibles et solutions** :

| Cause | Solution |
|---|---|
| `b43` chargé avant `wl` | Blacklist (§C.4.3) + `modprobe -r b43 ssb bcma; modprobe wl` |
| DKMS n'a pas compilé | `sudo apt install linux-headers-$(uname -r); sudo dkms autoinstall` |
| Secure Boot actif | Désactiver dans le BIOS, ou signer le module |
| Noyau HWE 6.17 incompatible | Utiliser noyau GA 6.8 (`sudo apt install linux-generic`) ou mettre à jour `broadcom-sta-dkms` en `23ubuntu1.2` |

### 10.2 — Firmware `b43` manquant (si basculement sur b43)

**Symptôme** : `b43-phy0 ERROR: Firmware file "b43/ucode29_mimo.fw" not found`.

**Cause** : l'URL de téléchargement du paquet `firmware-b43-installer` pointe vers un site obsolète (`lwfinger.com`).

**Solution** :

```bash
sudo apt purge broadcom-sta-dkms
sudo rm -f /etc/modprobe.d/broadcom-wl.conf
sudo apt install firmware-b43-installer

# Corriger l'URL obsolète
sudo sed -i 's,https://www.lwfinger.com/b43-firmware/${DOWNLOAD},https://github.com/minios-linux/b43-firmware/releases/download/b43-firmware/${DOWNLOAD},' \
  /var/lib/dpkg/info/firmware-b43-installer.postinst

sudo apt update && sudo apt upgrade
sudo reboot
```

### 10.3 — Netplan refuse la configuration (routes par défaut en conflit)

**Symptôme** :
```
Error: Conflicting default route declarations for IPv4 (table: main, metric: default)
```

**Cause** : deux interfaces déclarent une route par défaut avec la même métrique.

**Solution** : ajouter `metric` distinct sur chaque interface (voir §C.5.3). Ethernet `100`, Wi-Fi `600`.

### 10.4 — Wi-Fi visible mais pas d'IP (échec d'association WPA)

**Symptôme** : `wlp2s0` apparaît, mais `ip addr show wlp2s0` ne montre pas d'adresse `inet`. `iw dev wlp2s0 link` renvoie `Not connected`.

**Cause** : le pilote propriétaire `wl` est parfois incompatible avec le renderer `networkd`.

**Solution** : basculer sur NetworkManager.

```bash
sudo apt install network-manager
```

Modifier `/etc/netplan/50-cloud-init.yaml` pour ajouter `renderer: NetworkManager` **au niveau racine** :

```yaml
network:
  version: 2
  renderer: NetworkManager
  ...
```

Puis :

```bash
sudo netplan apply
```

### 10.5 — Retour arrière (restaurer la configuration précédente)

```bash
ls -l /etc/netplan/*.bak.*
sudo cp /etc/netplan/50-cloud-init.yaml.bak.YYYYMMDD-HHMMSS /etc/netplan/50-cloud-init.yaml
sudo netplan apply
```

### 10.6 — Partition ISO en lecture seule (impossible d'y écrire)

**Symptôme** : `mount: WARNING: source write-protected, mounted read-only` sur `/dev/sdb1`.

**Cause** : la partition ISO (`iso9660`) est en lecture seule par conception — c'est le support de démarrage.

**Solution** : utiliser la partition `CIDATA` (ou toute autre partition inscriptible) pour déposer des fichiers. Ne jamais tenter d'écrire sur `sdb1`.

---

## 11. Annexe — Script setup-hermes-network.sh

```bash
#!/usr/bin/env bash
#
# setup-hermes-network.sh
#
# Configure le pilote Wi-Fi Broadcom BCM4331 et le réseau Netplan
# (Ethernet + Wi-Fi en IP statique) sur la machine « hermes ».
#
# Usage :
#   sudo ./setup-hermes-network.sh
#
# Options :
#   --no-driver    Ne pas installer le pilote Broadcom (déjà installé)
#   --no-netplan   Ne pas toucher au fichier Netplan
#   --dry-run      Afficher les actions sans les exécuter
#   -h, --help     Afficher cette aide
#
# ATTENTION : si vous êtes connecté en SSH sur l'interface réseau
# qui va être reconfigurée, la session peut se figer pendant
# "netplan apply". Gardez une console physique de secours.

set -euo pipefail

# ---------------------------------------------------------------------------
# 1. Paramètres (modifiables)
# ---------------------------------------------------------------------------

ETH_IFACE="enp1s0f0"
ETH_IP="192.168.1.210/24"
ETH_METRIC=100

WIFI_IFACE="wlp2s0"
WIFI_IP="192.168.1.211/24"
WIFI_METRIC=600

GATEWAY="192.168.1.254"
DNS1="223.5.5.5"
DNS2="8.8.8.8"

WIFI_SSID="Bbox-322D70B6"
WIFI_PASS="nVqiD2sv1yV9Yw4M"

NETPLAN_FILE="/etc/netplan/50-cloud-init.yaml"
BLACKLIST_FILE="/etc/modprobe.d/broadcom-wl.conf"

# ---------------------------------------------------------------------------
# 2. Options en ligne de commande
# ---------------------------------------------------------------------------

DO_DRIVER=1
DO_NETPLAN=1
DRY_RUN=0

for arg in "$@"; do
    case "$arg" in
        --no-driver)   DO_DRIVER=0 ;;
        --no-netplan)  DO_NETPLAN=0 ;;
        --dry-run)     DRY_RUN=1 ;;
        -h|--help)
            grep '^#' "$0" | sed 's/^# \{0,1\}//' | head -n 20
            exit 0
            ;;
        *) echo "Option inconnue : $arg" >&2; exit 1 ;;
    esac
done

# ---------------------------------------------------------------------------
# 3. Helpers
# ---------------------------------------------------------------------------

log()  { printf '\033[1;34m[INFO]\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m[OK]\033[0m   %s\n' "$*"; }
warn() { printf '\033[1;33m[WARN]\033[0m %s\n' "$*"; }
err()  { printf '\033[1;31m[ERR]\033[0m  %s\n' "$*" >&2; }

run() {
    if [[ $DRY_RUN -eq 1 ]]; then
        printf '\033[1;35m[DRY]\033[0m  %s\n' "$*"
    else
        eval "$@"
    fi
}

# ---------------------------------------------------------------------------
# 4. Vérifications préalables
# ---------------------------------------------------------------------------

if [[ $EUID -ne 0 ]]; then
    err "Ce script doit être exécuté en root (utilisez sudo)."
    exit 1
fi

log "Vérification de la version d'Ubuntu…"
if ! lsb_release -d 2>/dev/null | grep -qi "24.04"; then
    warn "Ce script est prévu pour Ubuntu 24.04. Version détectée :"
    lsb_release -d 2>/dev/null || true
    read -rp "Continuer quand même ? [y/N] " ans
    [[ "$ans" =~ ^[Yy]$ ]] || exit 1
fi

log "Vérification de la connectivité réseau (nécessaire pour apt)…"
if ! ping -c 1 -W 2 "$GATEWAY" >/dev/null 2>&1; then
    warn "Passerelle $GATEWAY injoignable. Vérifiez le câble Ethernet."
    read -rp "Continuer quand même ? [y/N] " ans
    [[ "$ans" =~ ^[Yy]$ ]] || exit 1
fi

log "Vérification de Secure Boot…"
if command -v mokutil >/dev/null 2>&1 && mokutil --sb-state 2>/dev/null | grep -qi enabled; then
    warn "Secure Boot est ACTIVÉ. Le module broadcom-sta-dkms devra être signé."
    read -rp "Continuer quand même ? [y/N] " ans
    [[ "$ans" =~ ^[Yy]$ ]] || exit 1
fi

# ---------------------------------------------------------------------------
# 5. Installation du pilote Broadcom et gestion des modules concurrents
# ---------------------------------------------------------------------------

if [[ $DO_DRIVER -eq 1 ]]; then
    log "Installation du pilote Broadcom (broadcom-sta-dkms)…"
    run "apt-get update"

    if dpkg -s broadcom-sta-dkms >/dev/null 2>&1; then
        ok "broadcom-sta-dkms déjà installé."
    else
        run "DEBIAN_FRONTEND=noninteractive apt-get install -y broadcom-sta-dkms"
        ok "broadcom-sta-dkms installé."
    fi

    log "Vérification de la compilation DKMS…"
    if [[ $DRY_RUN -eq 0 ]]; then
        if ! dkms status | grep -q "broadcom-sta.*installed"; then
            err "DKMS n'a pas compilé le module pour le noyau $(uname -r)."
            err "Vérifiez avec : dkms status"
            err "Headers nécessaires : sudo apt install linux-headers-$(uname -r)"
            exit 1
        fi
        ok "DKMS : broadcom-sta compilé pour $(uname -r)."
    fi

    log "Blacklist des modules concurrents…"
    if [[ $DRY_RUN -eq 1 ]]; then
        printf '\033[1;35m[DRY]\033[0m  écriture de %s\n' "$BLACKLIST_FILE"
    else
        tee "$BLACKLIST_FILE" >/dev/null <<'EOF'
blacklist b43
blacklist b43legacy
blacklist ssb
blacklist bcma
blacklist brcmfmac
blacklist brcmsmac
EOF
        ok "Blacklist écrite dans $BLACKLIST_FILE."
    fi

    for mod in b43 b43legacy ssb bcma brcmfmac brcmsmac; do
        if lsmod | grep -q "^${mod} "; then
            log "Déchargement du module concurrent : $mod"
            run "modprobe -r $mod 2>/dev/null || true"
        fi
    done

    log "Mise à jour de l'initramfs…"
    run "update-initramfs -u"

    log "Rechargement du module wl…"
    run "modprobe -r wl 2>/dev/null || true"
    if ! run "modprobe wl"; then
        err "Échec du chargement de wl. Un redémarrage peut être nécessaire."
        exit 1
    fi
    ok "Module wl chargé."
fi

# ---------------------------------------------------------------------------
# 6. Détection de l'interface Wi-Fi
# ---------------------------------------------------------------------------

log "Détection de l'interface Wi-Fi…"
sleep 2
DETECTED_WIFI=$(ip -o link show 2>/dev/null | awk -F': ' '{print $2}' | grep '^wl' | head -n1 || true)

if [[ -n "$DETECTED_WIFI" ]]; then
    if [[ "$DETECTED_WIFI" != "$WIFI_IFACE" ]]; then
        warn "Interface détectée : $DETECTED_WIFI (au lieu de $WIFI_IFACE)."
        WIFI_IFACE="$DETECTED_WIFI"
    fi
    ok "Interface Wi-Fi : $WIFI_IFACE"
else
    err "Aucune interface wl* détectée après chargement de wl."
    err "Diagnostic : dmesg | grep -i -E 'wl|b43|brcm' | tail -30"
    err "             lsmod | grep -E 'wl|b43|ssb|bcma'"
    err "             dkms status"
    exit 1
fi

if ! ip -o link show 2>/dev/null | awk -F': ' '{print $2}' | grep -qx "$ETH_IFACE"; then
    err "Interface Ethernet $ETH_IFACE introuvable. Adaptez ETH_IFACE dans le script."
    exit 1
fi
ok "Interface Ethernet : $ETH_IFACE"

# ---------------------------------------------------------------------------
# 7. Configuration Netplan
# ---------------------------------------------------------------------------

if [[ $DO_NETPLAN -eq 1 ]]; then
    log "Configuration Netplan…"

    if [[ -f "$NETPLAN_FILE" ]]; then
        BACKUP="${NETPLAN_FILE}.bak.$(date +%Y%m%d-%H%M%S)"
        run "cp -a '$NETPLAN_FILE' '$BACKUP'"
        ok "Sauvegarde créée : $BACKUP"
    fi

    TMP_FILE=$(mktemp)
    cat > "$TMP_FILE" <<EOF
network:
  version: 2
  ethernets:
    ${ETH_IFACE}:
      addresses:
      - "${ETH_IP}"
      nameservers:
        addresses:
        - ${DNS1}
        - ${DNS2}
        search: []
      routes:
      - to: "default"
        via: "${GATEWAY}"
        metric: ${ETH_METRIC}
  wifis:
    ${WIFI_IFACE}:
      dhcp4: false
      dhcp6: false
      addresses:
      - "${WIFI_IP}"
      nameservers:
        addresses:
        - ${DNS1}
        - ${DNS2}
        search: []
      routes:
      - to: "default"
        via: "${GATEWAY}"
        metric: ${WIFI_METRIC}
      access-points:
        "${WIFI_SSID}":
          password: "${WIFI_PASS}"
EOF

    log "Nouveau fichier Netplan :"
    cat "$TMP_FILE"

    if command -v python3 >/dev/null 2>&1; then
        if ! python3 -c "import yaml,sys; yaml.safe_load(open('$TMP_FILE'))" 2>/dev/null; then
            err "YAML invalide. Abandon."
            rm -f "$TMP_FILE"
            exit 1
        fi
        ok "Syntaxe YAML valide."
    fi

    run "install -m 600 '$TMP_FILE' '$NETPLAN_FILE'"
    rm -f "$TMP_FILE"
    ok "Fichier écrit : $NETPLAN_FILE (mode 600)."

    log "Validation avec netplan generate…"
    run "netplan generate"
    ok "Validation réussie."

    warn "Application de la configuration (risque de coupure SSH)."
    read -rp "Appliquer maintenant ? [y/N] " ans
    if [[ "$ans" =~ ^[Yy]$ ]]; then
        run "netplan apply"
        sleep 2
        ok "Configuration appliquée."
    else
        warn "Application ignorée. Lancez plus tard : sudo netplan apply"
    fi
fi

# ---------------------------------------------------------------------------
# 8. Vérifications finales
# ---------------------------------------------------------------------------

log "Vérifications finales…"
echo; echo "── Interface Wi-Fi ─────────────────────────────"
ip addr show "$WIFI_IFACE" 2>/dev/null | sed 's/^/  /' || true
echo; echo "── Interface Ethernet ──────────────────────────"
ip addr show "$ETH_IFACE" 2>/dev/null | sed 's/^/  /' || true
echo; echo "── Modules chargés ─────────────────────────────"
lsmod | grep -E "^wl|^b43|^ssb|^bcma" | sed 's/^/  /' || true
echo; echo "── Routes par défaut ───────────────────────────"
ip route show default | sed 's/^/  /'
echo; echo "── Tests de connectivité ───────────────────────"
ping -c 2 -W 2 "$GATEWAY" >/dev/null 2>&1 && ok "Passerelle OK" || warn "Passerelle KO"
ping -c 2 -W 2 8.8.8.8 >/dev/null 2>&1 && ok "Internet OK" || warn "Internet KO"
ping -c 2 -W 2 -I "$WIFI_IFACE" "$GATEWAY" >/dev/null 2>&1 && ok "Wi-Fi OK" || warn "Wi-Fi KO"
echo
ok "Script terminé."
```

---

## 12. Annexe — Fichier autoinstall.yaml

Version nettoyée, directement utilisable dans la partition `CIDATA` (sous le nom `user-data`). Remplacer les champs entre `< >`.

```yaml
#cloud-config
autoinstall:
  version: 1

  locale: fr_FR.UTF-8
  keyboard:
    layout: fr
  timezone: Europe/Paris

  network:
    version: 2
    renderer: networkd
    ethernets:
      enp1s0f0:
        dhcp4: false
        addresses: [192.168.1.210/24]
        routes:
          - to: default
            via: 192.168.1.254
            metric: 100
        nameservers:
          addresses: [223.5.5.5, 8.8.8.8]
    wifis:
      wlp2s0:
        dhcp4: false
        addresses: [192.168.1.211/24]
        routes:
          - to: default
            via: 192.168.1.254
            metric: 600
        nameservers:
          addresses: [223.5.5.5, 8.8.8.8]
        access-points:
          "Bbox-322D70B6":
            password: "<MOT_DE_PASSE_WIFI>"

  storage:
    config:
      - type: disk
        id: disk0
        match:
          size: largest
        wipe: superblock
        ptable: gpt
      - type: partition
        id: part-swap
        device: disk0
        size: 8G
        flag: swap
      - type: format
        id: fmt-swap
        volume: part-swap
        fstype: swap
      - type: mount
        id: mount-swap
        device: fmt-swap
        path: none
      - type: partition
        id: part-root
        device: disk0
        size: -1
      - type: format
        id: fmt-root
        volume: part-root
        fstype: ext4
      - type: mount
        id: mount-root
        device: fmt-root
        path: /

  identity:
    hostname: hermes
    username: jmbaubet
    password: "<HASH_JMBAUBET>"
    lock_passwd: false

  packages:
    - openssh-server
    - broadcom-sta-dkms
    - bluez
    - bluetooth
  ssh:
    install-server: true
    allow-pw: true

  late-commands:
    - curtin in-target -- useradd -m -s /bin/bash ors
    - curtin in-target -- bash -c 'echo "ors:<MOT_DE_PASSE_ORS>" | chpasswd'
    - curtin in-target -- bash -c 'deluser ors sudo 2>/dev/null || true'
    - curtin in-target -- usermod -aG sudo jmbaubet
    - curtin in-target -- swapon --all
    - curtin in-target -- tee /etc/modprobe.d/broadcom-wl.conf <<'WL'
blacklist b43
blacklist b43legacy
blacklist ssb
blacklist bcma
blacklist brcmfmac
blacklist brcmsmac
WL
    - curtin in-target -- update-initramfs -u
    - curtin in-target -- sed -i 's/#AutoEnable=false/AutoEnable=true/' /etc/bluetooth/main.conf
```

**Génération des mots de passe hachés** :

```bash
openssl passwd -6 "<mot_de_passe>"
```

Copier les chaînes `$6$...` dans `password` (pour `jmbaubet`) et dans le `chpasswd` de `late-commands` (pour `ors`).

---

## 13. Historique du document

| Date | Version | Modifications |
|---|---|---|
| 2026-11-16 | 1.0 | Version initiale — regroupe l'intégralité des opérations de la conversation : installation manuelle, préparation CIDATA, pilote Broadcom BCM4331, Netplan, script setup-hermes-network.sh, sauvegarde autoinstall-user-data, ébauche Bluetooth. |

### Points non résolus ou non testés

- **autoinstall.yaml** : la version du §12 est nettoyée mais **n'a pas été testée en l'état**. La version générée par l'installateur (`/var/log/installer/autoinstall-user-data`) est disponible pour comparaison.
- **Bluetooth** : non implémenté. La procédure §8 est documentaire.
- **Modification permanente du grub.cfg de la clé USB** : abandonnée (repackaging ISO complexe). L'ajout manuel du paramètre `autoinstall` au boot (§B.2.2) est la méthode retenue.
- **Noyau HWE 6.17** : incompatibilité connue avec `broadcom-sta-dkms` version `23ubuntu1.1`. Si le serveur est réinstallé avec un noyau HWE récent, prévoir la mise à jour vers `23ubuntu1.2` ou rester sur le noyau GA 6.8.