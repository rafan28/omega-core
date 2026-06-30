from jarvis.memory import Memory
from jarvis.embedder import Embedder

class EmbeddingPipeline:
    def __init__(self):
        self.memory = Memory()
        self.embedder = Embedder()

    def _build_text_for_entry(self, entry):
        """Convert an activity log entry into a single string to embed."""
        parts = []

        if entry.get("app_name"):
            parts.append(f"App: {entry['app_name']}")
        if entry.get("window_title"):
            parts.append(f"Window: {entry['window_title']}")
        if entry.get("project"):
            parts.append(f"Project: {entry['project']}")
        if entry.get("timestamp"):
            # just the date part
            parts.append(f"Date: {entry['timestamp'][:10]}")

        return " | ".join(parts)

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