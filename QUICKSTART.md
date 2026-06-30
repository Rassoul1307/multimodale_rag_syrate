# Quick Start Guide

## Setup

1. **Install dependencies:**
```bash
pip install -r requirements.txt
```

2. **Configure environment:**
```bash
cp .env.example .env
# Edit .env with your credentials
```

Required environment variables:
- `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` - Database connection
- `VLM_URL` - NVIDIA VLM endpoint URL
- `VALIDATOR_API_KEY` - API key for VLM endpoint (if required)
- `OPENAI_API_KEY` - OpenAI API key for embeddings and LLM

## Basic Usage

### 1. Build the Index

First, build the vector index from your database:

```bash
python main.py --mode build --limit 100
```

The `--limit` parameter limits how many alerts to process (useful for testing). Omit it to process all alerts.

### 2. Query the System

**Single query:**
```bash
python main.py --mode query --query "Find all red vehicles" --top-k 5
```

**Interactive mode:**
```bash
python main.py --mode interactive
```

In interactive mode, you can:
- Type natural language queries
- Type `build` to rebuild the index
- Type `exit` to quit

## Example Queries

- "Find all vehicles with red color"
- "Show me people wearing safety vests"
- "Retrieve face detections with masks"
- "Find all intrusion events in zone monitoring"
- "Show vehicles of type SUV"
- "Find people with blue shirts"
- "Show all fire or smoke detections"

## How It Works

1. **Data Loading**: Alerts are fetched from PostgreSQL database
2. **Image Processing**: Images are extracted from Base64 fields
3. **VLM Description**: NVIDIA VLM endpoint generates textual descriptions and attributes
4. **Document Creation**: Documents are created combining:
   - Alert metadata (title, module, date, camera)
   - VLM-generated descriptions
   - Extracted attributes
5. **Indexing**: Documents are embedded and stored in ChromaDB vector store
6. **Retrieval**: Natural language queries are embedded and matched against stored documents

## Troubleshooting

**Index not found error:**
- Make sure you've built the index first with `--mode build`

**VLM endpoint errors:**
- Check your `VALIDATOR_API_KEY` is set correctly
- Verify the VLM endpoint URL is accessible
- Some images may fail to process - the system will continue with others

**Database connection errors:**
- Verify database credentials in `.env`
- Check network connectivity to database

**OpenAI API errors:**
- Ensure `OPENAI_API_KEY` is set
- Check your API quota

## Performance Tips

- Start with `--limit 50` to test the system
- The VLM endpoint can be slow - consider processing in batches
- The vector store persists in `./chroma_db` - you don't need to rebuild every time
- Use `--top-k` to control how many results to return

