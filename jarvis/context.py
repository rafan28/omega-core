from jarvis.memory import Memory
from jarvis.pipeline import EmbeddingPipeline
from jarvis.summarizer import DailySummarizer
from jarvis.projects import ProjectManager
from datetime import datetime

class ContextBuilder:
    def __init__(self, pipeline=None):
        self.memory = Memory()
        if pipeline:
            self.pipeline = pipeline
        else:
            from jarvis.pipeline import EmbeddingPipeline
            self.pipeline = EmbeddingPipeline()
        self.summarizer = DailySummarizer(pipeline=self.pipeline)
        self.project_manager = ProjectManager()

    def get_relevant_context(self, query, top_k=5):
        try:
            results = self.pipeline.search(query, top_k=top_k)
            if not results:
                return None
            lines = ["Relevant activity history:"]
            for r in results:
                lines.append(f"  - {r['text']} (relevance: {r['score']})")
            return "\n".join(lines)
        except Exception as e:
            print(f"[Context] Semantic search failed: {e}")
            return None

    def get_recent_context(self, hours=24):
        try:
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
        except Exception as e:
            print(f"[Context] Recent activity failed: {e}")
            return None

    def get_todays_context(self):
        try:
            today = datetime.now().strftime("%Y-%m-%d")
            entries = self.memory.get_activity_by_date(today)
            if not entries:
                recent = self.memory.get_recent_activity(limit=10)
                if recent:
                    last_date = recent[0].get("timestamp", "").split("T")[0]
                    return (
                        f"No activity recorded yet for today ({today}). "
                        f"Latest recorded session was on {last_date}."
                    )
                return f"No activity logged today ({today}) yet."

            # Group and summarize applications and durations
            app_durations = {}
            projects = set()
            for e in entries:
                app = e.get("app_name", "unknown")
                dur = e.get("duration_sec", 0)
                app_durations[app] = app_durations.get(app, 0) + dur
                p = e.get("project")
                if p:
                    projects.add(p)

            top_apps = sorted(app_durations.items(), key=lambda x: -x[1])[:6]
            app_summary = ", ".join(f"{app} ({round(dur/60, 1)} min)" for app, dur in top_apps if dur > 0)

            lines = [
                f"Activity Records for Today ({today}):",
                f"- Recorded entries: {len(entries)}",
                f"- Main applications: {app_summary or 'None tracked'}",
            ]
            if projects:
                lines.append(f"- Active projects: {', '.join(projects)}")

            lines.append("- Recent activity sequence:")
            for e in entries[-10:]:
                title = e.get("window_title", "")
                app = e.get("app_name", "app")
                if title:
                    lines.append(f"  * {app}: {title[:80]}")

            return "\n".join(lines)
        except Exception as e:
            print(f"[Context] Today's stats failed: {e}")
            return None

    def build_prompt_context(self, user_query):
        parts = []

        today_ctx = self.get_todays_context()
        if today_ctx:
            parts.append(today_ctx)

        # Include recent activity entries for work/tasks/summary questions
        q_lower = (user_query or "").lower()
        if any(w in q_lower for w in ("today", "recent", "task", "work", "summarize", "yesterday", "coding", "activity")):
            recent = self.get_recent_context(hours=24)
            if recent:
                parts.append(recent)

        project_ctx = self.project_manager.get_current_project_context()
        if project_ctx:
            parts.append(project_ctx)

        week_overview = self.summarizer.get_week_overview()
        if week_overview:
            parts.append(week_overview)

        relevant = self.get_relevant_context(user_query, top_k=5)
        if relevant:
            parts.append(relevant)

        if not parts:
            return None

        return "\n\n".join(parts)