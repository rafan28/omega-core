"""Automated verification tests for Omega File Analysis UI & Summarize/Explain Unification."""
from pathlib import Path
import pytest
from omega.document.analyst import DocumentAnalyst, CachedDocument

ROOT = Path(__file__).resolve().parent.parent
MAIN_TSX = ROOT / "src" / "main.tsx"
MORPH_ORB = ROOT / "src" / "components" / "MorphOrb.tsx"
ANALYST_PY = ROOT / "omega" / "document" / "analyst.py"
DOCUMENT_ROUTE = ROOT / "api" / "routes" / "document.py"
STYLES_CSS = ROOT / "src" / "styles.css"


def test_main_tsx_has_single_analyze_action():
    """Verify file search results contain Analyze action chip and no separate Summarize / Explain chips."""
    code = MAIN_TSX.read_text(encoding="utf-8")
    assert 'startFileAnalysis(item, "analyze")' in code or "startFileAnalysis(item)" in code
    assert "Analyze" in code
    # Contextual action buttons should not render separate Summarize / Explain
    assert 'startFileAnalysis(item, "summarize")' not in code
    assert 'startFileAnalysis(item, "explain")' not in code


def test_morph_orb_clean_desktop_design():
    """Verify MorphOrb removes disliked AI badges and sparkles."""
    code = MORPH_ORB.read_text(encoding="utf-8")
    # Disliked badges removed
    assert "OMEGA AI" not in code
    assert "Quick Launcher" not in code
    assert "Ollama Local" not in code
    assert "mo-model-tag" not in code
    assert "Switch to Explain" not in code
    assert "Switch to Summary" not in code
    assert "✦" not in code

    # Contains understated desktop controls
    assert "IconFileText" in code
    assert "IconX" in code
    assert "IconArrowUp" in code
    assert "New Question" in code
    assert "IconCopy" in code


def test_followup_prompts_configured():
    """Verify MorphOrb provides the four requested follow-up prompts."""
    code = MORPH_ORB.read_text(encoding="utf-8")
    assert "Make this simpler" in code
    assert "Explain in more detail" in code
    assert "Give practical examples" in code
    assert "What are the main conclusions?" in code


def test_analyst_backend_unified_prompt():
    """Verify DocumentAnalyst implements the structured Analyze synthesis prompt."""
    code = ANALYST_PY.read_text(encoding="utf-8")
    assert "Document Overview" in code
    assert "Key Points & Main Findings" in code
    assert "Important Concepts & Terminology" in code
    assert "Conclusions & Key Takeaways" in code
    assert 'action: str = "analyze"' in code or "action: str = 'analyze'" in code


def test_document_route_default_action():
    """Verify FastAPI document stream route defaults to analyze."""
    code = DOCUMENT_ROUTE.read_text(encoding="utf-8")
    assert 'default="analyze"' in code or "default='analyze'" in code


def test_analyst_cached_document_stores_analysis():
    """Verify CachedDocument supports storing the unified analysis."""
    cached = CachedDocument(doc_data={"file_name": "test.pdf"}, chunks=[])
    assert hasattr(cached, "analysis")
    cached.analysis = "Generated Analysis Content"
    assert cached.analysis == "Generated Analysis Content"


def test_styles_css_search_pill_centered():
    """Verify styles.css defines clean symmetrical search pill layout."""
    css = STYLES_CSS.read_text(encoding="utf-8")
    assert ".omega-search-pill" in css
    assert "align-items: center;" in css
    assert "justify-content: center;" in css
    assert ".omega-search-row" in css
    assert ".omega-search-input" in css
    assert ".omega-circle-btn" in css
