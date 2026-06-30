"""
Script de test pour envoyer des alertes de test à RabbitMQ
"""

import pika
import json
import os
import uuid
from datetime import datetime
from dotenv import load_dotenv
import time

load_dotenv()

class AlertProducer:
    def __init__(self):
        self.rabbitmq_host = os.getenv("RABBITMQ_HOST", "34.66.11.191")
        self.rabbitmq_port = int(os.getenv("RABBITMQ_PORT", "5672"))
        self.rabbitmq_user = os.getenv("RABBITMQ_USER", "rabbitmq")
        self.rabbitmq_password = os.getenv("RABBITMQ_PASSWORD", "rabbitmq")
        self.rabbitmq_queue = os.getenv("RABBITMQ_QUEUE", "alert_indexing_broker")
        
        self.connection = None
        self.channel = None
    
    def connect(self):
        """Établit la connexion à RabbitMQ"""
        try:
            credentials = pika.PlainCredentials(self.rabbitmq_user, self.rabbitmq_password)
            connection_params = pika.ConnectionParameters(
                host=self.rabbitmq_host,
                port=self.rabbitmq_port,
                credentials=credentials,
                connection_attempts=3,
                retry_delay=2
            )
            
            self.connection = pika.BlockingConnection(connection_params)
            self.channel = self.connection.channel()
            self.channel.queue_declare(queue=self.rabbitmq_queue, durable=True)
            
            print(f"✅ Connecté à RabbitMQ - {self.rabbitmq_host}:{self.rabbitmq_port}")
            print(f"✅ Queue déclarée: {self.rabbitmq_queue}")
            
        except Exception as e:
            print(f"❌ Erreur de connexion à RabbitMQ: {e}")
            raise
    
    def send_alert(self, alert_data: dict) -> bool:
        """
        Envoie une alerte à la queue RabbitMQ
        
        Args:
            alert_data: Dictionnaire contenant les données de l'alerte
            
        Returns:
            True si succès, False sinon
        """
        try:
            message = json.dumps(alert_data, ensure_ascii=False)
            
            self.channel.basic_publish(
                exchange='',
                routing_key=self.rabbitmq_queue,
                body=message,
                properties=pika.BasicProperties(delivery_mode=2)  # Message persistant
            )
            
            print(f"📤 Alerte envoyée: {alert_data.get('alert_id')}")
            return True
            
        except Exception as e:
            print(f"❌ Erreur envoi alerte: {e}")
            return False
    
    def close(self):
        """Ferme la connexion"""
        if self.connection:
            self.connection.close()
            print("✅ Connexion fermée")

def generate_sample_alert(index: int = 1) -> dict:
    """Génère une alerte de test"""
    return {
        "alert_id": str(uuid.uuid4()),
        "title": f"Véhicule détecté #{index}",
        "application": "Surveillance Entrée",
        "date": datetime.now().isoformat() + "Z",
        "camera_id": f"cam_00{index % 3 + 1}",
        "tenancy_id": "tenant_001",
        "dynamic_data": {
            "vehicle_type": "car",
            "confidence": 0.95,
            "color": "black",
            "license_plate": f"ABC{1000 + index}"
        },
        # Image 1x1 PNG en base64 (image factice pour test)
        "image_base64": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        "use_llm_description": False,
        "use_vlm": True
    }

def main():
    import sys
    
    print("=" * 60)
    print("🚀 Envoi d'alertes de test vers RabbitMQ")
    print("=" * 60)
    
    # Déterminer le nombre d'alertes à envoyer
    num_alerts = 1
    if len(sys.argv) > 1:
        try:
            num_alerts = int(sys.argv[1])
        except ValueError:
            print(f"❌ Argument invalide: {sys.argv[1]}")
            print("Usage: python test_producer.py [nombre_d'alertes]")
            sys.exit(1)
    
    if num_alerts < 1 or num_alerts > 100:
        print("❌ Le nombre d'alertes doit être entre 1 et 100")
        sys.exit(1)
    
    producer = AlertProducer()
    
    try:
        producer.connect()
        
        print(f"\n📤 Envoi de {num_alerts} alerte(s)...\n")
        
        for i in range(num_alerts):
            alert = generate_sample_alert(i + 1)
            success = producer.send_alert(alert)
            
            if not success:
                print(f"⚠️ Échec envoi alerte {i + 1}")
            
            if i < num_alerts - 1:
                time.sleep(0.5)  # Délai entre les envois
        
        print(f"\n✅ {num_alerts} alerte(s) envoyée(s) avec succès!")
        
        if num_alerts <= 10:
            print("📊 Consumer traitera le batch immédiatement")
        elif num_alerts % 10 != 0:
            print(f"📊 {(num_alerts // 10)} batch(es) complet(s) + 1 batch incomplet")
        else:
            print(f"📊 {(num_alerts // 10)} batch(es) complet(s)")
        
    except Exception as e:
        print(f"❌ Erreur: {e}")
        sys.exit(1)
    finally:
        producer.close()

if __name__ == "__main__":
    main()
