from dotenv import load_dotenv
load_dotenv()  # ← doit être en premier

import os
import uvicorn
import json
import time
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, Dict, List, Any
from fastapi import BackgroundTasks
import asyncio

from fastapi.responses import StreamingResponse
from datetime import datetime
import re

# Import usage-specific classes
from db_loader import DatabaseLoader
from vlm_client import VLMClient

from multimodal_rag import MultimodalRAG
from llama_index.core import VectorStoreIndex, StorageContext
from llama_index.vector_stores.chroma import ChromaVectorStore
from llama_index.core.node_parser import SentenceSplitter
import chromadb
from rag_system import get_rag_system
import logging
from langfuse import get_client
langfuse = get_client()


# load_dotenv()

class SuppressGeneratorExitFilter(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        if "receive_response_body.failed" in msg and "GeneratorExit" in msg:
            return False
        return True

# Appliquer sur root logger + tous les loggers connus
filter_instance = SuppressGeneratorExitFilter()

logging.getLogger().addFilter(filter_instance)  # root
logging.getLogger("httpcore").addFilter(filter_instance)
logging.getLogger("httpcore.http11").addFilter(filter_instance)
logging.getLogger("httpcore.connection").addFilter(filter_instance)
logging.getLogger("httpx").addFilter(filter_instance)

# app = FastAPI(title="Syrate Multimodal RAG API")

app = FastAPI(title="Syrate Multimodal RAG API")
# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://ton-front.com",
        "http://localhost:5000",  # pour le dev local
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class QueryRequest(BaseModel):
    query: str
    tenancy: Optional[List[str]] = None
    module: Optional[str] = None


class QueryResponse(BaseModel):
    response: Any
    results: List[Dict[str, Any]]


@app.on_event("startup")
async def startup_event():
    # Pre-initialize the RAG system in a background thread to prevent blocking Uvicorn startup
    asyncio.create_task(asyncio.to_thread(get_rag_system))


def json_serializable(obj):
    """Convertit récursivement tous les datetime et objets non sérialisables."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    elif isinstance(obj, dict):
        return {k: json_serializable(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [json_serializable(item) for item in obj]
    elif hasattr(obj, '__dict__'):
        return str(obj)
    return obj

# @app.post("/query")
# async def query_rag(request: QueryRequest):
#     rag = get_rag_system()
#     if not rag.index:
#         raise HTTPException(status_code=500, detail="Index not initialized.")

#     try:
#         # 1. On récupère les alertes brutes avec filtrage par tenancy si spécifié
#         raw_results = rag.get_raw_alerts(
#             query_text=request.query,
#             tenancy_ids=request.tenancy
#         )

#         # 2. Filtrer les alertes par module et tenancy si demandé
#         filtered_results = []
#         for result in raw_results:
#             alert_info = result.get("alert", {})
#             tenancy_id = str(alert_info.get("tenancy_id", ""))
#             module_name = str(alert_info.get("application", ""))

#             if request.tenancy and tenancy_id not in [str(t) for t in request.tenancy]:
#                 continue
#             if request.module and module_name != str(request.module):
#                 continue

#             filtered_results.append(result)

#         raw_results = filtered_results

#         # Créer une map pour accès rapide aux alertes par ID
#         alerts_map = {str(r.get("alert_id")): r for r in raw_results}

#         # 2. Générateur de flux pour le client (SSE)
#         async def event_generator():
#             valid_ids = []
#             invalid_ids = []
            
#             # Queue pour les résultats et Semaphore pour limiter la concurrence
#             queue: asyncio.Queue = asyncio.Queue()
#             semaphore = asyncio.Semaphore(10)  # Max 10 appels LLM concurrents

#             async def process_alert(alert):
#                 """Traite une alerte avec limitation de concurrence"""
#                 async with semaphore:
#                     try:
#                         buffer = ""
#                         async for content in rag.validate_alert_with_llm(alert, query_text=request.query):
#                             if content:
#                                 buffer += content
                        
#                         # Extraire TOUS les IDs de ce buffer (pour cette alerte uniquement)
#                         valid_ids_extracted = re.findall(r'\[VALID_ID:\s*([^\]]+)\]', buffer)
#                         invalid_ids_extracted = re.findall(r'\[INVALID_ID:\s*([^\]]+)\]', buffer)
                        
#                         # Envoyer les IDs extraits (pas les chunks bruts)
#                         for valid_id in valid_ids_extracted:
#                             clean_id = valid_id.strip()
#                             # Récupérer l'alerte complète pour envoyer les infos
#                             alert_data = alerts_map.get(clean_id, alert)
#                             await queue.put(("valid_id", clean_id, alert_data))
                        
#                         for invalid_id in invalid_ids_extracted:
#                             await queue.put(("invalid_id", invalid_id.strip()))
                        
#                         await queue.put(("done", None))
#                     except Exception as e:
#                         await queue.put(("error", str(e)))
#                         await queue.put(("done", None))

#             try:
#                 # Créer et lancer toutes les tâches de traitement en parallèle
#                 tasks = [asyncio.create_task(process_alert(alert)) for alert in raw_results]
                
#                 # Créer une tâche de monitoring de la queue
#                 async def monitor_queue():
#                     completed = 0
                    
#                     while completed < len(tasks):
#                         try:
#                             # Attendre un message avec timeout court
#                             msg = await asyncio.wait_for(queue.get(), timeout=1.0)
#                             msg_type = msg[0]

#                             if msg_type == "valid_id":
#                                 valid_id = msg[1]
#                                 alert_data = msg[2]
#                                 valid_ids.append(valid_id)

#                                 # 1. Extraction de la description visuelle depuis les métadonnées
#                                 metadata = alert_data.get("metadata", {})
#                                 visual_description = metadata.get("vlm_description", "")

#                                 # Fallback: extraire du texte si la description n'est pas dans les métadonnées
#                                 if not visual_description:
#                                     full_text = alert_data.get("text", "")
#                                     if "Visual Description:" in full_text:
#                                         visual_description = full_text.split("Visual Description:")[1].strip()
#                                     else:
#                                         visual_description = full_text

#                                 # 2. Nettoyage de l'objet "alert" (on retire les images en base64)
#                                 original_alert = alert_data.get("alert", {})
#                                 # On crée un nouveau dictionnaire en excluant les clés d'images
#                                 filtered_alert = {
#                                     k: v for k, v in original_alert.items() 
#                                     if k not in ["full_image_base64", "image_base64"]
#                                 }

#                                 # Préparer les données de réponse
#                                 response_data = {
#                                     "type": "valid_id",
#                                     "id": valid_id,
#                                     "description": visual_description,
#                                 }

#                             # if msg_type == "valid_id":
#                             #     valid_id = msg[1]
#                             #     alert_data = msg[2]
#                             #     valid_ids.append(valid_id)

#                             #     # 1. Récupérer le texte brut
#                             #     full_text = alert_data.get("text", "")

#                             #     # 2. Optionnel : Corriger l'encodage (pour avoir "Véhicule" au lieu de "V\u00c3\u00a9hicule")
#                             #     try:
#                             #         full_text = full_text.encode('latin-1').decode('utf-8')
#                             #     except Exception:
#                             #         pass # Si l'encodage est déjà correct, on ne fait rien

#                             #     # 3. Extraire uniquement la partie après "Visual Description:"
#                             #     event_description = ""
#                             #     if "Visual Description:" in full_text:
#                             #         # On coupe au label, on prend la partie de droite, puis on prend la 1ère ligne
#                             #         event_description = full_text.split("Visual Description:")[1].split("\n")[0].strip()
#                             #     else:
#                             #         # Fallback au texte complet si le format est imprévu
#                             #         event_description = full_text

#                             #     # Préparer les données de réponse
#                             #     response_data = {
#                             #         "type": "valid_id",
#                             #         "id": valid_id,
#                             #         "description": event_description, # Contiendra "Véhicule détecté"
#                             #         # "metadata": alert_data.get("metadata", {}),
#                             #         "alert": alert_data.get("alert", {})
#                             #     }
                            
#                             # if msg_type == "valid_id":
#                             #     valid_id = msg[1]
#                             #     alert_data = msg[2]
#                             #     valid_ids.append(valid_id)
                                
#                             #     # Préparer les données de réponse
#                             #     response_data = {
#                             #         "type": "valid_id",
#                             #         "id": valid_id,
#                             #         "description": alert_data.get("text", ""),
#                             #         # "metadata": alert_data.get("metadata", {}),
#                             #         # "alert": alert_data.get("alert", {})
#                             #     }
                                
                               
#                                 response_data = json_serializable(response_data)
#                                 yield f"data: {json.dumps(response_data, ensure_ascii=False)}\n\n"
#                                 await asyncio.sleep(0.01)  # 10ms pour forcer le flush

#                             elif msg_type == "invalid_id":
#                                 invalid_id = msg[1]
#                                 invalid_ids.append(invalid_id)
#                                 yield f"data: {json.dumps({'type': 'invalid_id', 'id': invalid_id}, ensure_ascii=False)}\n\n"
#                                 await asyncio.sleep(0.01)  # 10ms pour forcer le flush
                            
#                             elif msg_type == "done":
#                                 completed += 1
                            
#                             elif msg_type == "error":
#                                 error_msg = msg[1]
#                                 yield f"data: {json.dumps({'type': 'error', 'detail': error_msg}, ensure_ascii=False)}\n\n"
#                                 await asyncio.sleep(0.01)
#                                 completed += 1
#                                 await queue.put(("done", None))
                        
#                         except asyncio.TimeoutError:
#                             # Si timeout et toutes les tâches sont faites, sortir
#                             if all(t.done() for t in tasks):
#                                 break
#                             continue
                
#                 # Lancer le monitoring et traiter les résultats au fur et à mesure
#                 async for item in monitor_queue():
#                     yield item
                
#                 # Attendre que toutes les tâches se terminent
#                 await asyncio.gather(*tasks)

#                 # Envoyer le résumé final avec TOUS les IDs
#                 yield f"data: {json.dumps({'type': 'summary', 'valid_ids': valid_ids, 'invalid_ids': invalid_ids, 'valid_count': len(valid_ids), 'invalid_count': len(invalid_ids)}, ensure_ascii=False)}\n\n"
#                 await asyncio.sleep(0.01)
#                 yield "data: [DONE]\n\n"

#             except Exception as e:
#                 yield f"data: {json.dumps({'type': 'error', 'detail': str(e)}, ensure_ascii=False)}\n\n"

#         return StreamingResponse(
#             event_generator(),
#             media_type="text/event-stream",
#             headers={
#                 "Cache-Control": "no-cache",
#                 "X-Accel-Buffering": "no",
#                 "Connection": "keep-alive"
#             }
#         )

#     except Exception as e:
#         import traceback
#         traceback.print_exc()
#         raise HTTPException(status_code=500, detail=str(e))




# @app.post("/query")
# async def query_rag(request: QueryRequest):
#     rag = get_rag_system()
#     if not rag.index:
#         raise HTTPException(status_code=500, detail="Index not initialized.")

#     try:
#         # ⏱️ Début du chrono pour ChromaDB
#         start_chroma = time.perf_counter()


#         raw_results = rag.get_raw_alerts(
#             query_text=request.query,
#             tenancy_ids=request.tenancy
#         )

#         # ⏱️ Fin du chrono pour ChromaDB
#         end_chroma = time.perf_counter()
#         execution_time = end_chroma - start_chroma

#         # Log du temps exact (en secondes et millisecondes)
#         print(f"[CHROMADB] ✅ Recherche terminée en {execution_time:.4f} secondes ({execution_time * 1000:.2f} ms) | {len(raw_results)} résultats trouvés.")
#         # Optionnel : si vous utilisez la variable `logger` standard du projet :
#         # logger.info(f"ChromaDB query took {execution_time:.4f}s")

#         # Filtrage module/tenancy
#         filtered_results = []
#         for result in raw_results:
#             alert_info = result.get("alert", {})
#             tenancy_id = str(alert_info.get("tenancy_id", ""))
#             app_code = str(alert_info.get("title", "")).upper().strip()
#             app_module = str(alert_info.get("application", "")).upper().strip()
#             req_module = str(request.module).upper().strip()

#             if request.tenancy and tenancy_id not in [str(t) for t in request.tenancy]:
#                 continue
#             if request.module:
#                 if req_module != app_code and req_module != app_module:
#                     continue
#             filtered_results.append(result)

#         raw_results = filtered_results
#         alerts_map = {str(r.get("alert_id")): r for r in raw_results}

#         async def event_generator():
#             valid_ids = []
#             invalid_ids = []

#             queue: asyncio.Queue = asyncio.Queue()
#             semaphore = asyncio.Semaphore(5)

#             with langfuse.start_as_current_observation(
#                 as_type="span",
#                 name="recherche",
#                 input={"query": request.query, "total_alertes": len(raw_results)},
#             ) as trace_root:

#                 # ✅ On extrait les IDs DANS le contexte OTel actif
#                 root_trace_id = trace_root.trace_id
#                 root_span_id = trace_root.id
#                 print(f"[LANGFUSE] 🔍 Trace ouverte | trace_id={root_trace_id} | span_id={root_span_id} | {len(raw_results)} alertes")

#                 async def process_alert(alert):
#                     async with semaphore:
#                         aid = alert.get("alert_id")
#                         buffer = ""
#                         error_msg = None

#                         print(f"[PROCESS] ▶ Début traitement alerte {aid}")

#                         try:
#                             async for content in rag.validate_alert_with_llm(
#                                 alert,
#                                 query_text=request.query,
#                                 # ✅ IDs bruts passés en strings — pas l'objet span
#                                 trace_id=root_trace_id,
#                                 parent_span_id=root_span_id,
#                             ):
#                                 if content:
#                                     buffer += content

#                             print(f"[PROCESS] ✅ Buffer complet pour {aid} : '{buffer}'")

#                         except Exception as e:
#                             error_msg = str(e)
#                             logger.error(f"[PROCESS] ❌ process_alert error pour {aid}: {e}")
#                             await queue.put(("error", error_msg))

#                         finally:
#                             print(f"[PROCESS] 📬 Parse + envoi queue pour {aid} | buffer='{buffer}'")

#                             valid_ids_found = re.findall(r'\[VALID_ID:\s*([^\]]+)\]', buffer)
#                             invalid_ids_found = re.findall(r'\[INVALID_ID:\s*([^\]]+)\]', buffer)

#                             for vid in valid_ids_found:
#                                 clean_id = vid.strip()
#                                 alert_data = alerts_map.get(clean_id, alert)
#                                 print(f"[PROCESS] ✅ VALID : {clean_id}")
#                                 await queue.put(("valid_id", clean_id, alert_data))

#                             for iid in invalid_ids_found:
#                                 clean_iid = iid.strip()
#                                 print(f"[PROCESS] ❌ INVALID : {clean_iid}")
#                                 await queue.put(("invalid_id", clean_iid))

#                             if not valid_ids_found and not invalid_ids_found and not error_msg:
#                                 print(f"[PROCESS] ⚠️ Aucun pattern pour {aid} | buffer='{buffer}'")
#                                 await queue.put(("error", f"Réponse LLM inattendue pour {aid}: '{buffer}'"))

#                             # ✅ done toujours en dernier, même si exception
#                             await queue.put(("done", None))

#                 # Lancer toutes les tâches
#                 tasks = [asyncio.create_task(process_alert(alert)) for alert in raw_results]
#                 total = len(tasks)
#                 completed = 0
#                 print(f"[QUEUE] 🚀 {total} tâches lancées")

#                 try:
#                     while completed < total:
#                         try:
#                             msg = await asyncio.wait_for(queue.get(), timeout=30.0)
#                         except asyncio.TimeoutError:
#                             if all(t.done() for t in tasks):
#                                 print("[QUEUE] ⏱️ Timeout — toutes les tâches done → on sort")
#                                 break
#                             print("[QUEUE] ⏱️ Timeout partiel, on attend encore...")
#                             continue

#                         msg_type = msg[0]
#                         print(f"[QUEUE] 📨 Message reçu : type={msg_type}")

#                         if msg_type == "valid_id":
#                             valid_id = msg[1]
#                             alert_data = msg[2]
#                             valid_ids.append(valid_id)

#                             metadata = alert_data.get("metadata", {})
#                             visual_description = metadata.get("vlm_description", "")
#                             if not visual_description:
#                                 full_text = alert_data.get("text", "")
#                                 if "Visual Description:" in full_text:
#                                     visual_description = full_text.split("Visual Description:")[1].strip()
#                                 else:
#                                     visual_description = full_text

#                             response_data = json_serializable({
#                                 "type": "valid_id",
#                                 "id": valid_id,
#                                 "description": visual_description,
#                             })
#                             yield f"data: {json.dumps(response_data, ensure_ascii=False)}\n\n"

#                         elif msg_type == "invalid_id":
#                             invalid_ids.append(msg[1])
#                             yield f"data: {json.dumps({'type': 'invalid_id', 'id': msg[1]}, ensure_ascii=False)}\n\n"

#                         elif msg_type == "error":
#                             print(f"[QUEUE] ❌ Erreur reçue : {msg[1]}")
#                             yield f"data: {json.dumps({'type': 'error', 'detail': msg[1]}, ensure_ascii=False)}\n\n"

#                         elif msg_type == "done":
#                             completed += 1
#                             print(f"[QUEUE] ✅ done | {completed}/{total} complétées")

#                 except GeneratorExit:
#                     logger.warning("[QUEUE] Client SSE déconnecté → annulation des tâches")
#                     for task in tasks:
#                         task.cancel()
#                     await asyncio.gather(*tasks, return_exceptions=True)
#                     return

#                 except Exception as e:
#                     logger.error(f"[QUEUE] ❌ event_generator error: {e}")
#                     yield f"data: {json.dumps({'type': 'error', 'detail': str(e)}, ensure_ascii=False)}\n\n"

#                 finally:
#                     # ✅ Garantit que toutes les tâches sont bien terminées
#                     await asyncio.gather(*tasks, return_exceptions=True)

#                 # ✅ Bilan sur la trace racine — DANS le with, APRÈS le while
#                 trace_root.update(output={
#                     "total": len(raw_results),
#                     "valid": len(valid_ids),
#                     "invalid": len(invalid_ids),
#                     "valid_ids": valid_ids,
#                 })
#                 print(f"[LANGFUSE] ✅ trace_root.update() | valid={len(valid_ids)} invalid={len(invalid_ids)}")

#             # ✅ Flush APRÈS fermeture du with trace_root
#             langfuse.flush()
#             print(f"[LANGFUSE] 📤 Flush appelé")

#             # Résumé final SSE
#             yield f"data: {json.dumps({'type': 'summary', 'valid_ids': valid_ids, 'invalid_ids': invalid_ids, 'valid_count': len(valid_ids), 'invalid_count': len(invalid_ids)}, ensure_ascii=False)}\n\n"
#             yield "data: [DONE]\n\n"
       
#         return StreamingResponse(
#             event_generator(),
#             media_type="text/event-stream",
#             headers={
#                 "Cache-Control": "no-cache",
#                 "X-Accel-Buffering": "no",
#                 "Connection": "keep-alive"
#             }
#         )

#     except Exception as e:
#         import traceback
#         traceback.print_exc()
#         raise HTTPException(status_code=500, detail=str(e))










@app.post("/query")
async def query_rag(request: QueryRequest):

    rag = get_rag_system()

    if not rag.index:
        raise HTTPException(
            status_code=500,
            detail="Index not initialized."
        )

    try:
        # =====================================
        # Temps recherche ChromaDB
        # =====================================
        start_chroma = time.perf_counter()

        raw_results = rag.get_raw_alerts(
            query_text=request.query,
            tenancy_ids=request.tenancy
        )

        end_chroma = time.perf_counter()
        chroma_time = end_chroma - start_chroma

        print(
            f"[TIME] ChromaDB: {chroma_time:.2f}s "
            f"({chroma_time * 1000:.0f} ms) | "
            f"{len(raw_results)} résultats"
        )

        # =====================================
        # Filtrage module / tenancy
        # =====================================
        filtered_results = []

        for result in raw_results:
            alert_info = result.get("alert", {})

            tenancy_id = str(
                alert_info.get("tenancy_id", "")
            )

            app_code = str(
                alert_info.get("title", "")
            ).upper().strip()

            app_module = str(
                alert_info.get("application", "")
            ).upper().strip()

            req_module = str(
                request.module
            ).upper().strip()

            if (
                request.tenancy
                and tenancy_id not in [str(t) for t in request.tenancy]
            ):
                continue

            if request.module:
                if (
                    req_module != app_code
                    and req_module != app_module
                ):
                    continue

            filtered_results.append(result)

        raw_results = filtered_results

        alerts_map = {
            str(r.get("alert_id")): r
            for r in raw_results
        }

        async def event_generator():

            # =====================================
            # Temps global requête
            # =====================================
            global_start = time.perf_counter()

            valid_ids = []
            invalid_ids = []

            queue: asyncio.Queue = asyncio.Queue()
            semaphore = asyncio.Semaphore(5)

            with langfuse.start_as_current_observation(
                as_type="span",
                name="recherche",
                input={
                    "query": request.query,
                    "total_alertes": len(raw_results),
                },
            ) as trace_root:

                root_trace_id = trace_root.trace_id
                root_span_id = trace_root.id

                async def process_alert(alert):

                    async with semaphore:

                        aid = alert.get("alert_id")
                        buffer = ""
                        error_msg = None

                        try:

                            async for content in rag.validate_alert_with_llm(
                                alert,
                                query_text=request.query,
                                trace_id=root_trace_id,
                                parent_span_id=root_span_id,
                            ):
                                if content:
                                    buffer += content

                        except Exception as e:

                            error_msg = str(e)

                            logger.error(
                                f"process_alert error pour {aid}: {e}"
                            )

                            await queue.put(
                                ("error", error_msg)
                            )

                        finally:

                            valid_ids_found = re.findall(
                                r'\[VALID_ID:\s*([^\]]+)\]',
                                buffer
                            )

                            invalid_ids_found = re.findall(
                                r'\[INVALID_ID:\s*([^\]]+)\]',
                                buffer
                            )

                            for vid in valid_ids_found:

                                clean_id = vid.strip()

                                alert_data = alerts_map.get(
                                    clean_id,
                                    alert
                                )

                                await queue.put(
                                    (
                                        "valid_id",
                                        clean_id,
                                        alert_data
                                    )
                                )

                            for iid in invalid_ids_found:

                                await queue.put(
                                    (
                                        "invalid_id",
                                        iid.strip()
                                    )
                                )

                            if (
                                not valid_ids_found
                                and not invalid_ids_found
                                and not error_msg
                            ):
                                await queue.put(
                                    (
                                        "error",
                                        f"Réponse LLM inattendue pour {aid}"
                                    )
                                )

                            await queue.put(("done", None))

                tasks = [
                    asyncio.create_task(
                        process_alert(alert)
                    )
                    for alert in raw_results
                ]

                total = len(tasks)
                completed = 0

                try:

                    while completed < total:

                        try:

                            msg = await asyncio.wait_for(
                                queue.get(),
                                timeout=30.0
                            )

                        except asyncio.TimeoutError:

                            if all(
                                task.done()
                                for task in tasks
                            ):
                                break

                            continue

                        msg_type = msg[0]

                        if msg_type == "valid_id":

                            valid_id = msg[1]
                            alert_data = msg[2]

                            valid_ids.append(valid_id)

                            metadata = alert_data.get(
                                "metadata",
                                {}
                            )

                            visual_description = metadata.get(
                                "vlm_description",
                                ""
                            )

                            if not visual_description:

                                full_text = alert_data.get(
                                    "text",
                                    ""
                                )

                                if (
                                    "Visual Description:"
                                    in full_text
                                ):
                                    visual_description = (
                                        full_text.split(
                                            "Visual Description:"
                                        )[1]
                                        .strip()
                                    )
                                else:
                                    visual_description = full_text

                            response_data = json_serializable(
                                {
                                    "type": "valid_id",
                                    "id": valid_id,
                                    "description": visual_description,
                                }
                            )

                            yield (
                                f"data: "
                                f"{json.dumps(response_data, ensure_ascii=False)}"
                                f"\n\n"
                            )

                        elif msg_type == "invalid_id":

                            invalid_ids.append(msg[1])

                            yield (
                                f"data: "
                                f"{json.dumps({'type': 'invalid_id', 'id': msg[1]}, ensure_ascii=False)}"
                                f"\n\n"
                            )

                        elif msg_type == "error":

                            yield (
                                f"data: "
                                f"{json.dumps({'type': 'error', 'detail': msg[1]}, ensure_ascii=False)}"
                                f"\n\n"
                            )

                        elif msg_type == "done":

                            completed += 1

                except GeneratorExit:

                    logger.warning(
                        "Client SSE déconnecté"
                    )

                    for task in tasks:
                        task.cancel()

                    await asyncio.gather(
                        *tasks,
                        return_exceptions=True
                    )

                    return

                except Exception as e:

                    logger.error(
                        f"event_generator error: {e}"
                    )

                    yield (
                        f"data: "
                        f"{json.dumps({'type': 'error', 'detail': str(e)}, ensure_ascii=False)}"
                        f"\n\n"
                    )

                finally:

                    await asyncio.gather(
                        *tasks,
                        return_exceptions=True
                    )

                trace_root.update(
                    output={
                        "total": len(raw_results),
                        "valid": len(valid_ids),
                        "invalid": len(invalid_ids),
                        "valid_ids": valid_ids,
                    }
                )

            langfuse.flush()

            # =====================================
            # Temps total
            # =====================================
            global_end = time.perf_counter()
            total_time = global_end - global_start

            print(
                f"[TIME] Requête complète: "
                f"{total_time:.2f}s | "
                f"Alertes: {len(raw_results)} | "
                f"Valides: {len(valid_ids)} | "
                f"Invalides: {len(invalid_ids)}"
            )

            summary = {
                "type": "summary",

                # Résultats
                "valid_ids": valid_ids,
                "invalid_ids": invalid_ids,
                "valid_count": len(valid_ids),
                "invalid_count": len(invalid_ids),

                # Temps ChromaDB
                "chromadb_time_seconds": round(chroma_time, 2),
                "chromadb_time_ms": round(chroma_time * 1000),

                # Temps total
                "total_time_seconds": round(total_time, 2),
                "total_time_ms": round(total_time * 1000),

                # Statistiques
                "alerts_count": len(raw_results),

                # Texte prêt à afficher
                "chromadb_summary": (
                    f"{chroma_time:.2f}s "
                    f"({chroma_time * 1000:.0f} ms) | "
                    f"{len(raw_results)} résultats"
                ),

                "request_summary": (
                    f"{total_time:.2f}s | "
                    f"Alertes: {len(raw_results)} | "
                    f"Valides: {len(valid_ids)} | "
                    f"Invalides: {len(invalid_ids)}"
                )
            }

            yield (
                f"data: "
                f"{json.dumps(summary, ensure_ascii=False)}"
                f"\n\n"
            )

            yield "data: [DONE]\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    except Exception as e:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )








class SyncRequest(BaseModel):
    modules: Optional[List[str]] = None
    limit: Optional[int] = 5

class SyncSingleAlertRequest(BaseModel):
    alert_id: str
    title: str
    application: str
    date: str
    camera_id: str
    tenancy_id: str
    dynamic_data: Optional[Dict[str, Any]] = None
    image_base64: str
    use_llm_description: Optional[bool] = False  # ⚡ OPTIMISATION: False par défaut pour la rapidité
    use_vlm: Optional[bool] = True  # ⚡ NOUVEAU: Option pour désactiver le VLM complètement



# Stocke le statut des jobs de synchronisation en mémoire
sync_jobs = {}  # job_id -> {status, result, error, timing}

@app.post("/sync_new_alerts")
async def sync_new_alerts(request: SyncSingleAlertRequest):
    """
    Synchronise une alerte de manière synchrone.

    Args:
        request: Données de l'alerte à synchroniser

    Returns:
        Résultat immédiat avec description
    """
    total_start = time.time()

    print(f"📥 Début synchronisation alerte: {request.alert_id}")
    print(f"⚡ use_llm_description: {request.use_llm_description}")
    print(f"⚡ use_vlm: {request.use_vlm}")
    rag = get_rag_system()

    with langfuse.start_as_current_observation(
        as_type="span",
        name="synchronisation",
        input={
            "alert_id": request.alert_id,
            "title": request.title,
            "application": request.application,
            "use_llm_description": request.use_llm_description,
            "use_vlm": request.use_vlm
        },
    ) as trace_root:
        try:
            # Construire l'objet alerte complet
            alert = {
                "id": request.alert_id,
                "title": request.title,
                "application": request.application,
                "date": request.date,
                "camera_id": request.camera_id,
                "tenancy_id": request.tenancy_id,
                "dynamic_data": request.dynamic_data or {},
                "image_base64": request.image_base64
            }
    
            print(f"📝 Création document pour alerte: {request.alert_id}")
            # Créer le document à partir de l'alerte
            document, vlm_description = rag._create_document_from_alert(
                alert,
                use_llm_description=request.use_llm_description,
                use_vlm=request.use_vlm
            )
    
            if not document:
                print(f"❌ Échec création document pour alerte: {request.alert_id}")
                error_res = {
                    "success": False,
                    "error": "Impossible de créer le document à partir de l'alerte",
                    "alert_id": request.alert_id
                }
                trace_root.update(output=error_res)
                return error_res
    
            print(f"🗑️ Vérification et suppression de documents existants pour alert_id: {request.alert_id}")
            delete_start = time.time()
            # Supprimer tous les documents existants avec le même alert_id
            deleted_count = rag.delete_alert_by_id(request.alert_id)
            delete_time = time.time() - delete_start
            print(f"⏱️ Deletion took {delete_time:.2f}s ({deleted_count} document(s) supprimé(s))")
    
            print(f"💾 Insertion document dans ChromaDB: {request.alert_id}")
            insert_start = time.time()
            # Insérer le document dans l'index
            if rag.index:
                rag.index.insert_nodes([document])
            else:
                # Si l'index n'existe pas encore, le créer
                from llama_index.core import StorageContext
                storage_context = StorageContext.from_defaults(vector_store=rag.vector_store)
                rag.index = VectorStoreIndex.from_documents(
                    [document],
                    storage_context=storage_context,
                    transformations=[SentenceSplitter(chunk_size=1024)]
                )
            insert_time = time.time() - insert_start
            print(f"⏱️ ChromaDB insertion took {insert_time:.2f}s")
    
            total_time = time.time() - total_start
            print(f"✅ Succès synchronisation alerte: {request.alert_id}")
            print(f"⏱️ Total sync time: {total_time:.2f}s")
    
            result = {
                "success": True,
                "message": f"Alerte {request.alert_id} synchronisée avec succès",
                "alert_id": request.alert_id,
                "vlm_description": vlm_description,
                "timing": {
                    "total_seconds": round(total_time, 2),
                    "deletion_seconds": round(delete_time, 2),
                    "chromadb_insertion_seconds": round(insert_time, 2),
                    "deleted_documents_count": deleted_count
                }
            }
            print(f"📤 Envoi réponse: {result}")
            trace_root.update(output=result)
            return result
    
        except Exception as e:
            import traceback
            total_time = time.time() - total_start
            print(f"❌ Erreur synchronisation alerte {request.alert_id}: {str(e)}")
            print(f"⏱️ Time before error: {total_time:.2f}s")
            traceback.print_exc()
            error_res = {
                "success": False,
                "error": str(e),
                "alert_id": request.alert_id
            }
            trace_root.update(output=error_res)
            return error_res

async def process_sync_job(job_id: str, request: SyncSingleAlertRequest):
    """Traite une synchronisation en arrière-plan."""
    import time
    sync_jobs[job_id]["status"] = "processing"
    sync_jobs[job_id]["started_at"] = time.time()

    try:
        rag = get_rag_system()

        # Construire l'objet alerte complet
        alert = {
            "id": request.alert_id,
            "title": request.title,
            "application": request.application,
            "date": request.date,
            "camera_id": request.camera_id,
            "tenancy_id": request.tenancy_id,
            "dynamic_data": request.dynamic_data or {},
            "image_base64": request.image_base64
        }

        # Créer le document
        document, vlm_description = rag._create_document_from_alert(
            alert,
            use_llm_description=request.use_llm_description,
            use_vlm=request.use_vlm
        )

        if not document:
            sync_jobs[job_id]["status"] = "failed"
            sync_jobs[job_id]["error"] = "Impossible de créer le document"
            sync_jobs[job_id]["completed_at"] = time.time()
            return

        # Insérer dans ChromaDB
        if rag.index:
            rag.index.insert_nodes([document])
        else:
            from llama_index.core import StorageContext
            storage_context = StorageContext.from_defaults(vector_store=rag.vector_store)
            rag.index = VectorStoreIndex.from_documents(
                [document],
                storage_context=storage_context,
                transformations=[SentenceSplitter(chunk_size=1024)]
            )

        # Marquer comme terminé
        sync_jobs[job_id]["status"] = "completed"
        sync_jobs[job_id]["result"] = {
            "success": True,
            "message": f"Alerte {request.alert_id} synchronisée avec succès",
            "alert_id": request.alert_id,
            "vlm_description": vlm_description
        }
        sync_jobs[job_id]["completed_at"] = time.time()

    except Exception as e:
        import traceback
        sync_jobs[job_id]["status"] = "failed"
        sync_jobs[job_id]["error"] = str(e)
        sync_jobs[job_id]["completed_at"] = time.time()
        traceback.print_exc()

@app.get("/sync_job/{job_id}")
async def get_sync_job(job_id: str):
    """Récupère le statut d'un job de synchronisation."""
    if job_id not in sync_jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = sync_jobs[job_id].copy()

    # Calculer le timing si en cours
    if job["status"] == "processing" and job["started_at"]:
        job["elapsed_seconds"] = round(time.time() - job["started_at"], 2)

    return job

@app.post("/sync_new_alerts_sync")
async def sync_new_alerts_sync(request: SyncSingleAlertRequest):
    """
    Synchronise une alerte de manière synchrone (option rapide).

    Args:
        request: Données de l'alerte à synchroniser

    Returns:
        Résultat immédiat avec description
    """
    total_start = time.time()

    print(f"📥 Début synchronisation synchrone alerte: {request.alert_id}")
    print(f"⚡ use_llm_description: {request.use_llm_description}")
    print(f"⚡ use_vlm: {request.use_vlm}")
    rag = get_rag_system()

    try:
        # Construire l'objet alerte complet
        alert = {
            "id": request.alert_id,
            "title": request.title,
            "application": request.application,
            "date": request.date,
            "camera_id": request.camera_id,
            "tenancy_id": request.tenancy_id,
            "dynamic_data": request.dynamic_data or {},
            "image_base64": request.image_base64
        }

        print(f"📝 Création document pour alerte: {request.alert_id}")
        # Créer le document à partir de l'alerte
        document, vlm_description = rag._create_document_from_alert(
            alert,
            use_llm_description=request.use_llm_description,
            use_vlm=request.use_vlm
        )

        if not document:
            print(f"❌ Échec création document pour alerte: {request.alert_id}")
            return {
                "success": False,
                "error": "Impossible de créer le document à partir de l'alerte",
                "alert_id": request.alert_id
            }

        print(f"🗑️ Vérification et suppression de documents existants pour alert_id: {request.alert_id}")
        delete_start = time.time()
        # Supprimer tous les documents existants avec le même alert_id
        deleted_count = rag.delete_alert_by_id(request.alert_id)
        delete_time = time.time() - delete_start
        print(f"⏱️ Deletion took {delete_time:.2f}s ({deleted_count} document(s) supprimé(s))")

        print(f"💾 Insertion document dans ChromaDB: {request.alert_id}")
        insert_start = time.time()
        # Insérer le document dans l'index
        if rag.index:
            rag.index.insert_nodes([document])
        else:
            # Si l'index n'existe pas encore, le créer
            from llama_index.core import StorageContext
            storage_context = StorageContext.from_defaults(vector_store=rag.vector_store)
            rag.index = VectorStoreIndex.from_documents(
                [document],
                storage_context=storage_context,
                transformations=[SentenceSplitter(chunk_size=1024)]
            )
        insert_time = time.time() - insert_start
        print(f"⏱️ ChromaDB insertion took {insert_time:.2f}s")

        total_time = time.time() - total_start
        print(f"✅ Succès synchronisation alerte: {request.alert_id}")
        print(f"⏱️ Total sync time: {total_time:.2f}s")

        result = {
            "success": True,
            "message": f"Alerte {request.alert_id} synchronisée avec succès",
            "alert_id": request.alert_id,
            "vlm_description": vlm_description,
            "timing": {
                "total_seconds": round(total_time, 2),
                "deletion_seconds": round(delete_time, 2),
                "chromadb_insertion_seconds": round(insert_time, 2),
                "deleted_documents_count": deleted_count
            }
        }
        print(f"📤 Envoi réponse: {result}")
        return result

    except Exception as e:
        import traceback
        total_time = time.time() - total_start
        print(f"❌ Erreur synchronisation alerte {request.alert_id}: {str(e)}")
        print(f"⏱️ Time before error: {total_time:.2f}s")
        traceback.print_exc()
        return {
            "success": False,
            "error": str(e),
            "alert_id": request.alert_id
        }



@app.delete("/reset_database")
async def reset_database():
    rag = get_rag_system()
    try:
        message = rag.reset_database()
        return {"message": message}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


    
if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)
