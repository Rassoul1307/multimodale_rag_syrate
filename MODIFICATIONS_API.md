# Documentation des Modifications pour l'API FastAPI

Ce document explique en détail les modifications apportées au projet pour répondre à la demande : créer une API prenant en paramètres la requête utilisateur, le tenancy et le module, et retournant un JSON.

## 1. Modifications du fichier `multimodal_rag.py`

Ce fichier est le cœur du système RAG. Il a dû être adapté pour supporter le filtrage contextuel.

### A. Ajout des Imports de Filtrage
*   **Quoi :** Import des classes `MetadataFilters`, `MetadataFilter`, `FilterCondition` depuis `llama_index.core.vector_stores.types`.
*   **Pourquoi :** LlamaIndex utilise ces classes pour construire des requêtes filtrées indépendantes du backend vectoriel (ChromaDB dans notre cas). Cela permet d'appliquer des filtres "WHERE" sur les métadonnées.

### B. Indexation du `tenancy_id`
*   **Quoi :** Dans la méthode `_create_document_from_alert`, nous avons ajouté l'extraction du `tenancy_id` depuis l'alerte pour l'insérer dans les métadonnées (`metadata`) du document vectoriel.
    ```python
    "tenancy_id": str(alert.get("tenancy_id", "")),
    ```
*   **Pourquoi :** Pour pouvoir filtrer par tenancy (isolation des données par client/entité), cette information doit être stockée avec chaque vecteur. 
    *   *Note importante :* Les documents déjà indexés avant cette modification ne possèdent pas ce champ. Il faudra reconstruire l'index (`build_index`) pour que le filtrage fonctionne sur l'historique complet.

### C. Mise à jour des signatures de méthodes (`query` et `query_with_llm`)
*   **Quoi :** Ajout des arguments optionnels `tenancy` et `module` (tous deux de type `Optional[str]`) aux définitions des fonctions.
*   **Pourquoi :** Ces paramètres doivent transiter depuis l'appel API jusqu'au cœur de la logique de recherche.

### D. Implémentation de la logique de filtrage
*   **Quoi :** Dans les méthodes de recherche, nous construisons dynamiquement un objet `MetadataFilters` :
    ```python
    filters_list = []
    if tenancy:
        filters_list.append(MetadataFilter(key="tenancy_id", value=tenancy))
    if module:
        filters_list.append(MetadataFilter(key="application", value=module))
    filters = MetadataFilters(filters=filters_list) if filters_list else None
    ```
    Cet objet est ensuite passé au `VectorIndexRetriever`.
*   **Pourquoi :** C'est cette étape qui instruit le moteur vectoriel de ne considérer **que** les documents qui correspondent aux critères fournis. Cela améliore la pertinence (en filtrant par module) et la sécurité (en filtrant par tenancy).

### E. Nettoyage et Corrections
*   **Quoi :** Correction de doublons dans les docstrings et remplacement des "smart quotes" (guillemets courbes) par des guillemets standard dans les prompts.
*   **Pourquoi :** Les caractères spéciaux invalides provoquaient des `SyntaxError` qui empêchaient l'exécution du script.

---

## 2. Création du fichier `api.py`

C'est un nouveau fichier créé pour exposer la logique RAG via HTTP.

### A. Framework FastAPI
*   **Quoi :** Utilisation de FastAPI pour créer le serveur web.
*   **Pourquoi :** FastAPI est performant, gère nativement l'asychronisme (utile pour les appels LLM/DB) et génère automatiquement la documentation (Swagger).

### B. Modèles Pydantic (`QueryRequest`, `QueryResponse`)
*   **Quoi :** Définition de la structure des données attendues et retournées.
    ```python
    class QueryRequest(BaseModel):
        query: str
        tenancy: Optional[str] = None
        module: Optional[str] = None
    ```
*   **Pourquoi :** Cela valide automatiquement les données entrantes. Si un utilisateur oublie le champ `query`, l'API renverra une erreur 422 claire.

### C. Initialisation Unique (Singleton Pattern)
*   **Quoi :** La fonction `get_rag_system()` initialise le chargeur de base de données, le client VLM et l'index vectoriel une seule fois au démarrage (ou au premier appel), et le réutilise ensuite.
*   **Pourquoi :** L'initialisation prend du temps (connexion DB, chargement index ChromaDB). La refaire à chaque requête rendrait l'API extrêmement lente.

### D. Endpoint `/query`
*   **Quoi :** La route qui orchestre le tout :
    1.  Reçoit la demande JSON.
    2.  Appelle `rag.query_with_llm` en passant les filtres `tenancy` et `module`.
    3.  Tente de parser la réponse du LLM (qui est une chaîne de caractères) en objet JSON propre.
    4.  Nettoie les artefacts Markdown éventuels (ex: ` ```json ... ``` `).
*   **Pourquoi :** Le LLM retourne souvent du texte formaté en Markdown. Pour une API, le client s'attend à recevoir un objet JSON structuré, pas une chaîne de caractères contenant du JSON. Ce nettoyage facilite l'intégration côté client.

### E. Ajout de l'endpoint `/sync_new_alerts`
*   **Quoi :** Ajout d'une nouvelle route POST pour déclencher la synchronisation des nouvelles alertes.
    ```python
    class SyncRequest(BaseModel):
        modules: Optional[List[str]] = None

    @app.post("/sync_new_alerts")
    async def sync_new_alerts(request: SyncRequest):
        ...
    ```
    ```
*   **Pourquoi :** Permet de mettre à jour l'index vectoriel avec les nouvelles données de la base de données sans redémarrer l'application.

### F. Filtrage Strict (Sécurité)
*   **Quoi :** Ajout d'une couche de sécurité supplémentaire dans `api.py` pour filtrer les résultats par `tenancy` et `module` APRES la récupération vectorielle.
*   **Pourquoi :** Même si la recherche vectorielle applique des filtres, une double vérification garantie qu'aucune donnée d'un autre tenant ou module ne fuite accidentellement dans la réponse finale, assurant une isolation stricte des données. De plus, les champs de métadonnées internes du LLM (`valid_images`, `retrieved_metadata`) sont supprimés de la réponse si un filtrage est appliqué pour éviter toute confusion.
