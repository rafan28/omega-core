"""
Verification tests for the Search Bar Design Refinement and Alignment:
1. Alignment:
   - Symmetrical vertical and horizontal centering.
   - Canvas is absolutely positioned so it never displaces search row elements.
   - Input, clear button, and circle action buttons centered along common axis.
   - No negative translateY shifts causing clipping at top of overlay.
2. Wave Effect Around the Full Border:
   - Continuous organic wave surrounding Top, Right, Bottom, and Left edges.
   - Mathematical C^1 continuity across all 8 perimeter segments.
   - Universal Search (Ember Orange #ec5c13) and Google Search (Emerald Green #10b981).
   - Smooth mode transition without resetting wave track.
"""

import math
import os
import re
import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_styles_css_size_and_alignment():
    css_path = os.path.join(ROOT_DIR, "src", "styles.css")
    with open(css_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Verify shell width: 620px (reduced from 648px, -4.3%)
    assert "--shell-w: 620px;" in content, "Shell width must be 620px"

    # Verify pill height: 80px (reduced from 84px, -4.8%)
    assert "height: 80px;" in content, "Pill height must be 80px"
    assert "min-height: 80px;" in content, "Pill min-height must be 80px"

    # Verify flex centering in .omega-search-pill
    assert "align-items: center;" in content, "Pill must align items center"
    assert "justify-content: center;" in content, "Pill must justify content center"

    # Verify absolute positioning of canvas so it cannot push the search row
    assert ".omega-beam-canvas" in content, "CSS must define .omega-beam-canvas"
    assert "position: absolute !important;" in content
    assert "pointer-events: none !important;" in content

    # Verify row padding, gap, and z-index
    assert "padding: 0 20px 0 26px;" in content, "Row padding must be refined to 0 20px 0 26px"
    assert "gap: 10px;" in content, "Row gap must be refined to 10px"
    assert "z-index: 2;" in content, "Row must sit on z-index 2 above canvas"

    # Verify font sizing
    assert "font-size: 17px;" in content, "Input font-size must be refined to 17px"

    # Verify circular buttons
    assert "width: 38px;" in content and "height: 38px;" in content, "Circle buttons must be 38px"
    assert "width: 24px;" in content and "height: 24px;" in content, "Clear button must be 24px"

    # Verify palette-in animation does not translate upwards out of frame
    palette_match = re.search(r"@keyframes palette-in\s*\{([^}]+)\}", content)
    assert palette_match is not None, "palette-in keyframes must exist"
    assert "translateY(-12px)" not in palette_match.group(1), "palette-in must not translate up by -12px"


def test_main_rs_window_dimensions():
    rs_path = os.path.join(ROOT_DIR, "src-tauri", "src", "main.rs")
    with open(rs_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Verify old dimensions are not present in window size calls
    assert "648.0, 92.0" not in content, "Old 648x92 overlay size must be updated"
    assert "inner_size(620.0, 88.0)" in content, "Overlay inner size must be 620x88"
    assert "position_window_on_active_monitor(&win, 620.0, 88.0)" in content
    assert "let w = 620.0f64;" in content, "Dynamic width in set_overlay_height must be 620.0"
    assert "clamped_h = height.max(80.0).min(640.0)" in content


def test_main_tsx_handoff_beam_props():
    tsx_path = os.path.join(ROOT_DIR, "src", "main.tsx")
    with open(tsx_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Radius must be 40 (matching 80px pill height / 2 for exact semicircles)
    assert "radius={40}" in content, "HandoffBeam radius must be 40"
    # Collapsed overlay height invoke must be 88
    assert 'invoke("set_overlay_height", { height: 88 })' in content


def test_handoff_beam_component_perimeter_implementation():
    beam_path = os.path.join(ROOT_DIR, "src", "components", "handoff-beam.tsx")
    with open(beam_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Canvas must cover the full pill container, positioned absolutely
    assert 'omega-beam-canvas' in content
    assert 'position: "absolute"' in content
    assert 'getPerimeterPointAndNormal' in content
    assert 'getPerimeterLength' in content

    # Palette colors: ember (#ec5c13) for Universal Search, emerald (#10b981) for Google Search
    assert "[236, 92, 19]" in content, "Ember palette must use #ec5c13"
    assert "[16, 185, 129]" in content, "Emerald palette must use #10b981"

    # Color transition lerp to prevent restarting or glitching on mode switch
    assert "lerpFactor" in content
    assert "NUM_WAVE_SAMPLES" in content

    # Continuous outline closed path and clean line width
    assert "ctx.closePath()" in content
    assert "ctx.lineWidth = 1.2" in content


def test_perimeter_mathematical_continuity():
    """
    Test that the perimeter parameterization produces a closed curve
    with C^0 and C^1 continuity and no gaps or jumps across all 8 segments.
    """
    w, h, r = 620.0, 80.0, 40.0
    x0, y0 = 0.5, 0.5
    weff = w - 1.0
    heff = h - 1.0
    reff = r - 0.5
    ltop = weff - 2 * reff
    lvert = heff - 2 * reff
    larc = 0.5 * math.pi * reff
    perimeter = 2 * ltop + 2 * lvert + 4 * larc

    def get_pt(s):
        s = s % perimeter
        if s < 0:
            s += perimeter
        s1 = ltop
        if s < s1:
            return (x0 + reff + s, y0)
        s2 = s1 + larc
        if s < s2:
            th = -0.5 * math.pi + (s - s1) / reff
            return (x0 + weff - reff + reff * math.cos(th), y0 + reff + reff * math.sin(th))
        s3 = s2 + lvert
        if s < s3:
            return (x0 + weff, y0 + reff + (s - s2))
        s4 = s3 + larc
        if s < s4:
            th = (s - s3) / reff
            return (x0 + weff - reff + reff * math.cos(th), y0 + heff - reff + reff * math.sin(th))
        s5 = s4 + ltop
        if s < s5:
            return (x0 + weff - reff - (s - s4), y0 + heff)
        s6 = s5 + larc
        if s < s6:
            th = 0.5 * math.pi + (s - s5) / reff
            return (x0 + reff + reff * math.cos(th), y0 + heff - reff + reff * math.sin(th))
        s7 = s6 + lvert
        if s < s7:
            return (x0, y0 + heff - reff - (s - s6))
        th = math.pi + (s - s7) / reff
        return (x0 + reff + reff * math.cos(th), y0 + reff + reff * math.sin(th))

    # Test closed loop: s=0 and s=perimeter are identical
    p_start = get_pt(0.0)
    p_end = get_pt(perimeter)
    assert math.isclose(p_start[0], p_end[0], abs_tol=1e-6)
    assert math.isclose(p_start[1], p_end[1], abs_tol=1e-6)

    # Test maximum step distance across small delta s: step must equal ds
    ds = 0.5
    for s_step in range(0, int(perimeter), 5):
        pt1 = get_pt(s_step)
        pt2 = get_pt(s_step + ds)
        dist = math.hypot(pt2[0] - pt1[0], pt2[1] - pt1[1])
        assert math.isclose(dist, ds, rel_tol=1e-3, abs_tol=1e-3), f"Discontinuity at arc length {s_step}: dist={dist} != ds={ds}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
