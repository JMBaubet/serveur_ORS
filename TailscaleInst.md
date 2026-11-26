# Guide complet : Tailscale sur Ubuntu 24.04
## Installation, configuration et administration

---

## 1. Installation de Tailscale sur Ubuntu 24.04

### Méthode recommandée : script officiel
La méthode la plus simple et la plus fiable pour installer Tailscale sur Ubuntu 24.04 (Noble Numbat) est d'utiliser le script d'installation officiel. Celui-ci détecte automatiquement votre distribution et configure le dépôt APT nécessaire.[reference:0]

```bash
curl -fsSL https://tailscale.com/install.sh | sh
```

### Méthode alternative : dépôt APT manuel
Si vous préférez ne pas exécuter un script provenant d'Internet, vous pouvez configurer le dépôt manuellement. Le nom de code pour Ubuntu 24.04 est **`noble`**.

```bash
# Ajouter la clé de signature
curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/noble.noarmor.gpg | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null

# Ajouter le dépôt
curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/noble.tailscale-keyring.list | sudo tee /etc/apt/sources.list.d/tailscale.list

# Mettre à jour et installer
sudo apt-get update
sudo apt-get install tailscale
```

### Méthode alternative : Snap
Tailscale est également disponible au format Snap.[reference:1]

```bash
sudo snap install tailscale
```

>[!warning]
>Cette solution n'est pas priviligiée car elle nous impose avoir les exe dans /snap/bin
>

---

## 2. Configuration initiale et connexion au réseau

### Démarrer le client et s'authentifier
Après l'installation, la commande `tailscale up` connecte votre machine au réseau Tailscale (votre "tailnet") et, si nécessaire, lance le processus d'authentification.[reference:2]

```bash
sudo tailscale up
```

Un **lien d'authentification** s'affiche dans le terminal. Ouvrez ce lien dans un navigateur web, connectez-vous avec votre compte Tailscale et autorisez l'appareil à rejoindre votre réseau.

### Alternative pour les serveurs : clé d'authentification
Pour les machines sans navigateur ou pour automatiser le déploiement, générez une **clé d'authentification** depuis la console d'administration (section **Settings > Keys**) et utilisez-la directement.[reference:3]

```bash
sudo tailscale up --auth-key=VOTRE_CLE_ICI
```

### Vérifier la connexion
Une fois authentifié, vérifiez que la machine est bien connectée et récupérez son adresse IP Tailscale.

```bash
# Afficher l'état de la connexion et la liste des pairs
tailscale status

# Afficher les adresses IPv4 et IPv6 attribuées à cette machine
tailscale ip
```

---

## 3. Actions à mener sur l'interface d'administration Tailscale

L'interface d'administration est accessible à l'adresse : **https://login.tailscale.com/admin** (ou `https://console.tailscale.com/admin`).

### 3.1 Gestion des appareils (Machines)

La page **Machines** est le point central pour superviser et contrôler tous les appareils de votre tailnet.[reference:4]

**Actions principales :**
- **Approuver un appareil** : Si l'approbation des appareils est activée, un nouvel appareil apparaît avec le statut *Needs approval*. Cliquez sur le menu `...` à droite de l'appareil et sélectionnez **Approve**.
- **Désactiver l'expiration de la clé** : Par défaut, les clés des appareils expirent (souvent après 180 jours). Pour un serveur ou un appareil critique, désactivez cette expiration via le menu `...` > **Disable Key Expiry**.[reference:5]
- **Modifier les paramètres de route** : Pour un appareil configuré comme *exit node* ou *subnet router*, ouvrez le menu `...` > **Edit route settings** et activez les routes souhaitées.[reference:6]
- **Gérer les tags** : Les tags permettent d'appliquer des politiques ACL basées sur des rôles plutôt que sur des adresses IP individuelles. Utilisez **Machine settings > Edit tags**.
- **Exporter la liste des appareils** : La page Machines permet d'exporter un inventaire de tous les appareils du tailnet.[reference:7]

### 3.2 Gestion des utilisateurs (Users)

La page **Users** permet d'inviter de nouveaux membres et de gérer les accès au tailnet.[reference:8]

**Actions principales :**
- **Inviter un utilisateur** : Cliquez sur **Invite users**, saisissez l'adresse e-mail de la personne et envoyez l'invitation. L'utilisateur recevra un e-mail pour créer son compte et installer Tailscale.
- **Révoquer l'accès** : Localisez l'utilisateur dans la liste et cliquez sur **Remove** ou désactivez son accès. La perte d'accès est immédiate.

### 3.3 Gestion des clés (Keys)

La page **Settings > Keys** permet de générer et de gérer différents types de clés.

**Actions principales :**
- **Générer une clé d'authentification (Auth key)** : Utilisée pour connecter des appareils sans interaction manuelle. Définissez une durée de validité et copiez la clé (elle commence par `tskey-auth-`).
- **Générer une clé d'API (API key)** : Utilisée pour interagir avec l'API Tailscale de manière programmatique. Copiez la clé (elle commence par `tskey-api-`).[reference:9]
- **Définir l'expiration par défaut des clés de nœud** : Dans la section **Key Expiry** de la page **Device management**, vous pouvez modifier la durée d'expiration par défaut pour tous les appareils.[reference:10]

### 3.4 Contrôle d'accès (Access Controls / ACLs)

La page **Access Controls** permet de définir précisément qui peut communiquer avec quoi sur le réseau, via un fichier de politique centralisé (format HuJSON).[reference:11]

**Actions principales :**
- **Utiliser l'éditeur visuel** : Cliquez sur **Add rule** dans l'onglet **General access rules** pour créer une règle de manière graphique. Définissez la **Source** (qui peut se connecter) et la **Destination** (vers quoi).
- **Modifier le fichier de politique** : Pour un contrôle avancé, éditez directement le fichier de politique (HuJSON). Vous pouvez y définir des groupes (`group:engineering`), des tags (`tag:server`) et des règles d'accès précises.[reference:12]
- **Créer des tags** : Dans le panneau **Tags** de la page Access Controls, sélectionnez **Create tag** pour définir un nouveau tag qui pourra être appliqué aux appareils et utilisé dans les règles ACL.[reference:13]
- **Valider une politique** : Utilisez la fonction **Validate ACL** pour vérifier la syntaxe JSON/HuJSON de votre politique avant de l'appliquer.[reference:14]

### 3.5 Configuration DNS et MagicDNS

La page **DNS** permet de configurer la résolution de noms pour votre tailnet.[reference:15]

**Actions principales :**
- **Activer MagicDNS** : Basculez l'interrupteur **MagicDNS** sur activé. Cela permet aux appareils de se joindre par leur nom d'hôte (par exemple, `mon-serveur`) au lieu de leur adresse IP Tailscale. Chaque tailnet reçoit un nom DNS de la forme `<nom>.ts.net`.[reference:16]
- **Ajouter des serveurs DNS** : Dans la section **Nameservers**, cliquez sur **Add nameserver** pour configurer un résolveur DNS personnalisé (par exemple, Cloudflare `1.1.1.1` ou Google `8.8.8.8`). Cochez **Override local DNS** pour forcer tous les nœuds à utiliser ce résolveur.[reference:17]
- **Configurer des domaines de recherche** : Ajoutez des domaines de recherche (search domains) pour simplifier la résolution de noms courts au sein de votre réseau.

### 3.6 Paramètres généraux (Settings > General)

La page **Settings > General** regroupe des options de configuration globale pour le tailnet.

**Actions principales :**
- **Activer/Désactiver l'approbation des appareils** : Basculez l'option **Device Approval** pour exiger une validation manuelle de chaque nouvel appareil avant qu'il ne rejoigne le réseau.[reference:18]
- **Gérer les politiques de sécurité** : D'autres paramètres de sécurité et de conformité peuvent être configurés à cet endroit selon votre plan Tailscale.

---

## 4. Résumé des commandes CLI essentielles

| Commande | Description |
|---|---|
| `sudo tailscale up` | Connecter la machine au tailnet et lancer l'authentification |
| `sudo tailscale up --auth-key=CLE` | Se connecter avec une clé d'authentification (sans navigateur) |
| `tailscale status` | Afficher l'état de la connexion et la liste des pairs |
| `tailscale ip` | Afficher les adresses IP Tailscale (IPv4 et IPv6) de la machine |
| `sudo tailscale down` | Déconnecter la machine du tailnet |
| `sudo tailscale set --exit-node=IP` | Utiliser un autre appareil comme *exit node* |
| `sudo tailscale up --advertise-exit-node` | Proposer cette machine comme *exit node* |

---

## 5. Points importants à retenir

1.  **Installation** : Le script `curl -fsSL https://tailscale.com/install.sh | sh` est la méthode la plus simple et fonctionne parfaitement sur Ubuntu 24.04.
2.  **Connexion** : `sudo tailscale up` est la commande universelle pour rejoindre le réseau. L'authentification se fait via un lien web, ou via une clé d'authentification pour les serveurs.
3.  **Administration** : La console d'administration (`login.tailscale.com/admin`) est le centre de contrôle. Les pages clés sont **Machines** (appareils), **Users** (utilisateurs), **Access Controls** (sécurité réseau), **DNS** (MagicDNS) et **Settings > Keys** (clés).
4.  **Bonnes pratiques** : Désactivez l'expiration de la clé pour les serveurs critiques, activez MagicDNS pour simplifier la connexion par nom, et utilisez les tags et les ACL pour segmenter finement les accès.