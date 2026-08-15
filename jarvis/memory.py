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

        # New table — projects as first-class entities
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS projects (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            name          TEXT NOT NULL UNIQUE,
            path          TEXT,
            first_seen    TEXT NOT NULL,
            last_active   TEXT NOT NULL,
            total_seconds INTEGER DEFAULT 0,
            file_count    INTEGER DEFAULT 0,
            notes         TEXT
            )
        """)

        # New table — files associated with projects
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS project_files (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_name TEXT NOT NULL,
            filename    TEXT NOT NULL,
            last_seen   TEXT NOT NULL,
            times_seen  INTEGER DEFAULT 1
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

    def get_recent_activity(self, limit=20, offset=0, app_name=None, project=None):
        """
        Get recent activity entries with optional filtering and pagination.
        
        Args:
            limit: max entries to return
            offset: entries to skip (for pagination)
            app_name: filter by application name
            project: filter by project name
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        # Build query dynamically based on filters
        query = "SELECT * FROM activity_log WHERE 1=1"
        params = []

        if app_name:
            query += " AND app_name = ?"
            params.append(app_name)

        if project:
            query += " AND project = ?"
            params.append(project)

        query += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def get_activity_count(self, app_name=None, project=None):
        """Get total count of activity entries (for pagination metadata)."""
        conn = self._get_connection()
        cursor = conn.cursor()

        query = "SELECT COUNT(*) as count FROM activity_log WHERE 1=1"
        params = []

        if app_name:
            query += " AND app_name = ?"
            params.append(app_name)

        if project:
            query += " AND project = ?"
            params.append(project)

        cursor.execute(query, params)
        row = cursor.fetchone()
        conn.close()
        return dict(row)["count"] if row else 0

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
    
    def upsert_project(self, name, path=None, duration_sec=0):
        """
        Insert a new project or update an existing one.
        UPSERT = UPDATE if exists, INSERT if not.
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()

        cursor.execute("""
            INSERT INTO projects (name, path, first_seen, last_active, total_seconds)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                last_active = excluded.last_active,
                total_seconds = total_seconds + excluded.total_seconds,
                path = COALESCE(excluded.path, path)
        """, (name, path, now, now, duration_sec))

        conn.commit()
        conn.close()

    def upsert_project_file(self, project_name, filename):
        """Track a file as belonging to a project."""
        conn = self._get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()

        # First check if the record exists
        cursor.execute("""
            SELECT id FROM project_files
            WHERE project_name = ? AND filename = ?
        """, (project_name, filename))

        existing = cursor.fetchone()

        if existing:
            cursor.execute("""
                UPDATE project_files
                SET last_seen = ?, times_seen = times_seen + 1
                WHERE project_name = ? AND filename = ?
            """, (now, project_name, filename))
        else:
            cursor.execute("""
                INSERT INTO project_files (project_name, filename, last_seen, times_seen)
                VALUES (?, ?, ?, 1)
            """, (project_name, filename, now))

        conn.commit()
        conn.close()

    def get_all_projects(self):
        """Get all known projects ordered by most recently active."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM projects
            ORDER BY last_active DESC
        """)

        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def get_project(self, name):
        """Get a single project by name."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM projects WHERE name = ?", (name,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None

    def get_project_files(self, project_name, limit=20):
        """Get files associated with a project, most seen first."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM project_files
            WHERE project_name = ?
            ORDER BY times_seen DESC
            LIMIT ?
        """, (project_name, limit))

        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def get_most_active_project(self, days=7):
        """Get the project with the most time logged in the last N days."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT project, SUM(duration_sec) as total
            FROM activity_log
            WHERE project IS NOT NULL
            AND timestamp >= datetime('now', ?)
            GROUP BY project
            ORDER BY total DESC
            LIMIT 1
        """, (f"-{days} days",))

        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None