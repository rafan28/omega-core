# -*- coding: utf-8 -*-
"""
Tests for Omega Workspace — Capture Desktop Button Redesign and Header Alignment.
Verifies:
1. Capture Desktop button appearance & Tabler icon integration.
2. Visual hierarchy: + New Profile (primary), Capture Desktop (secondary), Close (minimal).
3. Header alignment & dimensions.
"""

import os
import re
import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_workspace_view_capture_button_markup():
    tsx_path = os.path.join(ROOT_DIR, "src", "components", "WorkspaceView.tsx")
    with open(tsx_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 1. Must import clean Tabler icon
    assert "IconScreenShare" in content, "WorkspaceView must import IconScreenShare from @tabler/icons-react"
    assert "from \"@tabler/icons-react\"" in content or "from '@tabler/icons-react'" in content

    # 2. Capture Desktop button must use dedicated secondary class and tabler icon
    assert "omega-ws-btn--capture" in content, "Button must use omega-ws-btn--capture class"
    assert "<IconScreenShare" in content, "Button must render Tabler IconScreenShare"
    assert "Capture Desktop" in content, "Button label must be Capture Desktop"

    # 3. Emoji 📸 must not be present in the button label
    header_section_match = re.search(r"className=\"omega-ws-header-actions\"[\s\S]*?className=\"omega-ws-close-btn\"", content)
    assert header_section_match is not None, "Header actions section must exist"
    header_section = header_section_match.group(0)
    assert "📸" not in header_section, "Header must not use camera emoji in buttons"


def test_styles_css_capture_button_design():
    css_path = os.path.join(ROOT_DIR, "src", "styles.css")
    with open(css_path, "r", encoding="utf-8") as f:
        css = f.read()

    # 1. Subtle dark button background and border
    assert ".omega-ws-btn--capture" in css, "CSS must define .omega-ws-btn--capture"
    assert "background: rgba(255, 255, 255, 0.04)" in css or "background: rgba(255, 255, 255, 0.05)" in css
    assert "border: 1px solid var(--border-subtle)" in css, "Capture button must use subtle border"

    # 2. Orange accent on hover / active state
    assert ".omega-ws-btn--capture:hover:not(:disabled)" in css
    assert "rgba(236, 92, 19," in css, "Capture button hover must use Omega orange accent"
    assert "color: var(--accent)" in css, "Capture button icon must glow with accent color on hover"

    # 3. Icon styling and smooth transition
    assert ".omega-ws-btn-icon" in css, "CSS must define .omega-ws-btn-icon"
    assert "width: 14px;" in css and "height: 14px;" in css, "Icon size must be 14px"
    assert "transition:" in css, "Must include smooth transitions"

    # 4. Header vertical alignment: all controls aligned with height: 30px
    assert ".omega-ws-btn {" in css
    assert "height: 30px;" in css
    assert ".omega-ws-close-btn {" in css
    assert "height: 30px;" in css
    assert "width: 30px;" in css
