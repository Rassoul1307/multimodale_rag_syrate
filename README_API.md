# Documentation de l'API RAG Multimodal (FastAPI)

Cette API permet d'interroger en langage naturel une base de données d'alertes de vidéoprotection (détections, lecture de plaques, reconnaissance faciale, etc.), enrichie par des descriptions visuelles générées par IA (VLM).

##  Prérequis

Avant de lancer l'API, assurez-vous que :
1.  **Python 3.10+** est installé.
2.  Les dépendances sont installées : `pip install -r requirements.txt`.
3.  Le fichier **`.env`** est correctement configuré avec les accès à la base de données PostgreSQL, l'URL du VLM et la clé OpenAI.

---

##  Lancement de l'API

L'API est construite avec **FastAPI**. Pour lancer le serveur de développement :

```bash
uvicorn api:app --reload
```

Le serveur sera accessible à l'adresse : `http://localhost:8000`.
La documentation interactive (Swagger UI) est disponible sur : `http://localhost:8000/docs`.

---

## 🔌 Endpoints de l'API

### 1. Interroger le système (`POST /query`)

C'est le point d'entrée principal pour effectuer une recherche.

**URL :** `/query`
**Méthode :** `POST`

**Corps de la requête (JSON) :**

| Champ | Type | Obligatoire | Description |
| :--- | :--- | :--- | :--- |
| `query` | `str` | Oui | La question en langage naturel (ex: "Montre-moi les voitures rouges"). |
| `tenancy` | `str` | Non | Identifiant du tenant (client) pour filtrer strictement les données. |
| `module` | `str` | Non | Code de l'application/module (ex: `VEHICLE`, `FACE`) pour filtrer les résultats. |

**Exemple de requête :**
```json
{
  "query": "toutes les voitures jaunes",
  "tenancy": "tenant_123",
  "module": "VEHICLE"
}
```

**Réponse (JSON) :**

```json
{
  "response": {
    "response": "2 véhicules jaunes détectés correspondant à la requête",
    "response_count": 2,
    "justification": "Les véhicules trouvés possèdent dans les métadonnées l'attribut \"couleur\":\"jaune\"..."
  },
  "results": [
    {
      "alert_id": "uuid-...",
      "alert": {
        "id": "uuid-...",
        "title": "VEHICLE",
        "application": "lpr_module",
        "camera_id": "cam-entrance-01",
        "date": "2026-02-15T14:32:18.123000",
        "track_id": "track_12345",
        "track_id_times": "14:32:15-14:32:25",
        "image_uri": "https://...",
        "tenancy_id": "tenant_123",
        "reporting_user_id": null,
        "origin": "AUTO_GENERATED",
        "dynamic_data": [],
        "full_image_uri": "https://..."
      },
      "score": 0.89,
      "text": "Event: VEHICLE\nEvent Description: Détection de véhicule\n...",
      "metadata": {
        "alert_id": "uuid-...",
        "Event": "VEHICLE",
        "Event description": "Détection de véhicule",
        "application": "lpr_module",
        "tenancy_id": "tenant_123",
        "date": "2026-02-15 14:32:18.123000",
        "camera_id": "cam-entrance-01",
        "detection_type": "vehicle",
        "image_base64": "alert_...",
        "couleur": "jaune",
        "marque": "Renault",
        "type_vehicule": "berline",
        "plaque": "AB-123-CD",
        "pays_plaque": "FR"
      }
    }
  ]
}
```



**Note :** Les métadonnées varient selon le type de détection :
- **VEHICLE** : couleur, marque, type_vehicule, plaque, pays_plaque
- **BODY/RUN** : couleur_vêtement_du_haut, type_vêtement_du_haut, couleur_vêtement_du_bas, type_vêtement_du_bas, porte_sac, porte_parapluie
- **FACE** : nom, prénom, âge, sexe, etc.


**Note de Sécurité :**
L'API applique un **filtrage strict** sur le `tenancy` et le `module`.
1. Une **vérification** est effectuée avant de renvoyer la réponse pour garantir qu'aucune donnée d'un autre tenant ou module ne fuite, même en cas d'erreur de l'index.

---

### 2. Synchroniser les nouvelles alertes (`POST /sync_new_alerts`)

Déclenche la récupération des nouvelles alertes depuis la base PostgreSQL et leur indexation dans ChromaDB. Cette opération s'effectue en **arrière-plan** (asynchrone).

**URL :** `/sync_new_alerts`
**Méthode :** `POST`

**Corps de la requête (JSON) :**

| Champ | Type | Obligatoire | Description |
| :--- | :--- | :--- | :--- |
| `modules` | `List[str]` | Non | Liste des modules spécifiques à synchroniser. Si vide, synchronise tous les modules. |
| `limit` | `int` | Non | Nombre maximum d'alertes à récupérer par module (Défaut : 5). |

**Fonctionnement :**
1.  **Récupération :** Le système interroge PostgreSQL pour trouver les alertes créées après la dernière synchronisation enregistrée (pour chaque module).
2.  **Analyse VLM :** Pour chaque nouvelle alerte, l'image est envoyée au modèle visuel (VLM) pour extraire des attributs sémantiques (couleurs, type de vêtement, marque de véhicule, etc.).
3.  **Indexation :** Les descriptions générées et les métadonnées sont converties en vecteurs et stockées dans **ChromaDB**.
4.  **Suivi :** La date de la dernière alerte traitée est sauvegardée localement pour éviter les doublons lors du prochain appel.

**Exemple de requête :**
```json
{
  "modules": ["VEHICLE", "FACE"],
  "limit": 10
}
```

**Réponse :**
```json
{
  "message": "✅ Synchronisation lancée en arrière-plan"
}
```

---

### 3. Suivre le statut de synchronisation

Comme la synchronisation peut être longue (analyse d'images par IA), ces endpoints permettent de suivre l'avancement.

#### A. Statut ponctuel (`GET /sync_status`)
Retourne l'état actuel de la tâche.

**URL :** `/sync_status`
**Méthode :** `GET`

**Réponse (Exemple à la fin) :**
```json
{
  "running": false,
  "message": "✅ 15 nouvelles alertes synchronisées sur 2 modules."
}
```

#### B. Statut en temps réel (`GET /sync_status_stream`)
Permet de recevoir des mises à jour en temps réel via le protocole **SSE (Server-Sent Events)**.

**URL :** `/sync_status_stream`
**Méthode :** `GET`
**Format :** `text/event-stream`

---

### 4. Réinitialiser la base de données (`DELETE /reset_database`)

 **ATTENTION :** Cette commande supprime **toutes** les données de l'index vectoriel (ChromaDB) et réinitialise les marqueurs de synchronisation. À utiliser uniquement pour repartir de zéro.

**URL :** `/reset_database`
**Méthode :** `DELETE`

**Réponse :**
```json
{
  "message": " Database reset successfully. Collection cleared and sync metadata removed."
}
```

