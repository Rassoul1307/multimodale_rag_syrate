# Migration du VLM de NVIDIA vers Google Cloud Run

Ce document explique comment remplacer l'appel au VLM NVIDIA existant par un VLM hébergé sur Google Cloud Run dans le projet `multimodal_rag`.

## 1. Contexte actuel

Le client VLM est défini dans `vlm_client.py` :

- Classe : `VLMClient`
- Méthode principale : `get_attributes(image_base64, detection_type, bbox=None)`
- Envoi une requête HTTP POST vers `self.url` (NVIDIA endpoint).
- `self.api_key` est ajouté en header `X-API-Key` si présent.

La méthode est utilisée par `multimodal_rag.py` dans `_create_document_from_alert()` et `build_index_offline`.

## 2. Principes de migration vers Cloud Run

1. Déployer votre service sur Cloud Run en fournissant l’URL publique (et éventuellement l’authentification).
2. Adapter le payload attendu par le nouveau service (noms de clés, structure JSON, etc.).
3. Ajuster `VLMClient` ou créer un nouveau client si le protocole est différent.
4. Faire pointer le code principal (`multimodal_rag.py`) vers le nouveau client ou URL.

## 3. Deployment Cloud Run (rappel rapide)

- Build & push container :
  - `gcloud builds submit --tag gcr.io/<PROJECT-ID>/<SERVICE>`
- Deploy :
  - `gcloud run deploy <SERVICE> --image gcr.io/<PROJECT-ID>/<SERVICE> --platform managed --region <REGION> --allow-unauthenticated` (ou avec authentification selon besoin)
- Copier l’URL `https://<SERVICE>-<HASH>-<REGION>.a.run.app`

## 4. Mise à jour de `VLMClient` dans `vlm_client.py`

### 4.1 Modifier l’URL

- Dans `main.py` ou `multimodal_rag.py` (là où `VLMClient` est instancié), remplacer l’URL NVIDIA par ton URL Cloud Run :

```python
from vlm_client import VLMClient

vlm_client = VLMClient(url="https://<SERVICE>-<HASH>-<REGION>.a.run.app/predict", api_key="...")
```

- Si tu veux utiliser une variable d’environnement, définis :

```powershell
setx VLM_CLOUD_RUN_URL "https://..."
setx VALIDATOR_API_KEY "xxx"  # si tu veux garder X-API-Key
```

puis :

```python
vlm_client = VLMClient(url=os.getenv("VLM_CLOUD_RUN_URL"))
```

### 4.2 Adapter la requête si la spécification change

Dans `VLMClient.get_attributes` :

- Payload actuel :
  - `image_base64`, `detection_type`, optionnel `bbox`
- Si ton Cloud Run attend `image`, `type`, `crop`, etc. : modifie la création de `payload`

Exemple :

```python
payload = {
    "image": image_base64,
    "type": detection_type,
}
if bbox:
    payload["bbox"] = bbox
```

- Headers : ajoute `Authorization` si nécessaire :

```python
if self.api_key:
    headers["Authorization"] = f"Bearer {self.api_key}"
```

### 4.3 Adapter la lecture de la réponse

- Retours actuels attendus :
  - `{ "success": true, "content": { "detection_type": ..., "attributes": { ... } } }`
- Si la réponse Cloud Run est différente, change `get_attributes` pour normaliser :

```python
resp = response.json()
# Exemple transformation si structure différente
if "result" in resp and "attributes" in resp["result"]:
    return {
        "success": resp.get("success", True),
        "content": {
            "detection_type": resp["result"].get("type", detection_type),
            "attributes": resp["result"]["attributes"]
        }
    }
```

## 5. Possibilité : nouvelle classe CloudRunVLMClient

Si tu veux conserver le client NVIDIA pour retour arrière, crée un nouveau fichier `cloud_run_vlm_client.py` :

```python
class CloudRunVLMClient(VLMClient):
    def get_attributes(...):
        # adaptation de payload/headers/lecture JSON
```

Puis instancie la classe dans `main.py`.

## 6. Points d’attention dans le pipeline

- `multimodal_rag.py` appelle `normalize_body_attributes_fr` pour `body`.
  - Vérifie que ton Cloud Run continue à utiliser les mêmes clés (`couleur_haut`, etc.), sinon adapte également cette méthode ou la conversion.
- `_flatten_attributes()` fera la platification de la réponse finalisée.
- `get_description_with_llm` ne change pas, tant que tu gardes le format final d’attributs.

## 7. Configuration d’environnement recommandée

- `.env` ou variable système :
  - `VLM_CLOUD_RUN_URL=https://...`
  - `VALIDATOR_API_KEY=<token>`, ou `VLM_CLOUD_RUN_API_KEY`.

- Dans `main.py` ou chargeur :

```python
vlm_url = os.getenv("VLM_CLOUD_RUN_URL", "http://fallback/nvidia-url")
vlm_api_key = os.getenv("VLM_CLOUD_RUN_API_KEY", os.getenv("VALIDATOR_API_KEY"))
vlm_client = VLMClient(url=vlm_url, api_key=vlm_api_key)
```

## 8. Test et vérification

1. Exécute les tests existants (`pytest -q`).
2. Fais un run sur une alerte locale (offline) et vérifie les logs :
   - `get_attributes` (request URL / payload)
   - Réponse JSON reçue
   - `get_description_with_llm` (ou fallback)
3. Vérifie dans `chroma_db` que les métadonnées sont bien écrites.

---

## 9. Exemple rapide de migration complète

1. Déploie ton service Cloud Run (URL E.g. `https://mavlm-xxx.a.run.app/predict`).
2. Change 2 endroits : `main.py` + éventuellement `requirements` (si nouveau client choisi).
3. Teste un request manuel :

```python
import requests
payload = {"image_base64": "...", "detection_type": "body"}
resp = requests.post("https://mavlm-xxx.a.run.app/predict", json=payload)
print(resp.json())
```

4. Valide la compatibilité de sortie avec `normalize_body_attributes_fr`.

---

## 10. Enregistrement du document

Fichier créé : `VLM_CLOUD_RUN_MIGRATION.md`

## 11. Changements appliqués dans le code

1. `main.py`
   - `VLMClient` URL par défaut
     - `https://qwen3-vl-service-bqvwxg4cvq-uk.a.run.app/predict`
   - nouvelle variable d'environnement prioritaire : `VLM_API_KEY` (fallback `VALIDATOR_API_KEY`).

2. `vlm_client.py`
   - Header d'authentification :
     - `Authorization: Bearer <token>`
     - `X-API-Key: <token>` (compatibilité)

3. Documentation mise à jour : ce fichier contient le plan complet de migration depuis NVIDIA vers Google Cloud Run.

