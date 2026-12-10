"""
Action History + Usage Counts for Omega Core.

Records every planned/executed action into SQLite (same jarvis_memory.db),
tracks launcher usage counts for frequency ranking, and supports undo for
reversible actions (rename/move/copy/volume).

Writes happen on a daemon thread so the API never blocks on disk.
"""

import json
import threading
import queue
import os
import sqlite3
from datetime import datetime

from jarvis.config import get
from jarvis.logger import setup_logger
from jarvis.paths import get_data_dir

logger = setup_logger("omega.history")

DB_PATH = os.path.join(get_data_dir(), "jarvis_memory.db")


class ActionHistory:
    """Threaded recorder for the action history and usage-count tables."""

    def __init__(self, db_path=None):
        self.db_path = db_path or DB_PATH
        self._queue = queue.Queue()
        self._stop = threading.Event()
        self._cache_lock = threading.Lock()
        self._usage_cache = None
        self._recent_queries_cache = None
        self._init_db()
        self._thread = threading.Thread(target=self._worker, daemon=True,
                                        name="omega-history")
        self._thread.start()

    # ── Schema ────────────────────────────────────────────────────

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS action_history (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp    TEXT NOT NULL,
                query        TEXT,
                intent       TEXT,
                tool         TEXT,
                args         TEXT,
                status       TEXT NOT NULL,
                verification TEXT,
                reversible   INTEGER DEFAULT 0,
                undo_data    TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS usage_counts (
                key        TEXT PRIMARY KEY,
                name       TEXT,
                count      INTEGER DEFAULT 1,
                last_used  TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_action_history_query ON action_history (query, id DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_action_history_status ON action_history (status, id DESC)")
        conn.commit()
        conn.close()

    # ── Async write worker ────────────────────────────────────────

    def _worker(self):
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                self._queue.task_done()
                break
            kind, payload = item
            try:
                if kind == "record":
                    self._write_record(payload)
                elif kind == "usage":
                    self._write_usage(payload)
            except Exception as e:  # never crash the recorder thread
                logger.warning(f"history write failed: {e}")
            finally:
                self._queue.task_done()

    def _write_record(self, rec):
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT INTO action_history (timestamp, query, intent, tool, args,"
            " status, verification, reversible, undo_data)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (
                rec.get("timestamp", datetime.now().isoformat()),
                rec.get("query", ""),
                rec.get("intent", ""),
                rec.get("tool", ""),
                json.dumps(rec.get("args", {})),
                rec.get("status", "executed"),
                json.dumps(rec.get("verification", {})),
                1 if rec.get("reversible") else 0,
                json.dumps(rec.get("undo_data")) if rec.get("undo_data") else None,
            ),
        )
        conn.commit()
        conn.close()
        with self._cache_lock:
            self._recent_queries_cache = None

    def _write_usage(self, payload):
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT INTO usage_counts (key, name, count, last_used)"
            " VALUES (?,?,1,?)"
            " ON CONFLICT(key) DO UPDATE SET"
            " count = count + 1, last_used = excluded.last_used",
            (
                payload.get("key", ""),
                payload.get("name", ""),
                datetime.now().isoformat(),
            ),
        )
        conn.commit()
        conn.close()
        with self._cache_lock:
            self._usage_cache = None

    # ── Public API ────────────────────────────────────────────────

    def record(self, query="", intent="", tool="", args=None, status="executed",
               verification=None, reversible=False, undo_data=None):
        """Queue a history record (non-blocking)."""
        self._queue.put(("record", {
            "timestamp": datetime.now().isoformat(),
            "query": query, "intent": intent, "tool": tool,
            "args": args or {}, "status": status,
            "verification": verification or {},
            "reversible": reversible, "undo_data": undo_data,
        }))

    def record_usage(self, key, name=""):
        """Queue a usage-count bump for a launcher item (non-blocking)."""
        self._queue.put(("usage", {"key": key, "name": name}))

    def get_recent(self, limit=50, status=None):
        """Return recent history rows, newest first."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        if status:
            rows = conn.execute(
                "SELECT * FROM action_history WHERE status=?"
                " ORDER BY id DESC LIMIT ?", (status, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM action_history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        conn.close()
        out = []
        for r in rows:
            d = dict(r)
            d["args"] = json.loads(d.get("args") or "{}")
            d["verification"] = json.loads(d.get("verification") or "{}")
            d["undo_data"] = json.loads(d["undo_data"]) if d.get("undo_data") else None
            d["reversible"] = bool(d.get("reversible"))
            out.append(d)
        return out

    def get_recent_queries(self, limit=10):
        """Return list of distinct recent search queries (cached in memory)."""
        with self._cache_lock:
            if self._recent_queries_cache is not None:
                return self._recent_queries_cache[:limit]

        conn = sqlite3.connect(self.db_path)
        rows = conn.execute(
            "SELECT DISTINCT query FROM action_history WHERE query IS NOT NULL AND trim(query) != '' ORDER BY id DESC LIMIT ?",
            (max(limit, 20),),
        ).fetchall()
        conn.close()
        res = [r[0] for r in rows if r[0]]
        with self._cache_lock:
            self._recent_queries_cache = res
        return res[:limit]

    def get_entry(self, entry_id):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM action_history WHERE id=?", (entry_id,)
        ).fetchone()
        conn.close()
        if not row:
            return None
        d = dict(row)
        d["args"] = json.loads(d.get("args") or "{}")
        d["undo_data"] = json.loads(d["undo_data"]) if d.get("undo_data") else None
        return d

    def mark_undone(self, entry_id):
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "UPDATE action_history SET status='undone' WHERE id=?", (entry_id,)
        )
        conn.commit()
        conn.close()

    # ── Usage ranking ─────────────────────────────────────────────

    def usage_map(self):
        """key -> count map for ranking boosts (cached in memory)."""
        with self._cache_lock:
            if self._usage_cache is not None:
                return self._usage_cache.copy()

        conn = sqlite3.connect(self.db_path)
        rows = conn.execute("SELECT key, count FROM usage_counts").fetchall()
        conn.close()
        res = {k: c for k, c in rows}
        with self._cache_lock:
            self._usage_cache = res
        return res.copy()

    # ── Undo ──────────────────────────────────────────────────────

    def undo(self, entry_id):
        """
        Undo a reversible action. Returns dict with success + message.
        Supported: rename_path, move_path, copy_path, set_volume.
        """
        entry = self.get_entry(entry_id)
        if not entry:
            return {"success": False, "error": f"No history entry {entry_id}."}
        if not entry.get("reversible"):
            return {"success": False, "error": "This action is not reversible."}
        if entry.get("status") == "undone":
            return {"success": False, "error": "Already undone."}

        tool = entry.get("tool")
        undo = entry.get("undo_data") or {}
        result = {"success": False, "error": f"Undo not supported for {tool}."}

        try:
            if tool == "rename_path":
                os.rename(undo["new_path"], undo["original_path"])
                result = {"success": True, "message": f"Restored name to {undo['original_path']}"}

            elif tool == "move_path":
                import shutil
                shutil.move(undo["new_path"], undo["original_path"])
                result = {"success": True, "message": f"Moved back to {undo['original_path']}"}

            elif tool == "copy_path":
                if os.path.exists(undo["copy_path"]):
                    os.remove(undo["copy_path"])
                result = {"success": True, "message": f"Removed copy {undo['copy_path']}"}

            elif tool == "set_volume":
                from omega.computer.system import set_volume_level
                res = set_volume_level(undo.get("previous", 50))
                result = {"success": res.get("success"),
                          "message": f"Volume restored to {undo.get('previous')}%"}

            if result.get("success"):
                self.mark_undone(entry_id)
                self.record(query="(undo)", intent="undo", tool=tool,
                            args={"undid": entry_id}, status="executed")
        except Exception as e:
            result = {"success": False, "error": str(e)}

        return result

    def close(self):
        self._stop.set()
