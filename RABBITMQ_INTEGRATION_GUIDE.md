# Guide d'intégration RabbitMQ Consumer

Ce document explique comment intégrer le RabbitMQ Consumer avec votre application client.

## Architecture

```
┌─────────────────────┐
│   Application       │
│   Client/Frontend   │
└──────────┬──────────┘
           │
           │ POST /alerts
           ▼
┌─────────────────────┐
│   Backend/API       │
│   (api.py)          │
└──────────┬──────────┘
           │
           │ Envoie vers RabbitMQ
           ▼
┌─────────────────────────┐
│   RabbitMQ              │
│ (alert_indexing_broker) │
└──────────┬──────────────┘
           │
           │ Écoute et consume
           ▼
┌──────────────────────┐
│  Consumer            │
│ (rabbitmq_consumer)  │
└──────────┬───────────┘
           │
           │ Synchronise par batch de 10
           ▼
┌──────────────────────┐
│   ChromaDB           │
│   (Vector Store)     │
└──────────────────────┘
```

## Étape 1 : Configuration du côté serveur

### 1.1 Déployer le Consumer

#### Option A : Déploiement local

```bash
# Activer l'environnement virtuel
.venv\Scripts\Activate.ps1  # Windows

# Installer pika
pip install pika==1.3.2

# Lancer le consumer
python rabbitmq_consumer.py
```

#### Option B : Déploiement Docker

```bash
# Lancer avec docker-compose
docker-compose up -d consumer

# Ou construire et lancer manuellement
docker build -f Dockerfile.consumer -t alert-consumer .
docker run -d --name alert-consumer \
  --env-file .env \
  alert-consumer
```

#### Option C : Déploiement sur Cloud Run

```bash
# Lancer le script de déploiement
./deploy_consumer.sh us-east4 votre-project-id

# Ou déployer manuellement
gcloud run deploy alert-sync-consumer \
  --source . \
  --dockerfile Dockerfile.consumer \
  --region us-east4 \
  --memory 4Gi \
  --timeout 3600 \
  ...
```

### 1.2 Vérifier que le Consumer est actif

```bash
# Voir les logs du consumer
tail -f rabbitmq_consumer.log

# Ou avec Docker
docker logs -f alert-consumer

# Ou sur Cloud Run
gcloud run logs read alert-sync-consumer --region us-east4 --limit 50
```

Vous devriez voir :
```
✅ Connecté à RabbitMQ - 34.66.11.191:5672
✅ Queue déclarée: alert_indexing_broker
⏳ En attente de messages... (Ctrl+C pour arrêter)
```

## Étape 2 : Modifier votre backend pour envoyer les alertes

### 2.1 Ajouter un endpoint qui envoie les alertes à RabbitMQ

Si vous avez actuellement un endpoint `/alerts` qui crée les alertes, vous pouvez le modifier pour envoyer à RabbitMQ au lieu de traiter directement :

```python
# Dans api.py ou votre backend

import pika
import json

class AlertProducer:
    def __init__(self):
        credentials = pika.PlainCredentials(
            os.getenv("RABBITMQ_USER", "rabbitmq"),
            os.getenv("RABBITMQ_PASSWORD", "rabbitmq")
        )
        connection_params = pika.ConnectionParameters(
            host=os.getenv("RABBITMQ_HOST", "34.66.11.191"),
            port=int(os.getenv("RABBITMQ_PORT", "5672")),
            credentials=credentials
        )
        self.connection = pika.BlockingConnection(connection_params)
        self.channel = self.connection.channel()
        self.channel.queue_declare(
            queue=os.getenv("RABBITMQ_QUEUE", "alert_indexing_broker"),
            durable=True
        )
    
    def publish_alert(self, alert_data: dict) -> bool:
        """Envoie une alerte à RabbitMQ"""
        try:
            message = json.dumps(alert_data)
            self.channel.basic_publish(
                exchange='',
                routing_key=os.getenv("RABBITMQ_QUEUE", "alert_indexing_broker"),
                body=message,
                properties=pika.BasicProperties(delivery_mode=2)
            )
            return True
        except Exception as e:
            print(f"❌ Erreur envoi RabbitMQ: {e}")
            return False

# Utilisation dans votre endpoint
producer = AlertProducer()

@app.post("/alerts")
async def create_alert(alert_data: dict):
    """
    Reçoit une alerte et l'envoie à RabbitMQ pour traitement asynchrone
    """
    # Valider et formater les données
    alert_message = {
        "alert_id": alert_data.get("id"),
        "title": alert_data.get("title"),
        "application": alert_data.get("application"),
        "date": alert_data.get("date"),
        "camera_id": alert_data.get("camera_id"),
        "tenancy_id": alert_data.get("tenancy_id"),
        "dynamic_data": alert_data.get("dynamic_data", {}),
        "image_base64": alert_data.get("image_base64"),
        "use_vlm": True,
        "use_llm_description": False
    }
    
    # Envoyer à RabbitMQ
    if producer.publish_alert(alert_message):
        return {
            "status": "queued",
            "alert_id": alert_message["alert_id"],
            "message": "Alerte mise en queue pour synchronisation"
        }
    else:
        return {
            "status": "error",
            "message": "Erreur envoi RabbitMQ"
        }
```

### 2.2 Format des données attendues

Votre endpoint doit envoyer les alertes au consumer avec ce format :

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "title": "Véhicule détecté",
  "application": "Surveillance Entrée",
  "date": "2025-05-09T12:34:56Z",
  "camera_id": "cam_001",
  "tenancy_id": "tenant_123",
  "dynamic_data": {
    "vehicle_type": "car",
    "confidence": 0.95,
    "color": "black",
    "license_plate": "ABC1234"
  },
  "image_base64": "iVBORw0KGgoAAAANSUhEUg..."
}
```

## Étape 3 : Tester l'intégration

### 3.1 Utiliser le script de test

```bash
# Envoyer 1 alerte
python test_producer.py

# Envoyer 5 alertes
python test_producer.py 5

# Envoyer 10 alertes (batch complet)
python test_producer.py 10

# Envoyer 25 alertes (2 batches + 1 incomplet)
python test_producer.py 25
```

### 3.2 Vérifier les logs du consumer

Ouvrez une autre terminale et regardez les logs en direct :

```bash
# Windows
Get-Content -Path rabbitmq_consumer.log -Tail 20 -Wait

# Linux/Mac
tail -f rabbitmq_consumer.log
```

Vous devriez voir quelque chose comme :

```
2025-05-09 14:30:45 - __main__ - INFO - 📨 Message reçu: 550e8400-e29b-41d4-a716-446655440000
2025-05-09 14:30:45 - __main__ - INFO - 📦 Batch: 1/10 alertes
2025-05-09 14:30:50 - __main__ - INFO - 📦 Batch: 10/10 alertes
2025-05-09 14:30:50 - __main__ - INFO - 🔄 Batch plein (10 alertes), lancement du traitement...
2025-05-09 14:30:55 - __main__ - INFO - ✅ Alerte synchronisée: 550e8400-e29b-41d4-a716-446655440000
...
2025-05-09 14:31:00 - __main__ - INFO - 📊 Résultats batch:
2025-05-09 14:31:00 - __main__ - INFO -    ✅ Succès: 10
2025-05-09 14:31:00 - __main__ - INFO -    ❌ Échecs: 0
2025-05-09 14:31:00 - __main__ - INFO -    ⏱️ Temps total: 5.67s
```

## Étape 4 : Vérifier les alertes dans ChromaDB

### 4.1 Via la UI RabbitMQ

Accédez à http://localhost:15672 (sur dev) ou à votre URL RabbitMQ :
- Username: `rabbitmq`
- Password: `rabbitmq`

Allez dans l'onglet **Queues** pour voir la queue `alert_indexing_broker` et vérifier que les messages sont traités.

### 4.2 Via ChromaDB

Véifiez que les documents sont dans ChromaDB :

```python
import chromadb

client = chromadb.HttpClient(
    host="8.228.81.168",
    port=8000,
    headers={"Authorization": "Bearer ton_token_secret"}
)
collection = client.get_collection("multimodal_alerts")
print(f"📊 Nombre de documents: {collection.count()}")

# Voir les derniers documents
results = collection.get(limit=5)
for doc in results['documents']:
    print(f"  - {doc[:100]}...")
```

## Étape 5 : Requêtes depuis le client

Une fois les alertes synchronisées dans ChromaDB, vous pouvez les requêter via l'API :

```bash
# Query via API
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Véhicule détecté",
    "tenancy": ["tenant_123"],
    "module": "Surveillance Entrée"
  }'
```

## Architecture complète avec intégration

```
┌────────────────────────────────────────────────────────────────┐
│                        Frontend/Client                         │
└────────┬─────────────────────────────────────────────────┬─────┘
         │                                                 │
    Détecte une alerte                            Recherche une alerte
         │                                                 │
         ▼                                                 ▼
┌───────────────────────────────┐                ┌─────────────────┐
│  Backend API                  │                │  API /query     │
│  POST /alerts                 │                │  (streaming)    │
│  - Valider l'alerte          │                └────────┬────────┘
│  - Formater en JSON          │                         │
│  - Envoyer à RabbitMQ        │                         │
└───────────────┬───────────────┘                         │
                │                                         │
                │ AMQP                                    │
                ▼                                         │
    ┌──────────────────────────┐                        │
    │  RabbitMQ                │                        │
    │  Queue:                  │                        │
    │  alert_indexing_broker   │                        │
    └────────┬─────────────────┘                        │
             │                                          │
             │ Consume (10 max)                        │
             ▼                                         │
    ┌──────────────────────────┐                      │
    │  Consumer                │                      │
    │  - Batch processing      │                      │
    │  - VLM analysis          │                      │
    │  - ChromaDB sync         │                      │
    └────────┬─────────────────┘                      │
             │                                        │
             ▼                                        │
    ┌──────────────────────────┐                     │
    │  ChromaDB                │◄────────────────────┘
    │  (multimodal_alerts)     │
    │  - Embeddings            │ <- Vector search
    │  - Metadata              │
    └──────────────────────────┘
```

## Optimisations recommandées

### 1. Batch Size

Ajuster `BATCH_SIZE` dans `.env` selon vos besoins :
- **5-10** : Latence plus basse, mais plus de overhead
- **20-50** : Balance entre latence et throughput
- **100+** : Throughput maximal, latence plus haute

```env
BATCH_SIZE=20
```

### 2. VLM optionnel

Si vous n'avez pas besoin de l'analyse VLM pour certaines alertes :

```json
{
  "alert_id": "...",
  "use_vlm": false,  // Désactiver VLM
  "use_llm_description": false,
  ...
}
```

### 3. Parallélisation

Le consumer utilise déjà `asyncio` pour traiter les alertes en parallèle. Vous pouvez ajuster le nombre de worker du consumer sur Cloud Run :

```bash
gcloud run deploy alert-sync-consumer \
  --max-instances 5 \
  ...
```

## Dépannage

### Les alertes ne sont pas traitées

**Vérifier** :
1. Consumer est-il en cours d'exécution ?
   ```bash
   ps aux | grep rabbitmq_consumer.py
   ```

2. RabbitMQ est-il accessible ?
   ```bash
   telnet 34.66.11.191 5672
   ```

3. Les alertes sont-elles dans la queue ?
   - Accédez à http://34.66.11.191:15672
   - Allez dans **Queues**
   - Vérifiez `alert_indexing_broker`

### Erreur: Connection refused

```bash
# Vérifier que RabbitMQ est accessible
ping 34.66.11.191
telnet 34.66.11.191 5672

# Ou sur local avec docker-compose
docker-compose up -d rabbitmq
```

### Consumer s'arrête

**Vérifier les logs** :
```bash
tail -f rabbitmq_consumer.log
```

Redémarrer :
```bash
# Local
python rabbitmq_consumer.py

# Docker
docker restart alert-consumer

# Cloud Run
gcloud run services update alert-sync-consumer --region us-east4 --no-traffic-split
```

## Support

Pour plus d'aide, consultez :
- [README_RABBITMQ_CONSUMER.md](README_RABBITMQ_CONSUMER.md) - Documentation complète du consumer
- [Pika Documentation](https://pika.readthedocs.io/)
- [RabbitMQ Concepts](https://www.rabbitmq.com/concepts.html)
