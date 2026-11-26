# Mac mini mid-2012 sous Ubuntu Server 24.04 — Redémarrage automatique après coupure secteur

## Objectif

Configurer un Mac mini mid-2012 sous Ubuntu Server 24.04 pour qu'il :

1. redémarre automatiquement lorsque le courant revient après une coupure secteur ;
2. tente de réparer automatiquement le système de fichiers après un arrêt brutal, afin d'éviter un blocage sur une invite interactive `fsck`.

> Attention : la réparation automatique du système de fichiers privilégie la remise en route. Elle peut entraîner une perte de données récemment écrites ou de fichiers corrompus. C'est le compromis accepté pour garantir la disponibilité de la machine.

---

## 1. Activer le démarrage automatique après retour du courant

Sur un Mac, ce réglage est contrôlé par un registre bas niveau du chipset. Il n'est pas accessible via un BIOS/UEFI classique.

### 1.1. Identifier le contrôleur LPC

Commande :

```bash
lspci | grep -i "LPC"
```

Résultat observé sur cette machine :

```text
00:1f.0 ISA bridge: Intel Corporation HM77 Express Chipset LPC Controller (rev 04)
```

L'adresse PCI utilisée est donc :

```text
00:1f.0
```

### 1.2. Lire la valeur actuelle du registre

Commande :

```bash
sudo setpci -s 00:1f.0 0xa4.b
```

Résultat observé :

```text
09
```

La valeur `09` signifie que le Mac reste éteint après une coupure de courant.

### 1.3. Activer le démarrage automatique

Pour activer le démarrage automatique, il faut passer la valeur de `09` à `08` :

```bash
sudo setpci -s 00:1f.0 0xa4.b=08
```

Vérification :

```bash
sudo setpci -s 00:1f.0 0xa4.b
```

La valeur doit maintenant afficher `08` ou `8`.

### 1.4. Rendre le réglage persistant avec systemd

Ce réglage peut être perdu après une coupure de courant totale, notamment si la pile CMOS commence à faiblir. Il faut donc le réapplique à chaque démarrage via un service systemd.

Créer le fichier de service :

```bash
sudo nano /etc/systemd/system/auto-poweron.service
```

Contenu à ajouter :

```ini
[Unit]
Description=Activer le démarrage automatique après coupure de courant (Mac Mini 2012)
After=multi-user.target

[Service]
Type=oneshot
ExecStart=/usr/bin/setpci -s 00:1f.0 0xa4.b=08
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
```

Recharger systemd, activer et démarrer le service :

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now auto-poweron.service
```

L'option `--now` lance le service immédiatement, en plus de l'activer pour les prochains démarrages.

### 1.5. Remarque sur la persistance

Sur certains Mac mini, ce réglage peut persister de manière fiable même sans service systemd. Sur d'autres, il est perdu après une coupure de courant, en particulier si la pile CMOS CR2032 commence à faiblir.

La mise en place du service systemd est donc une mesure de sécurité robuste qui garantit le comportement souhaité dans tous les cas.

---

## 2. Gérer la reprise après un arrêt brutal

Après une coupure, Ubuntu tente normalement de vérifier et réparer les partitions. Cependant, il peut s'arrêter sur une invite interactive du type :

```text
RUN fsck MANUALLY
```

Cela bloque le démarrage automatique. Il faut donc configurer `fsck` pour qu'il répare automatiquement les erreurs sans intervention humaine.

### 2.1. Activer la réparation automatique de fsck

Éditer le fichier :

```bash
sudo nano /etc/default/rcS
```

Trouver la ligne :

```text
FSCKFIX=no
```

La remplacer par :

```text
FSCKFIX=yes
```

Cela indique à `fsck` d'exécuter une réparation automatique de type `fsck -y`, qui répond automatiquement « oui » aux questions de réparation.

### 2.2. Vérifier l'ordre de contrôle dans /etc/fstab

Éditer :

```bash
sudo nano /etc/fstab
```

Vérifier la sixième colonne, correspondant au champ `pass`.

Valeurs recommandées :

- `1` pour la partition racine `/` ;
- `2` pour les autres partitions de données ;
- `0` signifie qu'aucune vérification n'est effectuée au démarrage.

Exemple indicatif :

```text
UUID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx /     ext4 defaults 0 1
UUID=yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy /home ext4 defaults 0 2
```

### 2.3. Forcer la réparation avec systemd-fsck pour la racine

Sur Ubuntu 24.04, qui utilise systemd, ajouter une couche de sécurité en forçant `systemd-fsck` à réparer le système de fichiers racine.

Créer le répertoire de surcharge :

```bash
sudo mkdir -p /etc/systemd/system/systemd-fsck-root.service.d
```

Créer le fichier :

```bash
sudo nano /etc/systemd/system/systemd-fsck-root.service.d/override.conf
```

Contenu à ajouter :

```ini
[Service]
ExecStart=
ExecStart=/usr/lib/systemd/systemd-fsck --force --repair=yes /
```

Recharger la configuration systemd :

```bash
sudo systemctl daemon-reload
```

Cette configuration oblige `systemd-fsck` à tenter une réparation forcée sur la partition racine à chaque démarrage, ce qui maximise les chances que le système revienne en ligne automatiquement.

---

## 3. Résumé

En combinant ces deux volets, le Mac mini devrait :

1. redémarrer physiquement dès le retour du courant, grâce au service `auto-poweron.service` ;
2. rétablir le système de fichiers de manière autonome, grâce à `FSCKFIX=yes` et aux options de `systemd-fsck`, évitant ainsi de rester bloqué sur une invite de réparation manuelle.

---

## 4. Commandes récapitulatives

### Activation immédiate du démarrage automatique

```bash
sudo setpci -s 00:1f.0 0xa4.b=08
sudo setpci -s 00:1f.0 0xa4.b
```

### Création du service systemd

```bash
sudo nano /etc/systemd/system/auto-poweron.service
```

Contenu :

```ini
[Unit]
Description=Activer le démarrage automatique après coupure de courant (Mac Mini 2012)
After=multi-user.target

[Service]
Type=oneshot
ExecStart=/usr/bin/setpci -s 00:1f.0 0xa4.b=08
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
```

Activation :

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now auto-poweron.service
```

### Réparation automatique du système de fichiers

```bash
sudo nano /etc/default/rcS
```

Modifier :

```text
FSCKFIX=yes
```

Vérifier `/etc/fstab` :

```bash
sudo nano /etc/fstab
```

Forcer la réparation systemd pour la racine :

```bash
sudo mkdir -p /etc/systemd/system/systemd-fsck-root.service.d
sudo nano /etc/systemd/system/systemd-fsck-root.service.d/override.conf
```

Contenu :

```ini
[Service]
ExecStart=
ExecStart=/usr/lib/systemd/systemd-fsck --force --repair=yes /
```

Puis :

```bash
sudo systemctl daemon-reload
```

---

## 5. Avertissement final

La réparation automatique du système de fichiers ne remplace pas une sauvegarde. Après une coupure secteur, même avec `fsck -y`, des données peuvent être perdues ou corrompues.

Il est recommandé de :

- vérifier régulièrement l'état de la pile CMOS CR2032 du Mac mini ;
- effectuer des sauvegardes régulières ;
- tester le comportement de la machine lors d'une coupure secteur simulée, si possible.