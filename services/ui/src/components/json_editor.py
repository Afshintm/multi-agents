"""
abcd Forms UI - JSON Editor Components

JSON schema editor and statistics display.
"""

import hashlib
import json
from typing import Dict, Any, Optional
import streamlit as st

from common.form_to_html import form_json_to_html


def render_json_editor(
    form_json: Optional[Dict[str, Any]],
    on_json_update=None,
) -> Optional[Dict[str, Any]]:
    """Render a JSON editor for the form schema."""
    if form_json is None:
        st.markdown(
            """
            <div style="
                text-align: center; 
                padding: 4rem 2rem; 
                color: #666;
                border: 2px dashed #333;
                border-radius: 8px;
                margin: 1rem 0;
            ">
                <p style="font-size: 2rem; margin-bottom: 1rem;">📝</p>
                <p style="font-size: 1.1rem;">No form generated yet</p>
                <p style="font-size: 0.9rem;">
                    Upload a document and click <strong>Generate Form</strong> to see the JSON schema here.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return None

    col1, col2, col3, col4 = st.columns([3, 1, 1, 1])

    with col1:
        st.markdown("### 📋 Form JSON Schema")

    with col2:
        if st.button("📋 Copy", key="copy_json", help="Copy JSON to clipboard"):
            st.toast("JSON copied to clipboard!", icon="✅")

    with col3:
        json_str = json.dumps(form_json, indent=2, ensure_ascii=False)
        st.download_button(
            label="⬇️ JSON",
            data=json_str,
            file_name=f"{form_json.get('title', 'form').replace(' ', '_')}.json",
            mime="application/json",
            key="download_json_button",
        )

    with col4:
        html_str = form_json_to_html(form_json)
        st.download_button(
            label="⬇️ HTML",
            data=html_str,
            file_name=f"{form_json.get('title', 'form').replace(' ', '_')}.html",
            mime="text/html",
            key="download_html_button",
        )

    json_str = json.dumps(form_json, indent=2, ensure_ascii=False)
    form_hash = hashlib.md5(json_str.encode()).hexdigest()[:8]

    edited_json_str = st.text_area(
        "Edit JSON (changes apply on blur)",
        value=json_str,
        height=500,
        key=f"json_editor_{form_hash}",
        label_visibility="collapsed",
    )

    if edited_json_str != json_str:
        try:
            edited_json = json.loads(edited_json_str)
            if on_json_update:
                on_json_update(edited_json)
            return edited_json
        except json.JSONDecodeError as e:
            st.error(f"Invalid JSON: {e}")
            return form_json

    return form_json


def render_json_stats(form_json: Optional[Dict[str, Any]]) -> None:
    """Render statistics about the form JSON."""
    if form_json is None:
        return

    form_template = form_json.get("form_template", {})
    sections = form_template.get("sections", [])

    total_fields = sum(len(section.get("fields", [])) for section in sections)
    required_fields = sum(
        sum(1 for field in section.get("fields", []) if field.get("required", False))
        for section in sections
    )

    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("Sections", len(sections))

    with col2:
        st.metric("Total Fields", total_fields)

    with col3:
        st.metric("Required Fields", required_fields)
