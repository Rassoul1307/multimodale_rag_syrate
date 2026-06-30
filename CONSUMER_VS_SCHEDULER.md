# Comparaison : Consumer vs Scheduler

## Deux approches différentes

### 1️⃣ **Consumer Temps Réel** (`rabbitmq_consumer.py`)
Écoute **continuellement** la queue et traite les alertes par **batch de 10**.

```
Alerte 1 → 
Alerte 2 → 
Alerte 3 → ACCUMULE (jusqu'à 10)
...
Alerte 10 → TRAITE LE BATCH
Alerte 11 → ACCUMULE...
```

**Avantages** :
- ✅ Latence faible (immédiat)
- ✅ Efficace pour charge élevée
- ✅ Scalable automatiquement
- ✅ Parfait pour temps réel

**Inconvénients** :
- ❌ Processus toujours actif
- ❌ Consomme ressources constamment
- ❌ Plus complexe à monitorer

---

### 2️⃣ **Scheduler Périodique** (`rabbitmq_consumer_scheduler.py`)
Exécute un **job toutes les 5 minutes** qui récupère et traite **TOUTES les alertes**.

```
15:00 → Récupère 15 alertes → Traite les 15
15:05 → Récupère 0 alertes → Idle
15:10 → Récupère 30 alertes → Traite les 30
15:15 → Récupère 0 alertes → Idle
```

**Avantages** :
- ✅ Ressources minimes
- ✅ Moins cher sur Cloud Run
- ✅ Simple à monitorer
- ✅ Parfait pour charge basse/moyenne

**Inconvénients** :
- ❌ Latence 0-5 minutes
- ❌ Non scalable pour grande charge
- ❌ Pauses entre jobs

---

## Quand utiliser quoi ?

### Utiliser le **Consumer Temps Réel** si :
```
- Alertes critiques temps réel
- > 100 alertes/jour
- Charge imprévisible
- SLA < 1 minute
- Budget Cloud Run illimité
```

### Utiliser le **Scheduler** si :
```
- Latence acceptable 0-5 min
- < 100 alertes/jour
- Charge prévisible
- Budget limité
- Infrastructure simple
```

---

## Déploiement

### Option 1: Consumer + API

```powershell
# Déployer l'API
gcloud run deploy api-multimodal-rag ...

# Déployer le Consumer (OBLIGATOIRE)
gcloud run deploy alert-sync-consumer `
  --dockerfile Dockerfile.consumer ...
```

Services : **2** (API + Consumer)

### Option 2: Scheduler + API

```powershell
# Déployer l'API
gcloud run deploy api-multimodal-rag ...

# Déployer le Scheduler (OPTIONNEL)
gcloud run deploy alert-sync-scheduler `
  --dockerfile Dockerfile.scheduler ...
```

Services : **2** (API + Scheduler)

### Option 3: API seule (Sans aucun consumer)

```powershell
# Déployer l'API
gcloud run deploy api-multimodal-rag ...

# Utiliser `/sync_new_alerts` endpoint directement
```

Services : **1** (API)  
Latence : **Synchrone**  
Performance : **Limitée**

---

## Coût Cloud Run

### Estimation mensuelle (1M alertes/mois)

**Consumer Temps Réel** :
- Toujours actif
- ~730h/mois
- Coût : ~$500-600/mois

**Scheduler** (job toutes les 5 min) :
- 12 jobs/heure × 24h × 30j = 8640 jobs/mois
- ~4320 min/mois (72 heures)
- Coût : ~$60-80/mois

**API seule** :
- Exécution à la demande
- Coût : Selon utilisation

---

## Hybrid: Les deux en parallèle

Vous pouvez déployer **les deux** pour une redondance :

```powershell
# Consumer pour temps réel
gcloud run deploy alert-sync-consumer `
  --dockerfile Dockerfile.consumer ...

# Scheduler comme fallback
gcloud run deploy alert-sync-scheduler `
  --dockerfile Dockerfile.scheduler ...

# Ou vous pouvez tout faire via l'API
gcloud run deploy api-multimodal-rag ...
```

**Avantages** :
✅ Redondance complète  
✅ Consumer traite immédiat  
✅ Scheduler nettoie les retards  
✅ Plus de coûts mais plus fiable  

---

## Architecture recommandée

### Pour Production

```
┌─────────────┐
│  Frontend   │
└──────┬──────┘
       │
       ▼
┌──────────────────┐
│  API             │──────┐
│ /sync_new_alerts │      │
└──────────────────┘      │
                          │
                ┌─────────▼─────────┐
                │  RabbitMQ Queue   │
                └─────────┬─────────┘
                          │
          ┌───────────────┼───────────────┐
          │               │               │
          ▼               ▼               ▼
    ┌─────────┐    ┌─────────┐    ┌──────────┐
    │Consumer │    │Consumer │    │Scheduler │
    │Instance1│    │Instance2│    │Fallback  │
    └────┬────┘    └────┬────┘    └────┬─────┘
         │              │              │
         └──────────────┼──────────────┘
                        │
                        ▼
                  ┌──────────┐
                  │ChromaDB  │
                  └──────────┘
```

---

## Décision finale

| Critère | Consumer | Scheduler |
|---------|----------|-----------|
| **Latence** | Immédiat | 0-5 min |
| **Coût** | Élevé | Bas |
| **Complexité** | Moyenne | Basse |
| **Scalabilité** | Excellente | Limitée |
| **Monitoring** | Plus complexe | Simple |
| **Idéal pour** | High-volume RT | Low-medium batch |

**Recommandation** : **Commencez avec le Scheduler**, migrez vers Consumer si la latence devient un problème.
