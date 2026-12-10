import sqlite3
import os
from datetime import datetime
from jarvis.config import get
from jarvis.paths import get_data_dir
import json

# Persistent database path (AppData in installed builds, project root in dev)
DB_PATH = os.path.join(get_data_dir(), "jarvis_memory.db")

class Memory:
    def __init__(self, db_path=None):
        self.db_path = db_path or DB_PATH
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
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS workspaces (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL UNIQUE,
                description   TEXT,
                created_at    TEXT NOT NULL,
                last_used     TEXT,
                use_count     INTEGER DEFAULT 0,
                is_active     INTEGER DEFAULT 0
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS workspace_apps (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                workspace_name  TEXT NOT NULL,
                app_name        TEXT NOT NULL,
                executable_path TEXT,
                window_title    TEXT,
                launch_order    INTEGER DEFAULT 0
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS workspace_snapshots (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                workspace_name  TEXT NOT NULL,
                captured_at     TEXT NOT NULL,
                snapshot_data   TEXT NOT NULL
            )
        """)

        cursor.execute("CREATE INDEX IF NOT EXISTS idx_workspace_apps_name ON workspace_apps (workspace_name)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_workspace_snapshots_name ON workspace_snapshots (workspace_name, captured_at DESC)")
        for _col in ["placement_json TEXT", "state TEXT", "args TEXT", "cwd TEXT", "monitor TEXT"]:
            try:
                cursor.execute(f"ALTER TABLE workspace_apps ADD COLUMN {_col}")
            except Exception:
                pass
        for _col in ["category TEXT"]:
            try:
                cursor.execute(f"ALTER TABLE workspaces ADD COLUMN {_col}")
            except Exception:
                pass

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pinned_memories (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                content     TEXT NOT NULL,
                context     TEXT,
                created_at  TEXT NOT NULL,
                tags        TEXT
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS concepts (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                date        TEXT NOT NULL,
                concept     TEXT NOT NULL,
                context     TEXT,
                created_at  TEXT NOT NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS weekly_summaries (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                week_start  TEXT NOT NULL,
                week_end    TEXT NOT NULL,
                summary     TEXT NOT NULL,
                created_at  TEXT NOT NULL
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
    
    def create_workspace(self, name, description=None, category=None):
        """Create a new workspace."""
        conn = self._get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        try:
            cursor.execute("""
                INSERT INTO workspaces (name, description, category, created_at)
                VALUES (?, ?, ?, ?)
            """, (name, description, category, now))
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False  # already exists
        finally:
            conn.close()

    def get_workspace(self, name):
        """Get a workspace by name."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM workspaces WHERE name = ?", (name,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None

    def get_all_workspaces(self):
        """Get all workspaces."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM workspaces ORDER BY last_used DESC")
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def add_app_to_workspace(self, workspace_name, app_name,
                            executable_path=None, launch_order=0,
                            placement_json=None, state=None, args=None,
                            cwd=None, monitor=None):
        """Add an application to a workspace with optional placement metadata."""
        if isinstance(args, list):
            args = " ".join(args)
        elif args is not None:
            args = str(args)
        if isinstance(monitor, (dict, list)):
            monitor = json.dumps(monitor)
        elif monitor is not None:
            monitor = str(monitor)

        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO workspace_apps
            (workspace_name, app_name, executable_path, launch_order, placement_json, state, args, cwd, monitor)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (workspace_name, app_name, executable_path, launch_order, placement_json, state, args, cwd, monitor))
        conn.commit()
        conn.close()

    def get_workspace_apps(self, workspace_name):
        """Get all apps in a workspace ordered by launch order."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM workspace_apps
            WHERE workspace_name = ?
            ORDER BY launch_order ASC
        """, (workspace_name,))
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def delete_workspace(self, name):
        """Delete a workspace, its apps, and its snapshots."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM workspaces WHERE name = ?", (name,))
        cursor.execute("DELETE FROM workspace_apps WHERE workspace_name = ?", (name,))
        cursor.execute("DELETE FROM workspace_snapshots WHERE workspace_name = ?", (name,))
        conn.commit()
        conn.close()

    def clear_workspace_apps(self, workspace_name):
        """Remove all configured apps from a workspace before re-populating."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM workspace_apps WHERE workspace_name = ?", (workspace_name,))
        conn.commit()
        conn.close()

    def update_workspace(self, name, description=None, new_name=None, category=None):
        """Update workspace details (name, description, category)."""
        conn = self._get_connection()
        cursor = conn.cursor()
        if new_name and new_name != name:
            cursor.execute(
                """
                UPDATE workspaces
                SET name = ?,
                    description = coalesce(?, description),
                    category = coalesce(?, category)
                WHERE name = ?
                """,
                (new_name, description, category, name),
            )
            cursor.execute("UPDATE workspace_apps SET workspace_name = ? WHERE workspace_name = ?",
                           (new_name, name))
            cursor.execute("UPDATE workspace_snapshots SET workspace_name = ? WHERE workspace_name = ?",
                           (new_name, name))
        else:
            updates = []
            params = []
            if description is not None:
                updates.append("description = ?")
                params.append(description)
            if category is not None:
                updates.append("category = ?")
                params.append(category)
            if updates:
                params.append(name)
                cursor.execute(f"UPDATE workspaces SET {', '.join(updates)} WHERE name = ?", tuple(params))
        conn.commit()
        conn.close()
        return True

    def update_workspace_used(self, name):
        """Update last_used and increment use_count."""
        conn = self._get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        cursor.execute("""
            UPDATE workspaces
            SET last_used = ?, use_count = use_count + 1
            WHERE name = ?
        """, (now, name))
        conn.commit()
        conn.close()

    def save_workspace_snapshot(self, workspace_name, snapshot_data):
        """Save a snapshot of the current environment for a workspace."""
        conn = self._get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        cursor.execute("""
            INSERT INTO workspace_snapshots
            (workspace_name, captured_at, snapshot_data)
            VALUES (?, ?, ?)
        """, (workspace_name, now, json.dumps(snapshot_data)))
        conn.commit()
        conn.close()

    def get_latest_snapshot(self, workspace_name):
        """Get the most recent snapshot for a workspace."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM workspace_snapshots
            WHERE workspace_name = ?
            ORDER BY captured_at DESC
            LIMIT 1
        """, (workspace_name,))
        row = cursor.fetchone()
        conn.close()
        if row:
            result = dict(row)
            result["snapshot_data"] = json.loads(result["snapshot_data"])
            return result
        return None

    def pin_memory(self, content, context=None, tags=None):
        """Pin a memory so it never gets deleted."""
        conn = self._get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        cursor.execute("""
            INSERT INTO pinned_memories (content, context, created_at, tags)
            VALUES (?, ?, ?, ?)
        """, (content, context, now, tags))
        conn.commit()
        conn.close()

    def get_pinned_memories(self):
        """Get all pinned memories."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM pinned_memories ORDER BY created_at DESC")
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    # ─── Retention Cleanup ─────────────────────────────────────

    def get_old_activity(self, before_date):
        """Get activity entries older than a given date."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, timestamp FROM activity_log
            WHERE timestamp < ?
            ORDER BY timestamp ASC
        """, (before_date,))
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def delete_old_activity(self, before_date):
        """Delete activity entries older than a given date. Returns count deleted."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM activity_log WHERE timestamp < ?
        """, (before_date,))
        deleted = cursor.rowcount
        conn.commit()
        conn.close()
        return deleted

    def delete_old_summaries(self, before_date):
        """Delete session summaries older than a given date. Returns count deleted."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM sessions WHERE date < ?
        """, (before_date,))
        deleted = cursor.rowcount
        conn.commit()
        conn.close()
        return deleted

    # ─── Learning Concepts ─────────────────────────────────────

    def save_concept(self, date, concept, context=None):
        """Save a learning concept extracted from daily activity."""
        conn = self._get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        cursor.execute("""
            INSERT INTO concepts (date, concept, context, created_at)
            VALUES (?, ?, ?, ?)
        """, (date, concept, context, now))
        conn.commit()
        conn.close()

    def get_concepts(self, days=30):
        """Get learning concepts from the last N days."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM concepts
            WHERE date >= date('now', ?)
            ORDER BY date DESC
        """, (f"-{days} days",))
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    # ─── Weekly Summaries ──────────────────────────────────────

    def save_weekly_summary(self, week_start, week_end, summary):
        """Save a weekly summary."""
        conn = self._get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        cursor.execute("""
            INSERT INTO weekly_summaries (week_start, week_end, summary, created_at)
            VALUES (?, ?, ?, ?)
        """, (week_start, week_end, summary, now))
        conn.commit()
        conn.close()

    def get_weekly_summaries(self, limit=10):
        """Get recent weekly summaries."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM weekly_summaries
            ORDER BY week_end DESC
            LIMIT ?
        """, (limit,))
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]