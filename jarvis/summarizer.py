from datetime import datetime, timedelta
from jarvis.memory import Memory
from jarvis.chat import JarvisChat
from jarvis.pipeline import EmbeddingPipeline

class DailySummarizer:
    def __init__(self):
        self.memory = Memory()
        self.chat = JarvisChat()
        self.pipeline = EmbeddingPipeline()

    def _format_entries_for_prompt(self, entries):
        """Convert activity entries into a readable list for the LLM."""
        if not entries:
            return "No activity recorded."

        lines = []
        for entry in entries:
            app = entry.get("app_name", "unknown")
            title = entry.get("window_title", "")
            project = entry.get("project", "")
            duration = entry.get("duration_sec", 0)

            line = f"- {app}"
            if project:
                line += f" ({project})"
            if title:
                line += f": {title}"
            if duration:
                line += f" [{duration}s]"
            lines.append(line)

        return "\n".join(lines)

    def summarize_day(self, date_str=None):
        """
        Generate and store a summary for a given date.
        Defaults to today if no date given.
        """
        if date_str is None:
            date_str = datetime.now().strftime("%Y-%m-%d")

        # Check if summary already exists
        existing = self.memory.get_session_summary(date_str)
        if existing:
            print(f"[Summarizer] Summary for {date_str} already exists.")
            return existing["summary"]

        # Get all activity for that day
        entries = self.memory.get_activity_by_date(date_str)

        if not entries:
            print(f"[Summarizer] No activity found for {date_str}.")
            return None

        # Calculate total time
        total_seconds = sum(e.get("duration_sec", 0) for e in entries)

        # Format entries for prompt
        activity_text = self._format_entries_for_prompt(entries)

        # Ask LLM to summarize
        prompt = (
            f"Here is a log of computer activity for {date_str}:\n\n"
            f"{activity_text}\n\n"
            f"Write a concise 2-3 sentence summary of what the user worked on today. "
            f"Focus on projects, tasks, and topics. Be specific. "
            f"Do not include filler phrases like 'The user' repeatedly. "
            f"Write in past tense."
        )

        print(f"[Summarizer] Generating summary for {date_str} ({len(entries)} entries)...")
        summary = self.chat.chat(prompt)

        # Store in database
        self.memory.save_session_summary(date_str, summary, total_seconds)

        # Also embed the summary so it's searchable
        summary_embed_id = f"summary_{date_str}"
        embed_text = f"Daily summary for {date_str}: {summary}"
        self.pipeline.embedder.add_entry(summary_embed_id, embed_text)

        print(f"[Summarizer] Summary saved for {date_str}.")
        return summary

    def summarize_yesterday(self):
        """Convenience method to summarize yesterday."""
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        return self.summarize_day(yesterday)

    def get_recent_summaries(self, days=7):
        """Get summaries for the last N days."""
        summaries = []
        for i in range(days):
            date = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            summary = self.memory.get_session_summary(date)
            if summary:
                summaries.append(summary)
        return summaries

    def get_week_overview(self):
        """Build a multi-day context string from recent summaries."""
        summaries = self.get_recent_summaries(7)

        if not summaries:
            return None

        lines = ["Activity summaries from the last 7 days:"]
        for s in summaries:
            lines.append(f"  {s['date']}: {s['summary']}")

        return "\n".join(lines)