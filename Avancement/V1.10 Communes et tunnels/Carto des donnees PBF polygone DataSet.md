# Cartographie des données : PBF, Polygones et Datasets

Ce document illustre les relations spatiales et logiques entre les fichiers sources OpenStreetMap (`.osm.pbf`), les zones de découpe (polygones) et les jeux de données finaux (datasets) générés par le serveur `hermes`. Il détaille également les fichiers générés à chaque étape, leur localisation et leur taille approximative.

**Légende des tags :**
*   🟢 **PERMANENT** : Fichier à conserver, indispensable au fonctionnement ou coûteux à régénérer.
*   🟠 **TEMPORAIRE** : Fichier de travail, supprimé automatiquement à la fin du processus ou pouvant l'être sans impact.

---

## 1. Les trois niveaux de données

1. **Fichiers OSM.pbf (Sources) 🟢**
   Extraits régionaux téléchargés depuis Geofabrik. Stockés dans `/srv/hermes/pbf/`.
   *IdF (~324 Mo), PACA (~373 Mo), Monaco (~691 Ko), Italie Nord-Ouest (~568 Mo), Catalogne (~261 Mo), Valence (~135 Mo).*
2. **Polygones (Zones de découpe) 🟢**
   Formes géométriques (ex: rayon de 100 km) servant d'emporte-pièce. Stockés dans `/srv/hermes/polygons/`.
   *Nice, Cambrils, Calp. (L'IdF n'a pas de polygone car on prend la région entière).*
3. **Datasets (Résultats) 🟢**
   Jeux de données finaux compilés par `hermes-api`. Ce sont des assemblages de PBF entiers ou d'extraits. Stockés dans `/srv/hermes/datasets/<id>/`.
   *France, Espagne, Europe.*

---

## 2. Représentation spatiale et logique des Datasets

Le schéma ci-dessous montre comment les **polygones** découpent les **PBF sources**, et comment ces morceaux sont assemblés pour former les **Datasets finaux**. Les liens pointillés représentent l'appartenance géographique, les liens pleins (colorés) représentent les flux de données.

```mermaid
flowchart TD
    subgraph Europe["PBF Sources (Emprises géographiques)"]
        direction LR
        
        subgraph FR["France"]
            subgraph
                PBF_IdF["PBF : Île-de-France\n(~324 Mo)"]
                PBF_IdF -.-> Poly_IdF((Pas de polygone\nRégion entière))
            end
            PBF_PACA["PBF : PACA\n(~373 Mo)"]
            Poly_Nice(("Polygone : Nice\n(~5 Ko)"))
            
            PBF_PACA -.-> Poly_Nice
        end

        subgraph MC["Monaco"]
            PBF_Monaco["PBF : Monaco\n(~691 Ko)"]
            PBF_Monaco -.-> Poly_Nice
        end

        subgraph IT["Italie"]
            PBF_Italie["PBF : Italie N-O\n(~568 Mo)"]
            PBF_Italie -.-> Poly_Nice
        end

        subgraph ES["Espagne"]
            PBF_Cataluna["PBF : Catalogne\n(~261 Mo)"]
            PBF_Valence["PBF : Valence\n(~135 Mo)"]
            Poly_Cambrils(("Polygone : Cambrils\n(~5 Ko)"))
            Poly_Calp(("Polygone : Calp\n(~5 Ko)"))
            
            PBF_Cataluna -.-> Poly_Cambrils
            PBF_Valence -.-> Poly_Calp
        end
    end

    subgraph Datasets["Datasets Finaux (Assemblages)"]
        direction TB
        DS_FR["🇫🇷 Dataset : FRANCE\n(PBF IdF + Extract Nice)\nPBF: ~350 Mo | Graphe: ~1.5 Go"]
        DS_ES["🇪🇸 Dataset : ESPAGNE\n(Extract Cambrils + Extract Calp)\nPBF: ~35 Mo | Graphe: ~350 Mo"]
        DS_EU["🇪🇺 Dataset : EUROPE\n(Tout combiné)\nPBF: ~385 Mo | Graphe: ~1.8 Go"]
    end

    %% Liens vers Datasets (L'ordre définit le linkStyle)
    %% Index 0 à 5 : liens pointillés (non stylés, restent noirs)
    %% Index 6 et 7 : France (Rouge)
    PBF_IdF == "Inclus brut" ==> DS_FR
    Poly_Nice == "Extrait" ==> DS_FR
    
    %% Index 8 et 9 : Espagne (Orange)
    Poly_Cambrils == "Extrait" ==> DS_ES
    Poly_Calp == "Extrait" ==> DS_ES
    
    %% Index 10 à 13 : Europe (Bleu)
    PBF_IdF == "Inclus brut" ==> DS_EU
    Poly_Nice == "Extrait" ==> DS_EU
    Poly_Cambrils == "Extrait" ==> DS_EU
    Poly_Calp == "Extrait" ==> DS_EU

    %% Styles des liens vers les datasets
    %% Rouge pour France
    linkStyle 6,7 stroke:#ff0000,stroke-width:6px; 
    %% Orange pour Espagne
    linkStyle 8,9 stroke:#ff9800,stroke-width:4px; 
    %% Bleu pour Europe     
    linkStyle 10,11,12,13 stroke:#2196f3,stroke-width:2px;

    classDef pbf fill:#e1f5fe,stroke:#0288d1,stroke-width:2px;
    classDef poly fill:#fff9c4,stroke:#fbc02d,stroke-width:2px;
    classDef ds fill:#c8e6c9,stroke:#388e3c,stroke-width:2px;
    
    class PBF_IdF,PBF_PACA,PBF_Italie,PBF_Monaco,PBF_Cataluna,PBF_Valence pbf;
    class Poly_Nice,Poly_Cambrils,Poly_Calp poly;
    class DS_FR,DS_ES,DS_EU ds;
```

---

## 3. Logique de construction et fichiers générés

Voici le détail pas-à-pas de la construction par `hermes-api` pour un dataset (exemple : France).

### Étape 1 : Initialisation
*   **Action** : Création du dossier du dataset et du manifest.
*   **Fichier généré** : 
    *   `/srv/hermes/datasets/france/manifest.json` 🟢 (~1 Ko) : métadonnées (status, date).
    *   `/srv/hermes/datasets/france/ors-config.yml` 🟢 (~1 Ko) : configuration d'ORS.

### Étape 2 : Traitement des PBF (Mode `zones`)
*   **Action** : Découpe des PBF sources (PACA, Monaco, Italie) avec le polygone "Nice".
*   **Fichiers temporaires générés** :
    *   `/srv/hermes/datasets/france/extracts/extract-paca.osm.pbf` 🟠 (~25 Mo)
    *   `/srv/hermes/datasets/france/extracts/extract-monaco.osm.pbf` 🟠 (~0.5 Mo)
    *   `/srv/hermes/datasets/france/extracts/extract-italie.osm.pbf` 🟠 (~15 Mo)

### Étape 3 : Fusion (Merge)
*   **Action** : `osmium merge` assemble l'IdF (entier) et les extraits de Nice.
*   **Fichier généré** :
    *   `/srv/hermes/datasets/france/routing.osm.pbf` 🟢 (~350 Mo) : Le fichier PBF fusionné final.

### Étape 4 : Génération du graphe ORS
*   **Action** : `ors.jar` lit le `routing.osm.pbf` et construit le graphe.
*   **Fichiers générés** :
    *   `/srv/hermes/datasets/france/graphs/` 🟢 (~1.5 Go) : Graphe routier.
    *   `/srv/hermes/datasets/france/elevation_cache/` 🟢 (~500 Mo) : Tuiles SRTM.
    *   `/srv/hermes/datasets/france/logs/` 🟢 (~1 Mo) : Logs de construction.

### Étape 5 : Nettoyage
*   **Action** : Le serveur supprime le dossier `extracts/` temporaire. Seuls les fichiers 🟢 restent.

### Étape 6 : Enrichissement (Aux)
*   **Action** : Lancement via `POST /aux/prepare`.
*   **Fichiers générés** :
    *   `/srv/hermes/datasets/france/communes.geojson` 🟢 (~10 Mo)
    *   `/srv/hermes/datasets/france/tunnels-logiques.json` 🟢 (~300 Ko)
    *   `/srv/hermes/datasets/france/mm/` 🟢 (~300 Mo)

---

## 4. Tableau Récapitulatif des Fichiers par Dataset

| Dataset | Étape | Fichier / Dossier | Emplacement | Taille approx. | Statut |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **France** | Découpe | `extract-*.osm.pbf` | `.../france/extracts/` | ~40 Mo | 🟠 **Temporaire** |
| | Fusion | `routing.osm.pbf` | `.../france/` | **~350 Mo** | 🟢 Permanent |
| | Routage | `graphs/` | `.../france/` | **~1.5 Go** | 🟢 Permanent |
| | Altimétrie | `elevation_cache/` | `.../france/` | **~500 Mo** | 🟢 Permanent |
| | Aux | `communes.geojson` | `.../france/` | **~10 Mo** | 🟢 Permanent |
| | Aux | `mm/` | `.../france/` | **~300 Mo** | 🟢 Permanent |
| **Espagne** | Découpe | `extract-cambrils.osm.pbf` | `.../espagne/extracts/` | ~20 Mo | 🟠 **Temporaire** |
| | Découpe | `extract-calp.osm.pbf` | `.../espagne/extracts/` | ~15 Mo | 🟠 **Temporaire** |
| | Fusion | `routing.osm.pbf` | `.../espagne/` | **~35 Mo** | 🟢 Permanent |
| | Routage | `graphs/` | `.../espagne/` | **~350 Mo** | 🟢 Permanent |
| | Altimétrie | `elevation_cache/` | `.../espagne/` | **~150 Mo** | 🟢 Permanent |
| | Aux | `communes.geojson` | `.../espagne/` | **~3 Mo** | 🟢 Permanent |
| | Aux | `mm/` | `.../espagne/` | **~80 Mo** | 🟢 Permanent |
| **Europe** | Découpe | `extract-*.osm.pbf` | `.../europe/extracts/` | ~75 Mo | 🟠 **Temporaire** |
| | Fusion | `routing.osm.pbf` | `.../europe/` | **~385 Mo** | 🟢 Permanent |
| | Routage | `graphs/` | `.../europe/` | **~1.8 Go** | 🟢 Permanent |
| | Altimétrie | `elevation_cache/` | `.../europe/` | **~650 Mo** | 🟢 Permanent |
| | Aux | `communes.geojson` | `.../europe/` | **~13 Mo** | 🟢 Permanent |
| | Aux | `mm/` | `.../europe/` | **~380 Mo** | 🟢 Permanent |

---

## 5. Synthèse des données sources (PBF)

| Fichier PBF Source | Emplacement | Taille approx. | Statut |
| :--- | :--- | :--- | :--- |
| `ile-de-france-latest.osm.pbf` | `/srv/hermes/pbf/` | ~324 Mo | 🟢 Permanent |
| `provence-alpes-cote-dazur-latest.osm.pbf` | `/srv/hermes/pbf/` | ~373 Mo | 🟢 Permanent |
| `monaco-latest.osm.pbf` | `/srv/hermes/pbf/` | ~691 Ko | 🟢 Permanent |
| `italy-nord-ovest-latest.osm.pbf` | `/srv/hermes/pbf/` | ~568 Mo | 🟢 Permanent |
| `cataluna-latest.osm.pbf` | `/srv/hermes/pbf/` | ~261 Mo | 🟢 Permanent |
| `valencia-latest.osm.pbf` | `/srv/hermes/pbf/` | ~135 Mo | 🟢 Permanent |

*Note : Les polygones (fichiers `.geojson`) sont stockés dans `/srv/hermes/polygons/` et pèsent environ 5 Ko chacun.*