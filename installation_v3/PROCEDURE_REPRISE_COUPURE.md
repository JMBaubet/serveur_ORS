# Reprise du serveur Hermes après une coupure secteur

## Objet et limites

Cette procédure concerne les Mac mini mi-2012 `Macmini6,1` et
`Macmini6,2` de production et la V3.3 de l'installation Hermes. Elle
permet :

1. le démarrage automatique lorsque le courant revient ;
2. la réparation automatique des erreurs fsck réparables sans invite
   interactive ;
3. la reconnexion de Tailscale, de l'API et d'ORS sans intervention
   locale.

La réparation automatique peut perdre des données récemment écrites. Elle
ne remplace jamais une sauvegarde.

## Préparation

- Sauvegarder l'installation avec `sudo ./10_backup.sh`.
- Vérifier que la pile CMOS CR2032 est en bon état.
- Garder le serveur raccordé en Ethernet.
- Vérifier que l'ancien nœud Tailscale `hermes` a été supprimé ou renommé
  avant un réenregistrement from scratch.
- Ne réaliser le test physique qu'après l'installation complète et la
  validation de la phase 9.

## Installation de la résilience

Après la phase 2 :

```bash
cd /mnt/cidata/backup/installation_v3/scripts
sudo ./02b_power_recovery.sh --dry-run
sudo ./02b_power_recovery.sh
```

Le script refuse tout autre modèle que `Macmini6,1` ou `Macmini6,2`.
Il contrôle :

- le contrôleur LPC PCI `00:1f.0` ;
- le registre `0xa4.b`, attendu à `09` avant activation et `08` après ;
- la création et l'activation de `hermes-power-on.service` ;
- l'ajout de `fsck.repair=yes` sans retirer les options GRUB existantes ;
- la présence de l'option reconstruite dans `/boot/grub/grub.cfg`.

Le paramètre noyau devient actif au redémarrage suivant. Aucun contrôle
complet n'est forcé à chaque boot : `fsck.repair=yes` répond oui quand
systemd décide qu'un contrôle est nécessaire.

## Vérifications avant le test physique

```bash
sudo setpci -s 00:1f.0 0xa4.b
# 08

systemctl is-enabled hermes-power-on.service
systemctl is-active hermes-power-on.service

grep '^GRUB_CMDLINE_LINUX_DEFAULT=' /etc/default/grub
grep -o 'fsck.repair=yes' /boot/grub/grub.cfg | head -n1
```

Après un redémarrage normal :

```bash
grep -o 'fsck.repair=yes' /proc/cmdline
systemctl status tailscaled.service --no-pager
tailscale ip -4
# 100.118.62.10
systemctl status hermes-api.service --no-pager
curl -fsS http://100.118.62.10:9000/api/v1/ping
```

## Test réel d'une coupure

1. Confirmer que la sauvegarde est récente et lisible.
2. Couper l'alimentation du Mac mini pendant quelques secondes.
3. Rétablir le courant sans appuyer sur le bouton d'alimentation.
4. Attendre le démarrage du disque et de l'Ethernet.
5. Depuis un autre appareil du tailnet :

```bash
ping -c 3 hermes
ssh jmbaubet@hermes "uptime; tailscale status; systemctl --failed"
curl -fsS http://hermes:9000/api/v1/ping
```

6. Vérifier l'IHM `http://hermes:9000/admin/`.
7. Vérifier ORS indirectement via l'API et les tests de la phase 9.
8. Lancer `sudo ./09_validation.sh`.

## Diagnostic après une coupure

Si la machine ne redémarre pas :

```bash
# Depuis la console physique du Mac mini
sudo setpci -s 00:1f.0 0xa4.b
journalctl -b -u hermes-power-on.service --no-pager
journalctl -b -u systemd-fsck-root.service --no-pager
journalctl -b -p warning --no-pager
```

Si le démarrage s'arrête sur une invite fsck, ne pas modifier les
partitions à l'aveugle : relever le message, démarrer une sauvegarde ou
un support de secours, puis examiner le disque.

Si le système démarre mais Tailscale est absent :

```bash
systemctl status tailscaled.service --no-pager
journalctl -u tailscaled.service -n 100 --no-pager
ip -br addr show tailscale0
tailscale status
```

Si Tailscale fonctionne mais l'API ne répond pas :

```bash
systemctl status tailscaled.service hermes-api.service --no-pager
ss -tlnp | grep ':9000'
journalctl -u hermes-api.service -n 100 --no-pager
```

L'API doit écouter sur `100.118.62.10:9000`, jamais `0.0.0.0:9000`.
`hermes-api.service` attend Tailscale avec
`/usr/local/sbin/hermes-tailscale-ready` avant de démarrer.

## Retour arrière

Les fichiers remplacés sont sauvegardés par le script avec un suffixe
daté. Ne restaurer le registre PCI à `09` qu'après avoir compris la
cause du retour arrière ; dans la configuration Hermes, `08` est la
valeur attendue.

Pour GRUB, restaurer la dernière sauvegarde
`/etc/default/grub.bak.*`, exécuter `sudo update-grub`, puis redémarrer.
