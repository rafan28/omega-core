import numpy as np
import os
import json
from sentence_transformers import SentenceTransformer
from datetime import datetime

# Store vector files next to the database
EMBEDDINGS_DIR = os.path.join(os.path.dirname(__file__), "..", "embeddings")

class Embedder:
    def __init__(self, model_name="all-MiniLM-L6-v2"):
        print("[Embedder] Loading embedding model...")
        self.model = SentenceTransformer(model_name)
        self.embeddings_dir = EMBEDDINGS_DIR
        self._ensure_dir()

        # In-memory index: list of {"id": activity_id, "text": ..., "vector": np.array}
        self.index = []
        self._load_index()

    def _ensure_dir(self):
        """Create embeddings directory if it doesn't exist."""
        os.makedirs(self.embeddings_dir, exist_ok=True)

    def _index_path(self):
        return os.path.join(self.embeddings_dir, "index.json")

    def _vector_path(self, entry_id):
        return os.path.join(self.embeddings_dir, f"{entry_id}.npy")

    def _load_index(self):
        """Load the index from disk on startup."""
        if not os.path.exists(self._index_path()):
            return

        with open(self._index_path(), "r") as f:
            index_data = json.load(f)

        self.index = []
        for entry in index_data:
            vector_file = self._vector_path(entry["id"])
            if os.path.exists(vector_file):
                vector = np.load(vector_file)
                self.index.append({
                    "id": entry["id"],
                    "text": entry["text"],
                    "vector": vector
                })

        print(f"[Embedder] Loaded {len(self.index)} embeddings from disk.")

    def _save_index(self):
        """Save the index metadata to disk (without vectors, those are separate files)."""
        index_data = [{"id": e["id"], "text": e["text"]} for e in self.index]
        with open(self._index_path(), "w") as f:
            json.dump(index_data, f, indent=2)

    def embed_text(self, text):
        """Convert a string to a vector."""
        return self.model.encode(text, convert_to_numpy=True)

    def add_entry(self, entry_id, text):
        """Embed a text entry and store it."""
        # Check if already embedded
        for existing in self.index:
            if existing["id"] == entry_id:
                return  # already embedded, skip

        vector = self.embed_text(text)

        # Save vector to its own file
        np.save(self._vector_path(entry_id), vector)

        # Add to in-memory index
        self.index.append({
            "id": entry_id,
            "text": text,
            "vector": vector
        })

        # Update the index file on disk
        self._save_index()

    def search(self, query_text, top_k=5):
        """Find the most semantically similar entries to the query."""
        if not self.index:
            return []

        query_vector = self.embed_text(query_text)

        # Calculate cosine similarity between query and every stored vector
        scores = []
        for entry in self.index:
            similarity = self._cosine_similarity(query_vector, entry["vector"])
            scores.append({
                "id": entry["id"],
                "text": entry["text"],
                "score": float(similarity)
            })

        # Sort by score descending, return top_k
        scores.sort(key=lambda x: x["score"], reverse=True)
        return scores[:top_k]

    def _cosine_similarity(self, vec_a, vec_b):
        """Calculate cosine similarity between two vectors."""
        dot_product = np.dot(vec_a, vec_b)
        magnitude = np.linalg.norm(vec_a) * np.linalg.norm(vec_b)
        if magnitude == 0:
            return 0.0
        return dot_product / magnitude

    def get_index_size(self):
        """Return how many entries are in the index."""
        return len(self.index)