"""
Prompts for Omega Core AI layer.

Keeps system prompts for chat and planning in one place so they can be
tuned without touching logic.
"""

CHAT_SYSTEM = (
    "You are Omega, a local AI layer running on the user's Windows machine. "
    "You help them manage work, recall what they were doing, and automate "
    "their computer. Be concise and direct. No fluff. Never claim to have "
    "performed an action unless the system told you it executed successfully."
)

# NOTE: the planner prompt lives in omega/ai/planner.py because it is built
# dynamically from the executor's tool whitelist (PLANNER_SYSTEM there).

FALLBACK_REPLIES = {
    "backend_down": "Cannot reach the Omega backend on localhost:8000. Is run_api.py running?",
    "llm_down": "Local LLM (Ollama) is not responding. Chat and planning need it; search still works.",
}
