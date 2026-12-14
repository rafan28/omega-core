"""
Scheduler for Jarvis Core.

Uses APScheduler to run background jobs:
- Daily summary generation (default: 11:30 PM)
- Embedding sync (default: every 15 minutes)
- Weekly memory cleanup (default: Sunday 2 AM)
- Weekly summary generation (default: Sunday 3 AM)
"""

from datetime import datetime


class JarvisScheduler:
    """Manages all background scheduled jobs for Jarvis."""

    def __init__(self):
        from apscheduler.schedulers.background import BackgroundScheduler
        self.scheduler = BackgroundScheduler()
        self._jobs = []

    def schedule_daily_summary(self, summarizer, hour=23, minute=30):
        """
        Schedule the daily summary to run every day at the given time.
        Default: 11:30 PM so it captures the full day.
        """
        def run_summary():
            print(f"[Scheduler] Running daily summary at {datetime.now()}")
            summarizer.summarize_day()

        self.scheduler.add_job(
            run_summary,
            trigger="cron",
            hour=hour,
            minute=minute,
            id="daily_summary"
        )
        self._jobs.append("daily_summary")
        print(f"[Scheduler] Daily summary scheduled at {hour:02d}:{minute:02d}.")

    def schedule_embed_sync(self, pipeline, interval_minutes=15):
        """
        Periodically embed new activity entries so search stays current.
        Runs every N minutes.
        """
        def run_embed():
            pipeline.embed_recent(limit=50)

        self.scheduler.add_job(
            run_embed,
            trigger="interval",
            minutes=interval_minutes,
            id="embed_sync"
        )
        self._jobs.append("embed_sync")
        print(f"[Scheduler] Embed sync scheduled every {interval_minutes} minutes.")

    def schedule_weekly_cleanup(self, retention, hour=2, day_of_week="sun"):
        """
        Schedule weekly memory cleanup.
        Default: Sunday at 2 AM.

        Args:
            retention: MemoryRetention instance.
            hour: Hour to run (24h format).
            day_of_week: Day of the week (e.g. 'sun', 'mon').
        """
        def run_cleanup():
            print(f"[Scheduler] Running weekly cleanup at {datetime.now()}")
            stats = retention.run_cleanup(dry_run=False)
            print(f"[Scheduler] Cleanup done: {stats}")

        self.scheduler.add_job(
            run_cleanup,
            trigger="cron",
            day_of_week=day_of_week,
            hour=hour,
            minute=0,
            id="weekly_cleanup"
        )
        self._jobs.append("weekly_cleanup")
        print(f"[Scheduler] Weekly cleanup scheduled: {day_of_week} at {hour:02d}:00.")

    def schedule_weekly_summary(self, summarizer, hour=3, day_of_week="sun"):
        """
        Schedule weekly summary generation from daily summaries.
        Default: Sunday at 3 AM (after cleanup).

        Args:
            summarizer: DailySummarizer instance.
            hour: Hour to run (24h format).
            day_of_week: Day of the week.
        """
        def run_weekly():
            print(f"[Scheduler] Running weekly summary at {datetime.now()}")
            summarizer.generate_weekly_summary()

        self.scheduler.add_job(
            run_weekly,
            trigger="cron",
            day_of_week=day_of_week,
            hour=hour,
            minute=0,
            id="weekly_summary"
        )
        self._jobs.append("weekly_summary")
        print(f"[Scheduler] Weekly summary scheduled: {day_of_week} at {hour:02d}:00.")

    def start(self):
        """Start the scheduler."""
        self.scheduler.start()
        print("[Scheduler] Started.")

    def stop(self):
        """Stop the scheduler."""
        self.scheduler.shutdown()
        print("[Scheduler] Stopped.")