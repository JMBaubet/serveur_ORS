# Installation automatisée d'Ubuntu Server 24.04.5 — Machine « hermes »

## 1. Objectif

Installer Ubuntu Server 24.04.5 sur la machine **hermes** avec :

- **Hostname** : `hermes`
- **Swap** : 8 Go (partition physique dédiée, sans LVM)
- **Utilisateurs** :
  - `jmbaubet` : avec accès `sudo`
  - `ors` : sans accès `sudo`
- **Réseau Ethernet statique** : `192.168.1.210/24`
- **Réseau Wi-Fi statique** : `192.168.1.211/24`
- **Pas de LVM** (partitions classiques GPT)

Le tout de manière **automatisée et reproductible** via un fichier `autoinstall.yaml`.

---

## 2. Prérequis

### Matériel / logiciel

- Une clé USB (≥ 2 Go).
- L'image ISO **Ubuntu Server 24.04.5 LTS** :
  - Téléchargement : https://releases.ubuntu.com/24.04/
  - Fichier attendu : `ubuntu-24.04.5-live-server-amd64.iso`
- Un accès réseau (pour récupérer les paquets pendant l'installation).
- Le nom réel des interfaces réseau de la machine (voir §3).

### Informations à préparer AVANT de lancer l'installation

Remplacer dans le fichier `autoinstall.yaml` :

| Élément | Valeur à fournir |
|---|---|
| Nom de l'interface Ethernet | ex. `enp0s3`, `eno1`, `enp1s0` … |
| Nom de l'interface Wi-Fi | ex. `wlp2s0`, `wlan0` … |
| Adresse IP de la passerelle | ex. `192.168.1.1` |
| SSID du Wi-Fi | nom du réseau Wi-Fi |
| Mot de passe du Wi-Fi | mot de passe du réseau |
| Mot de passe de `jmbaubet` | haché (voir §4) |
| Mot de passe de `ors` | haché (voir §4) |

---

## 3. Identifier les noms réels des interfaces réseau

**Important** : les noms `enp0s3` / `wlp2s0` sont des exemples. Il faut les remplacer par les noms réels de la machine cible, sinon le réseau ne fonctionnera pas.

### Méthode A — Depuis un Live USB Ubuntu

1. Démarrer la machine sur la clé USB Ubuntu.
2. Choisir « Try Ubuntu » (ou ouvrir un shell depuis l'installateur).
3. Exécuter :

   ```bash
   ip link
   ```

4. Noter les noms des interfaces :
   - Ethernet : interface commençant par `en…` (ex. `enp0s3`, `eno1`).
   - Wi-Fi : interface commençant par `wl…` (ex. `wlp2s0`, `wlan0`).

### Méthode B — Depuis une machine déjà installée

```bash
ip -br link
```

---

## 4. Générer les mots de passe hachés

L'installateur Ubuntu attend des mots de passe **hachés** (format SHA-512, préfixe `$6$`).

Sur n'importe quelle machine Linux :

```bash
openssl passwd -6 "MonMotDePasse"
```

Exemple de sortie :

```
$6$abcdefgh$xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

Répéter l'opération pour :
- `jmbaubet`
- `ors`

Conserver les deux chaînes `$6$…` pour les insérer dans `autoinstall.yaml`.

---

## 5. Créer le fichier `autoinstall.yaml`

Créer un fichier nommé exactement **`autoinstall.yaml`** (ou `user-data`) avec le contenu suivant, en **remplaçant tous les champs entre `< >`** :

```yaml
#cloud-config
autoinstall:
  version: 1

  # --- Identité et locale ---
  locale: fr_FR.UTF-8
  keyboard:
    layout: fr
  timezone: Europe/Paris

  # --- Configuration réseau ---
  # Remplacer les noms d'interface et les paramètres Wi-Fi
  network:
    version: 2
    renderer: networkd
    ethernets:
      <INTERFACE_ETHERNET>:          # ex. enp0s3
        dhcp4: false
        addresses: [192.168.1.210/24]
        routes:
          - to: default
            via: <IP_PASSERELLE>     # ex. 192.168.1.1
        nameservers:
          addresses: [223.5.5.5, 8.8.8.8]
    wifis:
      <INTERFACE_WIFI>:              # ex. wlp2s0
        dhcp4: false
        addresses: [192.168.1.211/24]
        routes:
          - to: default
            via: <IP_PASSERELLE>     # ex. 192.168.1.1
        nameservers:
          addresses: [223.5.5.5, 8.8.8.8]
        access-points:
          "<SSID_WIFI>":
            password: "<MOT_DE_PASSE_WIFI>"

  # --- Stockage : partitions classiques, SANS LVM ---
  # 1) Swap 8 Go  (partition physique)
  # 2) /  (ext4, reste du disque)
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

  # --- Utilisateur principal (avec sudo) ---
  identity:
    hostname: hermes
    username: jmbaubet
    password: "<HASH_JMBAUBET>"      # chaîne $6$… générée en §4
    lock_passwd: false

  # --- Paquets et SSH ---
  packages:
    - openssh-server
  ssh:
    install-server: true
    allow-pw: true

  # --- Scripts post-installation ---
  late-commands:
    # Création de l'utilisateur ors (sans sudo)
    - curtin in-target -- useradd -m -s /bin/bash ors
    - curtin in-target -- bash -c 'echo "ors:<MOT_DE_PASSE_ORS_EN_CLAIR>" | chpasswd'
    - curtin in-target -- bash -c 'deluser ors sudo 2>/dev/null || true'

    # Vérifier que jmbaubet est bien dans sudo
    - curtin in-target -- usermod -aG sudo jmbaubet

    # Activer la swap
    - curtin in-target -- swapon --all
```

---

## 6. Préparer la clé USB

### Méthode recommandée : ISO + cloud-init embarqué

1. **Graver l'ISO** sur la clé USB :

   ```bash
   sudo dd if=ubuntu-24.04.5-live-server-amd64.iso of=/dev/sdX bs=4M status=progress oflag=sync
   ```

   (Remplacer `/dev/sdX` par le périphérique réel de la clé — **vérifier avec `lsblk` avant**.)

2. **Créer une seconde partition** sur la clé nommée **`CIDATA`** :

   ```bash
   sudo sgdisk -n 2:0:0 -t 2:8300 -c 2:CIDATA /dev/sdX
   sudo mkfs.vfat -n CIDATA /dev/sdX2
   ```

3. **Monter la partition et y copier les fichiers** :

   ```bash
   sudo mkdir -p /mnt/cidata
   sudo mount /dev/sdX2 /mnt/cidata
   sudo cp autoinstall.yaml /mnt/cidata/autoinstall.yaml
   sudo cp autoinstall.yaml /mnt/cidata/user-data
   sudo touch /mnt/cidata/meta-data
   sudo umount /mnt/cidata
   ```

> Alternative : utiliser un serveur HTTP local pour servir le fichier `autoinstall.yaml` via l'option kernel `autoinstall ds=nocloud-net;s=http://…`.

---

## 7. Lancer l'installation

1. Brancher la clé USB sur la machine **hermes**.
2. Démarrer la machine et **choisir le boot USB** (F12 / F2 / Del selon le BIOS).
3. Dans le menu GRUB d'Ubuntu, **éditer la ligne de démarrage** (touche `e`).
4. Sur la ligne commençant par `linux`, **ajouter** à la fin :

   ```
   autoinstall
   ```

   Exemple :
   ```
   linux /casper/vmlinuz quiet --- autoinstall
   ```

5. Appuyer sur **F10** ou **Ctrl+X** pour démarrer.

L'installation se déroule alors **automatiquement**, sans aucune question.

---

## 8. Vérifications après installation

Se connecter (en console ou en SSH sur `192.168.1.210`) et vérifier :

### 8.1 Hostname

```bash
hostname
# doit afficher : hermes
```

### 8.2 Utilisateurs

```bash
id jmbaubet      # doit inclure le groupe sudo
id ors           # ne doit PAS inclure sudo
getent passwd jmbaubet ors
```

### 8.3 Swap

```bash
swapon --show
free -h
```

Attendu :
- `/dev/sda1` (ou équivalent) avec 8 Go de swap.

### 8.4 Absence de LVM

```bash
lsblk
```

Attendu :
```
sda
├─sda1   [SWAP]
└─sda2   /
```

**Pas** de `ubuntu-vg` / `ubuntu-lv`.

Vérifications complémentaires :

```bash
sudo pvs     # doit renvoyer "No physical volume found"
sudo vgs     # doit renvoyer "No volume group found"
sudo lvs     # doit renvoyer "No logical volume found"
```

### 8.5 Réseau

```bash
ip a
ip route
```

Attendu :
- Ethernet : `192.168.1.210/24`
- Wi-Fi : `192.168.1.211/24`
- Route par défaut via la passerelle.

Test de connectivité :

```bash
ping -c 3 192.168.1.1
ping -c 3 8.8.8.8
```

Test Wi-Fi :

```bash
nmcli dev status
nmcli con show
```

---

## 9. Rejouer l'installation

Le fichier `autoinstall.yaml` est **idempotent** : il suffit de relancer la procédure §6–§7 pour réinstaller la machine à l'identique.

**Conseil** : conserver ce fichier dans un dépôt Git avec un `README.md` documentant :

- la date d'installation,
- la version d'ISO utilisée,
- les noms d'interface réseau de la machine,
- tout écart éventuel avec les valeurs par défaut.

---

## 10. Points d'attention

1. **Noms d'interface** : à vérifier impérativement avant le premier lancement (§3).
2. **Mot de passe `ors`** : le mot de passe est en clair dans le `late-commands` (visible dans l'historique de l'installation). Pour un environnement de production, préférer un hash dans `chpasswd -e`.
3. **Wi-Fi + autoinstall** : si la machine n'a pas de carte Wi-Fi détectée au moment de l'installation, la section `wifis` sera ignorée silencieusement. Vérifier après coup avec `nmcli`.
4. **Disque cible** : `match: size: largest` sélectionne le plus grand disque. Si plusieurs disques de grande taille sont présents, remplacer par un match explicite (`/dev/sda` ou par numéro de série).
5. **UEFI vs Legacy** : la config suppose un démarrage UEFI (GPT). En Legacy BIOS, adapter `storage` (ajouter une partition `/boot` si nécessaire).
6. **Pas de LVM** : confirmé dans la config §5 — partitions physiques classiques, sans `lvm_volgroup` ni `lvm_partition`.