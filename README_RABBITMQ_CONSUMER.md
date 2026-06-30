# RabbitMQ Consumer - Alert Synchronization

## Vue d'ensemble

Le `rabbitmq_consumer.py` est un service qui écoute les alertes sur une queue RabbitMQ et les synchronise avec ChromaDB par **batch de 10**.

### Fonctionnalités

✅ **Traitement par batch** : Collecte jusqu'à 10 alertes avant de les traiter  
✅ **Traitement parallèle** : Synchronise les alertes du batch en parallèle  
✅ **Gestion d'erreurs** : Retry automatique en cas d'erreur  
✅ **Logs détaillés** : Enregistre tous les événements dans `rabbitmq_consumer.log`  
✅ **Connexion persistante** : Reste connecté et écoute continuellement  

## Configuration

Les variables d'environnement se trouvent dans le fichier `.env` :

```env
# RabbitMQ Configuration
RABBITMQ_HOST=34.66.11.191        # IP du serveur RabbitMQ
RABBITMQ_PORT=5672                # Port RabbitMQ (5672 par défaut)
RABBITMQ_USER=rabbitmq             # Utilisateur RabbitMQ
RABBITMQ_PASSWORD=rabbitmq         # Mot de passe RabbitMQ
RABBITMQ_QUEUE=alert_indexing_broker  # Nom de la queue
BATCH_SIZE=10                      # Nombre d'alertes par batch
```

## Installation

1. **Installer les dépendances** :
   ```bash
   pip install pika==1.3.2
   ```
   
   Ou utiliser le requirements.txt :
   ```bash
   pip install -r requirements.txt
   ```

2. **Vérifier la configuration** :
   ```bash
   # Vérifier l'accessibilité de RabbitMQ
   # IP: 34.66.11.191, Port: 5672
   ```

## Utilisation

### Démarrage sur Windows

```powershell
# Exécuter le script PowerShell
.\start_consumer.ps1
```

### Démarrage sur Linux/Mac

```bash
# Rendre le script exécutable
chmod +x start_consumer.sh

# Lancer le consumer
./start_consumer.sh
```

### Lancement direct

```bash
# Activer l'environnement virtuel (si applicable)
source .venv/bin/activate  # Linux/Mac
.venv\Scripts\Activate.ps1 # Windows

# Lancer le consumer
python rabbitmq_consumer.py
```

## Format des messages RabbitMQ

Les messages dans la queue `alert_indexing_broker` doivent être en **JSON** avec la structure suivante :

```json
{
  "alert_id": "550e8400-e29b-41d4-a716-446655440000",
  "title": "Véhicule détecté",
  "application": "Surveillance Entrée",
  "date": "2025-05-09T12:34:56Z",
  "camera_id": "cam_001",
  "tenancy_id": "tenant_123",
  "dynamic_data": {
    "vehicle_type": "car",
    "confidence": 0.95
  },
  "image_base64": "iVBORw0KGgoAAAANSUhEUgAAAAUA...",
  "use_llm_description": false,
  "use_vlm": true
}
```

### Champs obligatoires

| Champ | Type | Description |
|-------|------|-------------|
| `alert_id` | string | ID unique de l'alerte (UUID) |
| `title` | string | Titre/description de l'alerte |
| `application` | string | Nom de l'application/module |
| `date` | string | Date et heure ISO 8601 |
| `camera_id` | string | ID de la caméra source |
| `tenancy_id` | string | ID du tenant (client) |
| `image_base64` | string | Image en base64 |

### Champs optionnels

| Champ | Type | Défaut | Description |
|-------|------|--------|-------------|
| `dynamic_data` | object | `{}` | Données dynamiques additionnelles |
| `use_llm_description` | boolean | `false` | Utiliser LLM pour la description |
| `use_vlm` | boolean | `true` | Utiliser VLM pour l'analyse d'image |

## Comportement du traitement

### Cycle de traitement

1. **Réception** : Les messages arrivent un par un
2. **Accumulation** : Les alertes sont accumulées jusqu'à 10 (ou moins si la queue se vide)
3. **Traitement en parallèle** : Les alertes du batch sont traitées simultanément
4. **Synchronisation** : Chaque alerte est :
   - Transformée en document (avec ou sans VLM)
   - Supprimée si elle existe déjà dans ChromaDB
   - Insérée dans l'index ChromaDB
5. **ACK** : Les messages sont confirmés après traitement

### Timeout et Retry

- **Timeout de connexion** : 5 tentatives avec délai de 2s
- **Timeout de message** : Aucun (écoute persistante)
- **Retry automatique** : En cas d'erreur, le message est remis en queue

## Logs

Les logs sont enregistrés dans `rabbitmq_consumer.log` et affichés dans la console :

```
2025-05-09 14:30:45,123 - __main__ - INFO - 🚀 Démarrage du RabbitMQ Consumer
2025-05-09 14:30:45,234 - __main__ - INFO - ✅ Connecté à RabbitMQ - 34.66.11.191:5672
2025-05-09 14:30:45,345 - __main__ - INFO - 📨 Message reçu: alert-001
2025-05-09 14:30:45,456 - __main__ - INFO - 📦 Batch: 1/10 alertes
...
2025-05-09 14:31:00,789 - __main__ - INFO - 📊 Résultats batch:
2025-05-09 14:31:00,789 - __main__ - INFO -    ✅ Succès: 10
2025-05-09 14:31:00,789 - __main__ - INFO -    ❌ Échecs: 0
2025-05-09 14:31:00,789 - __main__ - INFO -    ⏱️ Temps total: 5.67s
```

## Déploiement

### Docker

Vous pouvez exécuter le consumer dans un conteneur Docker :

```dockerfile
# Dans votre Dockerfile existant
RUN pip install pika==1.3.2

# Ajouter une commande de démarrage du consumer
CMD ["python", "rabbitmq_consumer.py"]
```

### Cloud Run (Google Cloud)

```bash
# Déployer le consumer sur Cloud Run
gcloud run deploy alert-sync-consumer \
  --source . \
  --region us-east4 \
  --execution-environment gen2 \
  --memory 4Gi \
  --cpu 2 \
  --timeout 1800 \
  --set-env-vars "RABBITMQ_HOST=34.66.11.191,RABBITMQ_PORT=5672,RABBITMQ_USER=rabbitmq,RABBITMQ_PASSWORD=rabbitmq,RABBITMQ_QUEUE=alert_indexing_broker,BATCH_SIZE=10,DB_HOST=34.66.11.191,DB_PORT=5432,DB_USER=surveye,DB_PASSWORD=surveye@ecure6,DB_NAME=surveye,CHROMADB_HOST=8.228.81.168,CHROMADB_PORT=8000,CHROMADB_TOKEN=ton_token_secret,VLM_URL=https://qwen3-vl-service-bqvwxg2cvq-uk.a.run.app/v1/chat/completions,OPENAI_API_KEY=sk-proj-..." \
  --no-gen2-upgrade-on-deploy \
  --entry-point "python rabbitmq_consumer.py"
```

## Dépannage

### Connexion refusée à RabbitMQ

**Symptôme** :
```
❌ Erreur de connexion à RabbitMQ: [Errno 111] Connection refused
```

**Solutions** :
1. Vérifier que RabbitMQ est accessible : `ping 34.66.11.191`
2. Vérifier le port : `telnet 34.66.11.191 5672`
3. Vérifier les identifiants RabbitMQ
4. Vérifier les règles de firewall

### Erreur JSON

**Symptôme** :
```
❌ Erreur décodage JSON: Expecting value: line 1 column 1 (char 0)
```

**Solution** :
- Vérifier que le message RabbitMQ est un JSON valide
- Utiliser un validateur JSON : `https://jsonlint.com`

### ChromaDB inaccessible

**Symptôme** :
```
❌ Erreur lors du traitement du batch: Could not connect to ChromaDB
```

**Solutions** :
1. Vérifier que ChromaDB est accessible : `ping 8.228.81.168`
2. Vérifier les credentials ChromaDB dans `.env`
3. Vérifier que la collection `multimodal_alerts` existe

## Performance

### Benchmarks

Exemple de performance avec batch de 10 :

```
📊 Résultats batch:
   ✅ Succès: 10
   ❌ Échecs: 0
   ⏱️ Temps total: 5.67s
   
⏱️ Temps par alerte: 0.567s
```

### Optimisations

Pour améliorer les performances :

1. **Augmenter le batch size** : Modifier `BATCH_SIZE=20` ou plus
2. **Parallélisation** : Le consumer utilise déjà `asyncio` pour le traitement parallèle
3. **VLM optionnel** : Désactiver VLM avec `"use_vlm": false` si possible
4. **Allocation CPU** : Augmenter les ressources allouées au consumer

## Intégration avec l'API

Le consumer utilise les mêmes fonctions que l'endpoint `/sync_new_alerts` de l'API :

```python
# Dans l'API (api.py)
@app.post("/sync_new_alerts")
async def sync_new_alerts(request: SyncSingleAlertRequest):
    # ...sync une alerte...

# Dans le consumer (rabbitmq_consumer.py)
# Utilise la même logique via rag._create_document_from_alert()
```

Cela garantit la cohérence entre le traitement en temps réel via l'API et le traitement par batch via RabbitMQ.

## Support et Debugging

Pour plus de détails, consultez :
- `rabbitmq_consumer.log` - Logs complets du consumer
- `api.py` - Logique de synchronisation
- `multimodal_rag.py` - Système RAG
