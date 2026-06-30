#!/bin/bash
# Script de démarrage du RabbitMQ Consumer

echo "🚀 Démarrage du RabbitMQ Consumer pour Alert Synchronization"
echo "=============================================="

# Activer l'environnement virtuel s'il existe
if [ -d ".venv" ]; then
    source .venv/bin/activate
    echo "✅ Environnement virtuel activé"
fi

# Vérifier que pika est installé
python -c "import pika" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "❌ Pika n'est pas installé, installation en cours..."
    pip install pika==1.3.2
fi

# Lancer le consumer
echo "▶️ Lancement du consumer..."
python rabbitmq_consumer.py
