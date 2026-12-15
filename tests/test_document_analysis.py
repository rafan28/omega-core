"""
Tests for Omega Document Analysis:
- Extractor (PDF, DOCX, TXT, MD, Scanned PDF, Encrypted, Corrupted)
- Analyst (Chunking, RAG Retrieval, Caching, Prompt Construction)
- API Routes (/omega/document/info, /omega/document/stream, /omega/document/recent)
"""

import os
import json
import tempfile
import pytest
from fastapi.testclient import TestClient

from omega.document.extractor import DocumentExtractor, DocumentExtractionError
from omega.document.analyst import DocumentAnalyst, CachedDocument
from jarvis.config import get
from api.main import app

client = TestClient(app)
API_HEADERS = {"X-API-Key": get("api_key", "")}


@pytest.fixture
def sample_txt_file():
    fd, path = tempfile.mkstemp(suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("Machine learning is a subset of artificial intelligence.\nIt enables systems to learn from data.\nDeep learning uses multi-layer neural networks.")
    yield path
    if os.path.exists(path):
        os.unlink(path)


@pytest.fixture
def sample_docx_file():
    import docx
    doc = docx.Document()
    doc.add_heading("Cloud Architecture Principles", level=1)
    doc.add_paragraph("Microservices provide modularity and independent deployability.")
    doc.add_heading("Scalability Metrics", level=2)
    doc.add_paragraph("Horizontal pod autoscaling adjusts replica counts dynamically based on CPU utilization.")
    fd, path = tempfile.mkstemp(suffix=".docx")
    os.close(fd)
    doc.save(path)
    yield path
    if os.path.exists(path):
        os.unlink(path)


@pytest.fixture
def sample_pdf_file():
    from pypdf import PdfWriter
    writer = PdfWriter()
    # Add blank page
    writer.add_blank_page(width=612, height=792)
    fd, path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    with open(path, "wb") as f:
        writer.write(f)
    yield path
    if os.path.exists(path):
        os.unlink(path)


# ── Extractor Tests ───────────────────────────────────────────────

def test_extract_txt(sample_txt_file):
    res = DocumentExtractor.extract(sample_txt_file)
    assert res["ext"] == ".txt"
    assert "Machine learning" in res["full_text"]
    assert res["char_count"] > 50
    assert res["error"] is None
    assert res["total_pages"] == 1


def test_extract_docx(sample_docx_file):
    res = DocumentExtractor.extract(sample_docx_file)
    assert res["ext"] == ".docx"
    assert "Cloud Architecture Principles" in res["full_text"]
    assert "Scalability Metrics" in res["full_text"]
    assert len(res["pages"]) >= 2
    assert res["error"] is None


def test_extract_scanned_pdf(sample_pdf_file):
    res = DocumentExtractor.extract(sample_pdf_file)
    assert res["ext"] == ".pdf"
    assert res["is_scanned"] is True
    assert "scanned image" in res["error"]


def test_extract_missing_file():
    with pytest.raises(DocumentExtractionError) as exc_info:
        DocumentExtractor.extract("non_existent_file_9999.pdf")
    assert "not found" in str(exc_info.value).lower()


def test_extract_unsupported_format():
    fd, path = tempfile.mkstemp(suffix=".xyz")
    with os.fdopen(fd, "w") as f:
        f.write("test")
    try:
        with pytest.raises(DocumentExtractionError) as exc_info:
            DocumentExtractor.extract(path)
        assert "unsupported" in str(exc_info.value).lower()
    finally:
        os.unlink(path)


# ── Analyst Tests ─────────────────────────────────────────────────

def test_analyst_caching_and_chunking(sample_docx_file):
    cached1 = DocumentAnalyst.load_document(sample_docx_file)
    assert isinstance(cached1, CachedDocument)
    assert len(cached1.chunks) > 0

    # Second load should return same cached object
    cached2 = DocumentAnalyst.load_document(sample_docx_file)
    assert cached1 is cached2


def test_analyst_retrieval(sample_docx_file):
    cached = DocumentAnalyst.load_document(sample_docx_file)
    retrieved = DocumentAnalyst.retrieve_relevant_chunks(cached, "horizontal autoscaling", top_k=2)
    assert len(retrieved) > 0
    assert any("autoscaling" in c.text.lower() for c in retrieved)


def test_stream_analysis_generator(sample_txt_file):
    events = []
    for ev in DocumentAnalyst.stream_analysis(sample_txt_file, action="summarize"):
        events.append(ev)
        if len(events) >= 3:
            break

    assert events[0]["type"] == "status"
    assert events[0]["stage"] == "reading"
    assert events[1]["type"] == "status"
    assert events[1]["stage"] == "extracting"


# ── API Route Tests ───────────────────────────────────────────────

def test_api_document_info(sample_txt_file):
    resp = client.get(
        "/omega/document/info",
        params={"path": sample_txt_file},
        headers=API_HEADERS
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == os.path.basename(sample_txt_file)
    assert data["can_extract"] is True
    assert data["char_count"] > 50


def test_api_document_recent():
    resp = client.get("/omega/document/recent", headers=API_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert "documents" in data
    assert isinstance(data["documents"], list)


def test_api_document_stream_missing_file():
    resp = client.post(
        "/omega/document/stream",
        json={"path": "missing_test_file.pdf", "action": "summarize"},
        headers=API_HEADERS
    )
    assert resp.status_code == 404


def test_extract_pptx(tmp_path):
    import zipfile
    pptx_path = tmp_path / "deck.pptx"
    slide1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<p:cSld><p:spTree><p:sp><p:txBody>'
        '<a:p><a:r><a:t>Quantum Computing Basics</a:t></a:r></a:p>'
        '<a:p><a:r><a:t>Qubits support superposition and entanglement.</a:t></a:r></a:p>'
        '</p:txBody></p:sp></p:spTree></p:cSld></p:sld>'
    )
    notes1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:notes xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<p:cSld><p:spTree><p:sp><p:txBody>'
        '<a:p><a:r><a:t>Explain Bloch sphere visually.</a:t></a:r></a:p>'
        '</p:txBody></p:sp></p:spTree></p:cSld></p:notes>'
    )
    with zipfile.ZipFile(pptx_path, "w") as zf:
        zf.writestr("ppt/slides/slide1.xml", slide1)
        zf.writestr("ppt/notesSlides/notesSlide1.xml", notes1)

    res = DocumentExtractor.extract(str(pptx_path))
    assert res["ext"] == ".pptx"
    assert res["total_pages"] == 1
    assert "Quantum Computing Basics" in res["full_text"]
    assert "Bloch sphere" in res["full_text"]
    assert res["error"] is None


def test_stream_analysis_rejects_empty_ollama_response(sample_txt_file):
    from unittest.mock import patch

    with patch("omega.document.analyst.ollama.chat", return_value=iter([{"message": {"content": ""}}])):
        events = list(DocumentAnalyst.stream_analysis(sample_txt_file, action="analyze"))

    assert events[-1]["type"] == "error"
    assert "empty response" in events[-1]["error"].lower()
    assert not any(e.get("type") == "done" for e in events)


def test_stream_analysis_large_doc_hierarchical_and_followup(tmp_path):
    from unittest.mock import patch

    large_doc = tmp_path / "large_report.txt"
    section_a = "SECTION_ALPHA: Renewable solar microgrids increased rural uptime by 42%.\n\n" * 60
    section_b = "SECTION_MIDDLE: Solid-state battery chemistry reduced thermal runaway risk.\n\n" * 60
    section_c = "SECTION_OMEGA: Final conclusion recommends decentralized storage hubs.\n\n" * 60
    large_doc.write_text(section_a + section_b + section_c, encoding="utf-8")

    map_prompts = []

    def fake_ollama_chat(model, messages, stream=False):
        if not stream:
            map_prompts.append(messages[-1]["content"])
            return {"message": {"content": f"Distilled section summary ({len(map_prompts)})."}}
        user_txt = messages[-1]["content"]
        assert "Distilled section summary (1)." in user_txt
        return iter([
            {"message": {"content": "### Document Overview\nMicrogrids & storage analysis.\n"}},
            {"message": {"content": "### Conclusions & Key Takeaways\nDecentralized storage works."}},
        ])

    with patch("omega.document.analyst.ollama.chat", side_effect=fake_ollama_chat):
        events = list(DocumentAnalyst.stream_analysis(str(large_doc), action="analyze"))

    assert len(map_prompts) >= 2
    assert any("SECTION_MIDDLE" in p for p in map_prompts)
    assert events[-1]["type"] == "done"
    assert "Microgrids & storage analysis" in events[-1]["full_text"]

    # Follow-up should retain context and stream grounded response
    with patch("omega.document.analyst.ollama.chat", return_value=iter([{"message": {"content": "Thermal runaway risk was reduced."}}])):
        q_events = list(DocumentAnalyst.stream_analysis(str(large_doc), action="ask", query="What happened to battery safety?"))
    assert q_events[-1]["type"] == "done"
    assert "Thermal runaway risk" in q_events[-1]["full_text"]


def test_frontend_error_not_swallowed_and_no_fake_complete():
    api_code = (ROOT_DIR / "src" / "api.ts").read_text(encoding="utf-8") if False else ""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    api_ts = (root / "src" / "api.ts").read_text(encoding="utf-8")
    morph_tsx = (root / "src" / "components" / "MorphOrb.tsx").read_text(encoding="utf-8")
    assert 'if (parseErr instanceof Error && parseErr.message.includes("Document analysis"))' not in api_ts
    assert '|| "Analysis complete."' not in morph_tsx
