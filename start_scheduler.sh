#!/bin/bash
# Script de démarrage du RabbitMQ Scheduler

echo "Demarrage du RabbitMQ Consumer Scheduler"
echo "========================================"

# Activer l'environnement virtuel s'il existe
if [ -d ".venv" ]; then
    source .venv/bin/activate
    echo "Environnement virtuel active"
fi

# Vérifier que apscheduler est installé
python -c "import apscheduler" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "Installation de apscheduler..."
    pip install apscheduler==3.10.4
fi

# Lancer le scheduler
echo "Lancement du scheduler..."
python rabbitmq_consumer_scheduler.py
