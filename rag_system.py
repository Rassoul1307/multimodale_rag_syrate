"""
Module d'initialisation du système RAG (sans FastAPI)
"""
import os
from db_loader import DatabaseLoader
from vlm_client import VLMClient
from multimodal_rag import MultimodalRAG
from llama_index.core import VectorStoreIndex, StorageContext
from llama_index.vector_stores.chroma import ChromaVectorStore
from llama_index.core.node_parser import SentenceSplitter
import chromadb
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
        vector_store_path=os.getenv("VECTOR_STORE_PATH", "./chroma_db")
    )

    # Initialize/Load Index
    try:
        # HttpClient vers la VM
        chroma_client = chromadb.HttpClient(
            host=os.getenv("CHROMADB_HOST", "8.228.81.168"),
            port=int(os.getenv("CHROMADB_PORT", "8000")),
            headers={"Authorization": f"Bearer {os.getenv('CHROMADB_TOKEN', 'ton_token_secret')}"}
        )
        collection = chroma_client.get_or_create_collection("multimodal_alerts")

        if collection.count() > 0:
            vector_store = ChromaVectorStore(chroma_collection=collection)
            storage_context = StorageContext.from_defaults(vector_store=vector_store)
            rag.index = VectorStoreIndex.from_vector_store(
                vector_store=vector_store,
                storage_context=storage_context
            )
            print(f"✅ ChromaDB VM connecté — {collection.count()} documents chargés")
        else:
            print("⚠️ Collection vide. Documents need to be built first.")
    except Exception as e:
        print(f"❌ Erreur connexion ChromaDB VM: {e}")

    rag_system = rag
    return rag_system
