"""
Example usage of the multi-modal RAG system.
"""
import os
from dotenv import load_dotenv

from db_loader import DatabaseLoader
from vlm_client import VLMClient
from multimodal_rag import MultimodalRAG


def example_build_and_query():
    """Example: Build index and query the system."""
    load_dotenv()
    
    # Initialize components
    db_loader = DatabaseLoader(
        host=os.getenv("DB_HOST", "141.145.214.172"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "surveye"),
        password=os.getenv("DB_PASSWORD", "surveye@ecure6"),
        database=os.getenv("DB_NAME", "postgres")
    )
    
    vlm_client = VLMClient(
        url=os.getenv("VLM_URL", "https://ai-validator-654942414948.europe-west9.run.app/validate/attributes"),
        api_key=os.getenv("VALIDATOR_API_KEY")
    )
    
    rag = MultimodalRAG(
        db_loader=db_loader,
        vlm_client=vlm_client,
        vector_store_path="./vector_store_data"
    )
    
    # Build index with first 50 alerts (for testing)
    print("Building index...")
    rag.build_index(limit=50)
    
    # Example queries
    queries = [
        "Find all red vehicles",
        "Show me people wearing safety vests",
        "Retrieve face detections with masks",
        "Find all intrusion events",
        "Show vehicles of type SUV"
    ]
    
    print("\n" + "="*50)
    print("Running example queries...")
    print("="*50)
    
    for query in queries:
        print(f"\nQuery: {query}")
        print("-" * 50)
        results = rag.query(query, top_k=3)
        print(rag._format_results(results))
        print()
    
    db_loader.close()


if __name__ == "__main__":
    example_build_and_query()

