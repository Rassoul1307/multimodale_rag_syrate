"""
Main script for multi-modal RAG system.
"""
import os
import argparse
from dotenv import load_dotenv
import json


# Lazy imports to speed up CLI response
# from db_loader import DatabaseLoader
# from vlm_client import VLMClient
# from multimodal_rag import MultimodalRAG



def main():
    """Main function to run the multi-modal RAG system."""
    load_dotenv()
    
    parser = argparse.ArgumentParser(description="Multi-modal RAG System for Detection Events")
    parser.add_argument(
        "--mode",
        choices=["build", "query", "interactive"],
        default="interactive",
        help="Mode: build index, query once, or interactive mode"
    )
    parser.add_argument(
        "--query",
        type=str,
        help="Query text (for query mode)"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit number of alerts to process when building index"
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Number of results to return"
    )
    
    args = parser.parse_args()
    
    # Lazy imports
    from db_loader import DatabaseLoader
    from vlm_client import VLMClient
    from multimodal_rag import MultimodalRAG

    
    # Initialize database loader
    db_loader = DatabaseLoader(
        host=os.getenv("DB_HOST", "141.145.214.172"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "surveye"),
        password=os.getenv("DB_PASSWORD", "surveye@ecure6"),
        # database=os.getenv("DB_NAME", "postgres")
    )
    
    # Initialize VLM client
    vlm_client = VLMClient(
        url=os.getenv("VLM_URL", "https://qwen3-vl-service-bqvwxg4cvq-uk.a.run.app/predict"),
        api_key=os.getenv("VLM_API_KEY", os.getenv("VALIDATOR_API_KEY"))
    )
    
    # Initialize RAG system
    rag = MultimodalRAG(
        db_loader=db_loader,
        embedding_model ="text-embedding-3-large",
        # llm_model="gpt-3.5-turbo",
        llm_model="o4-mini",
        # llm_model="gpt-4o-mini",
        # llm_model="gpt-5-nano",
        vlm_client=vlm_client,
        vector_store_path=os.getenv("VECTOR_STORE_PATH", "./chroma_db")
    )
    
    if args.mode == "build":
        print("Building index...")
        rag.build_index(limit=args.limit)
        # rag.build_index_offline(limit=args.limit)
        # rag.build_index_offline(directory_path="/home/abda/ai/ai_validator/data/batch/car", detection_type="car")
        print("Index built successfully!")
    
    elif args.mode == "query":
        if not args.query:
            print("Error: --query argument required for query mode")
            return
        
        # Try to load existing index
        try:
            from llama_index.core import VectorStoreIndex, StorageContext
            from llama_index.vector_stores.chroma import ChromaVectorStore
            import chromadb
            
            chroma_client = chromadb.HttpClient(host="8.228.81.168", port=8000, headers={"Authorization": "Bearer ton_token_secret"})
            collection = chroma_client.get_or_create_collection("multimodal_alerts")
            vector_store = ChromaVectorStore(chroma_collection=collection)
            storage_context = StorageContext.from_defaults(vector_store=vector_store)
            
            # Check if index exists
            if collection.count() > 0:
                rag.index = VectorStoreIndex.from_vector_store(
                    vector_store=vector_store,
                    storage_context=storage_context
                )
            else:
                print("Index not found. Building index first...")
                rag.build_index(limit=args.limit)
        except Exception as e:
            print(f"Error loading index: {e}")
            print("Building new index...")
            rag.build_index(limit=args.limit)
        
        print(f"\nQuery: {args.query}")
        print("\nResults:")
        # results = rag.query(args.query, top_k=args.top_k)
        response , results = rag.query_with_llm(args.query, top_k=args.top_k ,offline=True)
        # results = rag.query_with_llm(query, top_k=args.top_k)
        print(rag._format_results(results))
        # print(results)
        # rag.save_offline_results(results, "./output")
        
        print("\nLLM JSON Response:\n", response)
        
        
        print("\n Type LLM JSON Response:\n", type(response))
        
        rag.save_response_images_rgb(json.loads(response))
    
    elif args.mode == "interactive":
        print("Multi-modal RAG System - Interactive Mode")
        print("Type 'exit' to quit, 'build' to rebuild index")
        print("-" * 50)
        
        # Try to load existing index
        try:
            from llama_index.core import VectorStoreIndex, StorageContext
            from llama_index.vector_stores.chroma import ChromaVectorStore
            import chromadb
            
            chroma_client = chromadb.HttpClient(host="8.228.81.168", port=8000, headers={"Authorization": "Bearer ton_token_secret"})
            collection = chroma_client.get_or_create_collection("multimodal_alerts")
            
            if collection.count() > 0:
                vector_store = ChromaVectorStore(chroma_collection=collection)
                storage_context = StorageContext.from_defaults(vector_store=vector_store)
                rag.index = VectorStoreIndex.from_vector_store(
                    vector_store=vector_store,
                    storage_context=storage_context
                )
                print(f"Loaded existing index with {collection.count()} documents")
            else:
                print("No existing index found. Building new index...")
                rag.build_index(limit=args.limit)
        except Exception as e:
            print(f"Error loading index: {e}")
            print("Building new index...")
            rag.build_index(limit=args.limit)
        
        while True:
            try:
                query = input("\nEnter your query: ").strip()
                
                if query.lower() == "exit":
                    break
                elif query.lower() == "build":
                    print("Rebuilding index...")
                    rag.build_index(limit=args.limit)
                    continue
                elif not query:
                    continue
                
                print("\nSearching...")
                results = rag.query(query, top_k=args.top_k)
                # results = rag.query_with_llm(query, top_k=args.top_k)
                print(rag._format_results(results))
                
            except KeyboardInterrupt:
                print("\nExiting...")
                break
            except Exception as e:
                print(f"Error: {e}")
    
    db_loader.close()


if __name__ == "__main__":
    main()

