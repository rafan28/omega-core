import sqlite3
import os
from datetime import datetime
from jarvis.config import get

# Database lives next to config.json in the project root
DB_PATH = os.path.join(os.path.dirname(__file__), "..", "jarvis_memory.db")

class Memory:
    def __init__(self):
        self.db_path = DB_PATH
        self._init_db()

    def _get_connection(self):
        """Create and return a database connection."""
        conn = sqlite3.connect(self.db_path)
        # This makes rows behave like dictionaries instead of plain tuples
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Create tables if they don't exist yet."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS activity_log (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp    TEXT NOT NULL,
                app_name     TEXT NOT NULL,
                window_title TEXT,
                project      TEXT,
                duration_sec INTEGER DEFAULT 0
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                date       TEXT NOT NULL,
                summary    TEXT,
                total_time INTEGER DEFAULT 0
            )
        """)

        conn.commit()
        conn.close()

    def log_activity(self, app_name, window_title=None, project=None, duration_sec=0):
        """Log a single activity entry."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO activity_log (timestamp, app_name, window_title, project, duration_sec)
            VALUES (?, ?, ?, ?, ?)
        """, (
            datetime.now().isoformat(),
            app_name,
            window_title,
            project,
            duration_sec
        ))

        conn.commit()
        conn.close()

    def get_recent_activity(self, limit=20):
        """Get the most recent activity entries."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM activity_log
            ORDER BY timestamp DESC
            LIMIT ?
        """, (limit,))

        rows = cursor.fetchall()
        conn.close()

        # Convert Row objects to plain dictionaries
        return [dict(row) for row in rows]

    def get_activity_by_date(self, date_str):
        """Get all activity for a specific date (format: YYYY-MM-DD)."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM activity_log
            WHERE timestamp LIKE ?
            ORDER BY timestamp ASC
        """, (f"{date_str}%",))

        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def get_active_projects(self, days=7):
        """Get distinct projects worked on in the last N days."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT DISTINCT project, COUNT(*) as activity_count
            FROM activity_log
            WHERE project IS NOT NULL
            AND timestamp >= datetime('now', ?)
            GROUP BY project
            ORDER BY activity_count DESC
        """, (f"-{days} days",))

        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def get_todays_summary_stats(self):
        """Get basic stats for today."""
        today = datetime.now().strftime("%Y-%m-%d")
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT 
                COUNT(*) as total_entries,
                SUM(duration_sec) as total_seconds,
                COUNT(DISTINCT app_name) as unique_apps,
                COUNT(DISTINCT project) as unique_projects
            FROM activity_log
            WHERE timestamp LIKE ?
        """, (f"{today}%",))

        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else {}

    def save_session_summary(self, date_str, summary, total_time):
        """Save a daily session summary (used on Day 13)."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT OR REPLACE INTO sessions (date, summary, total_time)
            VALUES (?, ?, ?)
        """, (date_str, summary, total_time))

        conn.commit()
        conn.close()

    def get_session_summary(self, date_str):
        """Retrieve a session summary by date."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM sessions WHERE date = ?
        """, (date_str,))

        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None