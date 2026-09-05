"""
Intent Classifier for Jarvis Core.

Uses a local LLM (via Ollama) to classify user messages into
actionable tool calls. Returns structured JSON with tool name
and arguments. Falls back to 'chat' on any parse or LLM failure.
"""

import json
import ollama
from jarvis.config import get
from jarvis.logger import setup_logger

logger = setup_logger("jarvis.intent")

# All tools the dispatcher can handle
AVAILABLE_TOOLS = [
    "launch_workspace",
    "create_workspace",
    "capture_snapshot",
    "restore_snapshot",
    "open_application",
    "open_file",
    "open_url",
    "get_system_info",
    "resume_project",
    "chat",
]

# Description of each tool for the LLM prompt
TOOL_DESCRIPTIONS = {
    "launch_workspace": "Launch all apps in a saved workspace. Args: {\"name\": \"workspace_name\"}",
    "create_workspace": "Create a new workspace with apps. Args: {\"name\": \"workspace_name\", \"apps\": [\"app1\", \"app2\"]}",
    "capture_snapshot": "Save a snapshot of currently open windows for a workspace. Args: {\"workspace_name\": \"name\"}",
    "restore_snapshot": "Restore a workspace from its last saved snapshot. Args: {\"workspace_name\": \"name\"}",
    "open_application": "Open a specific application. Args: {\"app_name\": \"name_or_path\"}",
    "open_file": "Open a file with its default application. Args: {\"file_path\": \"path/to/file\"}",
    "open_url": "Open a URL in the browser. Args: {\"url\": \"https://...\"}",
    "get_system_info": "Get system resource usage (CPU, RAM, disk, top processes). Args: {}",
    "resume_project": "Resume working on a project — restores workspace, opens files. Args: {\"project_name\": \"name\"}",
    "chat": "Normal conversation — no action needed, just reply. Args: {}",
}


class IntentClassifier:
    """
    Classifies user messages into tool calls using a local LLM.

    Uses a separate Ollama call with a structured JSON prompt to determine
    which tool (if any) should handle the user's request. Falls back to
    'chat' on any failure to ensure the conversation never breaks.
    """

    def __init__(self):
        self.model = get("model", "llama3.2")

    def _build_classification_prompt(self, user_message, available_workspaces=None):
        """Build the prompt that asks the LLM to classify the intent."""
        tools_section = "\n".join(
            f"  - {name}: {desc}"
            for name, desc in TOOL_DESCRIPTIONS.items()
        )

        workspace_section = ""
        if available_workspaces:
            ws_names = ", ".join(available_workspaces)
            workspace_section = f"\nAvailable workspaces: {ws_names}\n"

        return (
            "You are an intent classifier for a local AI assistant called Jarvis.\n"
            "Your job is to decide which tool should handle the user's message.\n\n"
            f"Available tools:\n{tools_section}\n"
            f"{workspace_section}\n"
            "RULES:\n"
            "- Respond with ONLY valid JSON, no explanation.\n"
            "- Format: {\"tool\": \"tool_name\", \"arguments\": {...}}\n"
            "- If the user is just chatting, asking questions, or you're unsure, use \"chat\".\n"
            "- If the user mentions resuming, continuing, or getting back to a project, use \"resume_project\".\n"
            "- If the user asks about system performance, CPU, RAM, or why their PC is slow, use \"get_system_info\".\n"
            "- Extract relevant arguments from the message.\n\n"
            f"User message: \"{user_message}\"\n\n"
            "JSON response:"
        )

    def classify(self, user_message, available_workspaces=None):
        """
        Classify a user message into a tool call.

        Args:
            user_message: The raw user input string.
            available_workspaces: Optional list of workspace names for context.

        Returns:
            dict with 'tool' (str) and 'arguments' (dict) keys.
            Falls back to {"tool": "chat", "arguments": {}} on any failure.
        """
        try:
            prompt = self._build_classification_prompt(
                user_message, available_workspaces
            )

            response = ollama.chat(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                options={"temperature": 0.1},  # Low temp for deterministic classification
            )

            raw_text = response["message"]["content"].strip()
            logger.debug(f"Intent raw response: {raw_text}")

            # Parse JSON from the response
            result = self._parse_json_response(raw_text)

            # Validate the tool name
            if result.get("tool") not in AVAILABLE_TOOLS:
                logger.warning(
                    f"Unknown tool '{result.get('tool')}', falling back to chat"
                )
                return {"tool": "chat", "arguments": {}}

            # Ensure arguments is a dict
            if not isinstance(result.get("arguments"), dict):
                result["arguments"] = {}

            logger.info(
                f"Classified intent: tool={result['tool']}, "
                f"args={result['arguments']}"
            )
            return result

        except Exception as e:
            logger.error(f"Intent classification failed: {e}")
            return {"tool": "chat", "arguments": {}}

    def _parse_json_response(self, raw_text):
        """
        Extract and parse JSON from the LLM response.

        Handles cases where the LLM wraps JSON in markdown code blocks
        or includes extra text before/after the JSON.
        """
        # Try direct parse first
        try:
            return json.loads(raw_text)
        except json.JSONDecodeError:
            pass

        # Try to extract JSON from markdown code block
        if "```" in raw_text:
            # Find content between ``` markers
            parts = raw_text.split("```")
            for part in parts:
                clean = part.strip()
                # Remove language identifier like 'json'
                if clean.startswith("json"):
                    clean = clean[4:].strip()
                try:
                    return json.loads(clean)
                except json.JSONDecodeError:
                    continue

        # Try to find JSON object in the text
        start = raw_text.find("{")
        end = raw_text.rfind("}") + 1
        if start != -1 and end > start:
            try:
                return json.loads(raw_text[start:end])
            except json.JSONDecodeError:
                pass

        # Give up — return chat fallback
        logger.warning(f"Could not parse JSON from: {raw_text[:100]}")
        return {"tool": "chat", "arguments": {}}
