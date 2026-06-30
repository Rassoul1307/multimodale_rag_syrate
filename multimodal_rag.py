"""
Multi-modal RAG system for retrieving detection events using natural language.
"""
import os
import base64
import json
from typing import List, Dict, Optional, Any, Tuple, Generator
from pathlib import Path
from io import BytesIO

from llama_index.core import VectorStoreIndex, StorageContext, Document
from llama_index.core.schema import TextNode, NodeWithScore
from llama_index.embeddings.openai import OpenAIEmbedding
from llama_index.vector_stores.chroma import ChromaVectorStore
from llama_index.core.query_engine import RetrieverQueryEngine
from llama_index.core.retrievers import VectorIndexRetriever 
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.vector_stores.types import VectorStoreQueryMode, MetadataFilters, MetadataFilter, FilterCondition
from llama_index.core.retrievers import VectorIndexAutoRetriever
from llama_index.core.vector_stores.types import MetadataInfo, VectorStoreInfo

from llama_index.core import Settings
import chromadb
from PIL import Image
Settings.chunk_size=1024
from db_loader import DatabaseLoader
from vlm_client import VLMClient
from openai import AsyncOpenAI


import time
import os
import logging
from openai import AsyncOpenAI
from langfuse import get_client

logger = logging.getLogger(__name__)

langfuse = get_client()

class MultimodalRAG:

    """Multi-modal RAG system for detection event retrieval."""
    
    def __init__(
        self,
        db_loader: DatabaseLoader,
        vlm_client: VLMClient,
        embedding_model: Optional[str] = None,
        vector_store_path: str = "./chroma_db",
        llm_model: Optional[str] = None
    ):
        """
        Initialize multi-modal RAG system.
        
        Args:
            db_loader: DatabaseLoader instance
            vlm_client: VLMClient instance
            embedding_model: Embedding model name (default: OpenAI)
            vector_store_path: Path to store vector database
            llm_model: LLM model name for querying
        """
        self.db_loader = db_loader
        self.vlm_client = vlm_client
        self.vector_store_path = vector_store_path
        self.llm_model = llm_model
        
        # Initialize embedding model
        if embedding_model:
            Settings.embed_model = OpenAIEmbedding(model=embedding_model)
        else:
            Settings.embed_model = OpenAIEmbedding()
        
        # Initialize vector store
        self._init_vector_store()
        
        # Load modules information (modules mapping and flat app->description dict)
        self.modules, self.app_descriptions = self._load_modules()

        # Initialize index (will be built when documents are added)
        self.index = None
    
    def _init_vector_store(self):
        """Initialize ChromaDB vector store."""
        host = os.getenv("CHROMADB_HOST", "8.228.81.168")
        port = int(os.getenv("CHROMADB_PORT", "8000"))
        token = os.getenv("CHROMADB_TOKEN", "ton_token_secret")
        
        try:
            chroma_client = chromadb.HttpClient(
                host=host, 
                port=port, 
                headers={"Authorization": f"Bearer {token}"}
            )
            collection = chroma_client.get_or_create_collection("multimodal_alerts")
            self.vector_store = ChromaVectorStore(chroma_collection=collection)
            self.chroma_collection = collection  # Store collection for direct access
            print(f"✅ ChromaDB connected successfully to {host}:{port}")
        except Exception as e:
            print(f"❌ Error connecting to ChromaDB at {host}:{port}: {e}")
            self.vector_store = None
            self.chroma_collection = None

    def delete_alert_by_id(self, alert_id: str) -> int:
        """
        Supprime tous les documents avec l'alert_id spécifié de ChromaDB.

        Args:
            alert_id: ID de l'alerte à supprimer

        Returns:
            Nombre de documents supprimés
        """
        try:
            # Récupérer tous les documents avec cet alert_id
            results = self.chroma_collection.get(
                where={"alert_id": alert_id}
            )

            deleted_count = 0
            if results and results.get('ids'):
                ids_to_delete = results['ids']
                deleted_count = len(ids_to_delete)

                print(f"🗑️ Suppression de {deleted_count} document(s) existant(s) pour alert_id: {alert_id}")

                # Supprimer les documents
                self.chroma_collection.delete(ids=ids_to_delete)

                print(f"✅ {deleted_count} document(s) supprimé(s)")
            else:
                print(f"ℹ️ Aucun document existant pour alert_id: {alert_id}")

            return deleted_count

        except Exception as e:
            print(f"⚠️ Erreur lors de la suppression des documents pour alert_id {alert_id}: {e}")
            import traceback
            traceback.print_exc()
            return 0


    def save_response_images_rgb(self, llm_response: Any, output_folder: str = "online_output"):
        """
        Save images from LLM JSON response (with 'retrieved_metadata') in RGB format to output_folder.
        Args:
            llm_response: LLM JSON response as dict (with 'retrieved_metadata' key)
            output_folder: Directory to save images
        """
        import shutil
        if os.path.exists(output_folder):
            try:
                shutil.rmtree(output_folder)
            except Exception as e:
                print(f"Warning: failed to remove existing output folder {output_folder}: {e}")
        os.makedirs(output_folder, exist_ok=True)

        # Accept JSON string or dict
        if isinstance(llm_response, str):
            try:
                llm_response = json.loads(llm_response)
            except Exception as e:
                print(f"Provided llm_response is a string but not valid JSON: {e}")
                return

        metadata_list = llm_response.get("retrieved_metadata", [])
        if not metadata_list:
            print("No 'retrieved_metadata' found in response.")
            return

        for i, meta in enumerate(metadata_list, 1):
            alert_id = meta.get("alert_id")
            if not alert_id:
                print(f"Item {i}: No alert_id found in metadata.")
                continue
            alert =self.db_loader.fetch_alert_by_id(alert_id)
            image_b64 = self.db_loader.get_image_base64_from_alert(alert)
            if not image_b64:
                print(f"Item {i}: No image base64 found for alert_id {alert_id}.")
                continue
            try:
                image_bytes = base64.b64decode(image_b64)
                image = Image.open(BytesIO(image_bytes)).convert("RGB")
                filename = f"{alert_id}.jpg"
                output_path = os.path.join(output_folder, filename)
                image.save(output_path, format="JPEG")
                print(f"Item {i}: Image saved to {output_path}")
            except Exception as e:
                print(f"Item {i}: Failed to save image for alert_id {alert_id}. Error: {e}")
                
    def get_vector_store_info(self) -> VectorStoreInfo:
        """
        Build a VectorStoreInfo object describing the underlying vector store.

        This is useful for creating a VectorIndexAutoRetriever or other
        automatic retrievers that need metadata about the vector store.
        """

        # Build metadata info entries for the store
        metadata_info = [
            MetadataInfo(name="alert_id", type="str",description="Unique alert identifier"),
            MetadataInfo(name="event", type="str",description="Event title"),
            MetadataInfo(name="event_description ", type="str",description="Description of the event"),
            MetadataInfo(name="application", type="str",description="Module/application name"),
            MetadataInfo(name="date", type="str",description="Event datate and time"),
            MetadataInfo(name="camera_id", type="str", description="Camera identifier"),
            MetadataInfo(name="detection_type", type="str", description="Type of detection: body/face/car"),
            MetadataInfo(name="attributes", type="str",description="Attributes of the detected event face/car/body attributes"),
            # Explicit attribute fields extracted from VLM (flattened into top-level metadata)
            MetadataInfo(name="couleur_vêtement_du_haut", type="str", description="Couleur du vêtement du haut"),
            MetadataInfo(name="type_vêtement_du_haut", type="str", description="Type de vêtement du haut (chemise, t-shirt, etc.)"),
            MetadataInfo(name="couleur_vêtement_du_bas", type="str", description="Couleur du vêtement du bas"),
            MetadataInfo(name="type_vêtement_du_bas", type="str", description="Type de vêtement du bas (pantalon, jupe, etc.)"),
            MetadataInfo(name="porte_sac", type="bool", description="Indique si la personne porte un sac"),
            MetadataInfo(name="porte_parapluie", type="bool", description="Indique si la personne porte un parapluie"),
            # Common person/body attributes (flattened keys)
            MetadataInfo(name="sexe", type="str", description="Sexe estimé de la personne (homme/femme)"),
            MetadataInfo(name="age", type="int", description="Groupe d'âge estimé (ex: 25-34)"),
            MetadataInfo(name="teint_de_peau", type="str", description="Teint de peau estimé"),
            MetadataInfo(name="coiffure", type="str", description="Description rapide de la coiffure"),
            MetadataInfo(name="barbe", type="bool", description="Présence d'une barbe"),
            MetadataInfo(name="moustache", type="bool", description="Présence d'une moustache"),
            MetadataInfo(name="chapeau", type="bool", description="Présence d'un chapeau"),
            MetadataInfo(name="capuche", type="bool", description="Présence d'une capuche"),
            MetadataInfo(name="masque", type="bool", description="Présence d'un masque"),
            MetadataInfo(name="lunettes", type="bool", description="Présence de lunettes"),
        ]

        # Construct VectorStoreInfo. The exact accepted fields are provided by
        # llama_index; we include a conservative config that contains the
        # persistent path and collection name used above.
        vsi = VectorStoreInfo(
            content_info="Brief description of multimodal alert documents",
            metadata_info=metadata_info,
        )

        return vsi
    
    def _load_modules(self) -> Tuple[Dict[str, Dict[str, str]], Dict[str, str]]:
        """Load modules and applications from modules.txt.

        Returns a mapping of module_name -> { application_code: description }
        If an application line contains " - " the part after the first separator
        is treated as a human-readable description; otherwise description is empty.
        """
        modules: Dict[str, Dict[str, str]] = {}
        app_descriptions: Dict[str, str] = {}
        current_module: Optional[str] = None

        try:
            with open("modules.txt", "r") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    # New module header
                    if line.endswith(":"):
                        current_module = line[:-1].strip()
                        modules[current_module] = {}
                    elif current_module and line:
                        # Expect lines like: CODE - Description (description optional)
                        parts = [p.strip() for p in line.split(" - ", 1)]
                        code = parts[0]
                        desc = parts[1] if len(parts) > 1 else ""
                        modules[current_module][code] = desc
                        # also populate flat app->description mapping
                        app_descriptions[code] = desc
        except FileNotFoundError:
            print("Warning: modules.txt not found")

        return modules, app_descriptions
    
    def _save_image_from_base64(self, image_b64: str, alert_id: Any, output_folder: str = "fetched_images") -> Optional[str]:
        """
        Save image from base64 string using alert ID as filename.
        
        Args:
            image_b64: Base64 encoded image string
            alert_id: Alert ID to use as filename
            output_folder: Directory to save the image
            
        Returns:
            Path to saved image or None if save failed
        """
        try:
            # Create output folder if it doesn't exist
            os.makedirs(output_folder, exist_ok=True)
            
            # Decode base64 to bytes
            image_bytes = base64.b64decode(image_b64)
            
            # Determine file extension from image data (default to jpg)
            try:
                image = Image.open(BytesIO(image_bytes))
                ext = image.format.lower() if image.format else "jpg"
            except:
                ext = "jpg"
            
            # Create filepath using alert ID
            filename = f"{alert_id}.{ext}"
            filepath = os.path.join(output_folder, filename)
            
            # Save image
            with open(filepath, "wb") as f:
                f.write(image_bytes)
            
            print(f"Image saved for alert {alert_id}: {filepath}")
            return filepath
            
        except Exception as e:
            print(f"Error saving image for alert {alert_id}: {e}")
            return None
    
    def _flatten_attributes(self, attributes: Dict) -> Dict:
        """
        Extract a flat attributes dict from VLM response structures.

        Handles shapes like:
        {"success": True, "content": {"detection_type": "body", "attributes": { ... }}}
        or directly {"attributes": {...}} or already-flat dicts.

        Returns only keys that have a non-empty value (non-empty string, not None).
        """
        if not attributes or not isinstance(attributes, dict):
            return {}

        # dig into common wrappers
        if "content" in attributes and isinstance(attributes["content"], dict):
            content = attributes["content"]
            if "attributes" in content and isinstance(content["attributes"], dict):
                raw = content["attributes"]
            else:
                # content might already be the attributes
                raw = {k: v for k, v in content.items() if k != "detection_type"}
        elif "attributes" in attributes and isinstance(attributes["attributes"], dict):
            raw = attributes["attributes"]
        else:
            # assume the dict is already the attributes mapping
            raw = attributes

        flat = {}
        for k, v in raw.items():
            # skip empty strings / None
            if v is None:
                continue
            if isinstance(v, str) and v.strip() == "":
                continue
            flat[k] = v

        return flat
    
     
    def _determine_detection_type(self, alert: Dict) -> Optional[str]:
        """
        Determine detection type from alert metadata.
        
        Args:
            alert: Alert dictionary
            
        Returns:
            Detection type: "car", "body", "face", or None
        """
        title = (alert.get("title") or "").upper()
        application = (alert.get("application") or "").upper()
        dynamic_data = alert.get("dynamic_data") or {}
        
        # Check for vehicle-related events
        # vehicle_events = ["VEHICLE", "NON_MOTOR", "PLATE"]
        vehicle_events = ["VEHICLE" , "NON_MOTOR" , "PLATE", "PARK"]
        if any(event in title for event in vehicle_events):
            return "car"
        
        # Check for person-related events
        person_events = [
            "FACE_COMPARISON_SUCCESSFUL", "FACE_LOW_COMPARISON_SCORE",
            "STRANGER", "FACE_CAPTURE", "BODY_CAPTURE", "PEDESTRIAN", "FACE",   "SAFETY_CAP", "REFLECTIVE_VEST", "SAFETY_UNIFORM",
            "CROSS_LINE", "LEAVE_POST", "INTRUSION", "TRIPWIRE", "OVERWALL", "CLIMB", "WANDER", "FIGHT", "EXIT", "GATHERING", "SMOKING", "RUN", "CALL", "FALL", "WATCH_PHONE", "SLEEP", "HOLDWEAPON"
        ]
        if any(event in title for event in person_events):
            if "FACE" in title :
                return "face"
            else:
                return "body"
        
        # Check dynamic_data for clues
        # if isinstance(dynamic_data, dict):
        #     if "vehicle" in str(dynamic_data).lower():
        #         return "car"
        #     if "face" in str(dynamic_data).lower():
        #         return "face"
        #     if "body" in str(dynamic_data).lower() or "person" in str(dynamic_data).lower():
        #         return "body"
        
        # Default to body for most detection events
        # return "body"
    
    def _create_document_from_alert(self, alert: Dict, use_llm_description: bool = False, use_vlm: bool = True) -> tuple[Optional[Document], str]:
        """
        Create a LlamaIndex Document from an alert.

        Args:
            alert: Alert dictionary
            use_llm_description: Whether to use LLM for description (slower) or rule-based (faster)
            use_vlm: Whether to use VLM for attribute extraction (slower) or fallback (faster)

        Returns:
            Tuple of (Document object or None, visual description string)
        """
        import time
        start_time = time.time()

        # Get image base64 string (already in string format from database)
        image_b64 = self.db_loader.get_image_base64_from_alert(alert)
        if not image_b64:
            return None, ""

        # Save image using alert ID as filename
        alert_id = alert.get('id')
        alert_desc = self.app_descriptions.get(alert.get("title"), "")
        # Determine detection type
        detection_type = self._determine_detection_type(alert)
        if not detection_type:
            print(f"Could not determine detection type for alert ID: {alert_id}, Title: {alert.get('title')}")
            return None, ""

        print(f"Determined detection type: {detection_type} for alert ID: {alert_id}")

        # ⚡ OPTIMISATION: VLM extraction (optionnel)
        vlm_start = time.time()
        if use_vlm:
            raw_attributes = self.vlm_client.get_attributes(image_b64, detection_type)
        else:
            # Utiliser directement le fallback sans appeler le VLM
            raw_attributes = self.vlm_client._get_fallback_attributes(detection_type)
            print(f"⚡ VLM skipped, using fallback attributes directly")
        vlm_time = time.time() - vlm_start
        print(f"⏱️ VLM processing took {vlm_time:.2f}s (method: {'VLM' if use_vlm else 'fallback'})")

        if detection_type == "body":
            raw_attributes = self.vlm_client.normalize_body_attributes_fr(raw_attributes)

        # Flatten and clean attributes for metadata and for LLM prompt
        flat_attrs = self._flatten_attributes(raw_attributes)
        description_attributes = flat_attrs
        print("flat_attrs type:", flat_attrs)

        # ⚡ OPTIMISATION: Description generation avec le même VLM
        llm_start = time.time()
        if use_llm_description:
            # Optionnel: utiliser GPT-4 si vraiment nécessaire
            vlm_description = self.vlm_client.get_description_with_llm(flat_attrs, detection_type, llm_model=self.llm_model)
        else:
            # Par défaut: utiliser le même VLM pour la description textuelle
            vlm_description = self.vlm_client.get_description_with_vlm(flat_attrs, detection_type)
        llm_time = time.time() - llm_start
        print(f"⏱️ Description generation took {llm_time:.2f}s (method: {'GPT-4' if use_llm_description else 'VLM'})")

        # Build text content
        text_parts = []

        # Add alert metadata
        if alert.get("title"):
            text_parts.append(f"Event: {alert['title']}")
        if alert_desc:
            text_parts.append(f"Event Description: {alert_desc}")
        if alert.get("application"):
            text_parts.append(f"Module: {alert['application']}")
        if alert.get("date"):
            text_parts.append(f"Date: {alert['date']}")
        if alert.get("camera_id"):
            text_parts.append(f"Camera ID: {alert['camera_id']}")

        # Add VLM description
        text_parts.append(f"Visual Description: {vlm_description}")

        text_content = "\n".join(text_parts)

        print("text_content:", text_content)

        # Create document with image
        # Store image as base64 in metadata for later retrieval
        # The VLM description is embedded in the text for search
        try:
            # Build metadata and merge flat attributes as top-level metadata entries
            meta: Dict[str, Any] = {
                "alert_id": str(alert.get("id")),
                "Event": alert.get("title", ""),
                "Event description": alert_desc,
                "application": alert.get("application", ""),
                "tenancy_id": str(alert.get("tenancy_id", "")), # Add tenancy_id
                "date": str(alert.get("date", "")),
                "camera_id": str(alert.get("camera_id", "")),
                "detection_type": detection_type,
                "vlm_description": vlm_description,  # Store VLM description in metadata
                "image_base64": f"alert_{alert.get('id')}"  # Store for retrieval
            }

            # Insert attributes as top-level metadata; avoid clobbering existing keys by
            # prefixing with 'attr_' when there's a conflict.
            for k, v in flat_attrs.items():
                if k in meta:
                    meta_key = f"attr_{k}"
                else:
                    meta_key = k
                meta[meta_key] = v

            document = TextNode(text=text_content, metadata=meta)
            # Note: LlamaIndex Document can have image attribute, but for vector search
            # we primarily use the text embeddings. The image is stored in metadata.

            total_time = time.time() - start_time
            print(f"⏱️ Total _create_document_from_alert took {total_time:.2f}s")

            return document, vlm_description
        except Exception as e:
            print(f"Error creating document from alert {alert.get('id')}: {e}")
            # Fallback to text-only document
            meta: Dict[str, Any] = {
                "alert_id": str(alert.get("id")),
                "title": alert.get("title", ""),
                "application": alert.get("application", ""),
                "application_description": alert_desc,
                "date": str(alert.get("date", "")),
                "camera_id": str(alert.get("camera_id", "")),
                "detection_type": detection_type,
                "vlm_description": vlm_description,
                "image_base64": f"alert_{alert.get('id')}"
            }
            for k, v in flat_attrs.items():
                if k in meta:
                    meta_key = f"attr_{k}"
                else:
                    meta_key = k
                meta[meta_key] = v

            return Document(text=text_content, metadata=meta), vlm_description

    def build_index(self, limit: Optional[int] = None, offset: int = 0):
        """
        Build vector index from database alerts.
        
        Args:
            limit: Maximum number of alerts to process
            offset: Offset for pagination
        """
        print("Fetching alerts from database...")
        alerts = self.db_loader.fetch_alerts(limit=limit, offset=offset)
        print(f"Found {len(alerts)} alerts")
        
        documents = []
        for i, alert in enumerate(alerts):
            if (i + 1) % 10 == 0:
                print(f"Processing alert {i + 1}/{len(alerts)}...")

            document, _ = self._create_document_from_alert(alert)
            print("document:", type(document))
            if document:
                documents.append(document)
        
        print(f"Created {len(documents)} documents")
        
        if not documents:
            print("No documents to index!")
            return
        
        print("Building vector index...")
        storage_context = StorageContext.from_defaults(vector_store=self.vector_store)
        self.index = VectorStoreIndex.from_documents(
            documents,
            storage_context=storage_context , 
            transformations=[SentenceSplitter(chunk_size=1024)]
        )
    
    def build_index_offline(self, directory_path: str, detection_type: str):
        """
        Build vector index from all images in a directory.

        Args:
            directory_path: Path to the directory containing image files
            detection_type: Type of detection ("body", "car", "face")
        """
        if not os.path.exists(directory_path):
            print(f"Error: Directory not found at {directory_path}")
            return

        if not os.path.isdir(directory_path):
            print(f"Error: {directory_path} is not a directory")
            return

        documents = []

        for filename in os.listdir(directory_path):
            file_path = os.path.join(directory_path, filename)

            if not os.path.isfile(file_path):
                continue

            try:
                # Read image and encode to base64
                with open(file_path, "rb") as image_file:
                    image_bytes = image_file.read()
                    image_b64 = base64.b64encode(image_bytes).decode("utf-8")

                # Get VLM description
                attributes = self.vlm_client.get_attributes(image_b64, detection_type)
                description_attributes = attributes["content"]["attributes"] if "content" in attributes and "attributes" in attributes["content"] else attributes
                vlm_description = self.vlm_client.get_description_text(description_attributes, detection_type)

                # Build text content
                text_content = f"Detection Type: {detection_type}\nVisual Description: {vlm_description}\nAttributes: {json.dumps(attributes, ensure_ascii=False)}"
                # text_content = f"Detection Type: {detection_type}\nAttributes: {json.dumps(attributes, ensure_ascii=False)}"
                
                # Create document
                document = Document(
                    text=text_content,
                    metadata={
                        "image_path": file_path,
                        "detection_type": detection_type,
                        "vlm_description": vlm_description,
                        "attributes": json.dumps(attributes, ensure_ascii=False)
                    }
                )

                documents.append(document)

            except Exception as e:
                print(f"Error processing file {file_path}: {e}")

        if not documents:
            print("No documents to index!")
            return

        # Build vector index
        print("Building vector index...")
        storage_context = StorageContext.from_defaults(vector_store=self.vector_store)
        self.index = VectorStoreIndex.from_documents(
            documents,
            storage_context=storage_context,
            transformations=[SentenceSplitter(chunk_size=1024)]
        )
        print("Index built successfully!")
        print("Index built successfully!")


    def sync_new_alerts(self, progress_callback=None, modules: Optional[List[str]] = None, limit: Optional[int] = None) -> str:
        """
        Synchronize new alerts strictly per module.
        Each module tracks its own last_sync_date in last_sync_metadata.json.
        """
        sync_file = os.path.join(self.vector_store_path, "last_sync_metadata.json")
        default_date = "2026-02-04 00:00:00"

        # ------------------------------
        # Load metadata for per-module sync
        # ------------------------------
        try:
            if os.path.exists(sync_file):
                with open(sync_file, "r") as f:
                    meta = json.load(f)
            else:
                meta = {}
        except Exception as e:
            print(f"Error reading sync file: {e}")
            meta = {}

        # ------------------------------
        # Determine modules to sync
        # ------------------------------
        # ------------------------------
        # Determine modules to sync
        # ------------------------------
        if modules:
            modules_to_sync = modules
        else:
            print("Aucun module spécifié → récupération de tous les modules depuis la BDD...")
            modules_to_sync = self.db_loader.get_distinct_modules()

        print(f"Modules à synchroniser : {modules_to_sync}")

        documents = []
        updates = {}  # module → new_last_date
        total_new = 0

        # ------------------------------
        # Per-module incremental sync
        # ------------------------------
        for module in modules_to_sync:
            last_date = meta.get(module, default_date)
            print(f"[{module}] Recherche d'alertes plus récentes que {last_date}...")

            alerts = self.db_loader.fetch_alerts_after_date(last_date, modules=[module], limit=limit)
            
            if not alerts:
                print(f"[{module}] Aucune nouvelle alerte.")
                continue

            print(f"[{module}] {len(alerts)} nouvelles alertes trouvées.")
            total_new += len(alerts)

            # Compute new max date
            max_date = max(str(a.get("date", "")) for a in alerts)

            # Convert alerts to indexable documents
            for alert in alerts:
                doc, _ = self._create_document_from_alert(alert)
                if doc:
                    documents.append(doc)

            updates[module] = max_date

        # ------------------------------
        # Nothing to index
        # ------------------------------
        if not documents:
            if total_new > 0:
                return "⚠️ De nouvelles alertes ont été trouvées mais n'ont pas pu être converties en documents."
            return "✅ Système à jour. Aucune nouvelle alerte trouvée."

        # ------------------------------
        # Insert into vector store
        # ------------------------------
        msg = f"Insertion de {len(documents)} documents dans l'index vectoriel..."
        print(msg)
        if progress_callback:
            progress_callback(0.9, msg)

        if self.index:
            self.index.insert_nodes(documents)
        else:
            storage_context = StorageContext.from_defaults(vector_store=self.vector_store)
            self.index = VectorStoreIndex.from_documents(
                documents,
                storage_context=storage_context,
                transformations=[SentenceSplitter(chunk_size=1024)]
            )

        # ------------------------------
        # Save metadata
        # ------------------------------
        meta.update(updates)

        try:
            with open(sync_file, "w") as f:
                json.dump(meta, f, indent=2)
        except Exception as e:
            print(f"Erreur lors de l'écriture du fichier de synchronisation : {e}")

        return f"✅ {len(documents)} nouvelles alertes synchronisées sur {len(updates)} modules."


    def reset_database(self) -> str:
        """
        Reset the ChromaDB database and sync metadata.
        This deletes the collection and the last_sync_metadata.json file.
        """
        try:
            # 1. Delete ChromaDB collection
            host = os.getenv("CHROMADB_HOST", "8.228.81.168")
            port = int(os.getenv("CHROMADB_PORT", "8000"))
            token = os.getenv("CHROMADB_TOKEN", "ton_token_secret")
            
            chroma_client = chromadb.HttpClient(
                host=host, 
                port=port, 
                headers={"Authorization": f"Bearer {token}"}
            )
            try:
                chroma_client.delete_collection("multimodal_alerts")
                print("Deleted existing collection 'multimodal_alerts'.")
            except Exception as e:
                print(f"Collection might not exist or could not be deleted: {e}")
            
            # Re-create empty collection
            collection = chroma_client.get_or_create_collection("multimodal_alerts")
            self.vector_store = ChromaVectorStore(chroma_collection=collection)
            self.index = None
            
            # 2. Delete sync metadata file
            sync_file = os.path.join(self.vector_store_path, "last_sync_metadata.json")
            if os.path.exists(sync_file):
                os.remove(sync_file)
                print(f"Deleted {sync_file}.")
                
            return "✅ Database reset successfully. Collection cleared and sync metadata removed."
        except Exception as e:
            return f"❌ Error resetting database: {e}"
   
    def query(
        self,
        query_text: str,
        top_k: int = 5,
        offline: bool = False,
        tenancy_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """
        Query the RAG system with natural language.

        Args:
            query_text: Natural language query
            top_k: Number of results to return
            offline: Whether to query the offline index
            tenancy_ids: List of tenant IDs to filter results (optional)

        Returns:
            List of retrieved alert dictionaries with scores
        """

        if not self.index:
            raise ValueError("Index not built. Call build_index() or build_index_offline() first.")

        retriever = VectorIndexRetriever(
            index=self.index,
            vector_store_query_mode=VectorStoreQueryMode.SEMANTIC_HYBRID,
            similarity_top_k=top_k
        )

        nodes = retriever.retrieve(query_text)

        results = []

        for node in nodes:
            alert_id = node.metadata.get("alert_id")
            tenancy_id = node.metadata.get("tenancy_id", "")

            # Filtrage par tenancy si spécifié
            if tenancy_ids and tenancy_id not in tenancy_ids:
                continue

            # Construire l'objet alert directement depuis les métadonnées du node
            alert_from_metadata = {
                "id": alert_id,
                "title": node.metadata.get("Event", ""),
                "application": node.metadata.get("application", ""),
                "date": node.metadata.get("date", ""),
                "camera_id": node.metadata.get("camera_id", ""),
                "tenancy_id": tenancy_id,
                "detection_type": node.metadata.get("detection_type", "")
            }

            results.append({
                "alert_id": alert_id,
                "alert": alert_from_metadata,
                "score": node.score if hasattr(node, "score") else None,
                "text": node.text,
                "metadata": node.metadata
            })

        return results
    
    def get_raw_alerts(self, query_text: str, top_k: int = 50, offline: bool = False, tenancy_ids: Optional[List[str]] = None) -> List[Dict]:
        """
        Récupère les alertes brutes sans les valider avec le LLM.
        Utilisé pour le streaming - une alerte à la fois.

        Args:
            query_text: Texte de la requête
            top_k: Nombre maximum de résultats
            offline: Mode hors ligne
            tenancy_ids: Liste des IDs de tenancy pour filtrer les résultats (optionnel)
        """
        if not self.index:
            raise ValueError("Index non initialisé. Veuillez d'abord charger les données.")

        # --- 1. RECHERCHE VECTORIELLE (RAG) ---
        retriever = VectorIndexRetriever(index=self.index, similarity_top_k=top_k)
        nodes = retriever.retrieve(query_text)

        # --- 2. PRÉPARATION DES RÉSULTATS DIRECTEMENT DEPUIS CHROMADB ---
        results = []

        for node in nodes:
            aid = node.metadata.get("alert_id")
            tenancy_id = node.metadata.get("tenancy_id", "")

            # Filtrage par tenancy si spécifié
            if tenancy_ids and tenancy_id not in tenancy_ids:
                continue

            # Construire l'objet alert directement depuis les métadonnées du node
            alert_from_metadata = {
                "id": aid,
                "title": node.metadata.get("Event", ""),
                "application": node.metadata.get("application", ""),
                "date": node.metadata.get("date", ""),
                "camera_id": node.metadata.get("camera_id", ""),
                "tenancy_id": tenancy_id,
                "detection_type": node.metadata.get("detection_type", "")
            }

            res_item = {
                "alert_id": aid,
                "score": getattr(node, "score", None),
                "text": node.text,
                "metadata": node.metadata,
                "alert": alert_from_metadata
            }
            results.append(res_item)

        return results














    # async def validate_alert_with_llm(self, alert: Dict, query_text: str = ""):
    #     start_time = time.time()
    #     aid = alert.get("alert_id")
    #     metadata = alert.get("metadata", {})

    #     attr_str = ", ".join(
    #         f"{k}:{v}" for k, v in metadata.items() if v and k != "alert_id"
    #     )
    #     context_block = f"ID:{aid} | DESC:{alert.get('text','')} | ATTRS:{{{attr_str}}}"

    #     prompt = f"""
    # Tu es un agent de triage.

    # REQUÊTE: {query_text}

    # ALERTE:
    # {context_block}

    # Répond uniquement:
    # [VALID_ID: {aid}] ou [INVALID_ID: {aid}]
    # """

    #     client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    #     model = self.llm_model or "gpt-4-turbo"
    #     full_response = ""
    #     chunk_count = 0
    #     input_tokens = 0
    #     output_tokens = 0

    #     logger.info(f"🚀 START alert_id={aid}")
    #     logger.info(f"📡 Model={model}")

    #         # Créer le span Langfuse manuellement
    #     span = langfuse.start_as_current_observation(
    #         as_type="generation",
    #         name="validate-alert",
    #         model=model,
    #         input=prompt,
    #         metadata={
    #             "alert_id": aid,
    #             "query": query_text,
    #         }
    #     )
    #     ctx = span.__enter__()

    #     try:
    #         stream = await client.chat.completions.create(
    #             model=model,
    #             messages=[{"role": "user", "content": prompt}],
    #             stream=True,
    #             stream_options={"include_usage": True}
    #         )

    #         async for chunk in stream:
    #             if chunk.usage:
    #                 input_tokens = chunk.usage.prompt_tokens
    #                 output_tokens = chunk.usage.completion_tokens
    #             delta = chunk.choices[0].delta.content if chunk.choices else None
    #             if delta:
    #                 full_response += delta
    #                 chunk_count += 1
    #                 yield delta

    #         # Mettre à jour AVANT fermeture
    #         ctx.update(
    #             output=full_response,
    #             usage={
    #                 "input": input_tokens,
    #                 "output": output_tokens,
    #                 "total": input_tokens + output_tokens,
    #                 "unit": "TOKENS"
    #             }
    #         )

    #         logger.info(f"✅ OpenAI done | chunks={chunk_count} | tokens_in={input_tokens} | tokens_out={output_tokens}")
    #         logger.info(f"🏁 DONE | time={time.time() - start_time:.2f}s | alert_id={aid}")

    #     except GeneratorExit:
    #         logger.warning(f"⚠️ GeneratorExit pour alert_id={aid}")
    #         span.__exit__(None, None, None)
    #         return

    #     except Exception as e:
    #         logger.error(f"❌ ERROR alert_id={aid} | {e}")
    #         span.__exit__(type(e), e, e.__traceback__)
    #         yield f"Erreur: {str(e)}"
    #         return

    #     finally:
    #         try:
    #             span.__exit__(None, None, None)
    #         except Exception:
    #             pass






    







    async def validate_alert_with_llm(
        self,
        alert: Dict,
        query_text: str = "",
        trace_id: str = None,        # ✅ remplace trace_context=None
        parent_span_id: str = None,  # ✅ nouveau
    ):
        aid = alert.get("alert_id")
        m = alert.get("metadata", {})
        attr_str = ", ".join([f"{k}:{v}" for k, v in m.items() if v and k != 'alert_id'])
        context_block = f"ID:{aid} | DESC:{alert.get('text', '')} | ATTRS:{{ {attr_str} }}"

        prompt = f"""Tu es l'agent de triage du système de sécurité Syrate.

            REQUÊTE UTILISATEUR : "{query_text}"

            ALERTE À ANALYSER :
            {context_block}

            INSTRUCTIONS :
            1. Est-ce que cette alerte correspond à la requête ?
            2. Si OUI, écris exactement : [VALID_ID: {aid}]
            3. Si NON, écris exactement : [INVALID_ID: {aid}]
            4. AUCUN autre texte.

            RÉPONSE :"""

        # ✅ Déclarés avant le try → accessibles dans le finally
        model = self.llm_model if self.llm_model else "gpt-4-turbo"
        full_response = ""
        chunk_count = 0
        error = None

        # print(f"[LLM] ▶ Début stream | alert_id={aid} | model={model}")

        try:
            client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
            stream = await client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                stream=True,
                timeout=60.0,
            )
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    content = chunk.choices[0].delta.content
                    full_response += content
                    chunk_count += 1
                    if chunk_count <= 3 or chunk_count % 10 == 0:
                        # print(f"[LLM] 📦 Chunk #{chunk_count} : '{content}'")
                        pass
                    yield content

        except Exception as e:
            error = e
            print(f"[LLM] ❌ Exception : {type(e).__name__} | {e}")
            yield f"Erreur : {str(e)}"

        finally:
            # print(f"[LLM] 🏁 Stream fini | {chunk_count} chunks | réponse='{full_response}'")

            try:
                # ✅ Construit trace_context seulement si les IDs sont fournis
                trace_context = None
                if trace_id and parent_span_id:
                    trace_context = {
                        "trace_id": trace_id.replace("-", ""),  # 32 hex chars obligatoire
                        "parent_span_id": parent_span_id,       # 16 hex chars
                    }
                    # print(f"[LANGFUSE] 🔗 Rattachement | trace_id={trace_id} | parent={parent_span_id}")

                with langfuse.start_as_current_observation(
                    as_type="span",
                    name="validate-alert",
                    input={"query": query_text, "alert_id": aid},
                    trace_context=trace_context,  # ✅ None si appelé seul, IDs si appelé depuis recherche
                ) as span:
                    # print(f"[LANGFUSE] 🔵 Span ouvert | span_id={span.id}")

                    with langfuse.start_as_current_observation(
                        as_type="generation",
                        name="llm-alert-validation",
                        model=model,
                        input=prompt,
                    ) as generation:
                        # print(f"[LANGFUSE] 🟢 Generation ouverte | generation_id={generation.id}")

                        if error:
                            generation.update(output=f"Erreur : {str(error)}", level="ERROR")
                            span.update(output=f"Erreur : {str(error)}", level="ERROR")
                            print(f"[LANGFUSE] ❌ Erreur loggée")
                        else:
                            generation.update(output=full_response)
                            span.update(output=full_response)
                            # print(f"[LANGFUSE] ✅ update() | output='{full_response}'")

                # print(f"[LANGFUSE] 🔒 Span + Generation fermés")

                # Flush seulement si appelé sans contexte parent
                if not trace_id:
                    langfuse.flush()
                    print(f"[LANGFUSE] 📤 Flush appelé\n")

            except Exception as langfuse_error:
                print(f"[LANGFUSE] ❌ ERREUR TRACING (non bloquante) : {type(langfuse_error).__name__} | {langfuse_error}")




    # async def validate_alert_with_llm(self, alert: Dict, query_text: str = ""):
    #     aid = alert.get("alert_id")
    #     m = alert.get("metadata", {})
    #     attr_str = ", ".join([f"{k}:{v}" for k, v in m.items() if v and k != 'alert_id'])
    #     context_block = f"ID:{aid} | DESC:{alert.get('text', '')} | ATTRS:{{ {attr_str} }}"

    #     prompt = f"""Tu es l'agent de triage du système de sécurité Syrate.

    #         REQUÊTE UTILISATEUR : "{query_text}"

    #         ALERTE À ANALYSER :
    #         {context_block}

    #         INSTRUCTIONS :
    #         1. Est-ce que cette alerte correspond à la requête ?
    #         2. Si OUI, écris exactement : [VALID_ID: {aid}]
    #         3. Si NON, écris exactement : [INVALID_ID: {aid}]
    #         4. AUCUN autre texte.

    #         RÉPONSE :"""

    #     try:
    #         client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    #         model = self.llm_model if self.llm_model else "gpt-4-turbo"

    #         async with client.chat.completions.stream(
    #             model=model,
    #             messages=[{"role": "user", "content": prompt}],
    #             timeout=60.0
    #         ) as stream:
    #             async for chunk in stream:
    #                 content = chunk.choices[0].delta.content
    #                 if content:
    #                     yield content  # yield directement le texte, plus besoin de ChunkWrapper

    #     except Exception as e:
    #         print(f"Erreur Streaming OpenAI : {e}")
    #         yield f"Erreur : {str(e)}"

    def query_with_llm(self, query_text: str, top_k: int = 50, offline: bool = False, tenancy_ids: Optional[List[str]] = None) -> Tuple[Generator, List[Dict]]:
        """
        Version Agent Syrate :
        1. Annonce l'intention du LLM.
        2. Filtre les IDs correspondants en streaming.
        3. Affiche le décompte final.

        Args:
            query_text: Texte de la requête
            top_k: Nombre maximum de résultats
            offline: Mode hors ligne
            tenancy_ids: Liste des IDs de tenancy pour filtrer les résultats (optionnel)
        """
        if not self.index:
            raise ValueError("Index non initialisé. Veuillez d'abord charger les données.")

        # --- 1. CONFIGURATION DU LLM ---
        try:
            from llama_index.llms.openai import OpenAI
            # On utilise une température de 0 pour un filtrage strict et précis
            Settings.llm = OpenAI(
                model=self.llm_model if self.llm_model else "gpt-4-turbo",
                streaming=True,
                temperature=0,
                additional_kwargs={"timeout": 60.0}
            )
        except Exception as e:
            print(f"Erreur LLM : {e}")
            # Repli sur une recherche vectorielle classique sans LLM en cas d'erreur
            results = self.query(query_text, top_k, offline=offline, tenancy_ids=tenancy_ids)
            def error_gen(): yield "Désolé, le moteur d'analyse est indisponible."
            return error_gen(), results

        # --- 2. RECHERCHE VECTORIELLE (RAG) ---
        retriever = VectorIndexRetriever(index=self.index, similarity_top_k=top_k)
        nodes = retriever.retrieve(query_text)

        # --- 3. PRÉPARATION DES RÉSULTATS DIRECTEMENT DEPUIS CHROMADB ---
        results = []

        context_blocks = []
        for node in nodes:
            aid = node.metadata.get("alert_id")
            tenancy_id = node.metadata.get("tenancy_id", "")

            # Filtrage par tenancy si spécifié
            if tenancy_ids and tenancy_id not in tenancy_ids:
                continue

            # Construire l'objet alert directement depuis les métadonnées du node
            alert_from_metadata = {
                "id": aid,
                "title": node.metadata.get("Event", ""),
                "application": node.metadata.get("application", ""),
                "date": node.metadata.get("date", ""),
                "camera_id": node.metadata.get("camera_id", ""),
                "tenancy_id": tenancy_id,
                "detection_type": node.metadata.get("detection_type", "")
            }

            # Structure pour que le Front-end puisse retrouver l'image via l'ID
            res_item = {
                "alert_id": aid,
                "score": getattr(node, "score", None),
                "text": node.text,
                "metadata": node.metadata,
                "alert": alert_from_metadata
            }
            results.append(res_item)

            # Bloc ultra-compact pour le LLM (économie de tokens et rapidité)
            m = node.metadata
            attr_str = ", ".join([f"{k}:{v}" for k, v in m.items() if v and k != 'alert_id'])
            context_blocks.append(f"ID:{aid} | DESC:{node.text} | ATTRS:{{ {attr_str} }}")

        context_str = "\n".join(context_blocks)

        # --- 4. PROMPT AGENT DE FILTRAGE ---
        final_prompt = f"""
            Tu es l'agent de triage du système de sécurité Syrate.

            REQUÊTE UTILISATEUR : "{query_text}"

            LISTE DES ALERTES À ANALYSER :
            {context_str}

            INSTRUCTIONS :
            1. Parcoure CHAQUE ligne IMMÉDIATEMENT.
            2. Pour chaque alerte PERTINENTE, écris : [VALID_ID: l'identifiant]
            3. Pour chaque alerte QUI NE MATCH PAS, écris exactement sur la ligne suivante : [INVALID_ID: l'identifiant]
            4. AUCUN texte entre les balises.
            5. À la fin, écris une seule ligne : "Analyse terminée. J'ai validé X alertes et rejeté Y alertes."

            RÉPONSE :
        """

        # --- 5. GÉNÉRATION DU STREAM ---
        try:
            streaming_response = Settings.llm.stream_complete(final_prompt)
            # On retourne le générateur (le flux texte) et la liste complète (le dictionnaire d'images)
            return streaming_response, results
        except Exception as e:
            print(f"Erreur Streaming : {e}")
            def error_gen(): yield "L'analyse a été interrompue."
            return error_gen(), results


    # def query_with_llm(self, query_text: str, top_k: int = 50, offline: bool = False) -> Tuple[Generator, List[Dict]]:
    #     """
    #     Version Syrate : Streaming interactif avec injection d'IDs en temps réel.
    #     """
    #     if not self.index:
    #         raise ValueError("Index non construit.")

    #     # 1. Configuration du LLM
    #     try:
    #         from llama_index.llms.openai import OpenAI
    #         Settings.llm = OpenAI(
    #             model=self.llm_model if self.llm_model else "gpt-4-turbo",
    #             streaming=True
    #         )
    #     except Exception as e:
    #         results = self.query(query_text, top_k, offline=offline)
    #         def error_gen(): yield "Erreur de configuration LLM."
    #         return error_gen(), results

    #     # 2. Récupération vectorielle (RAG)
    #     retriever = VectorIndexRetriever(index=self.index, similarity_top_k=top_k)
    #     nodes = retriever.retrieve(query_text)
    #     # 3. Récupération des données SQL & Préparation des résultats
    #     results = []
    #     alert_ids = [n.metadata.get("alert_id") for n in nodes if n.metadata.get("alert_id")]
    #     alerts_map = {}
        
    #     if not offline and alert_ids:
    #         # On récupère toutes les alertes d'un coup pour éviter de boucler sur la DB
    #         alerts_list = self.db_loader.fetch_alerts_by_ids(alert_ids)
    #         alerts_map = {str(a['id']): a for a in alerts_list}

    #     context_blocks = []
    #     for node in nodes:
    #         aid = node.metadata.get("alert_id")
    #         # Données pour le Front-end
    #         res_item = {"alert_id": aid, "score": getattr(node, "score", None), "text": node.text, "metadata": node.metadata}
    #         if aid and str(aid) in alerts_map:
    #             res_item["alert"] = alerts_map[str(aid)]
    #         results.append(res_item)

    #         # Données pour le LLM (Format compact)
    #         m = node.metadata
    #         context_blocks.append(f"ID: {aid}\nDESC: {node.text}\nATTRS: {{ {', '.join([f'{k}:{v}' for k,v in m.items() if v])} }}")

    #     context_str = "\n---\n".join(context_blocks)

    #     # 4. Prompt d'injection séquentielle
    #     final_prompt = f"""
    #         Tu es l'expert Syrate. Analyse ces alertes vidéo et présente-les à l'utilisateur.
            
    #         CONTEXTE :
    #         {context_str}
            
    #         REQUÊTE :
    #         {query_text}
            
    #         MISSION :
    #         - Parcoure les alertes. Pour chaque alerte qui correspond à la requête :
    #         1. Décris ce que tu vois (ex: "Une voiture rouge circulant à vive allure").
    #         2. Écris IMMÉDIATEMENT après : [ID: l'identifiant].
    #         - Si une alerte ne correspond pas, ignore-la.
    #         - Parle naturellement en français.
            
    #         RÉPONSE :
    #     """
        
    #     try:
    #         streaming_response = Settings.llm.stream_complete(final_prompt)
    #         return streaming_response, results
    #     except Exception as e:
    #         def error_gen(): yield "Erreur lors de la génération."
    #         return error_gen(), results

    # def query_with_llm(self, query_text: str, top_k: int = 50, offline: bool = False) -> Tuple[str, List[Dict]]:
    #     """
    #     Version corrigée : Optimisation Batch SQL et gestion des Timeouts.
    #     """
    #     if not self.index:
    #         raise ValueError("Index not built. Call build_index() first.")

    #     # 1. SETUP LLM avec Timeout explicite
    #     try:
    #         from llama_index.llms.openai import OpenAI
    #         # On définit un timeout de 120s pour éviter que httpx ne coupe avant la réponse
    #         Settings.llm = OpenAI(
    #             model=self.llm_model if self.llm_model else "gpt-4-turbo",
    #             additional_kwargs={"timeout": 120.0} 
    #         )
    #     except Exception as e:
    #         print(f"Warning: OpenAI LLM error: {e}. Returning raw results.")
    #         results = self.query(query_text, top_k, offline=offline)
    #         return "Erreur configuration LLM", results

    #     # 2. RETRIEVE NODES (Simple et efficace)
    #     retriever = VectorIndexRetriever(
    #         index=self.index,
    #         similarity_top_k=top_k
    #     )
        
    #     nodes = retriever.retrieve(query_text)
    #     print(f"Retrieved {len(nodes)} nodes for query.")

    #     # 3. BATCH FETCH ALERTS (Optimisation Performance)
    #     results = []
    #     if offline:
    #         for node in nodes:
    #             results.append({
    #                 "score": getattr(node, "score", None),
    #                 "text": node.text,
    #                 "metadata": node.metadata
    #             })
    #     else:
    #         # On récupère tous les IDs d'un coup pour éviter de boucler sur la DB
    #         alert_ids = [node.metadata.get("alert_id") for node in nodes if node.metadata.get("alert_id")]
    #         alerts_map = {}
    #         if alert_ids:
    #             # Assure-toi que cette méthode fetch_alerts_by_ids existe dans ton db_loader
    #             alerts_list = self.db_loader.fetch_alerts_by_ids(alert_ids)
    #             alerts_map = {str(a['id']): a for a in alerts_list}

    #         for node in nodes:
    #             alert_id = node.metadata.get("alert_id")
    #             if alert_id and str(alert_id) in alerts_map:
    #                 results.append({
    #                     "alert_id": alert_id,
    #                     "alert": alerts_map[str(alert_id)],
    #                     "score": getattr(node, "score", None),
    #                     "text": node.text,
    #                     "metadata": node.metadata
    #                 })

    #     # 4. BUILD LLM CONTEXT
    #     context_blocks = []
    #     for i, node in enumerate(nodes):
    #         context_blocks.append(
    #             f"[Document {i}]\n"
    #             f"TEXT: {node.text}\n"
    #             f"METADATA: {json.dumps(node.metadata, ensure_ascii=False)}\n"
    #             f"SCORE: {getattr(node, 'score', 'N/A')}"
    #         )
    #     context_str = "\n\n".join(context_blocks)

    #     # 5. GENERATE RESPONSE
    #     final_prompt = f"""
    #         Tu es l’assistant d’analyse vidéo de Syrate. 
    #         Ton rôle est d’interpréter la requête de l’utilisateur et de filtrer les événements RAG en te basant **uniquement** sur les métadonnées retrouvées.

    #         DOCUMENTS RETROUVÉS :
    #         {context_str}

    #         REQUÊTE UTILISATEUR :
    #         {query_text}

    #         OBJECTIF :
    #         Identifier touts les événements correspondent réellement à la requête, en prenant en comptes les attibuts et la description visuelle de chaque evenements  dans les documents retrouves.
    #         Il faut bien vérifier chaque attribut (ex: sexe, lunettes, couleur du véhicule, type d’objet, couleur des vêtements, plaque, etc.) et la description visuelle pour confirmer la correspondance.
       
    #         TA MISSION :
    #         1. Comprendre l’intention de la recherche (ex: “toutes les femmes qui portent des lunettes”, “véhicules rouges”, “personnes avec sac à dos”…).  
    #         2. Comparer cette intention avec les métadonnées des documents.  
    #         3. Sélectionner uniquement les événements **confirmés** par les métadonnées.  
    #         4. Exclure tout événement incertain ou absent des données.  
    #         5. Ne jamais inventer de nouvelles métadonnées ou valeurs.

    #         FORMAT DE SORTIE (JSON STRICT UNIQUEMENT) :

    #         {{
    #         "response": "Résumé clair de ce que tu as trouvé",
    #         "response_count": int,  // nombre d’événements pertinents retrouvés
    #         "valid_images": ["list_of_image_paths_confirmed"],
    #         "justification": "Explique pourquoi ces événements correspondent réellement aux critères",
    #         "retrieved_metadata": [
    #             // uniquement les métadonnées EXACTES tirées de context_str
    #         ]
    #         }}

    #         RÈGLES STRICTES :
    #         - Ne retourne **aucun texte** avant ou après le JSON.
    #         - Pas d’hallucinations : utilise uniquement les métadonnées réellement présentes dans les documents.
    #         - Si une métadonnée nécessaire pour évaluer la requête n’existe pas dans un document, ignore ce document.
    #         - Si un attribut est vide ou manquant (ex: "lunettes":""), ne l’utilise pas dans ta décision.
    #         - Si aucun événement ne correspond, retourne une liste vide et explique pourquoi.
    #         - Réponds en français.
    #     """
    #     response = Settings.llm.complete(final_prompt).text
            
    #     # response = query_engine.query(valid_response_prompt)
    #     return response , results
  
    
    
    # def query_with_llm(self, query_text: str, top_k: int = 50, offline: bool = False) -> Tuple[str, List[Dict]]:
    #     """
    #     Query the RAG system and generate a response using LLM.

    #     Args:
    #         query_text: Natural language query
    #         top_k: Number of results to retrieve
    #         offline: Whether to query the offline index

    #     Returns:
    #         Generated response string
    #     """
    #     if not self.index:
    #         raise ValueError("Index not built. Call build_index() or build_index_offline() first.")

    #     # 1. SETUP LLM
    #     try:
    #         from llama_index.llms.openai import OpenAI
    #         Settings.llm = OpenAI(model=self.llm_model) if self.llm_model else OpenAI()
    #     except:
    #         print("Warning: OpenAI LLM not available. Returning raw results.")
    #         results = self.query(query_text, top_k, offline=offline)
    #         return self._format_results(results), results
        
    #     # 2. RETRIEVE NODES OR FETCH RECENT
    #     # HEURISTIC: Check if query asks for "latest" or "recent" items, which vector search fails at.
    #     time_keywords = ["dernier", "latest", "recent", "récent", "nouveau", "new", "dernière"]
    #     obj_keywords = ["voiture", "véhicule", "camion", "moto", "personne", "homme", "femme", "enfant", "face", "visage"]
        
    #     has_time_kw = any(k in query_text.lower() for k in time_keywords)
    #     has_obj_kw = any(k in query_text.lower() for k in obj_keywords)
        
    #     # Only treat as time query if time keyword present AND (query is short OR no specific object requested)
    #     is_time_query = has_time_kw and len(query_text.split()) < 7 and not has_obj_kw
        
    #     with open("rag_debug_query.log", "a", encoding="utf-8") as f:
    #         f.write(f"\n--- Query: {query_text} ---\n")
    #         f.write(f"Is Time Query: {is_time_query}\n")
        
    #     nodes = []
        
    #     if is_time_query and not offline:
    #         print(f"Time-based query detected ('{query_text}'). Fetching recent alerts from DB directly.")
    #         # Bypass vector search, fetch from SQL
    #         recent_alerts = self.db_loader.fetch_alerts(limit=top_k)
    #         # Convert to pseudo-nodes for consistency
    #         for alert in recent_alerts:
    #             # create a dummy TextNode
    #             text_content = f"Date: {alert.get('date')}\nTitle: {alert.get('title')}"
    #             node = TextNode(text=text_content)
    #             node.metadata = {
    #                 "alert_id": str(alert.get('id')),
    #                 "date": str(alert.get('date')),
    #                 "title": alert.get('title'),
    #                 "tenancy_id": alert.get('tenancy_id'),
    #                 "application": alert.get("application")
    #                 # minimal metadata needed for next steps
    #             }
    #             # Wrap in NodeWithScore
    #             nodes.append(NodeWithScore(node=node, score=1.0))
    #         print(f"Direct fetch retrieved {len(nodes)} nodes.")
    #         with open("rag_debug_query.log", "a", encoding="utf-8") as f:
    #             f.write(f"Direct SQL Fetch retrieved {len(nodes)} nodes (RUN/Recent events usually).\n")
    #     else:
    #         # Standard retriever
    #         retriever = VectorIndexRetriever(
    #             index=self.index,
    #             similarity_top_k=top_k
    #         )
            
    #         nodes = retriever.retrieve(query_text)
    #         print(f"Retrieved {len(nodes)} nodes for query.")
    #         with open("rag_debug_query.log", "a", encoding="utf-8") as f:
    #             f.write(f"Vector Retrieval retrieved {len(nodes)} nodes.\n")
    #             for i, n in enumerate(nodes):
    #                 title = n.metadata.get('Event') or n.metadata.get('title')
    #                 f.write(f"Node {i}: {title} (Score {n.score})\n")
        
    #     # 3. GENERATE RESPONSE
    #     results = []
    #     if offline:
    #          for node in nodes:
    #             results.append({
    #                 "score": node.score if hasattr(node, "score") else None,
    #                 "text": node.text,
    #                 "metadata": node.metadata
    #             })
    #     else:
    #          # Batch fetch alerts
    #         alert_ids = [node.metadata.get("alert_id") for node in nodes if node.metadata.get("alert_id")]
    #         alerts_map = {}
    #         if alert_ids:
    #             alerts_list = self.db_loader.fetch_alerts_by_ids(alert_ids)
    #             alerts_map = {str(a['id']): a for a in alerts_list}

    #         for node in nodes:
    #             alert_id = node.metadata.get("alert_id")
    #             if alert_id and str(alert_id) in alerts_map:
    #                 alert = alerts_map[str(alert_id)]
    #                 results.append({
    #                     "alert_id": alert_id,
    #                     "alert": alert,
    #                     "score": node.score if hasattr(node, "score") else None,
    #                     "text": node.text,
    #                     "metadata": node.metadata
    #                 })
        
    #     # 4. BUILD LLM CONTEXT
    #     context_blocks = []
    #     for i, node in enumerate(nodes):
    #         context_blocks.append(
    #             f"""
    #             [Document {i}]
    #             TEXT:{node.text}
    #             METADATA:{json.dumps(node.metadata, ensure_ascii=False)}
    #             SCORE:{node.score}
    #             """
    #         )
    #     context_str = "\n\n".join(context_blocks)
    #     print("Context:", context_str)
    #     # 5. LLM FINAL PROMPT
    #     print("Building final LLM prompt...")
    #     final_prompt = f"""
    #     Tu es l'assistant d'analyse vidéo de Syrate. 
    #     Ton rôle est d'interpréter la requête de l'utilisateur et de filtrer les événements RAG en te basant **uniquement** sur les métadonnées retrouvées.

    #     DOCUMENTS RETROUVÉS :
    #     {context_str}

    #     REQUÊTE UTILISATEUR :
    #     {query_text}

    #     OBJECTIF :
    #     Identifier tous les événements correspondent réellement à la requête, en prenant en compte les attributs et la description visuelle de chaque événement dans les documents retrouvés.
    #     Il faut bien vérifier chaque attribut (ex: sexe, lunettes, couleur du véhicule, type d'objet, couleur des vêtements, plaque, etc.) et la description visuelle pour confirmer la correspondance.
       
    #     TA MISSION :
    #     1. Comprendre l'intention de la recherche (ex: "toutes les femmes qui portent des lunettes", "véhicules rouges", "personnes avec sac à dos"...).  
    #     2. Comparer cette intention avec les métadonnées des documents.  
    #     3. Sélectionner uniquement les événements **confirmés** par les métadonnées.  
    #     4. Exclure tout événement incertain ou absent des données.  
    #     5. Ne jamais inventer de nouvelles métadonnées ou valeurs.

    #     FORMAT DE SORTIE (JSON STRICT UNIQUEMENT) :

    #     {{
    #     "response": "Résumé clair de ce que tu as trouvé",
    #     "response_count": int,  // nombre d'événements pertinents retrouvés
    #     "valid_images": ["list_of_image_paths_confirmed"],
    #     "justification": "Explique pourquoi ces événements correspondent réellement aux critères",
    #     "retrieved_metadata": [
    #         // uniquement les métadonnées EXACTES tirées de context_str
    #     ]
    #     }}

    #     RÈGLES STRICTES :
    #     - Ne retourne **aucun texte** avant ou après le JSON.
    #     - Pas d'hallucinations : utilise uniquement les métadonnées réellement présentes dans les documents.
    #     - Si une métadonnée nécessaire pour évaluer la requête n'existe pas dans un document, ignore ce document.
    #     - Si un attribut est vide ou manquant (ex: "lunettes":""), ne l'utilise pas dans ta décision.
    #     - Si aucun événement ne correspond, retourne une liste vide et explique pourquoi.
    #     - Réponds en français.
    #     """
    #     response = Settings.llm.complete(final_prompt).text
            
    #     # response = query_engine.query(valid_response_prompt)
    #     return response , results



    
    
    def _format_results(self, results: List[Dict]) -> str:
        """
        Format query results as a readable string.

        Args:
            results: List of query results containing metadata

        Returns:
            A formatted string summarizing the results.
        """
        if not results:
            return "No results found."

        formatted = []
        for i, result in enumerate(results, 1):
            metadata = result.get("metadata", {})
            alert = result.get("alert")
            alert_id = result.get("alert_id", metadata.get("image_path", "N/A"))

            formatted.append(f"\n--- Result {i} (Score: {result.get('score', 'N/A')}) ---")

            if alert:
                formatted.append(f"Event: {alert.get('title', 'N/A')}")
                formatted.append(f"Event ID: {alert_id}")
                formatted.append(f"Module: {alert.get('application', 'N/A')}")
                formatted.append(f"Date: {alert.get('date', 'N/A')}")
            else:
                formatted.append(f"Image Path: {metadata.get('image_path', 'N/A')}")
                formatted.append(f"Detection Type: {metadata.get('detection_type', 'N/A')}")

            formatted.append(f"Description: {metadata.get('vlm_description', 'N/A')}")
            formatted.append(f"Text: {result.get('text', '')}...")
            formatted.append(f"Metadata: {result.get('metadata', '')}...")

        return "\n".join(formatted)
    
    def save_offline_results(self, results: List[Dict], output_folder: str = "offline_results"):
        """
        Save extracted images from offline query results.

        Args:
            results: List of query results containing metadata
            output_folder: Directory to save the extracted images
        """
        # Ensure output folder is fresh: remove if it exists then recreate
        try:
            import shutil
            if os.path.exists(output_folder):
                shutil.rmtree(output_folder)
        except Exception as e:
            print(f"Warning: failed to remove existing output folder {output_folder}: {e}")

        os.makedirs(output_folder, exist_ok=True)

        for i, result in enumerate(results, 1):
            metadata = result.get("metadata", {})
            image_path = metadata.get("image_path")

            if not image_path:
                print(f"Result {i}: No image path found in metadata.")
                continue

            try:
                # Copy the image to the output folder
                filename = os.path.basename(image_path)
                output_path = os.path.join(output_folder, filename)
                with open(image_path, "rb") as src_file:
                    with open(output_path, "wb") as dest_file:
                        dest_file.write(src_file.read())

                print(f"Result {i}: Image saved to {output_path}")

            except Exception as e:
                print(f"Result {i}: Failed to save image. Error: {e}")

