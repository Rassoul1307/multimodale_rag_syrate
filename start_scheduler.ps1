# Script de démarrage du RabbitMQ Scheduler pour Windows

Write-Host "Demarrage du RabbitMQ Consumer Scheduler" -ForegroundColor Green
Write-Host "========================================"

# Activer l'environnement virtuel
if (Test-Path ".venv\Scripts\Activate.ps1") {
    & ".venv\Scripts\Activate.ps1"
    Write-Host "Environnement virtuel active" -ForegroundColor Green
}

# Vérifier apscheduler
$apCheck = python -c "import apscheduler" 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installation de apscheduler..." -ForegroundColor Yellow
    pip install apscheduler==3.10.4
}

# Lancer le scheduler
Write-Host "Lancement du scheduler..." -ForegroundColor Cyan
python rabbitmq_consumer_scheduler.py
