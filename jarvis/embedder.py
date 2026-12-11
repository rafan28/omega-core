import numpy as np
import os
import json
import threading
import faiss
from jarvis.paths import get_data_dir, get_bundled_model_dir

EMBEDDINGS_DIR = os.path.join(get_data_dir(), "embeddings")
DIMENSION = 384  # all-MiniLM-L6-v2 produces 384-dimensional vectors

class Embedder:
    def __init__(self, model_name="all-MiniLM-L6-v2"):
        self.model_name = model_name
        self._model = None
        self._model_lock = threading.Lock()
        self.embeddings_dir = EMBEDDINGS_DIR
        self._ensure_dir()

        # FAISS index for fast similarity search
        self.faiss_index = faiss.IndexFlatL2(DIMENSION)

        # Metadata index: maps FAISS position → {id, text}
        # FAISS only stores vectors, not metadata, so we track this separately
        self.metadata = []

        self._load_index()

    @property
    def model(self):
        """Lazy-load SentenceTransformer on first embedding operation to keep startup fast."""
        if self._model is None:
            with self._model_lock:
                if self._model is None:
                    print("[Embedder] Loading embedding model...")
                    from sentence_transformers import SentenceTransformer
                    bundled = get_bundled_model_dir(self.model_name)
                    model_source = bundled if bundled else self.model_name
                    self._model = SentenceTransformer(model_source)
        return self._model

    def _ensure_dir(self):
        os.makedirs(self.embeddings_dir, exist_ok=True)

    def _faiss_path(self):
        return os.path.join(self.embeddings_dir, "faiss.index")

    def _metadata_path(self):
        return os.path.join(self.embeddings_dir, "metadata.json")

    def _load_index(self):
        """Load FAISS index and metadata from disk on startup."""
        if os.path.exists(self._faiss_path()) and os.path.exists(self._metadata_path()):
            self.faiss_index = faiss.read_index(self._faiss_path())
            with open(self._metadata_path(), "r", encoding="utf-8") as f:
                self.metadata = json.load(f)
            print(f"[Embedder] Loaded {len(self.metadata)} embeddings from disk.")
        else:
            print("[Embedder] No existing index found. Starting fresh.")

    def _save_index(self):
        """Persist FAISS index and metadata to disk."""
        faiss.write_index(self.faiss_index, self._faiss_path())
        with open(self._metadata_path(), "w", encoding="utf-8") as f:
            json.dump(self.metadata, f, indent=2)

    def _normalize(self, vector):
        """Normalize a vector to unit length for cosine-equivalent search."""
        norm = np.linalg.norm(vector)
        if norm == 0:
            return vector
        return vector / norm

    def embed_text(self, text):
        """Convert a string to a normalized vector."""
        vector = self.model.encode(text, convert_to_numpy=True)
        return self._normalize(vector).astype(np.float32)

    def add_entry(self, entry_id, text):
        """Embed a text entry and add it to the FAISS index."""
        # Check if already embedded
        for meta in self.metadata:
            if meta["id"] == entry_id:
                return  # already indexed

        vector = self.embed_text(text)

        # FAISS expects a 2D array: shape (1, DIMENSION)
        self.faiss_index.add(np.array([vector]))

        # Store metadata at the same position
        self.metadata.append({
            "id": entry_id,
            "text": text
        })

        self._save_index()

    def search(self, query_text, top_k=5):
        """Find the most similar entries to the query."""
        if self.faiss_index.ntotal == 0:
            return []

        query_vector = self.embed_text(query_text)

        # FAISS expects 2D array, returns distances and indices
        distances, indices = self.faiss_index.search(
            np.array([query_vector]),
            min(top_k, self.faiss_index.ntotal)  # can't request more than we have
        )

        results = []
        for distance, idx in zip(distances[0], indices[0]):
            if idx == -1:  # FAISS returns -1 for empty slots
                continue

            # Convert L2 distance to a similarity score (lower distance = more similar)
            # For normalized vectors, L2 distance ranges 0-2, so we convert to 0-1 score
            similarity_score = 1 - (distance / 2)

            results.append({
                "id": self.metadata[idx]["id"],
                "text": self.metadata[idx]["text"],
                "score": round(float(similarity_score), 3)
            })

        return results

    def get_index_size(self):
        return self.faiss_index.ntotal