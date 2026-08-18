import time
from datetime import datetime
from jarvis.memory import Memory
from jarvis.actions import (
    open_application, get_open_windows, action_logger
)

# Map common app names to their executables
APP_EXECUTABLES = {
    "vs code": "code",
    "vscode": "code",
    "code": "code",
    "chrome": "chrome",
    "brave": "brave",
    "firefox": "firefox",
    "discord": "discord",
    "spotify": "spotify",
    "notepad": "notepad",
    "terminal": "wt",
    "windows terminal": "wt",
    "explorer": "explorer",
    "steam": "steam",
    "obsidian": "obsidian",
    "slack": "slack",
}


class WorkspaceManager:
    def __init__(self):
        self.memory = Memory()

    def create_workspace(self, name, description=None, apps=None):
        """
        Create a new workspace with optional app list.
        
        Args:
            name: workspace name (e.g. 'coding', 'gaming')
            description: optional description
            apps: list of app names to include
        
        Returns:
            dict with success status
        """
        success = self.memory.create_workspace(name, description)
        if not success:
            return {"success": False, "error": f"Workspace '{name}' already exists."}

        if apps:
            for i, app in enumerate(apps):
                executable = APP_EXECUTABLES.get(app.lower(), app)
                self.memory.add_app_to_workspace(
                    name, app, executable_path=executable, launch_order=i
                )

        action_logger.info(f"Created workspace: {name}")
        return {
            "success": True,
            "workspace": name,
            "apps": apps or []
        }

    def launch_workspace(self, name, delay_between_apps=1.5):
        """
        Launch all applications in a workspace.
        
        Args:
            name: workspace name to launch
            delay_between_apps: seconds between launching each app
        
        Returns:
            dict with launch results
        """
        workspace = self.memory.get_workspace(name)
        if not workspace:
            return {"success": False, "error": f"Workspace '{name}' not found."}

        apps = self.memory.get_workspace_apps(name)
        if not apps:
            return {"success": False, "error": f"Workspace '{name}' has no apps configured."}

        print(f"\n[Jarvis] Launching workspace: {name}")
        results = []

        for app in apps:
            executable = app.get("executable_path") or app["app_name"]
            print(f"  Opening {app['app_name']}...")
            result = open_application(executable)
            results.append(result)
            time.sleep(delay_between_apps)

        self.memory.update_workspace_used(name)
        action_logger.info(f"Launched workspace: {name} ({len(apps)} apps)")

        return {
            "success": True,
            "workspace": name,
            "apps_launched": len(apps),
            "results": results
        }

    def capture_snapshot(self, workspace_name):
        """
        Capture the current open windows as a snapshot
        for the given workspace.
        """
        windows = get_open_windows()

        # Filter to meaningful windows
        snapshot = {
            "captured_at": datetime.now().isoformat(),
            "windows": [
                {
                    "app": w["app"],
                    "title": w["title"],
                    "exe": w.get("exe", "")
                }
                for w in windows
                if w["app"] not in ["SearchHost", "TextInputHost",
                                     "ShellExperienceHost", "StartMenuExperienceHost"]
            ]
        }

        self.memory.save_workspace_snapshot(workspace_name, snapshot)
        action_logger.info(
            f"Captured snapshot for workspace '{workspace_name}': "
            f"{len(snapshot['windows'])} windows"
        )

        return {
            "success": True,
            "workspace": workspace_name,
            "windows_captured": len(snapshot["windows"]),
            "snapshot": snapshot
        }

    def restore_from_snapshot(self, workspace_name, delay=1.5):
        """
        Restore the environment from the latest snapshot
        of a workspace.
        """
        snapshot = self.memory.get_latest_snapshot(workspace_name)
        if not snapshot:
            return {
                "success": False,
                "error": f"No snapshot found for workspace '{workspace_name}'."
            }

        windows = snapshot["snapshot_data"].get("windows", [])
        print(f"\n[Jarvis] Restoring workspace '{workspace_name}' "
              f"from snapshot ({len(windows)} windows)...")

        results = []
        seen_apps = set()

        for window in windows:
            app = window["app"]
            if app in seen_apps:
                continue  # Don't open the same app twice
            seen_apps.add(app)

            exe = window.get("exe") or APP_EXECUTABLES.get(app.lower(), app)
            print(f"  Restoring {app}...")
            result = open_application(exe)
            results.append(result)
            time.sleep(delay)

        return {
            "success": True,
            "workspace": workspace_name,
            "restored": len(seen_apps),
            "results": results
        }

    def list_workspaces(self):
        """List all workspaces with their details."""
        workspaces = self.memory.get_all_workspaces()
        result = []
        for ws in workspaces:
            apps = self.memory.get_workspace_apps(ws["name"])
            result.append({
                **ws,
                "app_count": len(apps),
                "apps": [a["app_name"] for a in apps]
            })
        return result

    def delete_workspace(self, name):
        """Delete a workspace."""
        workspace = self.memory.get_workspace(name)
        if not workspace:
            return {"success": False, "error": f"Workspace '{name}' not found."}
        self.memory.delete_workspace(name)
        return {"success": True, "workspace": name, "message": "Workspace deleted."}