"""
Module d'initialisation du système RAG (sans FastAPI)
"""
import os
from db_loader import DatabaseLoader
from vlm_client import VLMClient
from multimodal_rag import MultimodalRAG
from vector_store_config import create_qdrant_client, get_collection_count, load_index_from_vector_store
from dotenv import load_dotenv

load_dotenv()

# Global RAG instance
rag_system = None


def get_rag_system() -> MultimodalRAG:
    """Initialize or return the global RAG system instance."""
    global rag_system
    if rag_system is not None:
        return rag_system

    # Initialize database loader
    db_loader = DatabaseLoader(
        host=os.getenv("DB_HOST", "141.145.214.172"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "surveye"),
        password=os.getenv("DB_PASSWORD", "surveye@ecure6"),
    )

    # Initialize VLM client
    vlm_client = VLMClient(
        url=os.getenv("VLM_URL", "https://ai-validator-654942414948.europe-west9.run.app/validate/attributes"),
        api_key=os.getenv("VALIDATOR_API_KEY") or os.getenv("OPENAI_API_KEY"),
        skip_auth=True  # Service public, pas d'authentification requise
    )

    # Initialize RAG system
    rag = MultimodalRAG(
        db_loader=db_loader,
        embedding_model="text-embedding-3-large",
        llm_model="gpt-4-turbo",
        vlm_client=vlm_client,
        vector_store_path=os.getenv("VECTOR_STORE_PATH", "./vector_store_data")
    )

    # Initialize/Load Index
    try:
        client = create_qdrant_client()
        count = get_collection_count(client)

        if count > 0:
            rag.index, _ = load_index_from_vector_store(rag.vector_store)
            print(f"✅ Qdrant VM connecté — {count} documents chargés")
        else:
            print("⚠️ Collection vide. Documents need to be built first.")
    except Exception as e:
        print(f"❌ Erreur connexion Qdrant VM: {e}")

    rag_system = rag
    return rag_system
