"""
abcd Forms UI - Image Components

Extracted images panel. Images from the worker pipeline are already embedded
in the form as label fields. This panel shows thumbnails for reference.
"""

import logging
from typing import Dict, Any, List, Optional
import streamlit as st

logger = logging.getLogger(__name__)


def assign_image_to_form(
    form_json: Dict[str, Any],
    image_data: Dict[str, Any],
    section_index: int,
    field_index: int = None,
    insert_as_new_field: bool = False,
    insert_after_sort_order: int = None,
) -> Optional[Dict[str, Any]]:
    """
    Assign an image to the form JSON.

    Args:
        form_json: Current form JSON
        image_data: Image metadata including data_url
        section_index: Section to add/attach image to
        field_index: Field index for attachment (None if inserting new)
        insert_as_new_field: If True, create new image field; if False, attach to existing field
        insert_after_sort_order: Sort order to insert after (for new fields)

    Returns:
        Updated form JSON on success, or None if validation fails
    """
    import copy

    form_json = copy.deepcopy(form_json)

    # Validate form_template and sections exist
    if "form_template" not in form_json:
        logger.warning("form_template not found in form_json")
        return None

    form_template = form_json["form_template"]
    if "sections" not in form_template:
        logger.warning("sections not found in form_template")
        return None

    sections = form_template["sections"]
    if section_index < 0 or section_index >= len(sections):
        logger.warning(
            f"Invalid section_index: {section_index}, sections count: {len(sections)}"
        )
        return None

    section = sections[section_index]

    # Ensure fields list exists
    if "fields" not in section:
        section["fields"] = []
    fields = section["fields"]

    logger.info(
        f"Assigning image to section {section_index}, field {field_index}, insert={insert_as_new_field}"
    )

    if insert_as_new_field:
        # Create a new image field
        if insert_after_sort_order is not None:
            new_sort_order = insert_after_sort_order + 1
            # Shift existing fields with higher sort_order
            for field in fields:
                if field.get("sort_order", 0) >= new_sort_order:
                    field["sort_order"] = field.get("sort_order", 0) + 1
        else:
            max_sort_order = max((f.get("sort_order", 0) for f in fields), default=0)
            new_sort_order = max_sort_order + 1

        new_field = {
            "sort_order": new_sort_order,
            "name": None,
            "label": image_data.get("suggested_label", "Image"),
            "type": "image",
            "required": False,
            "read_only": True,
            "info": "",
            "help_text": "",
            "help_tip": "",
            "settings": {
                "image_id": image_data.get("image_id"),
                "presigned_url": image_data.get(
                    "data_url"
                ),  # Use data_url as presigned_url for display
                "alt_text": image_data.get("suggested_label", ""),
                "width": image_data.get("width"),
                "height": image_data.get("height"),
            },
            "options": [],
        }

        fields.append(new_field)
        section["fields"] = sorted(fields, key=lambda x: x.get("sort_order", 0))
        logger.info(
            f"Successfully inserted new image field with label '{new_field['label']}'"
        )

    else:
        # Attach image to existing field
        if field_index is None or field_index < 0 or field_index >= len(fields):
            logger.warning(
                f"Invalid field_index: {field_index}, fields count: {len(fields)}"
            )
            return None

        field = fields[field_index]
        field_label = field.get("label", "Unknown")

        if field.get("settings") is None:
            field["settings"] = {}

        data_url = image_data.get("data_url")
        logger.info(
            f"Attaching image to field '{field_label}', data_url exists: {bool(data_url)}"
        )

        field["settings"]["attached_image"] = {
            "image_id": image_data.get("image_id"),
            "presigned_url": data_url,  # Use data_url for display
            "alt_text": image_data.get("suggested_label", ""),
            "width": min(image_data.get("width", 300), 400),
            "height": image_data.get("height"),
        }
        logger.info(f"Successfully attached image to field '{field_label}'")

    logger.info("Returning updated form JSON")
    return form_json


def render_extracted_images_panel(
    extracted_images: List[Dict[str, Any]],
    form_json: Dict[str, Any],
    on_assign_callback=None,
) -> None:
    """
    Render a sidebar panel showing extracted images.

    Images from the worker pipeline are already embedded in the form as label fields.
    This panel shows thumbnails for reference.
    """
    st.sidebar.markdown("---")
    st.sidebar.markdown("## 🖼️ Extracted Images")

    if not extracted_images:
        st.sidebar.caption("No images extracted from document")
        return

    st.sidebar.caption(f"{len(extracted_images)} image(s) embedded in form")

    for img in extracted_images:
        img.get("image_id", "unknown")
        image_url = img.get("data_url") or img.get("presigned_url")
        suggested_label = img.get("suggested_label", "Image")
        page = img.get("page")
        width = img.get("width", 0)
        height = img.get("height", 0)

        with st.sidebar.container():
            if image_url:
                try:
                    st.sidebar.image(image_url, width=120, caption=suggested_label)
                except Exception:
                    st.sidebar.caption(f"📷 {suggested_label}")
            else:
                st.sidebar.caption(f"📷 {suggested_label}")

            meta_parts = []
            if page:
                meta_parts.append(f"Page {page}")
            if width and height:
                meta_parts.append(f"{width}×{height}")
            if meta_parts:
                st.sidebar.caption(" | ".join(meta_parts))
            st.sidebar.markdown("---")
