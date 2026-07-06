from datetime import date
from turtle import title

from jarvis.memory import Memory
from jarvis.embedder import Embedder

class EmbeddingPipeline:
    def __init__(self):
        self.memory = Memory()
        self.embedder = Embedder()

    def _build_text_for_entry(self, entry):
        """Convert an activity log entry into natural language for better embeddings."""
        app = entry.get("app_name", "")
        title = entry.get("window_title", "")
        project = entry.get("project", "")
        date = entry.get("timestamp", "")[:10]

        # Normalize app names to natural language
        app_descriptions = {
        "Code": "writing code in VS Code",
        "code": "writing code in VS Code", 
        "VS Code": "writing code in VS Code",
        "chrome": "browsing the web in Chrome",
        "Chrome": "browsing the web in Chrome",
        "WindowsTerminal": "using the terminal",
        "powershell": "using PowerShell terminal",
        "Obsidian": "writing notes in Obsidian",
        "Discord": "chatting on Discord",
        }

        app_desc = app_descriptions.get(app, f"using {app}")

        parts = [app_desc]

        if title:
            clean_title = title.replace(" - Visual Studio Code", "").strip()
            clean_title = clean_title.replace("●", "").strip()  # remove unsaved indicator
            parts.append(f"working on {clean_title}")

        if project and project != "Visual Studio Code":
            parts.append(f"in project {project}")

        if date:
            parts.append(f"on {date}")

        return ". ".join(parts)

    def embed_recent(self, limit=50):
        """Embed the most recent N activity entries that haven't been embedded yet."""
        entries = self.memory.get_recent_activity(limit=limit)
        embedded_count = 0

        for entry in entries:
            text = self._build_text_for_entry(entry)
            if text:
                self.embedder.add_entry(entry["id"], text)
                embedded_count += 1

        print(f"[Pipeline] Embedded {embedded_count} entries. Index size: {self.embedder.get_index_size()}")
        return embedded_count

    def embed_all(self):
        """Embed everything in the activity log."""
        return self.embed_recent(limit=10000)

    def search(self, query, top_k=5):
        """Search activity history semantically."""
        results = self.embedder.search(query, top_k=top_k)
        
        # Enrich results with full data from SQLite
        enriched = []
        for result in results:
            enriched.append({
                "score": round(result["score"], 3),
                "text": result["text"],
                "activity_id": result["id"]
            })
        
        return enriched