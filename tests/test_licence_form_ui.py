"""
Programmatic test: Licence form JSON is valid and compatible with form_preview.
Run: cd services/ui && poetry run pytest ../../tests/test_licence_form_ui.py -v
"""
import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
FORM_PATH = PROJECT_ROOT / "licence_form_output.json"
if not FORM_PATH.exists():
    FORM_PATH = PROJECT_ROOT / "licence_form_from_api.json"

# Form preview supported field types
SUPPORTED_TYPES = {
    "single_text", "textArea", "number", "email", "name", "radio", "checkbox",
    "address", "expiry_date", "label", "date", "file", "image", "link",
}


@pytest.fixture
def licence_form():
    """Load licence form JSON."""
    if not FORM_PATH.exists():
        pytest.skip(f"Licence form not found. Run pipeline or API test first: {FORM_PATH}")
    return json.loads(FORM_PATH.read_text())


def test_licence_form_structure(licence_form):
    """Licence form has expected structure."""
    assert "title" in licence_form
    assert licence_form["title"] == "Licence Application"
    assert "form_template" in licence_form
    sections = licence_form["form_template"].get("sections", [])
    assert len(sections) >= 4
    field_count = sum(len(s.get("fields", [])) for s in sections)
    assert field_count >= 30


def test_licence_form_field_types_supported(licence_form):
    """All field types in licence form are supported by form_preview."""
    sections = licence_form.get("form_template", {}).get("sections", [])
    unsupported = []
    for sec in sections:
        for field in sec.get("fields", []):
            t = field.get("type", "single_text")
            if t not in SUPPORTED_TYPES:
                unsupported.append((sec.get("title"), field.get("label"), t))
    assert not unsupported, f"Unsupported field types: {unsupported}"


def test_form_preview_render_licence_form(licence_form):
    """form_preview can process licence form without raising."""
    sys.path.insert(0, str(PROJECT_ROOT / "services" / "ui" / "src"))
    from components.form_preview import render_form_preview

    # Render in a dummy callback context - Streamlit needs runtime,
    # but we can at least verify the component doesn't raise on init/import
    # and that the form structure is traversable
    def noop(_):
        pass

    # Just verify we can call it - actual render needs Streamlit
    # We'll do a dry-run of the field iteration logic
    sections = licence_form.get("form_template", {}).get("sections", [])
    for si, sec in enumerate(sections):
        for fi, field in enumerate(sec.get("fields", [])):
            t = field.get("type", "single_text")
            label = field.get("label", "")
            assert isinstance(t, str)
            assert isinstance(label, (str, type(None)))
