import os
from datetime import datetime
from jarvis.memory import Memory

class ProjectManager:
    def __init__(self):
        self.memory = Memory()

    def process_activity(self, app_name, window_title, project_name, duration_sec, path=None):
        """
        Called whenever activity is logged.
        Updates project registry and extracts file information.
        """
        if not project_name:
            return

        # Update the project record
        self.memory.upsert_project(project_name, path=path, duration_sec=duration_sec)

        # Extract filename from window title if it's a code editor
        if app_name in ["Code", "code"] and window_title:
            filename = self._extract_filename(window_title)
            if filename:
                self.memory.upsert_project_file(project_name, filename)

    def _extract_filename(self, window_title):
        """
        Extract just the filename from a VS Code window title.
        'chat.py - jarvis-core - Visual Studio Code' → 'chat.py'
        '● memory.py - jarvis-core - Visual Studio Code' → 'memory.py'
        """
        if not window_title:
            return None

        # Remove unsaved indicator and VS Code suffix
        clean = window_title.replace("●", "").strip()
        clean = clean.replace(" - Visual Studio Code", "").strip()

        parts = clean.split(" - ")
        if parts:
            filename = parts[0].strip()
            # Make sure it looks like a file (has an extension)
            if "." in filename and len(filename) < 50:
                return filename

        return None

    def get_current_project_context(self):
        """
        Build a context string about the user's projects
        for injection into the LLM prompt.
        """
        projects = self.memory.get_all_projects()

        if not projects:
            return None

        lines = ["Known projects:"]
        for p in projects[:5]:  # top 5 most recent
            line = f"  - {p['name']}"
            if p.get("total_seconds"):
                hours = p["total_seconds"] // 3600
                minutes = (p["total_seconds"] % 3600) // 60
                if hours > 0:
                    line += f" ({hours}h {minutes}m total)"
                else:
                    line += f" ({minutes}m total)"
            if p.get("last_active"):
                line += f", last active: {p['last_active'][:10]}"
            lines.append(line)

        return "\n".join(lines)

    def get_project_summary(self, project_name):
        """Get a detailed summary of a specific project."""
        project = self.memory.get_project(project_name)
        if not project:
            return f"No project named '{project_name}' found."

        files = self.memory.get_project_files(project_name, limit=10)

        lines = [
            f"Project: {project['name']}",
            f"First seen: {project['first_seen'][:10]}",
            f"Last active: {project['last_active'][:10]}",
            f"Total time: {project['total_seconds'] // 60} minutes",
        ]

        if files:
            lines.append("Files worked on:")
            for f in files:
                lines.append(f"  - {f['filename']} (seen {f['times_seen']}x)")

        return "\n".join(lines)

    def list_projects(self):
        """Return all projects as a formatted string."""
        projects = self.memory.get_all_projects()

        if not projects:
            return "No projects tracked yet."

        lines = []
        for p in projects:
            total_min = p.get("total_seconds", 0) // 60
            lines.append(f"{p['name']:30} | {total_min:5}min | last active: {p['last_active'][:10]}")

        return "\n".join(lines)