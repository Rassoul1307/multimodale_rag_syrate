# Migration ChromaDB → Qdrant

Ce document décrit la migration du vector store de **ChromaDB** (VM distante) vers **Qdrant** (VM distante), les choix techniques et la marche à suivre pour la mise en production.

---

## Contexte et objectif

Le système RAG multimodal indexait les alertes de sécurité dans **ChromaDB** via `HttpClient` (LlamaIndex + `ChromaVectorStore`). L'objectif est de basculer vers **Qdrant**, déjà installé sur une VM, tout en conservant :

- la même logique métier (indexation, recherche, sync, suppression par `alert_id`) ;
- l'intégration **LlamaIndex** (`VectorStoreIndex`, `VectorIndexRetriever`) ;
- les métadonnées existantes (`alert_id`, `tenancy_id`, `application`, etc.).

---

## Pourquoi Qdrant ?

| Critère | ChromaDB (avant) | Qdrant (après) |
|--------|------------------|----------------|
| Déploiement | VM + token Bearer | VM + clé API optionnelle |
| Port HTTP par défaut | 8000 | **6333** |
| Filtrage métadonnées | `where={"alert_id": ...}` | Filtres Qdrant (`FieldCondition`) |
| Intégration LlamaIndex | `llama-index-vector-stores-chroma` | `llama-index-vector-stores-qdrant` |
| Scalabilité / perf | Correct pour POC | Meilleure gestion des collections à grande échelle |

Qdrant offre une API REST/gRPC mature, un dashboard natif, et une intégration LlamaIndex maintenue (filtrage, upsert, scroll).

---

## Architecture après migration

```
PostgreSQL (alertes)
        │
        ▼
  MultimodalRAG / API / Consumer RabbitMQ
        │
        ├── Embeddings OpenAI (text-embedding-3-large)
        │
        ▼
  QdrantVectorStore (LlamaIndex)
        │
        ▼
  Qdrant VM  —  collection « multimodal_alerts »
```

Les métadonnées de synchronisation incrémentielle (`last_sync_metadata.json`) restent **locales** dans `./vector_store_data` (plus de dépendance au dossier `chroma_db`).

---

## Fichiers modifiés

### Nouveau : `vector_store_config.py`

Module centralisé qui remplace la logique ChromaDB dupliquée dans plusieurs fichiers :

- `create_qdrant_client()` — connexion à la VM Qdrant
- `create_vector_store()` — instancie `QdrantVectorStore` LlamaIndex
- `load_index_from_vector_store()` — charge l'index existant
- `get_collection_count()` — compte les points indexés
- `delete_points_by_alert_id()` — scroll + delete par filtre `alert_id`
- `reset_collection()` — suppression/recréation de la collection

**Pourquoi centraliser ?** Avant, ChromaDB était configuré en dur (`8.228.81.168`, token) dans `main.py`, `streamlit_app.py`, `rag_system.py` et `multimodal_rag.py`. Une seule source de vérité évite les divergences et simplifie le changement de VM.

### `multimodal_rag.py`

- `_init_vector_store()` → connexion Qdrant
- `delete_alert_by_id()` → filtre Qdrant sur le payload `alert_id`
- `reset_database()` → `reset_collection()` Qdrant
- `self.qdrant_client` remplace `self.chroma_collection`

### `rag_system.py`, `main.py`, `streamlit_app.py`

Utilisent désormais `vector_store_config` au lieu d'importer `chromadb` directement.

### `api.py`

- Imports ChromaDB supprimés
- Métriques renommées : `qdrant_time_seconds`, `qdrant_insertion_seconds`, etc.

### `docker-compose.yml`

Variables d'environnement ChromaDB remplacées par Qdrant ; volume `./vector_store_data` pour les métadonnées de sync.

### `requirements.txt`

```diff
- chromadb==1.4.1
- llama-index-vector-stores-chroma==0.5.5
+ qdrant-client==1.16.2
+ llama-index-vector-stores-qdrant==0.9.2
```

---

## Configuration (variables d'environnement)

Ajoutez dans votre fichier `.env` ou dans la configuration Cloud Run / Docker :

```env
# Qdrant (VM distante)
QDRANT_HOST=<IP_ou_hostname_de_votre_VM_Qdrant>
QDRANT_PORT=6333
QDRANT_API_KEY=<votre_clé_api_si_configurée>
QDRANT_COLLECTION=multimodal_alerts
QDRANT_HTTPS=false

# Métadonnées de sync locales (inchangé côté usage)
VECTOR_STORE_PATH=./vector_store_data
```

| Variable | Description | Défaut |
|----------|-------------|--------|
| `QDRANT_HOST` | IP ou hostname de la VM Qdrant | `localhost` |
| `QDRANT_PORT` | Port HTTP Qdrant | `6333` |
| `QDRANT_API_KEY` | Clé API (si auth activée sur Qdrant) | *(vide)* |
| `QDRANT_COLLECTION` | Nom de la collection | `multimodal_alerts` |
| `QDRANT_HTTPS` | Connexion TLS (`true`/`false`) | `false` |
| `VECTOR_STORE_PATH` | Dossier local pour `last_sync_metadata.json` | `./vector_store_data` |

### Vérifier la connectivité depuis votre machine

```bash
curl http://<QDRANT_HOST>:6333/collections
```

Si une clé API est requise :

```bash
curl -H "api-key: <QDRANT_API_KEY>" http://<QDRANT_HOST>:6333/collections
```

---

## Migration des données existantes

Les vecteurs ChromaDB **ne sont pas migrés automatiquement**. Deux options :

### Option A — Réindexation complète (recommandée)

1. Configurer les variables Qdrant dans `.env`
2. Redémarrer l'API / le consumer
3. Appeler l'endpoint de sync ou lancer `sync_new_alerts` pour réindexer depuis PostgreSQL

```bash
# Exemple : reset + resync via API
curl -X POST http://localhost:8000/reset_database
curl -X POST http://localhost:8000/sync_new_alerts
```

### Option B — Script de migration manuel (si vous devez conserver les vecteurs ChromaDB)

Un export ChromaDB → import Qdrant n'est pas inclus dans cette PR. Si nécessaire, il faudrait :

1. Exporter les embeddings + payloads depuis ChromaDB
2. Les upserter dans Qdrant via `qdrant_client.upload_points()`

Pour ce projet, la **réindexation depuis PostgreSQL** est la voie la plus fiable (données source de vérité).

---

## Comportement fonctionnel conservé

| Fonctionnalité | Mécanisme Qdrant |
|----------------|------------------|
| Indexation alerte | `VectorStoreIndex.insert_nodes()` → upsert Qdrant |
| Recherche sémantique | `VectorIndexRetriever.retrieve()` |
| Suppression avant re-sync | `scroll` + `delete` filtré sur `alert_id` |
| Reset complet | `delete_collection("multimodal_alerts")` |
| Sync incrémentielle | Fichier JSON local + insert dans Qdrant |

---

## Déploiement Docker

```bash
# .env
QDRANT_HOST=10.x.x.x
QDRANT_PORT=6333
QDRANT_API_KEY=your_key

docker compose up --build
```

Assurez-vous que le firewall de la VM Qdrant autorise le port **6333** depuis l'hôte Docker / Cloud Run.

---

## Points d'attention

1. **Port différent** : ChromaDB utilisait le port `8000`, Qdrant utilise `6333` par défaut.
2. **Auth** : ChromaDB utilisait `Authorization: Bearer <token>`. Qdrant utilise le header `api-key` (géré automatiquement par `QdrantClient(api_key=...)`).
3. **Collection vide au premier démarrage** : LlamaIndex crée la collection au premier insert (dimension déduite de l'embedding OpenAI, typiquement **3072** pour `text-embedding-3-large`).
4. **Réponses API** : les champs `chromadb_*` ont été renommés en `qdrant_*`. Mettez à jour les clients front-end si nécessaire.
5. **Python 3.11** : le projet Docker utilise Python 3.11 ; `llama-index-vector-stores-qdrant==0.9.2` est compatible.

---

## Rollback vers ChromaDB

En cas de problème, revenir au commit précédent et restaurer :

- `CHROMADB_HOST`, `CHROMADB_PORT`, `CHROMADB_TOKEN`
- `chromadb` et `llama-index-vector-stores-chroma` dans `requirements.txt`

Les données ChromaDB sur la VM d'origine restent intactes tant que la collection n'a pas été supprimée.

---

## Résumé

La migration remplace ChromaDB par Qdrant via l'intégration LlamaIndex officielle, centralise la configuration dans `vector_store_config.py`, et conserve toute la logique RAG existante. Seule la couche de stockage vectoriel change ; la réindexation depuis PostgreSQL est nécessaire pour peupler la nouvelle collection Qdrant.
