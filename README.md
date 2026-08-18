# Jarvis Core

A local AI operating layer for Windows that understands what you're working on, 
remembers your activity, and helps you continue, search, and automate tasks 
using natural language.

## Current Status

**Phase 3 complete** — FastAPI backend fully built.

- [x] Local LLM via Ollama (streaming, multi-turn)
- [x] Real-time Windows activity tracking
- [x] SQLite activity log with project detection
- [x] Semantic embeddings (sentence-transformers)
- [x] Vector search via FAISS
- [x] RAG pipeline — LLM answers from activity history
- [x] Daily AI-generated summaries
- [x] Project registry with file tracking
- [x] FastAPI REST API with 15+ endpoints
- [x] Request logging, rate limiting, API key auth
- [ ] Action engine + workspaces (Days 23-27)
- [ ] Docker + portfolio polish (Days 28-30)

## Setup

1. Install [Ollama](https://ollama.com) and pull a model:
ollama pull llama3.2

2. Clone and set up environment:
git clone https://github.com/YOUR_USERNAME/jarvis-core
cd jarvis-core
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

3. Run Jarvis:
python main.py

## Commands

| Command | Description |
|---------|-------------|
| `embed` | Index recent activity for semantic search |
| `search <query>` | Semantic search over activity history |
| `recent` | Show last 5 activity entries |
| `projects` | List all tracked projects |
| `project <name>` | Detailed view of a specific project |
| `summarize` | Generate today's AI summary |
| `summaries` | Show last 7 days of summaries |
| `status` | Show tracker status |
| `tokens` | Show context window usage |

## Architecture

See [notes/architecture.md](notes/architecture.md) for full system diagram.

## Tech Stack

Python · Ollama · llama3.2 · SQLite · FAISS · sentence-transformers · 
APScheduler · pywin32 · psutil · pytest