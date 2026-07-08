# Jarvis Core — Architecture

## System Overview

Jarvis is a local AI operating layer that monitors Windows activity, builds a 
semantic memory of your work, and answers questions about your history using RAG.

## Component Map

main.py
├── ActivityTracker     → polls foreground window every 30s
│   └── ProjectManager  → maintains project registry
├── Memory              → SQLite CRUD operations
├── EmbeddingPipeline   → embeds activity entries into FAISS
│   ├── Embedder        → sentence-transformers + FAISS index
│   └── Memory          → reads entries to embed
├── ContextBuilder      → assembles context for RAG
│   ├── EmbeddingPipeline → semantic search
│   ├── DailySummarizer   → weekly overview
│   └── ProjectManager    → project context
├── JarvisChat          → Ollama LLM wrapper with streaming
├── DailySummarizer     → LLM-generated daily summaries
└── JarvisScheduler     → APScheduler for background jobs

## Data Flow

### Activity Logging
1. Tracker polls active window every 30 seconds
2. On window change: logs entry to SQLite via Memory
3. ProjectManager updates project registry and file tracking

### Semantic Search
1. EmbeddingPipeline reads activity entries from SQLite
2. Converts each to natural language via _build_text_for_entry()
3. Embeds using all-MiniLM-L6-v2 (384 dimensions)
4. Stores in FAISS IndexFlatL2 + metadata.json

### RAG Pipeline
1. User sends a message
2. ContextBuilder retrieves: today's stats + project context + 
   week summaries + top-5 semantic matches
3. Context injected into system prompt
4. LLM generates response with full awareness of user's activity

## Storage

| Store | File | Contents |
|-------|------|----------|
| SQLite | jarvis_memory.db | activity_log, sessions, projects, project_files |
| FAISS | embeddings/faiss.index | 384-dim vectors |
| Metadata | embeddings/metadata.json | id + text for each vector |

## Tech Stack

| Component | Technology |
|-----------|------------|
| LLM | Ollama + llama3.2 |
| Embeddings | sentence-transformers all-MiniLM-L6-v2 |
| Vector Search | FAISS IndexFlatL2 |
| Database | SQLite (built-in Python) |
| Scheduling | APScheduler |
| Windows APIs | pywin32 + psutil |