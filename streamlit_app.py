import streamlit as st
import os
import json
import base64
from dotenv import load_dotenv
from PIL import Image
from io import BytesIO

from db_loader import DatabaseLoader
from vlm_client import VLMClient
from multimodal_rag import MultimodalRAG

# Load environment variables
load_dotenv()

# Page config
st.set_page_config(
    page_title="Syrate Multimodal RAG",
    page_icon="",
    layout="wide"
)

# Title and description
st.title("Multimodal RAG")
st.markdown("Search through detection events using natural language.")

@st.cache_resource
def get_rag_system():
    """Initialize the RAG system. Cached to prevent reloading models."""
    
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
        api_key=os.getenv("VALIDATOR_API_KEY")
    )
    
    # Initialize RAG system
    rag = MultimodalRAG(
        db_loader=db_loader,
        embedding_model="text-embedding-3-large",
        llm_model="o4-mini",
        vlm_client=vlm_client,
        vector_store_path=os.getenv("VECTOR_STORE_PATH", "./chroma_db")
    )
    
    # Pre-check index
    try:
        from llama_index.core import VectorStoreIndex, StorageContext
        from llama_index.vector_stores.chroma import ChromaVectorStore
        import chromadb
        
        chroma_client = chromadb.HttpClient(host="10.150.0.2", port=8000, headers={"Authorization": "Bearer ton_token_secret"})
        collection = chroma_client.get_or_create_collection("multimodal_alerts")
        
        if collection.count() > 0:
            vector_store = ChromaVectorStore(chroma_collection=collection)
            storage_context = StorageContext.from_defaults(vector_store=vector_store)
            rag.index = VectorStoreIndex.from_documents(
                [], storage_context=storage_context
            )
            # Actually we usually load via VectorStoreIndex.from_vector_store
            rag.index = VectorStoreIndex.from_vector_store(
                 vector_store=vector_store,
                 storage_context=storage_context
            )
            return rag
        else:
            st.warning("Index is empty. Please use the 'Data Sync' section to index new alerts.")
            return rag
    except Exception as e:
        st.error(f"Error loading index: {e}")
        return None

try:
    rag = get_rag_system() 
except Exception as e:
    st.error(f"Failed to initialize RAG system: {e}")
    rag = None

# Sidebar configuration
with st.sidebar:
    st.header("Configuration")
    top_k = st.slider("Number of results (Top-k)", min_value=1, max_value=20, value=5)
    
    # Get RAG system to access database loader
    if rag:
        # Module filter
        st.subheader("🔍 Filters")
        try:
            module_categories = rag.db_loader.get_module_categories()
            module_names = list(module_categories.keys())
            selected_module = st.selectbox(
                "Module Selection",
                options=["All"] + module_names,
                index=0,
                help="Filter by module category (Safety, Zone monitoring, Behavior, Personne, Vehicule)"
            )
            # Store the mapping for later use
            if 'module_categories' not in st.session_state:
                st.session_state.module_categories = module_categories
        except Exception as e:
            st.warning(f"Could not load modules: {e}")
            selected_module = "All"
            st.session_state.module_categories = {}
        
        # Tenancy filter
        try:
            tenancies_list = rag.db_loader.get_distinct_tenancies()
            # Create a mapping of name -> id
            tenancy_map = {t['name']: t['id'] for t in tenancies_list}
            tenancy_names = [t['name'] for t in tenancies_list]
            
            # Store the mapping in session state
            if 'tenancy_map' not in st.session_state:
                st.session_state.tenancy_map = tenancy_map
            
            selected_tenancy_name = st.selectbox(
                "Tenancy Selection",
                options=["All"] + tenancy_names,
                index=0,
                help="Filter by tenancy"
            )
            
            # Get the actual ID for the selected name
            if selected_tenancy_name == "All":
                selected_tenancy_id = "All"
            else:
                selected_tenancy_id = tenancy_map.get(selected_tenancy_name, "All")
                
        except Exception as e:
            st.warning(f"Could not load tenancies: {e}")
            selected_tenancy_name = "All"
            selected_tenancy_id = "All"
            st.session_state.tenancy_map = {}
            
        # Sync Button
        st.subheader("🔄 Synchronisation des données")
        
        # Get module categories from modules.txt
        default_sync_index = 0
        sync_module_options = []
        try:
            # rag.db_loader.get_module_categories() returns dict {Category: [codes...]}
            # We want the user to select a Category (e.g. "Safety")
            # But sync_new_alerts expects actual module CODES or the category name?
            # Looking at previous logic, sync_new_alerts takes module names as they appear in the DB application column?
            # Or does it take the category name if we modified it?
            
            # The user request says: "pour les module il faut prendre dans le fichier modules.txt"
            # And "on doit obligatoirement choisir un module".
            
            # Let's get the categories from modules.txt
            module_cats = rag.db_loader.get_module_categories()
            sync_module_options = list(module_cats.keys())
        except Exception as e:
            st.error(f"Error loading modules.txt: {e}")
            
        if not sync_module_options:
            st.warning("Aucun module trouvé dans modules.txt")
        else:
            # Selectbox for sync module - NO "All" option as requested ("obligatoirement choisir un module")
            selected_sync_module_category = st.selectbox(
                "Sélectionner un module à synchroniser",
                options=sync_module_options,
                index=0
            )
            
            # We need to map the Category Name (e.g. "Safety") to the actual application codes (e.g. "SAFETY_CAP", "REFLECTIVE_VEST")
            # Because fetch_alerts_after_date filters by 'application' column in DB.
            # If we pass "Safety", the DB won't find anything if the application column holds "SAFETY_CAP".
            
            if st.button(f"Synchroniser ({selected_sync_module_category})"):
                # Get the application codes for this category
                app_codes = module_cats.get(selected_sync_module_category, [])
                
                if not app_codes:
                    st.warning(f"Aucun code d'application trouvé pour le module {selected_sync_module_category}")
                else:
                    # Create progress elements
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    
                    def update_progress(p, text):
                        progress_bar.progress(p)
                        status_text.text(text)
                        
                    with st.spinner(f"Recherche de nouvelles alertes pour {selected_sync_module_category}..."):
                        try:
                            # Pass the list of application codes to sync
                            result_msg = rag.sync_new_alerts(progress_callback=update_progress, modules=app_codes)
                            
                            # Clear progress on completion
                            progress_bar.progress(1.0)
                            status_text.empty()
                            
                            if "✅" in result_msg:
                                st.success(result_msg)
                            elif "⚠️" in result_msg:
                                st.warning(result_msg)
                            else:
                                st.info(result_msg)
                        except Exception as e:
                            st.error(f"Échec de la synchronisation : {e}")

        
        # Reset Database
        st.subheader("⚠️ Gestion de la base de données")
        if st.button("Réinitialiser la base de données", help="⚠️ ATTENTION : Cela supprimera tous les vecteurs indexés et réinitialisera l'historique de synchronisation."):
            with st.spinner("Réinitialisation de la base de données..."):
                try:
                    msg = rag.reset_database()
                    if "✅" in msg:
                        st.success(msg)
                        # Optional: clear cache to force fresh index load if needed, though rag object is mutable
                        # st.cache_resource.clear() 
                    else:
                        st.error(msg)
                except Exception as e:
                    st.error(f"Échec de la réinitialisation de la base de données : {e}")
                    
    else:
        st.warning("RAG system not initialized. Filters unavailable.")
        selected_module = "All"
        selected_tenancy_name = "All"
        selected_tenancy_id = "All"
        st.session_state.module_categories = {}
        st.session_state.tenancy_map = {}
    
    # Optional: Allow overriding models via sidebar
    # embedding_model = st.text_input("Embedding Model", value="text-embedding-3-large")
    # llm_model = st.text_input("LLM Model", value="o4-mini")

# Query Input
query = st.text_input("Enter your query:", placeholder="e.g., 'Show me all red cars' or 'Person wearing a hat'")

if st.button("Search", type="primary") and query and rag:
    with st.spinner("Searching..."):
        try:
            # Get response from LLM
            response_json, raw_results = rag.query_with_llm(query, top_k=top_k, offline=False)
            
            # Apply filters to raw_results
            filtered_results = []
            
            # Get application codes for the selected module category
            module_app_codes = []
            if selected_module != "All" and selected_module in st.session_state.module_categories:
                module_app_codes = st.session_state.module_categories[selected_module]
            
            # Print filter information
            print("\n" + "="*80)
            print("🔍 FILTRAGE DES RÉSULTATS")
            print("="*80)
            print(f"📌 Module sélectionné: {selected_module}")
            if selected_module != "All":
                print(f"   → Codes d'application acceptés: {module_app_codes}")
            print(f"📌 Tenancy sélectionné: {selected_tenancy_name}")
            if selected_tenancy_id != "All":
                print(f"   → Tenancy ID pour comparaison: {selected_tenancy_id}")
            print(f"📊 Nombre de résultats bruts: {len(raw_results)}")
            print("-"*80)
            
            for idx, result in enumerate(raw_results):
                # print(result)
                alert = result.get('alert', {})
                alert_title = alert.get('title', 'N/A')
                alert_tenancy = alert.get('tenancy_id', 'N/A')
                
                print(f"\n[Résultat {idx + 1}]")
                print(f"  Title (pour module): {alert_title}")
                print(f"  Tenancy ID: {alert_tenancy}")
                
                # Apply module filter (check if application is in the selected category)
                if selected_module != "All":
                    if alert_title not in module_app_codes:
                        print(f"  ❌ EXCLU - Title '{alert_title}' n'est pas dans {module_app_codes}")
                        continue
                    else:
                        print(f"  ✅ ACCEPTÉ - Title '{alert_title}' est dans la catégorie '{selected_module}'")
                
                # Apply tenancy filter (compare with ID)
                if selected_tenancy_id != "All":
                    if alert_tenancy != selected_tenancy_id:
                        print(f"  ❌ EXCLU - Tenancy ID '{alert_tenancy}' != '{selected_tenancy_id}' (sélectionné: {selected_tenancy_name})")
                        continue
                    else:
                        print(f"  ✅ ACCEPTÉ - Tenancy ID '{alert_tenancy}' == '{selected_tenancy_id}' (sélectionné: {selected_tenancy_name})")
                
                print(f"  ✅ RÉSULTAT AJOUTÉ AUX RÉSULTATS FILTRÉS")
                filtered_results.append(result)
            
            print("\n" + "="*80)
            print(f"📊 RÉSULTAT FINAL: {len(filtered_results)} résultats sur {len(raw_results)} total")
            print("="*80 + "\n")
            
            # Parse the JSON response
            try:
                response_data = json.loads(response_json) if isinstance(response_json, str) else response_json
            except json.JSONDecodeError:
                st.error("Failed to parse LLM response.")
                response_data = {"response": response_json}

            # Display LLM Summary
            st.subheader("💡 Analysis")
            if "response" in response_data:
                st.info(response_data["response"])
            
            if "justification" in response_data:
                st.markdown(f"**Justification:** {response_data['justification']}")

            st.divider()
            
            # Display filter info if filters are applied
            if selected_module != "All" or selected_tenancy_id != "All":
                filter_info = []
                if selected_module != "All":
                    filter_info.append(f"Module: **{selected_module}**")
                if selected_tenancy_id != "All":
                    filter_info.append(f"Tenancy: **{selected_tenancy_name}**")
                st.info(f"🔍 Active Filters: {' | '.join(filter_info)}")
            
            # Display Results in a Grid
            st.subheader(f"📸 Retrieved Events ({len(filtered_results)} of {len(raw_results)} total)")
            
            # Create columns for grid layout
            cols = st.columns(2)
            
            for i, result in enumerate(filtered_results):
                col = cols[i % 2]
                
                alert = result.get('alert', {})
                metadata = result.get('metadata', {})
                score = result.get('score', 0)
                
                with col:
                    # Card-like container
                    with st.container(border=True):
                        # Display Image
                        image_b64 = alert.get('full_image_base64') or alert.get('image_base64')
                        if image_b64:
                            try:
                                # Clean base64 string
                                if ',' in image_b64:
                                    image_b64 = image_b64.split(',')[-1]
                                image_bytes = base64.b64decode(image_b64)
                                st.image(image_bytes, use_container_width=True)
                            except Exception as img_err:
                                st.warning(f"Could not load image: {img_err}")
                        else:
                            st.caption("No image available")

                        # Details
                        st.markdown(f"**Event:** {alert.get('title', 'Unknown')}")
                        st.caption(f"📅 {alert.get('date')} | 📷 {alert.get('camera_id')}")
                        st.caption(f"Score: {score:.4f}")
                        
                        # Expandable metadata
                        with st.expander("Event Details"):
                            st.code(json.dumps(metadata, indent=2, ensure_ascii=False), language="json")
                         
        except Exception as e:
            st.error(f"An error occurred during search: {e}")
