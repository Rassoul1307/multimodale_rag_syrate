# 🧠 Explication Complète du VLM (Vision Language Model) — `vlm_client.py`

> **Fichier source :** `vlm_client.py`  
> **Utilisé dans :** `multimodal_rag.py` → méthode `_create_document_from_alert()`  
> **Rôle global :** Le VLM est le composant qui **analyse les images** (caméras de surveillance) et en extrait des attributs visuels structurés (couleurs de vêtements, type de véhicule, caractéristiques du visage, etc.) pour alimenter la base vectorielle.

---

## 📋 Table des Matières

1. [Qu'est-ce que le VLM ?](#1-quest-ce-que-le-vlm)
2. [Étape 0 — Initialisation du client](#2-étape-0--initialisation-du-client)
3. [Étape 1 — Détermination du type de détection](#3-étape-1--détermination-du-type-de-détection)
4. [Étape 2 — Envoi de l'image au VLM (`get_attributes`)](#4-étape-2--envoi-de-limage-au-vlm-get_attributes)
5. [Étape 3 — Normalisation des attributs corps (`normalize_body_attributes_fr`)](#5-étape-3--normalisation-des-attributs-corps-normalize_body_attributes_fr)
6. [Étape 4 — Aplatissement des attributs (`_flatten_attributes`)](#6-étape-4--aplatissement-des-attributs-_flatten_attributes)
7. [Étape 5 — Génération de la description textuelle (`get_description_with_llm`)](#7-étape-5--génération-de-la-description-textuelle-get_description_with_llm)
8. [Étape 6 — Fallback : description par règles (`get_description_text`)](#8-étape-6--fallback--description-par-règles-get_description_text)
9. [Étape 7 — Construction du document textuel pour l'index vectoriel](#9-étape-7--construction-du-document-textuel-pour-lindex-vectoriel)
10. [Résumé visuel du flux complet](#10-résumé-visuel-du-flux-complet)
11. [Détail des attributs extraits par type de détection](#11-détail-des-attributs-extraits-par-type-de-détection)

---

## 1. Qu'est-ce que le VLM ?

Le **VLM (Vision Language Model)** est un modèle d'IA hébergé sur un **endpoint NVIDIA externe**. Il reçoit une image encodée en Base64 et un type de détection (`"car"`, `"body"`, ou `"face"`), et retourne des **attributs visuels structurés** en JSON.

Le client Python `VLMClient` (dans `vlm_client.py`) est le **pont** entre le système RAG et ce modèle distant.

```
Image (Base64) ──────────────────────▶ [Endpoint NVIDIA VLM]
                  + detection_type             │
                  + api_key (optionnel)        │
                                        Attributs JSON
                                              ▼
                              {couleur_haut, type_haut, sexe, ...}
```

---

## 2. Étape 0 — Initialisation du client

**Fichier :** `vlm_client.py`, ligne 55  
**Appelé dans :** `main.py` ou `multimodal_rag.py`

```python
vlm_client = VLMClient(url="http://...", api_key="xxxxx")
```

### Ce qui se passe :
| Paramètre | Description |
|-----------|-------------|
| `url` | L'URL de l'endpoint NVIDIA VLM (ex: `http://mon-serveur:8080/predict`) |
| `api_key` | Clé optionnelle pour l'authentification. Si non fournie, le système la cherche dans la variable d'environnement `VALIDATOR_API_KEY` |

```python
self.url = url
self.api_key = api_key or os.environ.get("VALIDATOR_API_KEY")
```

**Résultat :** Un objet `VLMClient` prêt à communiquer avec le serveur VLM.

---

## 3. Étape 1 — Détermination du type de détection

**Fichier :** `multimodal_rag.py`, méthode `_determine_detection_type()`, ligne 289  
**Appelé avant le VLM** pour savoir quel type d'analyse effectuer.

### Ce qui se passe :
Le système lit le **titre de l'alerte** provenant de la base de données PostgreSQL et le compare à des mots-clés prédéfinis :

```
Titre de l'alerte (ex: "VEHICLE_DETECTION")
          │
          ▼
  Contient "VEHICLE", "NON_MOTOR", "PLATE", "PARK" ?
          │ OUI → detection_type = "car"
          │ NON
          ▼
  Contient "FACE", "STRANGER", "BODY_CAPTURE", "PEDESTRIAN", etc. ?
          │ OUI + "FACE" dans le titre → detection_type = "face"
          │ OUI sans "FACE"           → detection_type = "body"
          │ NON                       → retourne None (alerte ignorée)
```

### Mots-clés utilisés :

**Véhicules (`"car"`) :**
- `VEHICLE`, `NON_MOTOR`, `PLATE`, `PARK`

**Corps/Personne (`"body"`) :**
- `BODY_CAPTURE`, `PEDESTRIAN`, `CROSS_LINE`, `LEAVE_POST`, `INTRUSION`, `TRIPWIRE`, `OVERWALL`, `CLIMB`, `WANDER`, `FIGHT`, `EXIT`, `GATHERING`, `SMOKING`, `RUN`, `CALL`, `FALL`, `WATCH_PHONE`, `SLEEP`, `HOLDWEAPON`, `SAFETY_CAP`, `REFLECTIVE_VEST`, `SAFETY_UNIFORM`, `STRANGER`

**Visage (`"face"`) :**
- Tout titre contenant `FACE` (ex: `FACE_CAPTURE`, `FACE_COMPARISON_SUCCESSFUL`, `FACE_LOW_COMPARISON_SCORE`)

> ⚠️ **Important :** Si le type ne peut pas être déterminé, l'alerte est **ignorée** et aucun document n'est créé pour elle.

---

## 4. Étape 2 — Envoi de l'image au VLM (`get_attributes`)

**Fichier :** `vlm_client.py`, méthode `get_attributes()`, ligne 66  
**Appelé dans :** `multimodal_rag.py`, ligne 360

```python
raw_attributes = self.vlm_client.get_attributes(image_b64, detection_type)
```

### Ce qui se passe étape par étape :

#### 4.1 — Construction du payload HTTP
```python
payload = {
    "image_base64": image_b64,      # L'image en Base64
    "detection_type": detection_type # "car", "body" ou "face"
}
```
Si une **bounding box** (`bbox`) est fournie (zone de l'image à analyser), elle est ajoutée :
```python
payload["bbox"] = {"x": int, "y": int, "width": int, "height": int}
```

#### 4.2 — Construction des headers HTTP
```python
headers = {"Content-Type": "application/json"}
if self.api_key:
    headers["X-API-Key"] = self.api_key  # Authentification
```

#### 4.3 — Envoi de la requête POST
```python
response = requests.post(
    self.url,
    json=payload,
    headers=headers,
    timeout=120   # Timeout de 2 minutes
)
response.raise_for_status()  # Raise si erreur HTTP
return response.json()       # Retourne le JSON de réponse
```

#### 4.4 — Gestion des erreurs
En cas d'erreur réseau (timeout, serveur hors ligne, etc.) :
```python
except requests.exceptions.RequestException as e:
    print(f"Error calling VLM endpoint: {e}")
    return {}   # Retourne un dict vide → attributs vides
```

### Exemple de réponse du VLM (type `"body"`) :
```json
{
  "success": true,
  "content": {
    "detection_type": "body",
    "attributes": {
      "couleur_haut": "bleu",
      "type_haut": "chemise",
      "couleur_bas": "noir",
      "type_bas": "pantalon",
      "sac": "non",
      "parapluie": "non"
    }
  }
}
```

### Exemple de réponse du VLM (type `"face"`) :
```json
{
  "success": true,
  "content": {
    "detection_type": "face",
    "attributes": {
      "sexe": "homme",
      "age": "25-34",
      "teint_de_peau": "clair",
      "coiffure": "cheveux courts",
      "barbe": "oui",
      "moustache": "non",
      "chapeau": "non",
      "capuche": "non",
      "masque": "non",
      "lunettes": "oui"
    }
  }
}
```

### Exemple de réponse du VLM (type `"car"`) :
```json
{
  "success": true,
  "content": {
    "detection_type": "car",
    "attributes": {
      "type_de_vehicule": "voiture",
      "marque": "Toyota",
      "couleur": "rouge"
    }
  }
}
```

---

## 5. Étape 3 — Normalisation des attributs corps (`normalize_body_attributes_fr`)

**Fichier :** `vlm_client.py`, méthode `normalize_body_attributes_fr()`, ligne 12  
**Appelé dans :** `multimodal_rag.py`, ligne 362 — **uniquement pour `detection_type == "body"`**

```python
if detection_type == "body":
    raw_attributes = self.vlm_client.normalize_body_attributes_fr(raw_attributes)
```

### Ce qui se passe :
Cette méthode transforme et renomme les clés des attributs corporels pour les rendre plus lisibles en français, et **convertit certaines valeurs en booléens** :

| Clé originale (VLM) | Clé normalisée (FR) | Transformation |
|---------------------|---------------------|----------------|
| `couleur_haut` | `couleur_vêtement_du_haut` | Valeur texte inchangée |
| `type_haut` | `type_vêtement_du_haut` | Valeur texte inchangée |
| `couleur_bas` | `couleur_vêtement_du_bas` | Valeur texte inchangée |
| `type_bas` | `type_vêtement_du_bas` | Valeur texte inchangée |
| `sac` | `porte_sac` | `"non"` → `False`, sinon → `True` |
| `parapluie` | `porte_parapluie` | `"non"` → `False`, sinon → `True` |

Le `detection_type` est également renommé de `"body"` vers `"corps"`.

### Exemple de transformation :
**Avant (réponse brute VLM) :**
```json
{
  "success": true,
  "content": {
    "detection_type": "body",
    "attributes": {
      "couleur_haut": "bleu",
      "type_haut": "chemise",
      "sac": "non",
      "parapluie": "oui"
    }
  }
}
```

**Après normalisation :**
```json
{
  "success": true,
  "content": {
    "detection_type": "corps",
    "attributes": {
      "couleur_vêtement_du_haut": "bleu",
      "type_vêtement_du_haut": "chemise",
      "porte_sac": false,
      "porte_parapluie": true
    }
  }
}
```

> ⚠️ Si la réponse n'a pas `"success": true` ou si `detection_type != "body"`, la méthode retourne les attributs inchangés.

---

## 6. Étape 4 — Aplatissement des attributs (`_flatten_attributes`)

**Fichier :** `multimodal_rag.py`, méthode `_flatten_attributes()`, ligne 250  
**Appelé dans :** `multimodal_rag.py`, ligne 365

```python
flat_attrs = self._flatten_attributes(raw_attributes)
```

### Ce qui se passe :
La réponse du VLM est **imbriquée** (`content → attributes → {...}`). Cette méthode extrait les attributs en un dictionnaire plat pour faciliter leur utilisation.

```
Réponse brute VLM (imbriquée) :
{
  "success": true,
  "content": {
    "detection_type": "corps",
    "attributes": { "couleur_vêtement_du_haut": "bleu", ... }  ← cible
  }
}
          │
          ▼ _flatten_attributes()
          │
{
  "couleur_vêtement_du_haut": "bleu",
  "type_vêtement_du_haut": "chemise",
  "porte_sac": false,
  ...
}
```

### Règles appliquées :
1. Cherche d'abord `content → attributes` (structure VLM standard)
2. Sinon cherche directement `attributes`
3. Sinon suppose que le dict est déjà plat
4. **Exclut** les valeurs `None` ou chaînes vides `""`

**Résultat :** Un dictionnaire propre et plat avec uniquement les attributs ayant une valeur valide.

---

## 7. Étape 5 — Génération de la description textuelle (`get_description_with_llm`)

**Fichier :** `vlm_client.py`, méthode `get_description_with_llm()`, ligne 173  
**Appelé dans :** `multimodal_rag.py`, ligne 369

```python
vlm_description = self.vlm_client.get_description_with_llm(
    raw_attributes, detection_type, llm_model=self.llm_model
)
```

### Ce qui se passe :

#### 7.1 — Préparation du prompt pour le LLM
Les attributs JSON sont convertis en texte lisible et un prompt est construit (en français) :

```
Tu es un assistant qui transforme des attributs visuels en une description détaillée.
Voici les attributs extraits :
{
  "couleur_vêtement_du_haut": "bleu",
  "type_vêtement_du_haut": "chemise",
  "porte_sac": false
}

Utilise ces attributs pour rédiger une description précise et concise...
Si le detection_type est 'body', donne une description de la personne.
...
Retourne uniquement le texte de la description, en une ou deux phrases claires, sans métadiscours ni JSON.
```

#### 7.2 — Appel au LLM (OpenAI via LlamaIndex)
```python
from llama_index.llms.openai import OpenAI
from llama_index.core import Settings

resp = Settings.llm.complete(prompt)
text = resp.text
return text.strip()
```

#### 7.3 — Exemple de sortie LLM
**Pour un body :**
> *"Une personne portant une chemise bleue et un pantalon noir. Elle ne porte ni sac ni parapluie."*

**Pour un face :**
> *"Un homme d'environ 25-34 ans avec un teint clair, des cheveux courts et une barbe. Il porte des lunettes."*

**Pour une car :**
> *"Une Toyota rouge de type voiture particulière."*

#### 7.4 — Fallback en cas d'erreur LLM
Si le LLM est indisponible ou génère une erreur :
```python
except Exception as e:
    print(f"LLM description generation failed: {e}. Using fallback formatter.")
    return self.get_description_text(attributes, detection_type)
```
→ Le système bascule automatiquement sur la méthode de description par règles (voir Étape 6).

---

## 8. Étape 6 — Fallback : description par règles (`get_description_text`)

**Fichier :** `vlm_client.py`, méthode `get_description_text()`, ligne 108  
**Utilisé :** en fallback si le LLM est indisponible, ou dans le mode offline

### Ce qui se passe :
Une description textuelle est construite **manuellement** en concaténant les attributs :

**Pour `"car"` :**
```
Vehicle detected:. Type: voiture. marque: Toyota. couleur: rouge
```

**Pour `"body"` :**
```
Person detected:. couleur de l'habillement du haut: bleu. Type de l'habillement du haut: chemise. couleur de l'habillement du bas: noir. type de l'habillement du bas: pantalon
```

**Pour `"face"` :**
```
Face detected:. Genre: homme. Age: 25-34. teint de peau: clair. coiffure: cheveux courts. barbe: oui. lunettes: oui
```

> Cette méthode est plus mécanique et moins naturelle que la version LLM, mais elle ne dépend d'aucune API externe.

---

## 9. Étape 7 — Construction du document textuel pour l'index vectoriel

**Fichier :** `multimodal_rag.py`, méthode `_create_document_from_alert()`, ligne 371  
**Cette étape utilise** le résultat du VLM pour créer un `TextNode` LlamaIndex.

### Ce qui se passe :
Toutes les informations (métadonnées de l'alerte + description VLM) sont combinées en un **document textuel** :

```
text_content = """
Event: BODY_CAPTURE
Event Description: Détection d'une personne
Module: CAM_ENTREE
Date: 2025-12-15 10:23:45
Camera ID: CAM_001
Visual Description: Une personne portant une chemise bleue et un pantalon noir.
"""
```

Ce texte sera **vectorisé** (transformé en embedding) par le modèle OpenAI Embedding pour être stocké dans **ChromaDB**.

### Les métadonnées stockées :
```python
meta = {
    "alert_id": "uuid-...",
    "Event": "BODY_CAPTURE",
    "Event description": "Détection d'une personne",
    "application": "CAM_ENTREE",
    "tenancy_id": "tenant-123",
    "date": "2025-12-15 10:23:45",
    "camera_id": "CAM_001",
    "detection_type": "body",
    "image_base64": "alert_uuid-...",
    # + Tous les attributs VLM aplatis :
    "couleur_vêtement_du_haut": "bleu",
    "type_vêtement_du_haut": "chemise",
    "porte_sac": False,
    ...
}
```

> Les attributs VLM sont ajoutés au niveau **top-level** des métadonnées du document, ce qui permet à l'auto-retriever de les filtrer directement lors des recherches.

---

## 10. Résumé visuel du flux complet

```
┌─────────────────────────────────────────────────────────────────────┐
│                    FLUX COMPLET DU VLM                              │
└─────────────────────────────────────────────────────────────────────┘

  [Base de données PostgreSQL]
          │
          │ fetch_alerts()
          ▼
  [Alerte brute : {id, title, application, date, camera_id, image...}]
          │
          │ _determine_detection_type(alert)
          ▼
  [detection_type = "car" | "body" | "face" | None]
          │
          │ (Si None → alerte ignorée)
          │
          │ get_image_base64_from_alert(alert)
          ▼
  [image_b64 = "base64string..."]
          │
          │ vlm_client.get_attributes(image_b64, detection_type)
          ▼
  [Requête HTTP POST → Endpoint NVIDIA VLM]
  {image_base64: "...", detection_type: "body", X-API-Key: "..."}
          │
          │    [Réponse JSON brute du VLM]
          ▼
  {"success": true, "content": {"detection_type": "body", "attributes": {...}}}
          │
          │ (Si detection_type == "body")
          │ normalize_body_attributes_fr(raw_attributes)
          ▼
  {"success": true, "content": {"detection_type": "corps", "attributes": {clés FR, booléens}}}
          │
          │ _flatten_attributes(raw_attributes)
          ▼
  {"couleur_vêtement_du_haut": "bleu", "porte_sac": false, ...}
          │
          │ vlm_client.get_description_with_llm(raw_attributes, detection_type)
          ▼
  [Prompt envoyé au LLM OpenAI]
          │
          │ (Si LLM OK)          (Si LLM échoue)
          ▼                             ▼
  "Une personne portant..."    get_description_text() → "Person detected:..."
          │                             │
          └──────────────┬──────────────┘
                         ▼
  [text_content = "Event: BODY_CAPTURE\nVisual Description: Une personne portant..."]
                         │
                         │ TextNode(text=text_content, metadata={...attributs VLM...})
                         ▼
  [Document LlamaIndex avec embedding vectoriel → ChromaDB]
```

---

## 11. Détail des attributs extraits par type de détection

### 🚗 Type `"car"` — Véhicules
| Attribut | Description | Exemple |
|----------|-------------|---------|
| `type_de_vehicule` | Type de véhicule | `"voiture"`, `"camion"`, `"moto"` |
| `marque` | Marque du véhicule | `"Toyota"`, `"BMW"`, `"Peugeot"` |
| `couleur` | Couleur du véhicule | `"rouge"`, `"blanc"`, `"noir"` |

### 🧍 Type `"body"` — Corps/Personne (après normalisation FR)
| Attribut (normalisé) | Description | Exemple |
|---------------------|-------------|---------|
| `couleur_vêtement_du_haut` | Couleur du vêtement du haut | `"bleu"`, `"blanc"` |
| `type_vêtement_du_haut` | Type de vêtement du haut | `"chemise"`, `"t-shirt"`, `"veste"` |
| `couleur_vêtement_du_bas` | Couleur du vêtement du bas | `"noir"`, `"gris"` |
| `type_vêtement_du_bas` | Type de vêtement du bas | `"pantalon"`, `"jupe"`, `"short"` |
| `porte_sac` | Porte un sac ? | `true` / `false` |
| `porte_parapluie` | Porte un parapluie ? | `true` / `false` |

### 👤 Type `"face"` — Visage
| Attribut | Description | Exemple |
|----------|-------------|---------|
| `sexe` | Genre estimé | `"homme"`, `"femme"` |
| `age` | Tranche d'âge estimée | `"25-34"`, `"45-54"` |
| `teint_de_peau` | Teint de peau | `"clair"`, `"foncé"`, `"mat"` |
| `coiffure` | Type de coiffure | `"cheveux courts"`, `"chauve"` |
| `barbe` | Présence de barbe | `"oui"` / `"non"` |
| `moustache` | Présence de moustache | `"oui"` / `"non"` |
| `chapeau` | Porte un chapeau ? | `"oui"` / `"non"` |
| `capuche` | Porte une capuche ? | `"oui"` / `"non"` |
| `masque` | Porte un masque ? | `"oui"` / `"non"` |
| `lunettes` | Porte des lunettes ? | `"oui"` / `"non"` |

---

## ⚠️ Points Importants & Limitations

1. **Timeout de 120 secondes :** Si le serveur VLM ne répond pas en 2 minutes, la requête échoue silencieusement (retourne `{}`).

2. **Alertes ignorées :** Si le type de détection ne peut pas être déterminé à partir du titre de l'alerte, l'alerte est entièrement ignorée et ne sera jamais indexée.

3. **Dépendance au LLM :** La génération de description de qualité dépend d'OpenAI (GPT). Sans accès à l'API OpenAI, le système bascule sur la méthode par règles `get_description_text()`, moins naturelle.

4. **Attributs vides :** Les attributs avec `None` ou chaîne vide sont filtrés par `_flatten_attributes()`. Seuls les attributs ayant une valeur valide sont stockés.

5. **Mode offline (`build_index_offline`)** : Dans ce mode, le VLM est utilisé directement sur des images locales (pas d'alerte BD). La description par règles (`get_description_text`) est utilisée à la place de `get_description_with_llm`.

---

*Document généré le 2026-02-20 — Projet : Multimodal RAG Syrate*
