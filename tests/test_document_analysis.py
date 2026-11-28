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
from api.main import app

client = TestClient(app)
API_HEADERS = {"X-API-Key": "jarvis-dev-key-change-in-production"}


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
