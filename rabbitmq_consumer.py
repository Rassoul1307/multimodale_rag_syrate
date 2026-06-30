"""
RabbitMQ Consumer for Alert Synchronization
Écoute la queue alert_indexing_broker et synchronise les alertes par batch de 10
"""

import pika
import json
import os
import sys
import time
import asyncio
from typing import List, Dict, Any
from dotenv import load_dotenv
import logging
from datetime import datetime

# Configure logging with UTF-8 encoding for Windows compatibility
import io

# Force UTF-8 for Windows console
if sys.platform == 'win32':
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'replace')

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('rabbitmq_consumer.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# Import du système RAG
from api import get_rag_system, SyncSingleAlertRequest
import asyncio

load_dotenv()

class AlertConsumer:
    def __init__(self, batch_size: int = 10):
        self.batch_size = batch_size
        self.connection = None
        self.channel = None
        self.alerts_batch: List[Dict[str, Any]] = []
        self.processed_count = 0
        
        # Configuration RabbitMQ
        self.rabbitmq_host = os.getenv("RABBITMQ_HOST", "34.66.11.191")
        self.rabbitmq_port = int(os.getenv("RABBITMQ_PORT", "5672"))
        self.rabbitmq_user = os.getenv("RABBITMQ_USER", "rabbitmq")
        self.rabbitmq_password = os.getenv("RABBITMQ_PASSWORD", "rabbitmq")
        self.rabbitmq_queue = os.getenv("RABBITMQ_QUEUE", "alert_indexing_broker")
        
        logger.info(f"🔧 Configuration:")
        logger.info(f"   Host: {self.rabbitmq_host}:{self.rabbitmq_port}")
        logger.info(f"   User: {self.rabbitmq_user}")
        logger.info(f"   Queue: {self.rabbitmq_queue}")
        logger.info(f"   Batch Size: {self.batch_size}")
    
    def connect(self):
        """Établit la connexion à RabbitMQ"""
        try:
            credentials = pika.PlainCredentials(self.rabbitmq_user, self.rabbitmq_password)
            connection_params = pika.ConnectionParameters(
                host=self.rabbitmq_host,
                port=self.rabbitmq_port,
                credentials=credentials,
                connection_attempts=5,
                retry_delay=2,
                blocked_connection_timeout=300
            )
            
            self.connection = pika.BlockingConnection(connection_params)
            self.channel = self.connection.channel()
            
            # Déclarer la queue (crée si elle n'existe pas)
            self.channel.queue_declare(queue=self.rabbitmq_queue, durable=True)
            
            # Limiter le nombre de messages non ackés (prefetch)
            self.channel.basic_qos(prefetch_count=self.batch_size)
            
            logger.info(f"✅ Connecté à RabbitMQ - {self.rabbitmq_host}:{self.rabbitmq_port}")
            logger.info(f"✅ Queue déclarée: {self.rabbitmq_queue}")
            
        except Exception as e:
            logger.error(f"❌ Erreur de connexion à RabbitMQ: {e}")
            raise
    
    async def process_batch(self, batch: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Traite un batch d'alertes et les synchronise avec ChromaDB
        
        Args:
            batch: Liste d'alertes à traiter
            
        Returns:
            Dictionnaire avec résultats du traitement
        """
        logger.info(f"📦 Traitement batch de {len(batch)} alerte(s)")
        
        rag = get_rag_system()
        results = {
            "batch_size": len(batch),
            "successful": [],
            "failed": [],
            "timing": {},
            "total_time": 0
        }
        
        batch_start_time = time.time()
        
        try:
            # Créer des tâches pour traiter toutes les alertes en parallèle
            tasks = []
            for alert_data in batch:
                task = asyncio.create_task(
                    self._sync_alert(alert_data, rag)
                )
                tasks.append(task)
            
            # Attendre tous les résultats
            alert_results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Compiler les résultats
            for idx, result in enumerate(alert_results):
                alert_id = batch[idx].get("alert_id", "unknown")
                
                if isinstance(result, Exception):
                    logger.error(f"❌ Erreur pour alerte {alert_id}: {result}")
                    results["failed"].append({
                        "alert_id": alert_id,
                        "error": str(result)
                    })
                elif result.get("success"):
                    logger.info(f"✅ Alerte synchronisée: {alert_id}")
                    results["successful"].append({
                        "alert_id": alert_id,
                        "vlm_description": result.get("vlm_description"),
                        "timing": result.get("timing", {})
                    })
                else:
                    logger.warning(f"⚠️ Échec synchronisation alerte {alert_id}")
                    results["failed"].append({
                        "alert_id": alert_id,
                        "error": result.get("error", "Erreur inconnue")
                    })
            
            results["total_time"] = round(time.time() - batch_start_time, 2)
            
            logger.info(f"📊 Résultats batch:")
            logger.info(f"   ✅ Succès: {len(results['successful'])}")
            logger.info(f"   ❌ Échecs: {len(results['failed'])}")
            logger.info(f"   ⏱️ Temps total: {results['total_time']}s")
            
            return results
            
        except Exception as e:
            logger.error(f"❌ Erreur lors du traitement du batch: {e}")
            results["error"] = str(e)
            results["total_time"] = round(time.time() - batch_start_time, 2)
            return results
    
    async def _sync_alert(self, alert_data: Dict[str, Any], rag) -> Dict[str, Any]:
        """
        Synchronise une alerte individuelle avec ChromaDB
        
        Args:
            alert_data: Données de l'alerte
            rag: Instance du système RAG
            
        Returns:
            Résultat de la synchronisation
        """
        try:
            alert_id = alert_data.get("alert_id")
            
            # Construire l'objet alerte complet
            alert = {
                "id": alert_id,
                "title": alert_data.get("title", ""),
                "application": alert_data.get("application", ""),
                "date": alert_data.get("date", ""),
                "camera_id": alert_data.get("camera_id", ""),
                "tenancy_id": alert_data.get("tenancy_id", ""),
                "dynamic_data": alert_data.get("dynamic_data", {}),
                "image_base64": alert_data.get("image_base64", "")
            }
            
            start_time = time.time()
            
            # Créer le document à partir de l'alerte
            document, vlm_description = rag._create_document_from_alert(
                alert,
                use_llm_description=alert_data.get("use_llm_description", False),
                use_vlm=alert_data.get("use_vlm", True)
            )
            
            if not document:
                return {
                    "success": False,
                    "error": f"Impossible de créer le document pour l'alerte {alert_id}",
                    "alert_id": alert_id
                }
            
            # Supprimer les documents existants avec le même alert_id
            deleted_count = rag.delete_alert_by_id(alert_id)
            
            # Insérer le document dans ChromaDB
            if rag.index:
                rag.index.insert_nodes([document])
            else:
                from llama_index.core import StorageContext
                from llama_index.core.node_parser import SentenceSplitter
                from llama_index.core import VectorStoreIndex
                
                storage_context = StorageContext.from_defaults(vector_store=rag.vector_store)
                rag.index = VectorStoreIndex.from_documents(
                    [document],
                    storage_context=storage_context,
                    transformations=[SentenceSplitter(chunk_size=1024)]
                )
            
            elapsed_time = time.time() - start_time
            
            return {
                "success": True,
                "alert_id": alert_id,
                "vlm_description": vlm_description,
                "timing": {
                    "total_seconds": round(elapsed_time, 2),
                    "deleted_documents_count": deleted_count
                }
            }
            
        except Exception as e:
            logger.error(f"❌ Erreur synchronisation alerte {alert_data.get('alert_id')}: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "alert_id": alert_data.get("alert_id", "unknown")
            }
    
    def callback(self, ch, method, properties, body):
        """
        Callback pour traiter les messages de RabbitMQ
        
        Args:
            ch: Channel
            method: Delivery method
            properties: Message properties
            body: Message body
        """
        try:
            # Décoder le message JSON
            alert_data = json.loads(body)
            alert_id = alert_data.get("alert_id", "unknown")
            
            logger.info(f"📨 Message reçu: {alert_id}")
            
            # Ajouter à la batch
            self.alerts_batch.append(alert_data)
            self.processed_count += 1
            
            logger.info(f"📦 Batch: {len(self.alerts_batch)}/{self.batch_size} alertes")
            
            # Traiter la batch si elle est pleine
            if len(self.alerts_batch) >= self.batch_size:
                logger.info(f"🔄 Batch plein ({self.batch_size} alertes), lancement du traitement...")
                batch_to_process = self.alerts_batch[:self.batch_size]
                self.alerts_batch = self.alerts_batch[self.batch_size:]
                
                # Traiter le batch (asynchrone)
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        asyncio.create_task(self.process_batch(batch_to_process))
                    else:
                        asyncio.run(self.process_batch(batch_to_process))
                except RuntimeError:
                    # Si pas de boucle active, en créer une
                    asyncio.run(self.process_batch(batch_to_process))
                
                # Acknowledge tous les messages de ce batch
                ch.basic_ack(delivery_tag=method.delivery_tag)
            else:
                # Acknowledge le message même s'il n'est pas en fin de batch
                ch.basic_ack(delivery_tag=method.delivery_tag)
                
        except json.JSONDecodeError as e:
            logger.error(f"❌ Erreur décodage JSON: {e}")
            # Rejeter le message
            ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        except Exception as e:
            logger.error(f"❌ Erreur traitement message: {e}", exc_info=True)
            # Rejeter et remettre en queue
            ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
    
    def start_consuming(self):
        """Démarre la consommation des messages"""
        try:
            logger.info(f"🔄 Début de l'écoute de la queue {self.rabbitmq_queue}...")
            
            self.channel.basic_consume(
                queue=self.rabbitmq_queue,
                on_message_callback=self.callback
            )
            
            logger.info("⏳ En attente de messages... (Ctrl+C pour arrêter)")
            self.channel.start_consuming()
            
        except KeyboardInterrupt:
            logger.info("⏸️ Arrêt du consumer...")
            self.close()
        except Exception as e:
            logger.error(f"❌ Erreur consommation: {e}")
            self.close()
            raise
    
    def close(self):
        """Ferme la connexion à RabbitMQ"""
        try:
            if self.channel:
                self.channel.stop_consuming()
            if self.connection:
                self.connection.close()
            logger.info("✅ Connexion RabbitMQ fermée")
        except Exception as e:
            logger.error(f"❌ Erreur fermeture connexion: {e}")

def main():
    """Point d'entrée du consumer"""
    batch_size = int(os.getenv("BATCH_SIZE", "10"))
    
    logger.info("=" * 60)
    logger.info("🚀 Démarrage du RabbitMQ Consumer")
    logger.info("=" * 60)
    
    consumer = AlertConsumer(batch_size=batch_size)
    
    try:
        consumer.connect()
        consumer.start_consuming()
    except Exception as e:
        logger.error(f"❌ Erreur fatale: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
