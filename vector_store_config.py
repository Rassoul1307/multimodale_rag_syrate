"""
Configuration et utilitaires pour le vector store Qdrant (VM distante).
"""
import os
from typing import Optional, Tuple

from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue
from llama_index.core import VectorStoreIndex, StorageContext
from llama_index.vector_stores.qdrant import QdrantVectorStore

DEFAULT_COLLECTION = "multimodal_alerts"


def get_qdrant_config() -> dict:
    """Lit la configuration Qdrant depuis les variables d'environnement."""
    return {
        "host": os.getenv("QDRANT_HOST", "8.228.81.168"),
        "port": int(os.getenv("QDRANT_PORT", "6333")),
        "api_key": os.getenv("QDRANT_API_KEY") or None,
        "collection_name": os.getenv("QDRANT_COLLECTION", DEFAULT_COLLECTION),
        "https": os.getenv("QDRANT_HTTPS", "false").lower() in ("true", "1", "yes"),
    }


def create_qdrant_client() -> QdrantClient:
    """Crée un client Qdrant connecté à la VM."""
    cfg = get_qdrant_config()
    kwargs = {
        "host": cfg["host"],
        "port": cfg["port"],
        "https": cfg["https"],
    }
    if cfg["api_key"]:
        kwargs["api_key"] = cfg["api_key"]
    return QdrantClient(**kwargs)


def create_vector_store(client: Optional[QdrantClient] = None) -> QdrantVectorStore:
    """Instancie le QdrantVectorStore LlamaIndex."""
    cfg = get_qdrant_config()
    if client is None:
        client = create_qdrant_client()
    return QdrantVectorStore(
        client=client,
        collection_name=cfg["collection_name"],
    )


def get_collection_count(client: Optional[QdrantClient] = None) -> int:
    """Retourne le nombre de points dans la collection Qdrant."""
    cfg = get_qdrant_config()
    if client is None:
        client = create_qdrant_client()
    try:
        result = client.count(collection_name=cfg["collection_name"], exact=True)
        return result.count
    except Exception:
        return 0


def load_index_from_vector_store(
    vector_store: Optional[QdrantVectorStore] = None,
) -> Tuple[VectorStoreIndex, QdrantVectorStore]:
    """Charge un VectorStoreIndex existant depuis Qdrant."""
    if vector_store is None:
        vector_store = create_vector_store()
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    index = VectorStoreIndex.from_vector_store(
        vector_store=vector_store,
        storage_context=storage_context,
    )
    return index, vector_store


def delete_points_by_alert_id(client: QdrantClient, alert_id: str) -> int:
    """Supprime tous les points dont le payload contient alert_id."""
    cfg = get_qdrant_config()
    collection = cfg["collection_name"]
    ids_to_delete = []
    offset = None

    while True:
        points, next_offset = client.scroll(
            collection_name=collection,
            scroll_filter=Filter(
                must=[
                    FieldCondition(
                        key="alert_id",
                        match=MatchValue(value=str(alert_id)),
                    )
                ]
            ),
            limit=100,
            offset=offset,
            with_payload=False,
        )
        if points:
            ids_to_delete.extend(point.id for point in points)
        if next_offset is None:
            break
        offset = next_offset

    if ids_to_delete:
        client.delete(
            collection_name=collection,
            points_selector=ids_to_delete,
        )

    return len(ids_to_delete)


def reset_collection(client: Optional[QdrantClient] = None) -> QdrantVectorStore:
    """Supprime et recrée la collection Qdrant (vide)."""
    cfg = get_qdrant_config()
    if client is None:
        client = create_qdrant_client()
    try:
        client.delete_collection(collection_name=cfg["collection_name"])
    except Exception:
        pass
    return create_vector_store(client=client)
