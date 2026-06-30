"""
RabbitMQ Consumer pour Cloud Run Jobs
Exécute une seule fois: récupère toutes les alertes et les traite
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
import codecs

# Force UTF-8 for Windows console
if sys.platform == 'win32':
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'replace')

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('rabbitmq_consumer_scheduler.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# Import du système RAG
from rag_system import get_rag_system

load_dotenv()


class AlertConsumerJob:
    """Consumer pour Cloud Run Jobs - exécute une seule fois"""

    def __init__(self):
        self.connection = None
        self.channel = None

        # Configuration RabbitMQ
        self.rabbitmq_host = os.getenv("RABBITMQ_HOST", "34.66.11.191")
        self.rabbitmq_port = int(os.getenv("RABBITMQ_PORT", "5672"))
        self.rabbitmq_user = os.getenv("RABBITMQ_USER", "rabbitmq")
        self.rabbitmq_password = os.getenv("RABBITMQ_PASSWORD", "rabbitmq")
        self.rabbitmq_queue = os.getenv("RABBITMQ_QUEUE", "alert_indexing_broker")

        logger.info("=" * 60)
        logger.info("[CLOUD RUN JOB] Configuration:")
        logger.info(f"   Host: {self.rabbitmq_host}:{self.rabbitmq_port}")
        logger.info(f"   Queue: {self.rabbitmq_queue}")
        logger.info("=" * 60)

    def connect(self):
        """Établit la connexion à RabbitMQ"""
        try:
            credentials = pika.PlainCredentials(self.rabbitmq_user, self.rabbitmq_password)
            connection_params = pika.ConnectionParameters(
                host=self.rabbitmq_host,
                port=self.rabbitmq_port,
                credentials=credentials,
                connection_attempts=5,
                retry_delay=2
            )

            self.connection = pika.BlockingConnection(connection_params)
            self.channel = self.connection.channel()
            self.channel.queue_declare(queue=self.rabbitmq_queue, durable=True)

            logger.info(f"[CONNECT] RabbitMQ connecté - {self.rabbitmq_host}:{self.rabbitmq_port}")

        except Exception as e:
            logger.error(f"[ERROR] Erreur de connexion à RabbitMQ: {e}")
            raise

    def consume_all_alerts(self) -> List[Dict[str, Any]]:
        """
        Récupère TOUTES les alertes actuellement en queue

        Returns:
            Liste de toutes les alertes trouvées
        """
        alerts = []

        try:
            method_frame, properties, body = None, None, None

            while True:
                try:
                    method_frame, properties, body = self.channel.basic_get(self.rabbitmq_queue)

                    if method_frame:
                        try:
                            alert_data = json.loads(body)
                            alerts.append(alert_data)
                            # Acknowledge immédiatement
                            self.channel.basic_ack(delivery_tag=method_frame.delivery_tag)
                        except json.JSONDecodeError as e:
                            logger.error(f"[ERROR] Erreur décodage JSON: {e}")
                            # Reject le message
                            self.channel.basic_nack(delivery_tag=method_frame.delivery_tag, requeue=False)
                    else:
                        # Queue vide
                        break

                except Exception as e:
                    logger.error(f"[ERROR] Erreur lors de la récupération: {e}")
                    break

            logger.info(f"[CONSUME] {len(alerts)} alerte(s) récupérée(s) de la queue")
            return alerts

        except Exception as e:
            logger.error(f"[ERROR] Erreur consommation alertes: {e}")
            return alerts

    async def process_alerts(self, alerts: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Traite et synchronise les alertes avec ChromaDB

        Args:
            alerts: Liste d'alertes à traiter

        Returns:
            Dictionnaire avec résultats du traitement
        """
        if not alerts:
            logger.info("[PROCESS] Aucune alerte à traiter")
            return {"batch_size": 0, "successful": [], "failed": []}

        logger.info(f"[PROCESS] Traitement de {len(alerts)} alerte(s)...")

        rag = get_rag_system()
        results = {
            "batch_size": len(alerts),
            "successful": [],
            "failed": [],
            "timing": {},
            "total_time": 0
        }

        batch_start_time = time.time()

        try:
            # Créer des tâches pour traiter toutes les alertes en parallèle
            tasks = []
            for alert_data in alerts:
                task = asyncio.create_task(
                    self._sync_alert(alert_data, rag)
                )
                tasks.append(task)

            # Attendre tous les résultats
            alert_results = await asyncio.gather(*tasks, return_exceptions=True)

            # Compiler les résultats
            for idx, result in enumerate(alert_results):
                alert_id = alerts[idx].get("alert_id", "unknown")

                if isinstance(result, Exception):
                    logger.error(f"[ERROR] Erreur alerte {alert_id}: {result}")
                    results["failed"].append({
                        "alert_id": alert_id,
                        "error": str(result)
                    })
                elif result.get("success"):
                    logger.info(f"[SUCCESS] Alerte {alert_id} synchronisée")
                    results["successful"].append({
                        "alert_id": alert_id,
                        "vlm_description": result.get("vlm_description")
                    })
                else:
                    logger.warning(f"[FAILED] Alerte {alert_id} - {result.get('error')}")
                    results["failed"].append({
                        "alert_id": alert_id,
                        "error": result.get("error", "Erreur inconnue")
                    })

            results["total_time"] = round(time.time() - batch_start_time, 2)

            logger.info(f"[SUMMARY] Succès: {len(results['successful'])}, Échecs: {len(results['failed'])}, Temps: {results['total_time']}s")

            return results

        except Exception as e:
            logger.error(f"[ERROR] Erreur traitement: {e}")
            results["error"] = str(e)
            results["total_time"] = round(time.time() - batch_start_time, 2)
            return results

    async def _sync_alert(self, alert_data: Dict[str, Any], rag) -> Dict[str, Any]:
        """Synchronise une alerte individuelle"""
        try:
            alert_id = alert_data.get("alert_id")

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

            # Créer le document
            document, vlm_description = rag._create_document_from_alert(
                alert,
                use_llm_description=alert_data.get("use_llm_description", False),
                use_vlm=alert_data.get("use_vlm", True)
            )

            if not document:
                return {
                    "success": False,
                    "error": f"Impossible de créer le document",
                    "alert_id": alert_id
                }

            # Supprimer les documents existants
            deleted_count = rag.delete_alert_by_id(alert_id)

            # Insérer dans ChromaDB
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
                "timing": {"total_seconds": round(elapsed_time, 2)}
            }

        except Exception as e:
            logger.error(f"[ERROR] Sync alerte {alert_data.get('alert_id')}: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "alert_id": alert_data.get("alert_id", "unknown")
            }

    def run(self):
        """Exécute le job une seule fois et se termine"""
        try:
            logger.info(f"[START] Démarrage du job Cloud Run ({datetime.now()})")

            # Se connecter
            self.connect()

            # Récupérer toutes les alertes
            alerts = self.consume_all_alerts()

            if alerts:
                # Traiter les alertes
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                results = loop.run_until_complete(self.process_alerts(alerts))
                loop.close()

                logger.info(f"[COMPLETE] Traitement terminé - {results['batch_size']} alerte(s)")
                logger.info(f"[COMPLETE] Succès: {len(results['successful'])}, Échecs: {len(results['failed'])}")
            else:
                logger.info("[COMPLETE] Aucune alerte en queue")

            # Fermer la connexion
            self.close()

            logger.info("[EXIT] Job terminé avec succès")

        except Exception as e:
            logger.error(f"[ERROR] Erreur fatale: {e}")
            self.close()
            sys.exit(1)

    def close(self):
        """Ferme la connexion à RabbitMQ"""
        try:
            if self.connection:
                self.connection.close()
            logger.info("[CLOSE] Connexion RabbitMQ fermée")
        except Exception as e:
            logger.error(f"[ERROR] Erreur fermeture: {e}")


def main():
    """Point d'entrée pour Cloud Run Jobs"""
    logger.info("=" * 60)
    logger.info("[MAIN] RabbitMQ Consumer pour Cloud Run Jobs")
    logger.info("=" * 60)

    consumer = AlertConsumerJob()
    consumer.run()


if __name__ == "__main__":
    main()
