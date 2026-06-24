# omega Core

A local AI operating layer for Windows that understands what you're working on, remembers your activity, and helps you continue, search, and automate tasks using natural language.

## What it does

- Runs a local LLM via Ollama (no cloud, no API costs)
- Maintains conversation history within a session
- Streaming responses in real time
- Modular architecture built to support memory, actions, and semantic search

## Tech stack

- Python 3.11+
- Ollama (local LLM inference)
- llama3.2 (default model)
- pytest (testing)

## Setup

1. Install [Ollama](https://ollama.com) and pull a model:
    ollama pull llama3.2
2. Clone the repo and set up the environment:
    git clone https://github.com/YOUR_USERNAME/jarvis-core

    cd jarvis-core

    python -m venv venv

    venv\Scripts\activate

    pip install -r requirements.txt
3. Run Jarvis:
    python main.py

## Project structure
jarvis-core/

jarvis/

init.py     # package init

chat.py         # LLM communication layer

config.py       # configuration loader

tests/

test_config.py

test_chat.py

main.py           # entry point

config.json       # model and prompt settings
