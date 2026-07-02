import os
import time
import statistics


from dotenv import load_dotenv
from openai import OpenAI
from qdrant_client import QdrantClient

load_dotenv()

# ==========================
# CONFIGURATION
# ==========================

QDRANT_HOST = "8.228.81.168"
QDRANT_PORT = 6333
COLLECTION_NAME = "multimodal_alerts"

QUERY = "A person entering the building"

TOP_K = 50
NB_RUNS = 100

# ==========================
# CLIENTS
# ==========================

openai_client = OpenAI(
    api_key=os.environ["OPENAI_API_KEY"]
)

qdrant_client = QdrantClient(
    host=QDRANT_HOST,
    port=QDRANT_PORT,
)

# ==========================
# EMBEDDING (hors benchmark)
# ==========================

print("Generating embedding...")

embedding = openai_client.embeddings.create(
    model="text-embedding-3-large",
    input=QUERY,
).data[0].embedding

print(f"Embedding dimension: {len(embedding)}")

# ==========================
# WARM-UP
# ==========================

print("Warm-up...")

for _ in range(5):
    qdrant_client.query_points(
        collection_name=COLLECTION_NAME,
        query=embedding,
        limit=TOP_K,
        with_payload=False,
        with_vectors=False,
    )

# ==========================
# BENCHMARK
# ==========================

print("Running benchmark...")

times = []

for _ in range(NB_RUNS):

    start = time.perf_counter()

    qdrant_client.query_points(
        collection_name=COLLECTION_NAME,
        query=embedding,
        limit=TOP_K,
        with_payload=False,
        with_vectors=False,
    )

    end = time.perf_counter()

    times.append((end - start) * 1000)

# ==========================
# RESULTS
# ==========================

print("\n========== RESULTS ==========")

print(f"Runs               : {NB_RUNS}")
print(f"Top-K              : {TOP_K}")

print(f"Average latency    : {statistics.mean(times):.2f} ms")
print(f"Median latency     : {statistics.median(times):.2f} ms")
print(f"Minimum latency    : {min(times):.2f} ms")
print(f"Maximum latency    : {max(times):.2f} ms")
print(f"Std deviation      : {statistics.stdev(times):.2f} ms")