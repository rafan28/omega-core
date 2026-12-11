"""
Document Analyst for Omega.

Orchestrates document summarization, educational explanation, and contextual
question answering using local Ollama models and FAISS retrieval.

Features:
- Size-adaptive processing: direct prompt path for small documents (<12,000 chars),
  hierarchical map-reduce / chunk retrieval for large documents.
- Lightweight LRU caching based on (path, mtime, size) to prevent redundant re-extraction.
- Semantic chunk retrieval via SentenceTransformer + FAISS for large document follow-ups.
- Progress reporting across stages: reading, extracting, processing, generating.
- Strict factual grounding to prevent hallucinations.
"""

import os
import re
import time
import threading
from typing import Dict, List, Any, Optional, Iterator, Tuple

import ollama
from jarvis.config import get as get_config
from jarvis.logger import setup_logger
from omega.document.extractor import DocumentExtractor, DocumentExtractionError

logger = setup_logger("omega.document.analyst")

# Small documents fit directly into the prompt without chunking or embeddings
SMALL_DOC_CHAR_LIMIT = 12000

# Chunk configuration for larger documents
CHUNK_TARGET_SIZE = 2200
CHUNK_OVERLAP = 250

# LRU Cache size limit (maximum active documents kept in RAM)
MAX_CACHE_ENTRIES = 5


class DocumentChunk:
    def __init__(self, chunk_id: int, text: str, page: int = 1, section: Optional[str] = None):
        self.chunk_id = chunk_id
        self.text = text
        self.page = page
        self.section = section
        self.char_count = len(text)


class CachedDocument:
    def __init__(self, doc_data: Dict[str, Any], chunks: List[DocumentChunk]):
        self.doc_data = doc_data
        self.chunks = chunks
        self.analysis: Optional[str] = None
        self.summary: Optional[str] = None
        self.explanation: Optional[str] = None
        self.faiss_index = None
        self.chunk_vectors = None
        self.last_accessed = time.time()


class DocumentAnalyst:
    """Manages document analysis, summarization, and interactive Q&A."""

    _cache: Dict[str, CachedDocument] = {}
    _cache_lock = threading.Lock()
    _embedder = None
    _embedder_lock = threading.Lock()

    @classmethod
    def _get_embedder(cls):
        """Lazy load SentenceTransformer for large document RAG, sharing backend model if available."""
        if cls._embedder is None:
            with cls._embedder_lock:
                if cls._embedder is None:
                    try:
                        import api.main as api_main
                        shared_pipeline = getattr(api_main, "pipeline", None)
                        if shared_pipeline is not None and getattr(shared_pipeline, "embedder", None) is not None:
                            cls._embedder = shared_pipeline.embedder.model
                            return cls._embedder
                    except Exception:
                        pass

                    from sentence_transformers import SentenceTransformer
                    from jarvis.paths import get_bundled_model_dir
                    logger.info("Initializing SentenceTransformer for document retrieval...")
                    bundled = get_bundled_model_dir("all-MiniLM-L6-v2")
                    cls._embedder = SentenceTransformer(bundled if bundled else "all-MiniLM-L6-v2")
        return cls._embedder

    @classmethod
    def _cache_key(cls, file_path: str, mtime: float, size_bytes: int) -> str:
        return f"{os.path.normpath(file_path)}_{mtime}_{size_bytes}"

    @classmethod
    def _prune_cache(cls):
        """Evict oldest entries when cache exceeds MAX_CACHE_ENTRIES."""
        with cls._cache_lock:
            if len(cls._cache) > MAX_CACHE_ENTRIES:
                sorted_entries = sorted(cls._cache.items(), key=lambda item: item[1].last_accessed)
                while len(cls._cache) > MAX_CACHE_ENTRIES:
                    old_key, old_item = sorted_entries.pop(0)
                    logger.info(f"Evicting document cache for {old_key}")
                    del cls._cache[old_key]

    @classmethod
    def load_document(cls, file_path: str) -> CachedDocument:
        """
        Load, extract, and chunk document, utilizing the cache if unchanged.
        """
        norm_path = os.path.normpath(file_path)
        if not os.path.exists(norm_path):
            raise DocumentExtractionError(f"File not found: '{norm_path}'")

        stat = os.stat(norm_path)
        ckey = cls._cache_key(norm_path, stat.st_mtime, stat.st_size)

        with cls._cache_lock:
            if ckey in cls._cache:
                cached = cls._cache[ckey]
                cached.last_accessed = time.time()
                return cached

        # Not cached: extract content
        doc_data = DocumentExtractor.extract(norm_path)
        if doc_data.get("error"):
            # If extraction returned an error (e.g. encrypted or scanned), raise it
            raise DocumentExtractionError(doc_data["error"])

        chunks = cls._chunk_document(doc_data)
        cached = CachedDocument(doc_data, chunks)

        with cls._cache_lock:
            cls._cache[ckey] = cached

        cls._prune_cache()
        return cached

    @classmethod
    def _chunk_document(cls, doc_data: Dict[str, Any]) -> List[DocumentChunk]:
        """Split document into manageable semantic chunks with page/section tracking."""
        chunks: List[DocumentChunk] = []
        chunk_id = 0
        pages = doc_data.get("pages", [])

        if not pages:
            full = doc_data.get("full_text", "")
            if full:
                chunks.append(DocumentChunk(chunk_id=0, text=full, page=1))
            return chunks

        for p in pages:
            page_num = p.get("page", 1)
            section = p.get("section")
            p_text = p.get("text", "").strip()
            if not p_text:
                continue

            if len(p_text) <= CHUNK_TARGET_SIZE + 400:
                chunks.append(DocumentChunk(chunk_id=chunk_id, text=p_text, page=page_num, section=section))
                chunk_id += 1
            else:
                # Split large page into sub-chunks by paragraphs
                paragraphs = p_text.split("\n\n")
                current_chunk_text = ""

                for para in paragraphs:
                    para = para.strip()
                    if not para:
                        continue
                    if len(current_chunk_text) + len(para) + 2 <= CHUNK_TARGET_SIZE:
                        current_chunk_text = (current_chunk_text + "\n\n" + para).strip()
                    else:
                        if current_chunk_text:
                            chunks.append(DocumentChunk(chunk_id=chunk_id, text=current_chunk_text, page=page_num, section=section))
                            chunk_id += 1
                        # If individual paragraph is enormous, hard slice
                        if len(para) > CHUNK_TARGET_SIZE:
                            step = CHUNK_TARGET_SIZE - CHUNK_OVERLAP
                            for i in range(0, len(para), step):
                                slice_text = para[i:i + CHUNK_TARGET_SIZE]
                                chunks.append(DocumentChunk(chunk_id=chunk_id, text=slice_text, page=page_num, section=section))
                                chunk_id += 1
                            current_chunk_text = ""
                        else:
                            current_chunk_text = para

                if current_chunk_text:
                    chunks.append(DocumentChunk(chunk_id=chunk_id, text=current_chunk_text, page=page_num, section=section))
                    chunk_id += 1

        return chunks

    @classmethod
    def _ensure_faiss_index(cls, cached_doc: CachedDocument):
        """Build transient FAISS index for document chunks if not already built."""
        if cached_doc.faiss_index is not None:
            return

        chunks = cached_doc.chunks
        if not chunks:
            return

        import faiss
        import numpy as np

        embedder = cls._get_embedder()
        texts = [c.text for c in chunks]
        vectors = embedder.encode(texts, convert_to_numpy=True)
        # Normalize vectors for cosine similarity
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        normalized_vectors = (vectors / norms).astype(np.float32)

        dimension = normalized_vectors.shape[1]
        index = faiss.IndexFlatIP(dimension)  # Inner Product on normalized vectors = cosine similarity
        index.add(normalized_vectors)

        cached_doc.faiss_index = index
        cached_doc.chunk_vectors = normalized_vectors

    @classmethod
    def retrieve_relevant_chunks(cls, cached_doc: CachedDocument, query: str, top_k: int = 4) -> List[DocumentChunk]:
        """Retrieve most relevant chunks using semantic search."""
        if not cached_doc.chunks:
            return []

        if len(cached_doc.chunks) <= top_k:
            return cached_doc.chunks

        # Check if FAISS/embedder succeeds; fall back cleanly to keyword overlap if unavailable
        try:
            cls._ensure_faiss_index(cached_doc)
            embedder = cls._get_embedder()
            import numpy as np
            q_vec = embedder.encode([query], convert_to_numpy=True)
            q_norm = np.linalg.norm(q_vec)
            if q_norm > 0:
                q_vec = q_vec / q_norm

            scores, indices = cached_doc.faiss_index.search(
                q_vec.astype(np.float32), min(top_k, len(cached_doc.chunks))
            )
            results = []
            for idx in indices[0]:
                if 0 <= idx < len(cached_doc.chunks):
                    results.append(cached_doc.chunks[idx])
            if results:
                return results
        except Exception as e:
            logger.warning(f"Semantic chunk retrieval fell back to keyword matching: {e}")

        # Keyword overlap fallback guarantees follow-up questions always keep document context
        terms = [t for t in re.findall(r"\w+", query.lower()) if len(t) > 2]
        scored = []
        for idx, c in enumerate(cached_doc.chunks):
            txt_l = c.text.lower()
            score = sum(txt_l.count(t) for t in terms)
            scored.append((score, idx, c))
        scored.sort(key=lambda row: (-row[0], row[1]))
        return [c for _, _, c in scored[:top_k]]

    @staticmethod
    def _extract_chunk_token(chunk: Any) -> str:
        """Safely extract streamed text token from dict or ollama.ChatResponse."""
        if chunk is None:
            return ""
        if isinstance(chunk, dict):
            msg = chunk.get("message") or {}
            if isinstance(msg, dict):
                return msg.get("content") or ""
            return getattr(msg, "content", "") or ""
        msg = getattr(chunk, "message", None)
        if isinstance(msg, dict):
            return msg.get("content") or ""
        return getattr(msg, "content", "") or ""

    @staticmethod
    def _build_section_batches(
        chunks: List[DocumentChunk],
        max_batch_chars: int = 7500,
        max_batches: int = 5,
    ) -> List[str]:
        """
        Group all document chunks into balanced sequential batches so long documents
        are covered end-to-end without silently dropping middle sections.
        """
        if not chunks:
            return []

        raw_batches: List[List[DocumentChunk]] = []
        cur_batch: List[DocumentChunk] = []
        cur_chars = 0

        for ch in chunks:
            ch_len = len(ch.text)
            if cur_batch and (cur_chars + ch_len > max_batch_chars):
                raw_batches.append(cur_batch)
                cur_batch = [ch]
                cur_chars = ch_len
            else:
                cur_batch.append(ch)
                cur_chars += ch_len
        if cur_batch:
            raw_batches.append(cur_batch)

        # If a massive document produced > max_batches, merge evenly across the full span
        if len(raw_batches) > max_batches:
            merged: List[List[DocumentChunk]] = []
            step = len(raw_batches) / max_batches
            for b_idx in range(max_batches):
                start = int(b_idx * step)
                end = int((b_idx + 1) * step) if b_idx + 1 < max_batches else len(raw_batches)
                combined: List[DocumentChunk] = []
                for idx in range(start, max(start + 1, end)):
                    # Keep representative lead/body chunks from each spanned slice within char budget
                    slice_chunks = raw_batches[idx]
                    combined.extend(slice_chunks[:2])
                merged.append(combined)
            raw_batches = merged

        formatted_batches: List[str] = []
        for batch in raw_batches:
            parts = []
            total = 0
            for c in batch:
                header = f"[Page {c.page}]" if c.page else ""
                if c.section:
                    header += f" ({c.section})"
                entry = f"{header}:\n{c.text}" if header else c.text
                if total + len(entry) > max_batch_chars and parts:
                    remaining = max_batch_chars - total
                    if remaining > 400:
                        parts.append(entry[:remaining] + "...")
                    break
                parts.append(entry)
                total += len(entry)
            if parts:
                formatted_batches.append("\n\n---\n\n".join(parts))
        return formatted_batches

    # ─────────────────────────────────────────────────────────────
    # Streaming Analysis Pipeline
    # ─────────────────────────────────────────────────────────────

    @classmethod
    def stream_analysis(
        cls,
        file_path: str,
        action: str = "analyze",
        query: str = "",
        history: Optional[List[Dict[str, str]]] = None,
        model: Optional[str] = None
    ) -> Iterator[Dict[str, Any]]:
        """
        Stream document analysis progress and output tokens.
        
        Yields events:
        - {"type": "status", "stage": "reading", "label": "..."}
        - {"type": "status", "stage": "extracting", "label": "..."}
        - {"type": "status", "stage": "processing", "label": "..."}
        - {"type": "status", "stage": "generating", "label": "..."}
        - {"type": "token", "token": "..."}
        - {"type": "done", "full_text": "..."}
        - {"type": "error", "error": "..."}
        """
        filename = os.path.basename(file_path)
        selected_model = model or get_config("model", "llama3.2")

        # Stage 1: Reading document
        yield {
            "type": "status",
            "stage": "reading",
            "label": f"Reading '{filename}'..."
        }

        try:
            cached_doc = cls.load_document(file_path)
        except DocumentExtractionError as e:
            yield {"type": "error", "error": str(e)}
            return
        except Exception as e:
            logger.error(f"Unexpected document load failure on '{file_path}': {e}")
            yield {"type": "error", "error": f"Failed to open document: {str(e)}"}
            return

        doc_data = cached_doc.doc_data
        total_pages = doc_data.get("total_pages", 1)
        char_count = doc_data.get("char_count", 0)
        full_doc_text = (doc_data.get("full_text") or "").strip()

        if not full_doc_text or char_count <= 0:
            yield {
                "type": "error",
                "error": f"'{filename}' contains no extractable text to analyze."
            }
            return

        # Stage 2: Extracting content
        yield {
            "type": "status",
            "stage": "extracting",
            "label": f"Extracted {char_count:,} characters from {total_pages} page{'s' if total_pages != 1 else ''}."
        }

        # Stage 3: Processing sections
        yield {
            "type": "status",
            "stage": "processing",
            "label": f"Analyzing document sections ({len(cached_doc.chunks)} content blocks)..."
        }

        # Check for cached results if no custom query
        if not query:
            if action in ("analyze", "summarize") and (cached_doc.analysis or cached_doc.summary):
                cached_text = (cached_doc.analysis or cached_doc.summary or "").strip()
                if cached_text:
                    yield {"type": "status", "stage": "generating", "label": "Loading cached analysis..."}
                    yield {"type": "token", "token": cached_text}
                    yield {"type": "done", "full_text": cached_text}
                    return
            elif action == "explain" and cached_doc.explanation and cached_doc.explanation.strip():
                cached_exp = cached_doc.explanation.strip()
                yield {"type": "status", "stage": "generating", "label": "Loading cached explanation..."}
                yield {"type": "token", "token": cached_exp}
                yield {"type": "done", "full_text": cached_exp}
                return

        # Large-document hierarchical section synthesis (cover all sections instead of silent truncation)
        synthesized_sections_text: Optional[str] = None
        if not query and char_count > SMALL_DOC_CHAR_LIMIT:
            batches = cls._build_section_batches(cached_doc.chunks)
            if len(batches) > 1:
                section_summaries: List[str] = []
                for b_idx, batch_text in enumerate(batches, start=1):
                    yield {
                        "type": "status",
                        "stage": "processing",
                        "label": f"Reading section {b_idx} of {len(batches)} ({filename})..."
                    }
                    try:
                        map_resp = ollama.chat(
                            model=selected_model,
                            messages=[
                                {
                                    "role": "system",
                                    "content": (
                                        "Extract the core topics, key facts, numbers, terminology, and conclusions "
                                        "from this section of the document faithfully and concisely. Do not invent facts."
                                    ),
                                },
                                {
                                    "role": "user",
                                    "content": f"Section {b_idx} of {len(batches)} from '{filename}':\n\n{batch_text}",
                                },
                            ],
                            stream=False,
                        )
                        sec_text = cls._extract_chunk_token(map_resp).strip()
                        if sec_text:
                            section_summaries.append(f"### Section {b_idx}/{len(batches)}\n{sec_text}")
                    except Exception as e:
                        from omega.ai.ollama_status import format_ollama_error
                        logger.error(f"Ollama section distillation failure on section {b_idx}: {e}")
                        yield {"type": "error", "error": format_ollama_error(e, selected_model)}
                        return

                if section_summaries:
                    synthesized_sections_text = "\n\n".join(section_summaries)

        # Build prompt based on document size, optional distilled sections, and action
        messages = cls._build_prompt_messages(
            cached_doc=cached_doc,
            action=action,
            query=query,
            history=history,
            synthesized_sections=synthesized_sections_text,
        )

        # Stage 4: Generating
        label = (
            f"Analyzing '{filename}'..." if action in ("analyze", "summarize") else (
                f"Explaining '{filename}'..." if action == "explain" else f"Answering question about {filename}..."
            )
        )
        yield {
            "type": "status",
            "stage": "generating",
            "label": label
        }

        # Stream from Ollama
        full_reply = ""
        try:
            stream = ollama.chat(
                model=selected_model,
                messages=messages,
                stream=True
            )
            for chunk in stream:
                token = cls._extract_chunk_token(chunk)
                if token:
                    full_reply += token
                    yield {"type": "token", "token": token}
        except Exception as e:
            from omega.ai.ollama_status import format_ollama_error
            logger.error(f"Ollama generation failure: {e}")
            yield {
                "type": "error",
                "error": format_ollama_error(e, selected_model)
            }
            return

        if not full_reply.strip():
            logger.warning(f"Ollama returned empty output for '{filename}' using model '{selected_model}'")
            yield {
                "type": "error",
                "error": (
                    f"Local AI model '{selected_model}' returned an empty response for '{filename}'. "
                    "Please check that Ollama is running and retry."
                ),
            }
            return

        # Cache completed result
        if not query:
            if action == "analyze":
                cached_doc.analysis = full_reply
                cached_doc.summary = full_reply
            elif action == "summarize":
                cached_doc.summary = full_reply
            elif action == "explain":
                cached_doc.explanation = full_reply

        yield {"type": "done", "full_text": full_reply}

    @classmethod
    def _build_prompt_messages(
        cls,
        cached_doc: CachedDocument,
        action: str,
        query: str,
        history: Optional[List[Dict[str, str]]] = None,
        synthesized_sections: Optional[str] = None,
    ) -> List[Dict[str, str]]:
        """Construct prompt grounded strictly in document content."""
        doc_data = cached_doc.doc_data
        filename = doc_data.get("name", "Document")
        char_count = doc_data.get("char_count", 0)
        total_pages = doc_data.get("total_pages", 1)

        # ── Follow-up Question about Document ──
        if query:
            # Semantic retrieval for follow-ups
            relevant_chunks = cls.retrieve_relevant_chunks(cached_doc, query, top_k=5)
            excerpts = []
            for c in relevant_chunks:
                header = f"[Page {c.page}]" if c.page else ""
                if c.section:
                    header += f" {c.section}"
                excerpts.append(f"{header}:\n{c.text}")
            context_block = "\n\n---\n\n".join(excerpts)

            system_prompt = (
                f"You are Omega AI, analyzing the local document '{filename}'.\n"
                "Ground your answers strictly in the provided document excerpts and prior analysis below.\n"
                "Do NOT invent facts, statistics, or conclusions that do not exist in the document.\n"
                "Preserve the author's original meaning and distinguish facts from interpretations.\n"
                "If the document does not contain information to answer the question, state so honestly.\n\n"
                f"--- DOCUMENT EXCERPTS FROM '{filename}' ---\n"
                f"{context_block}\n"
                "--- END EXCERPTS ---"
            )

            messages = [{"role": "system", "content": system_prompt}]
            if history:
                for h in history[-6:]:
                    role = h.get("role", "user")
                    content = h.get("content", "")
                    if role in ("user", "assistant") and content:
                        messages.append({"role": role, "content": content})
            elif cached_doc.analysis:
                messages.append({"role": "assistant", "content": cached_doc.analysis})

            messages.append({"role": "user", "content": query})
            return messages

        # ── Small Document: Direct Processing Path ──
        if char_count <= SMALL_DOC_CHAR_LIMIT:
            doc_content = doc_data.get("full_text", "")
            if action in ("analyze", "summarize"):
                system_prompt = (
                    f"You are Omega, an expert document analyst. Provide a structured, faithful, and clear analysis of '{filename}'.\n"
                    "Ground all information strictly in the document text. Do not invent information.\n"
                    "Explain important concepts and technical terminology in understandable language while preserving key details, data, and conclusions.\n\n"
                    "Format your response with the following sections:\n"
                    "### Document Overview\n"
                    "Concise overview of the document, identifying its main topic, domain, and primary purpose.\n\n"
                    "### Key Points & Main Findings\n"
                    "Core ideas, essential arguments, key findings, and figures, preserving important details.\n\n"
                    "### Important Concepts & Terminology\n"
                    "Clear explanation of critical concepts, frameworks, and technical terms in accessible language.\n\n"
                    "### Conclusions & Key Takeaways\n"
                    "Final conclusions, recommendations, and practical implications.\n"
                )
                user_msg = (
                    f"Please analyze this document:\n\n"
                    f"--- DOCUMENT: {filename} ---\n"
                    f"{doc_content}\n"
                    f"--- END DOCUMENT ---"
                )
            else:  # explain
                system_prompt = (
                    f"You are Omega, an educational tutor and technical explainer. Explain '{filename}' clearly.\n"
                    "Help the user understand the document contents in simple, accessible language without omitting technical depth.\n"
                    "Ground everything in the actual document text. Do not invent facts or sections.\n\n"
                    "Format your response with the following sections:\n"
                    "### Plain-Language Summary\n"
                    "What this document is about in simple terms.\n\n"
                    "### Core Concepts Explained\n"
                    "Break down the primary concepts step-by-step with intuitive analogies where helpful.\n\n"
                    "### Technical Terminology\n"
                    "Explain difficult jargon or acronyms used in the text.\n\n"
                    "### Section-by-Section Walkthrough\n"
                    "Walk through how the document is structured and what each part covers.\n\n"
                    "### Practical Applications\n"
                    "What this means in practice.\n"
                )
                user_msg = (
                    f"Please explain this document:\n\n"
                    f"--- DOCUMENT: {filename} ---\n"
                    f"{doc_content}\n"
                    f"--- END DOCUMENT ---"
                )
            return [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_msg}
            ]

        # ── Large Document: Hierarchical / Section Synthesis Path ──
        if synthesized_sections:
            doc_content = synthesized_sections
        else:
            chunks = cached_doc.chunks
            excerpts = []
            for c in chunks:
                header = f"[Page {c.page}]" if c.page else ""
                if c.section:
                    header += f" ({c.section})"
                excerpts.append(f"{header}:\n{c.text}")
            doc_content = "\n\n---\n\n".join(excerpts)

        if action in ("analyze", "summarize"):
            system_prompt = (
                f"You are Omega, analyzing the large document '{filename}' ({char_count:,} characters, {total_pages} pages).\n"
                "Synthesize a structured document analysis from the provided comprehensive excerpts.\n"
                "Ground all points strictly in the text without hallucinations.\n"
                "Explain important concepts and technical terminology in accessible language while preserving key details and conclusions.\n\n"
                "Format with:\n"
                "### Document Overview\n"
                "### Key Points & Main Findings\n"
                "### Important Concepts & Terminology\n"
                "### Conclusions & Key Takeaways\n"
            )
            user_msg = f"Analyze this document based on these excerpts:\n\n{doc_content}"
        else:
            system_prompt = (
                f"You are Omega AI, explaining the large document '{filename}' ({char_count:,} characters, {total_pages} pages).\n"
                "Explain the document's structure, primary concepts, and technical terminology in accessible language.\n"
                "Ground everything strictly in the text.\n\n"
                "Format with:\n"
                "### Plain-Language Summary\n"
                "### Core Concepts Explained\n"
                "### Technical Terminology\n"
                "### Section Walkthrough\n"
                "### Practical Takeaways\n"
            )
            user_msg = f"Explain this document based on these excerpts:\n\n{doc_content}"

        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_msg}
        ]
