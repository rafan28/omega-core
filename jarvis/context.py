from jarvis.memory import Memory
from jarvis.pipeline import EmbeddingPipeline
from datetime import datetime, timedelta
from jarvis.summarizer import DailySummarizer

class ContextBuilder:
    def __init__(self):
        self.memory = Memory()
        self.pipeline = EmbeddingPipeline()
        self.summarizer = DailySummarizer()

    def get_relevant_context(self, query, top_k=5):
        """
        Retrieve activity entries relevant to the query using semantic search.
        Returns a formatted string ready to inject into a prompt.
        """
        results = self.pipeline.search(query, top_k=top_k)

        if not results:
            return None

        lines = ["Relevant activity history:"]
        for r in results:
            lines.append(f"  - {r['text']} (relevance: {r['score']})")

        return "\n".join(lines)

    def get_recent_context(self, hours=24):
        """
        Get a summary of recent activity regardless of query.
        Useful for general questions like 'what was I doing today?'
        """
        entries = self.memory.get_recent_activity(limit=20)

        if not entries:
            return None

        lines = [f"Recent activity (last {hours}h):"]
        for entry in entries:
            app = entry.get("app_name", "unknown")
            title = entry.get("window_title", "")
            project = entry.get("project", "")
            duration = entry.get("duration_sec", 0)

            line = f"  - {app}"
            if project:
                line += f" | {project}"
            if title:
                line += f" | {title}"
            if duration:
                line += f" | {duration}s"
            lines.append(line)

        return "\n".join(lines)

    def get_todays_context(self):
        """Get a summary of today's work stats."""
        stats = self.memory.get_todays_summary_stats()
        today = datetime.now().strftime("%Y-%m-%d")

        if not stats or stats.get("total_entries", 0) == 0:
            return f"No activity logged today ({today}) yet."

        return (
            f"Today ({today}): "
            f"{stats['total_entries']} activity entries, "
            f"{stats['total_seconds']}s tracked, "
            f"{stats['unique_apps']} apps, "
            f"{stats['unique_projects']} projects."
        )

    def build_prompt_context(self, user_query):
        """
        Main method — builds full context string for a given user query.
        Combines semantic search results with recent activity.
        """
        parts = []

        # Always include today's stats
        today_ctx = self.get_todays_context()
        if today_ctx:
            parts.append(today_ctx)
        
        week_overview = self.summarizer.get_week_overview()
        if week_overview:
            parts.append(week_overview)

        # Add semantically relevant entries
        relevant = self.get_relevant_context(user_query, top_k=5)
        if relevant:
            parts.append(relevant)

        if not parts:
            return None

        return "\n\n".join(parts)