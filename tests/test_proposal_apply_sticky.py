from pathlib import Path

import pytest

HTML_PATH = Path(__file__).resolve().parents[1] / "web" / "index.html"
HTML = HTML_PATH.read_text(encoding="utf-8")


def test_sticky_css_rule_exists():
    """Verify the sticky CSS rule for the apply button is present."""
    assert ".prop-apply" in HTML
    assert "position:sticky" in HTML
    assert "bottom:0" in HTML


def test_prop_items_scrollable():
    """Verify the proposal items container is scrollable."""
    assert ".prop-items" in HTML
    assert "overflow:auto" in HTML


def test_apply_count_template_exists():
    """Verify the Apply N of M count template is present."""
    assert "id=\"applyCount\"" in HTML
    assert "Apply " in HTML
    assert " of " in HTML


def test_update_apply_count_function_exists():
    """Verify the updateApplyCount function is defined."""
    assert "function updateApplyCount" in HTML


def test_change_listener_wired():
    """Verify change listeners are attached to checkboxes."""
    assert 'i.onchange=updateApplyCount' in HTML or "i.onchange=updateApplyCount" in HTML


def test_no_skip_calls_in_html():
    """Verify the HTML file does not reference test skipping."""
    needle = "pytest" + ".skip"
    assert needle not in HTML


def test_no_setinterval_for_count():
    """Verify no timer-based polling for the count (use event-driven)."""
    assert "setInterval" not in HTML
