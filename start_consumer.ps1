# Script de démarrage du RabbitMQ Consumer pour Windows

Write-Host "🚀 Démarrage du RabbitMQ Consumer pour Alert Synchronization" -ForegroundColor Green
Write-Host "=============================================="

# Activer l'environnement virtuel s'il existe
if (Test-Path ".venv\Scripts\Activate.ps1") {
    & ".venv\Scripts\Activate.ps1"
    Write-Host "✅ Environnement virtuel activé" -ForegroundColor Green
}

# Vérifier que pika est installé
$pikaCheck = python -c "import pika" 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Pika n'est pas installé, installation en cours..." -ForegroundColor Red
    pip install pika==1.3.2
}

# Lancer le consumer
Write-Host "▶️ Lancement du consumer..." -ForegroundColor Cyan
python rabbitmq_consumer.py
