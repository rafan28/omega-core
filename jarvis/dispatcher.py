"""
Action Dispatcher for Jarvis Core.

Routes classified intents to their appropriate handlers. The flagship
feature is Resume Mode (_handle_resume_project), which intelligently
restores a user's working environment by searching memory, snapshots,
workspaces, and falling back gracefully.
"""

from jarvis.intent import IntentClassifier
from jarvis.memory import Memory
from jarvis.workspaces import WorkspaceManager
from jarvis.pipeline import EmbeddingPipeline
from jarvis.actions import (
    open_application, open_file, open_url, get_system_info, get_open_windows
)
from jarvis.logger import setup_logger

logger = setup_logger("jarvis.dispatcher")


class ActionDispatcher:
    """
    Dispatches user messages to the appropriate tool handler.

    Flow:
    1. Classify intent via IntentClassifier (LLM-based)
    2. Route to the matching handler method
    3. Return a structured result dict

    The result dict always contains:
        - action_taken (bool): whether an action was performed
        - tool (str): the tool that was invoked
        - message (str): human-readable description of what happened
        - result (dict): raw result from the handler
    """

    def __init__(self, memory=None, workspace_manager=None, pipeline=None):
        self.classifier = IntentClassifier()
        self.memory = memory or Memory()
        self.workspace_manager = workspace_manager or WorkspaceManager()
        self.pipeline = pipeline or EmbeddingPipeline()

        # Map tool names to handler methods
        self._handlers = {
            "launch_workspace": self._handle_launch_workspace,
            "create_workspace": self._handle_create_workspace,
            "capture_snapshot": self._handle_capture_snapshot,
            "restore_snapshot": self._handle_restore_snapshot,
            "open_application": self._handle_open_application,
            "open_file": self._handle_open_file,
            "open_url": self._handle_open_url,
            "get_system_info": self._handle_get_system_info,
            "resume_project": self._handle_resume_project,
        }

    def dispatch(self, user_message):
        """
        Classify and dispatch a user message to the appropriate handler.

        Args:
            user_message: The raw user input string.

        Returns:
            dict with action_taken, tool, message, and result keys.
        """
        try:
            # Get available workspaces for context
            workspaces = self.workspace_manager.list_workspaces()
            workspace_names = [ws["name"] for ws in workspaces]

            # Classify the intent
            intent = self.classifier.classify(user_message, workspace_names)
            tool = intent["tool"]
            args = intent.get("arguments", {})

            logger.info(f"Dispatching: tool={tool}, args={args}")

            # If it's a chat intent, no action needed
            if tool == "chat":
                return {
                    "action_taken": False,
                    "tool": "chat",
                    "message": "",
                    "result": {},
                }

            # Route to the handler
            handler = self._handlers.get(tool)
            if not handler:
                logger.warning(f"No handler for tool: {tool}")
                return {
                    "action_taken": False,
                    "tool": tool,
                    "message": f"Unknown tool: {tool}",
                    "result": {},
                }

            result = handler(args)
            return result

        except Exception as e:
            logger.error(f"Dispatch failed: {e}")
            return {
                "action_taken": False,
                "tool": "error",
                "message": f"Dispatch error: {str(e)}",
                "result": {"error": str(e)},
            }

    # ─── Handler Methods ──────────────────────────────────────────

    def _handle_launch_workspace(self, args):
        """Launch all apps in a saved workspace."""
        name = args.get("name", "")
        if not name:
            return {
                "action_taken": False,
                "tool": "launch_workspace",
                "message": "No workspace name provided.",
                "result": {},
            }

        result = self.workspace_manager.launch_workspace(name)
        success = result.get("success", False)

        return {
            "action_taken": success,
            "tool": "launch_workspace",
            "message": (
                f"Launched workspace '{name}' with {result.get('apps_launched', 0)} apps."
                if success
                else f"Failed to launch workspace: {result.get('error', 'unknown error')}"
            ),
            "result": result,
        }

    def _handle_create_workspace(self, args):
        """Create a new workspace with optional app list."""
        name = args.get("name", "")
        apps = args.get("apps", [])

        if not name:
            return {
                "action_taken": False,
                "tool": "create_workspace",
                "message": "No workspace name provided.",
                "result": {},
            }

        result = self.workspace_manager.create_workspace(
            name=name, apps=apps
        )
        success = result.get("success", False)

        return {
            "action_taken": success,
            "tool": "create_workspace",
            "message": (
                f"Created workspace '{name}' with apps: {', '.join(apps)}"
                if success
                else f"Failed: {result.get('error', 'unknown error')}"
            ),
            "result": result,
        }

    def _handle_capture_snapshot(self, args):
        """Capture current open windows as a workspace snapshot."""
        workspace_name = args.get("workspace_name", args.get("name", ""))

        if not workspace_name:
            return {
                "action_taken": False,
                "tool": "capture_snapshot",
                "message": "No workspace name provided for snapshot.",
                "result": {},
            }

        result = self.workspace_manager.capture_snapshot(workspace_name)
        success = result.get("success", False)

        return {
            "action_taken": success,
            "tool": "capture_snapshot",
            "message": (
                f"Captured snapshot for '{workspace_name}': "
                f"{result.get('windows_captured', 0)} windows saved."
                if success
                else f"Failed: {result.get('error', 'unknown error')}"
            ),
            "result": result,
        }

    def _handle_restore_snapshot(self, args):
        """Restore a workspace from its latest snapshot."""
        workspace_name = args.get("workspace_name", args.get("name", ""))

        if not workspace_name:
            return {
                "action_taken": False,
                "tool": "restore_snapshot",
                "message": "No workspace name provided.",
                "result": {},
            }

        result = self.workspace_manager.restore_from_snapshot(workspace_name)
        success = result.get("success", False)

        return {
            "action_taken": success,
            "tool": "restore_snapshot",
            "message": (
                f"Restored workspace '{workspace_name}': "
                f"{result.get('restored', 0)} apps restored."
                if success
                else f"Failed: {result.get('error', 'unknown error')}"
            ),
            "result": result,
        }

    def _handle_open_application(self, args):
        """Open a specific application."""
        app_name = args.get("app_name", args.get("name", ""))

        if not app_name:
            return {
                "action_taken": False,
                "tool": "open_application",
                "message": "No application name provided.",
                "result": {},
            }

        result = open_application(app_name)
        success = result.get("success", False)

        return {
            "action_taken": success,
            "tool": "open_application",
            "message": (
                f"Opened {app_name}."
                if success
                else f"Failed to open {app_name}: {result.get('error', 'unknown')}"
            ),
            "result": result,
        }

    def _handle_open_file(self, args):
        """Open a file with its default application."""
        file_path = args.get("file_path", args.get("path", ""))

        if not file_path:
            return {
                "action_taken": False,
                "tool": "open_file",
                "message": "No file path provided.",
                "result": {},
            }

        result = open_file(file_path)
        success = result.get("success", False)

        return {
            "action_taken": success,
            "tool": "open_file",
            "message": (
                f"Opened file: {file_path}"
                if success
                else f"Failed: {result.get('error', 'unknown')}"
            ),
            "result": result,
        }

    def _handle_open_url(self, args):
        """Open a URL in the default browser."""
        url = args.get("url", "")

        if not url:
            return {
                "action_taken": False,
                "tool": "open_url",
                "message": "No URL provided.",
                "result": {},
            }

        result = open_url(url)
        success = result.get("success", False)

        return {
            "action_taken": success,
            "tool": "open_url",
            "message": (
                f"Opened URL: {url}"
                if success
                else f"Failed: {result.get('error', 'unknown')}"
            ),
            "result": result,
        }

    def _handle_get_system_info(self, args):
        """Get system resource usage."""
        result = get_system_info()
        success = result.get("success", False)

        if success:
            message = (
                f"System: CPU {result['cpu_percent']}%, "
                f"RAM {result['ram_percent']}% "
                f"({result['ram_used_gb']}GB/{result['ram_total_gb']}GB), "
                f"Disk {result['disk_percent']}%"
            )
        else:
            message = f"Failed to get system info: {result.get('error', 'unknown')}"

        return {
            "action_taken": success,
            "tool": "get_system_info",
            "message": message,
            "result": result,
        }

    def _handle_resume_project(self, args):
        """
        Flagship Resume Mode feature.

        Intelligently restores a project's working environment by trying
        multiple strategies in order:
        1. Search memory for project context
        2. Check for a workspace snapshot → restore it
        3. Fall back to launching a matching workspace
        4. Fall back to opening VS Code
        5. Return what was done as context for the LLM response
        """
        project_name = args.get("project_name", args.get("name", ""))

        if not project_name:
            return {
                "action_taken": False,
                "tool": "resume_project",
                "message": "No project name provided.",
                "result": {},
            }

        logger.info(f"Resume Mode: attempting to resume '{project_name}'")
        actions_taken = []
        context_parts = []

        # Step 1: Search memory for project context
        try:
            project = self.memory.get_project(project_name)
            if project:
                context_parts.append(
                    f"Project '{project_name}' found: "
                    f"last active {project['last_active'][:10]}, "
                    f"{project['total_seconds'] // 60} minutes total."
                )

                # Get recent files
                files = self.memory.get_project_files(project_name, limit=5)
                if files:
                    file_list = ", ".join(f["filename"] for f in files)
                    context_parts.append(f"Recent files: {file_list}")

            # Semantic search for additional context
            search_results = self.pipeline.search(
                f"working on {project_name}", top_k=3
            )
            if search_results:
                context_parts.append("Recent activity related to this project:")
                for r in search_results:
                    context_parts.append(f"  - {r['text']}")

        except Exception as e:
            logger.warning(f"Resume: memory search failed: {e}")

        # Step 2: Check for workspace snapshot → restore it
        try:
            snapshot = self.memory.get_latest_snapshot(project_name)
            if snapshot:
                logger.info(f"Resume: found snapshot for '{project_name}', restoring...")
                restore_result = self.workspace_manager.restore_from_snapshot(
                    project_name
                )
                if restore_result.get("success"):
                    actions_taken.append(
                        f"Restored snapshot: {restore_result.get('restored', 0)} apps"
                    )
                    return {
                        "action_taken": True,
                        "tool": "resume_project",
                        "message": (
                            f"Resumed '{project_name}' from snapshot. "
                            + " | ".join(actions_taken)
                        ),
                        "result": {
                            "project": project_name,
                            "method": "snapshot_restore",
                            "actions": actions_taken,
                            "context": "\n".join(context_parts),
                        },
                    }
        except Exception as e:
            logger.warning(f"Resume: snapshot restore failed: {e}")

        # Step 3: Fall back to workspace launch
        try:
            workspace = self.memory.get_workspace(project_name)
            if workspace:
                logger.info(f"Resume: found workspace '{project_name}', launching...")
                launch_result = self.workspace_manager.launch_workspace(project_name)
                if launch_result.get("success"):
                    actions_taken.append(
                        f"Launched workspace: {launch_result.get('apps_launched', 0)} apps"
                    )
                    return {
                        "action_taken": True,
                        "tool": "resume_project",
                        "message": (
                            f"Resumed '{project_name}' via workspace. "
                            + " | ".join(actions_taken)
                        ),
                        "result": {
                            "project": project_name,
                            "method": "workspace_launch",
                            "actions": actions_taken,
                            "context": "\n".join(context_parts),
                        },
                    }
        except Exception as e:
            logger.warning(f"Resume: workspace launch failed: {e}")

        # Step 4: Fall back to opening VS Code
        try:
            project_data = self.memory.get_project(project_name)
            project_path = project_data.get("path") if project_data else None

            if project_path:
                logger.info(f"Resume: opening VS Code at {project_path}")
                result = open_application("code", args=[project_path])
            else:
                logger.info("Resume: opening VS Code (no project path found)")
                result = open_application("code")

            if result.get("success"):
                actions_taken.append("Opened VS Code")

        except Exception as e:
            logger.warning(f"Resume: VS Code launch failed: {e}")

        # Step 5: Return what was done
        has_actions = len(actions_taken) > 0
        message_parts = []

        if has_actions:
            message_parts.append(
                f"Resumed '{project_name}': " + " | ".join(actions_taken)
            )
        else:
            message_parts.append(
                f"Could not find workspace or snapshot for '{project_name}'. "
                "Opened VS Code as fallback."
            )

        if context_parts:
            message_parts.append("Context: " + " ".join(context_parts[:3]))

        return {
            "action_taken": has_actions,
            "tool": "resume_project",
            "message": " ".join(message_parts),
            "result": {
                "project": project_name,
                "method": "fallback",
                "actions": actions_taken,
                "context": "\n".join(context_parts),
            },
        }
