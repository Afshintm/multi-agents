"""
abcd Forms UI - Form Preview Components

Interactive form preview based on JSON schema.
"""

import copy
import html
import re
from typing import Dict, Any, Optional, List, Callable
import streamlit as st


def _extract_img_src_from_info(info: str) -> Optional[str]:
    """Extract first img src URL from HTML info string."""
    if not info:
        return None
    match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', info, re.IGNORECASE)
    return match.group(1) if match else None


def _strip_img_from_caption(text: str) -> str:
    """Remove img tags and clean HTML so caption doesn't show raw markup."""
    if not text:
        return ""
    # Strip img tags first
    out = re.sub(r"<img[^>]*>", "", text, flags=re.IGNORECASE)
    # Strip other common inline tags, collapse whitespace
    out = re.sub(r"</?p>|</?br\s*/?>", " ", out, flags=re.IGNORECASE)
    return out.strip()


def _update_form_image(
    form_json: Dict[str, Any],
    section_idx: int,
    field_idx: int,
    image_data: Dict[str, Any],
    is_label_with_img: bool = False,
    is_attached_image: bool = False,
) -> Dict[str, Any]:
    """Return updated form JSON with the given field's image replaced."""
    form = copy.deepcopy(form_json)
    sections = form.get("form_template", {}).get("sections", [])
    if section_idx < 0 or section_idx >= len(sections):
        return form_json
    section = sections[section_idx]
    fields = section.get("fields", [])
    sorted_fields = sorted(fields, key=lambda f: f.get("sort_order", 0))
    if field_idx < 0 or field_idx >= len(sorted_fields):
        return form_json
    field = sorted_fields[field_idx]
    data_url = image_data.get("data_url") or image_data.get("presigned_url")
    if not data_url:
        return form_json
    if is_label_with_img:
        field["info"] = (
            f'<p><img src="{data_url}" alt="{image_data.get("suggested_label", "")}"/></p>'
        )
    else:
        if "settings" not in field:
            field["settings"] = {}
        if is_attached_image:
            field["settings"]["attached_image"] = {
                "image_id": image_data.get("image_id"),
                "presigned_url": data_url,
                "alt_text": image_data.get("suggested_label", ""),
                "width": min(image_data.get("width", 300), 400),
                "height": image_data.get("height"),
            }
        else:
            field["settings"]["presigned_url"] = data_url
            field["settings"]["s3_uri"] = data_url
            field["settings"]["image_id"] = image_data.get("image_id")
            field["settings"]["alt_text"] = image_data.get("suggested_label", "")
    return form


def _render_swap_control(
    *,
    field_key: str,
    form_hash: str,
    form_json: Dict[str, Any],
    section_idx: int,
    field_idx: int,
    field: Dict[str, Any],
    extracted_images: List[Dict[str, Any]],
    on_form_update: Callable[[Dict[str, Any]], None],
    is_label_with_img: bool = False,
    is_attached_image: bool = False,
) -> None:
    """Render an expander with extracted images to swap in/out."""
    if not extracted_images or not on_form_update:
        return
    swap_key = f"swap_{field_key}_{form_hash}"
    COLS = 3
    THUMB_SIZE = 72
    with st.expander("🔄 Swap image", expanded=False):
        st.caption("Select an image to replace the current one:")
        # Rigid grid: process images row-by-row so each row aligns
        for row_start in range(0, len(extracted_images), COLS):
            row_images = extracted_images[row_start : row_start + COLS]
            cols = st.columns(COLS)
            for col_idx, img in enumerate(row_images):
                with cols[col_idx]:
                    i = row_start + col_idx
                    img_url = img.get("data_url") or img.get("presigned_url")
                    label = img.get("suggested_label", f"Image {i+1}")
                    if img_url and not img_url.startswith("s3://"):
                        try:
                            st.image(img_url, caption=label[:24], width=THUMB_SIZE)
                            if st.button(
                                "🔄",
                                key=f"{swap_key}_btn_{i}",
                                use_container_width=False,
                                help="Use this image",
                            ):
                                updated = _update_form_image(
                                    form_json,
                                    section_idx,
                                    field_idx,
                                    img,
                                    is_label_with_img=is_label_with_img,
                                    is_attached_image=is_attached_image,
                                )
                                on_form_update(updated)
                        except Exception:
                            st.caption(f"📷 {label}")


def _render_image_with_swap(
    *,
    image_url: Optional[str],
    alt_text: str,
    img_width: Optional[int],
    label: Optional[str],
    field_key: str,
    form_hash: str,
    form_json: Dict[str, Any],
    section_idx: int,
    field_idx: int,
    field: Dict[str, Any],
    extracted_images: List[Dict[str, Any]],
    on_form_update: Optional[Callable[[Dict[str, Any]], None]],
) -> None:
    """Render image field with swap control."""
    if label:
        st.markdown(f"**{label}**")
    if image_url:
        if image_url.startswith("s3://"):
            st.caption(f"📷 Image: {alt_text}")
            st.info("Image will be displayed when presigned URL is available")
        elif image_url.startswith("data:"):
            try:
                w = min(img_width or 280, 360)
                st.image(image_url, caption=alt_text, width=w)
            except Exception as e:
                st.error(f"Could not display image: {str(e)[:100]}")
        else:
            try:
                w = min(img_width or 280, 360)
                st.image(image_url, caption=alt_text, width=w)
            except Exception as e:
                st.warning(f"Could not load image: {e}")
    else:
        st.caption(f"📷 Image placeholder: {label or alt_text}")
    if extracted_images and on_form_update:
        _render_swap_control(
            field_key=field_key,
            form_hash=form_hash,
            form_json=form_json,
            section_idx=section_idx,
            field_idx=field_idx,
            field=field,
            extracted_images=extracted_images,
            on_form_update=on_form_update,
            is_label_with_img=False,
        )


def _render_field(
    field: Dict[str, Any],
    section_idx: int,
    field_idx: int,
    form_hash: str = "",
    form_json: Optional[Dict[str, Any]] = None,
    extracted_images: Optional[List[Dict[str, Any]]] = None,
    on_form_update=None,
) -> None:
    """Render a single form field based on its type."""
    field_type = field.get("type", "single_text")
    label = field.get("label", "Untitled Field")
    required = field.get("required", False)
    read_only = field.get("read_only", False)
    info = field.get("info")
    help_text = field.get("help_text", "")
    help_tip = field.get("help_tip", "")
    options = field.get("options", [])
    settings = field.get("settings") or {}

    display_label = f"{label} *" if required else label
    field_key = f"field_{form_hash}_{section_idx}_{field_idx}"

    if info:
        clean_info = html.unescape(
            info.replace("<p>", "").replace("</p>", " ").replace("<br>", " ")
        )
        # Strip img tags from caption - don't show raw HTML in tooltips/captions
        clean_info = _strip_img_from_caption(clean_info).strip()
        if clean_info:
            st.caption(f"ℹ️ {clean_info}")

    tooltip = " ".join(filter(None, [help_text, help_tip]))

    if field_type == "single_text":
        max_length = settings.get("max_length", 255) if settings else 255
        st.text_input(
            display_label,
            key=field_key,
            disabled=read_only,
            help=tooltip or None,
            max_chars=max_length,
        )

    elif field_type == "textArea":
        st.text_area(
            display_label,
            key=field_key,
            disabled=read_only,
            help=tooltip or None,
            height=120,
        )

    elif field_type == "number":
        st.number_input(
            display_label,
            key=field_key,
            disabled=read_only,
            help=tooltip or None,
            step=1,
        )

    elif field_type == "email":
        st.text_input(
            display_label,
            key=field_key,
            disabled=read_only,
            help=tooltip or None,
            placeholder="email@example.com",
        )

    elif field_type == "name":
        col1, col2 = st.columns(2)
        with col1:
            st.text_input(
                "First Name" + (" *" if required else ""),
                key=f"{field_key}_first",
                disabled=read_only,
            )
        with col2:
            st.text_input(
                "Last Name" + (" *" if required else ""),
                key=f"{field_key}_last",
                disabled=read_only,
            )

    elif field_type == "address":
        st.text_input(
            "Street Address" + (" *" if required else ""),
            key=f"{field_key}_street",
            disabled=read_only,
        )
        col1, col2, col3 = st.columns([2, 1, 1])
        with col1:
            st.text_input("City", key=f"{field_key}_city", disabled=read_only)
        with col2:
            st.text_input(
                "State/Province", key=f"{field_key}_state", disabled=read_only
            )
        with col3:
            st.text_input("Postal Code", key=f"{field_key}_postal", disabled=read_only)

    elif field_type == "radio":
        option_values = [opt.get("value", "") for opt in options]
        if option_values:
            st.radio(
                display_label,
                options=option_values,
                key=field_key,
                disabled=read_only,
                help=tooltip or None,
            )
        else:
            st.warning(f"Radio field '{label}' has no options defined")

    elif field_type == "checkbox":
        if options:
            st.markdown(f"**{display_label}**")
            if tooltip:
                st.caption(tooltip)
            for i, opt in enumerate(options):
                opt_value = opt.get("value", "")
                st.checkbox(opt_value, key=f"{field_key}_opt_{i}", disabled=read_only)
        else:
            st.checkbox(
                display_label, key=field_key, disabled=read_only, help=tooltip or None
            )

    elif field_type == "file":
        st.file_uploader(
            display_label, key=field_key, disabled=read_only, help=tooltip or None
        )

    elif field_type == "image":
        image_settings = settings or {}
        image_url = image_settings.get("presigned_url") or image_settings.get("s3_uri")
        alt_text = image_settings.get("alt_text", "Form image")
        img_width = image_settings.get("width")

        _render_image_with_swap(
            image_url=image_url,
            alt_text=alt_text,
            img_width=img_width,
            label=label,
            field_key=field_key,
            form_hash=form_hash,
            form_json=form_json or {},
            section_idx=section_idx,
            field_idx=field_idx,
            field=field,
            extracted_images=extracted_images or [],
            on_form_update=on_form_update,
        )

    elif field_type == "label":
        st.markdown(f"**{label}**")
        # Extract and render image from info HTML - don't show raw img tag
        img_url = _extract_img_src_from_info(info) if info else None
        if img_url and not img_url.startswith("s3://"):
            try:
                st.image(img_url, caption=label or None, width=280)
                if extracted_images and on_form_update and form_json:
                    _render_swap_control(
                        field_key=field_key,
                        form_hash=form_hash,
                        form_json=form_json,
                        section_idx=section_idx,
                        field_idx=field_idx,
                        field=field,
                        extracted_images=extracted_images,
                        on_form_update=on_form_update,
                        is_label_with_img=True,
                    )
            except Exception:
                st.markdown(info, unsafe_allow_html=True)
        elif info:
            # No image or S3 - render text only (strip img tags from display)
            text_only = _strip_img_from_caption(html.unescape(info))
            if text_only:
                st.markdown(text_only)

    elif field_type == "link":
        st.markdown(f"🔗 [{label}](#)")

    elif field_type in ("date", "expiry_date"):
        st.date_input(
            display_label, key=field_key, disabled=read_only, help=tooltip or None
        )

    else:
        st.text_input(
            f"{display_label} (type: {field_type})",
            key=field_key,
            disabled=read_only,
            help=tooltip or None,
        )

    # Check for attached image on any field type
    if settings and settings.get("attached_image"):
        attached = settings["attached_image"]
        attached_url = attached.get("presigned_url") or attached.get("s3_uri")
        attached_alt = attached.get("alt_text", "Attached image")
        attached_width = attached.get("width", 300)

        st.markdown("---")
        if attached_url and not attached_url.startswith("s3://"):
            try:
                st.image(
                    attached_url, caption=attached_alt, width=min(attached_width, 280)
                )
            except Exception as e:
                st.error(f"Image render error: {str(e)[:200]}")
        elif attached_url and attached_url.startswith("s3://"):
            st.warning(f"S3 URL needs presigning: {attached_alt}")
        if extracted_images and on_form_update and form_json:
            _render_swap_control(
                field_key=f"{field_key}_attached",
                form_hash=form_hash,
                form_json=form_json,
                section_idx=section_idx,
                field_idx=field_idx,
                field=field,
                extracted_images=extracted_images,
                on_form_update=on_form_update,
                is_label_with_img=False,
                is_attached_image=True,
            )


def _render_section(
    section: Dict[str, Any],
    section_idx: int,
    form_hash: str = "",
    form_json: Optional[Dict[str, Any]] = None,
    extracted_images: Optional[List[Dict[str, Any]]] = None,
    on_form_update=None,
) -> None:
    """Render a form section with its fields."""
    title = section.get("title", f"Section {section_idx + 1}")
    fields = section.get("fields", [])

    sorted_fields = sorted(fields, key=lambda f: f.get("sort_order", 0))

    with st.expander(f"📑 {title}", expanded=True):
        for field_idx, field in enumerate(sorted_fields):
            _render_field(
                field,
                section_idx,
                field_idx,
                form_hash,
                form_json=form_json,
                extracted_images=extracted_images,
                on_form_update=on_form_update,
            )
            st.markdown("")


def render_form_preview(
    form_json: Optional[Dict[str, Any]],
    extracted_images: Optional[List[Dict[str, Any]]] = None,
    on_form_update=None,
) -> None:
    """Render an interactive preview of the form based on the JSON schema."""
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
                <p style="font-size: 2rem; margin-bottom: 1rem;">👁️</p>
                <p style="font-size: 1.1rem;">Form preview will appear here</p>
                <p style="font-size: 0.9rem;">
                    Generate a form to see the interactive preview.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    title = form_json.get("title", "Untitled Form")
    description = form_json.get("description", "")
    category = form_json.get("category", {}).get("title", "")

    st.markdown(f"## {title}")

    if category:
        st.caption(f"📁 Category: {category}")

    if description:
        clean_desc = html.unescape(
            description.replace("<p>", "").replace("</p>", " ").replace("<br>", " ")
        )
        if clean_desc.strip():
            st.info(clean_desc.strip())

    st.divider()

    form_template = form_json.get("form_template", {})
    sections = form_template.get("sections", [])

    if not sections:
        st.warning("This form has no sections defined.")
        return

    sorted_sections = sorted(sections, key=lambda s: s.get("sort_order", 0))

    # Create a unique form key based on form content to force re-render on changes
    import hashlib
    import json

    form_hash = hashlib.md5(json.dumps(form_json, sort_keys=True).encode()).hexdigest()[
        :8
    ]

    # Don't use st.form - swap buttons need to trigger reruns immediately
    for section_idx, section in enumerate(sorted_sections):
        _render_section(
            section,
            section_idx,
            form_hash,
            form_json=form_json,
            extracted_images=extracted_images or [],
            on_form_update=on_form_update,
        )

    st.divider()

    col1, col2 = st.columns([3, 1])
    with col1:
        submitted = st.button(
            "📤 Submit Form", type="primary", use_container_width=True
        )
    with col2:
        st.button("💾 Save Draft", use_container_width=True)

    if submitted:
        st.success("✅ Form submitted successfully! (Preview mode - no data sent)")
