"""
Memory Retention for Jarvis Core.

Manages cleanup of old activity data based on configurable retention
periods. Handles the complexity of FAISS index rebuilding since
IndexFlatL2 is append-only and does not support deletion.
"""

import os
import json
from datetime import datetime, timedelta
from jarvis.memory import Memory
from jarvis.embedder import Embedder, DIMENSION, EMBEDDINGS_DIR
from jarvis.config import get
from jarvis.logger import setup_logger

logger = setup_logger("jarvis.retention")


class MemoryRetention:
    """
    Handles periodic cleanup of old activity data and FAISS vectors.

    Pinned memories and daily summaries (< 1 year old) are never deleted.
    Activity older than `memory_retention_days` is purged, and the FAISS
    index is rebuilt without the deleted vectors.
    """

    def __init__(self, memory=None, embedder=None):
        self.memory = memory or Memory()
        self.embedder = embedder
        self.retention_days = get("memory_retention_days", 30)

    def run_cleanup(self, dry_run=False):
        """
        Run the full cleanup process.

        Args:
            dry_run: If True, report what would be deleted without
                     actually deleting anything.

        Returns:
            dict with cleanup statistics.
        """
        cutoff_date = (
            datetime.now() - timedelta(days=self.retention_days)
        ).strftime("%Y-%m-%d")

        logger.info(
            f"Retention cleanup: cutoff={cutoff_date}, "
            f"retention_days={self.retention_days}, dry_run={dry_run}"
        )

        stats = {
            "cutoff_date": cutoff_date,
            "retention_days": self.retention_days,
            "dry_run": dry_run,
            "activity_deleted": 0,
            "vectors_removed": 0,
            "summaries_deleted": 0,
        }

        # Step 1: Find old activity entries
        old_entries = self.memory.get_old_activity(cutoff_date)
        stats["activity_to_delete"] = len(old_entries)
        old_ids = [entry["id"] for entry in old_entries]

        if dry_run:
            logger.info(
                f"[DRY RUN] Would delete {len(old_entries)} activity entries "
                f"older than {cutoff_date}"
            )
            # Check for old summaries (> 1 year)
            summary_cutoff = (
                datetime.now() - timedelta(days=365)
            ).strftime("%Y-%m-%d")
            stats["summary_cutoff"] = summary_cutoff
            return stats

        # Step 2: Delete old activity entries
        if old_ids:
            deleted_count = self.memory.delete_old_activity(cutoff_date)
            stats["activity_deleted"] = deleted_count
            logger.info(f"Deleted {deleted_count} old activity entries.")

            # Step 3: Rebuild FAISS index without deleted vectors
            if self.embedder:
                removed = self._cleanup_faiss_vectors(old_ids)
                stats["vectors_removed"] = removed
                logger.info(f"Removed {removed} vectors from FAISS index.")

        # Step 4: Clean up old summaries (> 1 year)
        summary_cutoff = (
            datetime.now() - timedelta(days=365)
        ).strftime("%Y-%m-%d")
        summary_deleted = self.memory.delete_old_summaries(summary_cutoff)
        stats["summaries_deleted"] = summary_deleted

        logger.info(f"Retention cleanup complete: {stats}")
        return stats

    def _cleanup_faiss_vectors(self, deleted_ids):
        """
        Rebuild the FAISS index without vectors for deleted activity entries.

        FAISS IndexFlatL2 is append-only — it does not support deletion.
        We must rebuild the entire index from scratch, keeping only the
        vectors whose metadata IDs are not in the deleted set.

        Args:
            deleted_ids: List of activity IDs that were deleted.

        Returns:
            Number of vectors removed.
        """
        if not self.embedder:
            return 0

        import numpy as np
        import faiss
        deleted_id_set = set(str(id) for id in deleted_ids)

        # Filter metadata to keep only non-deleted entries
        kept_metadata = []
        kept_indices = []

        for i, meta in enumerate(self.embedder.metadata):
            entry_id = str(meta["id"])
            if entry_id not in deleted_id_set:
                kept_metadata.append(meta)
                kept_indices.append(i)

        removed_count = len(self.embedder.metadata) - len(kept_metadata)

        if removed_count == 0:
            logger.info("No vectors to remove from FAISS index.")
            return 0

        # Rebuild index with kept vectors
        if kept_indices and self.embedder.faiss_index.ntotal > 0:
            # Extract the vectors we want to keep
            all_vectors = faiss.rev_swig_ptr(
                self.embedder.faiss_index.get_xb(),
                self.embedder.faiss_index.ntotal * DIMENSION,
            )
            all_vectors = np.array(all_vectors).reshape(-1, DIMENSION)

            kept_vectors = all_vectors[kept_indices]

            # Create new index
            new_index = faiss.IndexFlatL2(DIMENSION)
            new_index.add(kept_vectors.astype(np.float32))

            # Replace old index
            self.embedder.faiss_index = new_index
            self.embedder.metadata = kept_metadata
            self.embedder._save_index()
        else:
            # No vectors to keep — start fresh
            self.embedder.faiss_index = faiss.IndexFlatL2(DIMENSION)
            self.embedder.metadata = []
            self.embedder._save_index()

        logger.info(
            f"FAISS index rebuilt: {removed_count} vectors removed, "
            f"{len(kept_metadata)} vectors retained."
        )
        return removed_count
