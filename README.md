# Multi-Modal RAG System for Detection Events

A multi-modal retrieval-augmented generation (RAG) system for retrieving computer vision detection events using natural language queries. The system integrates:

- **PostgreSQL Database**: Stores detection metadata and Base64-encoded images
- **NVIDIA VLM Endpoint**: Generates textual descriptions from images
- **LlamaIndex**: Provides RAG framework and vector indexing
- **ChromaDB**: Vector database for similarity search

## Features

- Multi-modal retrieval combining images and text
- Natural language querying of detected events
- Automatic attribute extraction using VLM
- Support for multiple detection modules (Safety, Zone monitoring, Behavior, Personne, Vehicule)

## Installation

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Set up environment variables:
```bash
cp .env.example .env
# Edit .env with your configuration
```



## Usage

### Build ChromDB Index

Build the vector index from database alerts:
```bash
python main.py --mode build --limit 100
```

### Query Mode

Query the system with a single query:
```bash
python main.py --mode query --query "Find all vehicles with red color" --top-k 5
```

### Interactive Mode

Run in interactive mode for multiple queries:
```bash
python main.py --mode interactive
```

## System Architecture

### Components

1. **DatabaseLoader** (`db_loader.py`): Handles database connections and alert retrieval
2. **VLMClient** (`vlm_client.py`): Interfaces with NVIDIA VLM endpoint for attribute extraction
3. **MultimodalRAG** (`multimodal_rag.py`): Main RAG system that combines all components

### Data Flow

1. Alerts are fetched from PostgreSQL database
2. Images are extracted from Base64 fields
3. VLM endpoint generates textual descriptions and attributes
4. Documents are created with both image and text content
5. Documents are indexed in ChromaDB vector store
6. Natural language queries retrieve relevant alerts using similarity search

### Detection Types

The system automatically determines detection type based on alert metadata:
- **car**: Vehicle-related events (VEHICLE, NON_MOTOR, PLATE)
- **face**: Face-related events (FACE_CAPTURE, FACE_COMPARISON, etc.)
- **body**: Person-related events (BODY_CAPTURE, PEDESTRIAN, etc.)

## Configuration

Edit `.env` file with your settings:
- Database connection details
- VLM endpoint URL and API key
- OpenAI API key (for embeddings and LLM)
- Vector store path

## Example Queries

- "Find all red vehicles detected today"
- "Show me people wearing safety vests"
- "Retrieve face detections with masks"
- "Find all intrusion events in zone monitoring"
- "Show vehicles of type SUV"

## Modules and Events

The system supports detection events from multiple modules as defined in `modules.txt`:

- **Safety**: SAFETY_CAP, REFLECTIVE_VEST, FIRE, SMOKE, etc.
- **Zone monitoring**: CROSS_LINE, INTRUSION, TRIPWIRE, etc.
- **Behavior**: FIGHT, SMOKING, FALL, etc.
- **Personne**: FACE_COMPARISON, STRANGER, PEDESTRIAN, etc.
- **Vehicule**: VEHICLE, NON_MOTOR, PLATE

## Face Recognition & Alert Extraction

The system provides scripts to extract and analyze face recognition events from the database:

- `test_face_recognition.py` includes:
  - Extraction and display of successful face recognition events (FACE_COMPARISON_SUCCESSFUL)
  - Extraction and display of low face comparison score events (FACE_LOW_COMPARISON_SCORE)
  - Extraction and display of stranger detection events (STRANGER)
  - Pagination and statistics utilities for face recognition events

### Example Usage

```bash
# Test successful face recognition extraction
python test_face_recognition.py

# Test low comparison score extraction
python test_face_recognition.py low_score

# Test stranger detection extraction
python test_face_recognition.py stranger

# Test with pagination
python test_face_recognition.py pagination

# Get statistics
python test_face_recognition.py stats
```

## Notes

- The system processes images through the VLM endpoint, which may take time for large datasets
- Consider using `--limit` when building the index for testing
- The vector store persists in `./chroma_db` by default
- Ensure you have sufficient API quota for VLM and OpenAI endpoints

