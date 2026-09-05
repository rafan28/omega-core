"""
Summarizer for Jarvis Core.

Generates daily and weekly summaries from activity data using the LLM.
Also extracts learning concepts (tools, technologies, skills) from
daily summaries for awareness tracking.
"""

from datetime import datetime, timedelta
from jarvis.memory import Memory
from jarvis.chat import JarvisChat
from jarvis.pipeline import EmbeddingPipeline
from jarvis.logger import setup_logger

logger = setup_logger("jarvis.summarizer")


class DailySummarizer:
    """
    Generates LLM-powered summaries of user activity.

    Supports daily summaries, weekly rollups, and learning concept
    extraction from activity patterns.
    """

    def __init__(self, pipeline=None):
        self.memory = Memory()
        self.chat = JarvisChat()
        # Use shared pipeline if provided, otherwise create own
        if pipeline:
            self.pipeline = pipeline
        else:
            from jarvis.pipeline import EmbeddingPipeline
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
        Generate and store a daily summary for the given date.

        After generating the summary, also extracts learning concepts
        via a second LLM call.

        Args:
            date_str: Date to summarize (YYYY-MM-DD). Defaults to today.

        Returns:
            The summary string, or None if no activity found.
        """
        if date_str is None:
            date_str = datetime.now().strftime("%Y-%m-%d")

        existing = self.memory.get_session_summary(date_str)
        if existing:
            logger.info(f"Summary for {date_str} already exists.")
            return existing["summary"]

        entries = self.memory.get_activity_by_date(date_str)
        if not entries:
            logger.info(f"No activity found for {date_str}.")
            return None

        total_seconds = sum(e.get("duration_sec", 0) for e in entries)
        activity_text = self._format_entries_for_prompt(entries)

        prompt = (
            f"Here is a log of computer activity for {date_str}:\n\n"
            f"{activity_text}\n\n"
            f"Write a concise 2-3 sentence summary of what the user worked on today. "
            f"Focus on projects, tasks, and topics. Be specific. "
            f"Do not include filler phrases like 'The user' repeatedly. "
            f"Write in past tense."
        )

        logger.info(f"Generating summary for {date_str} ({len(entries)} entries)...")

        try:
            summary = self.chat.chat(prompt)
        except Exception as e:
            logger.error(f"LLM error during summarize: {e}")
            return None

        # Guard: don't store empty summaries
        if not summary or not summary.strip():
            logger.warning("LLM returned empty summary, skipping.")
            return None

        summary = summary.strip()
        self.memory.save_session_summary(date_str, summary, total_seconds)

        summary_embed_id = f"summary_{date_str}"
        embed_text = f"Daily summary for {date_str}: {summary}"
        self.pipeline.embedder.add_entry(summary_embed_id, embed_text)

        logger.info(f"Summary saved for {date_str}.")

        # Extract learning concepts (non-blocking)
        try:
            self.extract_learning_concepts(date_str, summary, activity_text)
        except Exception as e:
            logger.warning(f"Concept extraction failed: {e}")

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

    def generate_weekly_summary(self):
        """
        Generate a weekly summary from the last 7 daily summaries.

        Combines daily summaries into a single weekly rollup and stores
        it in the weekly_summaries table. Weekly summaries are kept
        indefinitely.

        Returns:
            The weekly summary string, or None if insufficient data.
        """
        today = datetime.now()
        week_end = today.strftime("%Y-%m-%d")
        week_start = (today - timedelta(days=7)).strftime("%Y-%m-%d")

        daily_summaries = self.get_recent_summaries(7)
        if not daily_summaries:
            logger.info("No daily summaries found for weekly rollup.")
            return None

        summaries_text = "\n".join(
            f"- {s['date']}: {s['summary']}" for s in daily_summaries
        )

        prompt = (
            f"Here are daily activity summaries from {week_start} to {week_end}:\n\n"
            f"{summaries_text}\n\n"
            f"Write a concise 3-4 sentence weekly summary that captures the major "
            f"themes, projects, and accomplishments of the week. Be specific about "
            f"what was achieved. Write in past tense."
        )

        logger.info(f"Generating weekly summary ({week_start} to {week_end})...")

        try:
            summary = self.chat.chat(prompt)
        except Exception as e:
            logger.error(f"LLM error during weekly summary: {e}")
            return None

        if not summary or not summary.strip():
            logger.warning("LLM returned empty weekly summary.")
            return None

        summary = summary.strip()
        self.memory.save_weekly_summary(week_start, week_end, summary)

        # Embed the weekly summary
        embed_id = f"weekly_{week_start}_{week_end}"
        embed_text = f"Weekly summary ({week_start} to {week_end}): {summary}"
        self.pipeline.embedder.add_entry(embed_id, embed_text)

        logger.info(f"Weekly summary saved: {week_start} to {week_end}")
        return summary

    def extract_learning_concepts(self, date_str, summary, activity_text=None):
        """
        Extract technical concepts and tools from a daily summary.

        Makes a second LLM call after daily summary generation to identify
        what the user worked with. Stores concepts in the concepts table
        for awareness tracking.

        Args:
            date_str: The date of the summary.
            summary: The daily summary text.
            activity_text: Optional raw activity text for more context.

        Returns:
            List of concept strings extracted.
        """
        context = f"Daily summary: {summary}"
        if activity_text:
            context += f"\n\nRaw activity:\n{activity_text}"

        prompt = (
            f"Based on this computer activity for {date_str}:\n\n"
            f"{context}\n\n"
            f"List the technical concepts, tools, programming languages, "
            f"frameworks, or skills the user worked with today. "
            f"Return ONLY a JSON array of strings, nothing else.\n"
            f"Example: [\"Python\", \"FastAPI\", \"SQLite\", \"git\"]\n"
            f"JSON array:"
        )

        try:
            response = self.chat.chat(prompt)
            # Parse the JSON array from the response
            import json
            concepts = self._parse_concepts(response)

            for concept in concepts:
                self.memory.save_concept(date_str, concept, summary[:200])

            logger.info(f"Extracted {len(concepts)} concepts for {date_str}: {concepts}")
            return concepts

        except Exception as e:
            logger.warning(f"Concept extraction failed for {date_str}: {e}")
            return []

    def _parse_concepts(self, response_text):
        """Parse a JSON array of concepts from the LLM response."""
        import json

        text = response_text.strip()

        # Direct JSON parse
        try:
            result = json.loads(text)
            if isinstance(result, list):
                return [str(c).strip() for c in result if c]
        except json.JSONDecodeError:
            pass

        # Try to extract from markdown code block
        if "```" in text:
            parts = text.split("```")
            for part in parts:
                clean = part.strip()
                if clean.startswith("json"):
                    clean = clean[4:].strip()
                try:
                    result = json.loads(clean)
                    if isinstance(result, list):
                        return [str(c).strip() for c in result if c]
                except json.JSONDecodeError:
                    continue

        # Try to find array in text
        start = text.find("[")
        end = text.rfind("]") + 1
        if start != -1 and end > start:
            try:
                result = json.loads(text[start:end])
                if isinstance(result, list):
                    return [str(c).strip() for c in result if c]
            except json.JSONDecodeError:
                pass

        logger.warning(f"Could not parse concepts from: {text[:100]}")
        return []