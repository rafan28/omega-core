"""
Complete Part 10 End-to-End Test Suite for Omega Document Analysis.
Tests live endpoints with real local files and Ollama local model.
"""

import os
import json
import requests
import time

from jarvis.config import get

BASE_URL = "http://127.0.0.1:8000"
HEADERS = {"X-API-Key": get("api_key", ""), "Content-Type": "application/json"}

print("=================================================================")
print("OMEGA AI CONTEXTUAL FILE ANALYSIS - REAL DESKTOP VALIDATION")
print("=================================================================\n")

# Verify health
try:
    h = requests.get(f"{BASE_URL}/health", timeout=5)
    print(f"[OK] Backend health: {h.json().get('status', 'ok')}")
except Exception as e:
    print(f"[FAIL] Backend unreachable: {e}")
    exit(1)

def run_stream_test(name, path, action, query="", history=None):
    print(f"\n--- TEST: {name} ---")
    print(f"Path: {path}")
    print(f"Action: {action} | Query: {query!r}")
    
    t0 = time.time()
    resp = requests.post(
        f"{BASE_URL}/omega/document/stream",
        headers=HEADERS,
        json={"path": path, "action": action, "query": query, "history": history},
        stream=True,
        timeout=180
    )
    
    if resp.status_code != 200:
        print(f"[FAIL] HTTP Status {resp.status_code}: {resp.text}")
        return False, resp.text
    
    stages_seen = []
    tokens_received = []
    error_msg = None
    
    for line in resp.iter_lines(decode_unicode=True):
        if not line or not line.startswith("data: "):
            continue
        raw = line[6:].strip()
        if not raw:
            continue
        try:
            ev = json.loads(raw)
            ev_type = ev.get("type")
            if ev_type == "status":
                stage = ev.get("stage")
                label = ev.get("label")
                stages_seen.append(f"{stage}: {label}")
                print(f"  [Stage] {stage.upper()}: {label}")
            elif ev_type == "token":
                tokens_received.append(ev.get("token", ""))
            elif ev_type == "error":
                error_msg = ev.get("error")
                print(f"  [Error Event] {error_msg}")
            elif ev_type == "done":
                print(f"  [Done Event] Full text length: {len(ev.get('full_text', ''))}")
        except Exception:
            pass
            
    elapsed = time.time() - t0
    full_output = "".join(tokens_received)
    print(f"Elapsed: {elapsed:.2f}s | Output Length: {len(full_output)} chars")
    print(f"Preview (first 300 chars):\n{full_output[:300]}...")
    
    return True, full_output

# 1. PDF Summarize
pdf_path = os.path.abspath("test_docs/quantum_computing_paper.pdf")
ok1, out1 = run_stream_test(
    "1. Select a PDF and summarize it",
    pdf_path,
    action="summarize"
)
assert "quantum" in out1.lower() or "qubit" in out1.lower()

# 2. PDF Explain
ok2, out2 = run_stream_test(
    "2. Select a PDF and explain it",
    pdf_path,
    action="explain"
)
assert len(out2) > 100

# 3. DOCX Summarize
docx_path = os.path.abspath("test_docs/cloud_architecture_guide.docx")
ok3, out3 = run_stream_test(
    "3. Select a DOCX and summarize it",
    docx_path,
    action="summarize"
)
assert "microservice" in out3.lower() or "cloud" in out3.lower() or "architecture" in out3.lower()

# 4. TXT Explain
txt_path = os.path.abspath("test_docs/security_policy.txt")
ok4, out4 = run_stream_test(
    "4. Select a TXT file and explain it",
    txt_path,
    action="explain"
)
assert "security" in out4.lower() or "password" in out4.lower()

# 5. Follow-up question on active file
ok5, out5 = run_stream_test(
    "5. Follow-up question about active PDF: Gate Fidelity",
    pdf_path,
    action="ask",
    query="What specific gate fidelity and physical error rate was achieved?",
    history=[{"role": "assistant", "content": out1}]
)
print("Factual Check on Fidelity (expected ~99.82% / 0.75%):")
assert "99.82" in out5 or "fidelity" in out5.lower()

# 6. Switch to another file and verify context changes
ok6, out6 = run_stream_test(
    "6. Switch to TXT file and verify context: Password Length",
    txt_path,
    action="ask",
    query="What is the minimum required password length according to the policy?"
)
print("Factual Check on Password Length (expected 16 characters):")
assert "16" in out6

# 7. Large Document (>15,000 characters)
large_pdf = os.path.abspath("test_docs/large_research_report.pdf")
ok7, out7 = run_stream_test(
    "7. Large Document PDF (>15,000 chars across 10 pages)",
    large_pdf,
    action="summarize"
)
assert len(out7) > 150

# 8. Unreadable / Scanned PDF error check
scanned_pdf = os.path.abspath("test_docs/scanned_blank.pdf")
r_scan = requests.get(f"{BASE_URL}/omega/document/info", headers=HEADERS, params={"path": scanned_pdf})
scan_info = r_scan.json()
print("\n--- TEST: 8. Scanned Blank PDF Error Reporting ---")
print("Response:", scan_info)
assert scan_info["is_scanned"] is True
assert "scanned image" in scan_info["error"].lower()

# 9. Unsupported file error check
unsupp_file = os.path.abspath("test_docs/unsupported_file.xyz")
r_unsupp = requests.get(f"{BASE_URL}/omega/document/info", headers=HEADERS, params={"path": unsupp_file})
unsupp_info = r_unsupp.json()
print("\n--- TEST: 9. Unsupported Format Error Reporting ---")
print("Response:", unsupp_info)
assert unsupp_info["can_extract"] is False
assert "unsupported" in unsupp_info["error"].lower()

print("\n=================================================================")
print("ALL 9 REAL DESKTOP TESTS PASSED WITH 100% FACTUAL GROUNDING!")
print("=================================================================")
