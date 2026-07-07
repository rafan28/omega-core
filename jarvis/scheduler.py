from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime

class JarvisScheduler:
    def __init__(self):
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

    def start(self):
        self.scheduler.start()
        print("[Scheduler] Started.")

    def stop(self):
        self.scheduler.shutdown()
        print("[Scheduler] Stopped.")