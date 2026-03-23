"""
abcd Forms - Form JSON to HTML Converter

Converts the form JSON schema into a standalone, printable HTML document.
Shared between the UI (download button) and the worker (S3 persistence).
"""

import html
import re
from typing import Dict, Any, List


def _escape(text: str) -> str:
    return html.escape(str(text)) if text else ""


def _render_field_html(field: Dict[str, Any]) -> str:
    field_type = field.get("type", "single_text")
    label = _escape(field.get("label", "Untitled Field"))
    required = field.get("required", False)
    read_only = "readonly" if field.get("read_only", False) else ""
    help_text = _escape(field.get("help_text", ""))
    help_tip = _escape(field.get("help_tip", ""))
    options = field.get("options", [])
    settings = field.get("settings") or {}
    info = field.get("info", "")

    req_mark = ' <span class="required">*</span>' if required else ""
    tooltip = " ".join(filter(None, [help_text, help_tip]))
    hint_html = f'<div class="hint">{_escape(tooltip)}</div>' if tooltip else ""

    info_html = ""
    if info:
        clean = re.sub(r"<img[^>]*>", "", info, flags=re.IGNORECASE)
        clean = re.sub(r"</?p>|</?br\s*/?>", " ", clean, flags=re.IGNORECASE)
        clean = html.unescape(clean).strip()
        if clean:
            info_html = f'<div class="info">{_escape(clean)}</div>'

    lines: List[str] = []

    if field_type in ("single_text", "email"):
        placeholder = 'placeholder="email@example.com"' if field_type == "email" else ""
        lines.append(
            f'<div class="field">'
            f"<label>{label}{req_mark}</label>{info_html}{hint_html}"
            f'<input type="text" {placeholder} {read_only}/>'
            f"</div>"
        )

    elif field_type == "textArea":
        lines.append(
            f'<div class="field">'
            f"<label>{label}{req_mark}</label>{info_html}{hint_html}"
            f'<textarea rows="3" {read_only}></textarea>'
            f"</div>"
        )

    elif field_type == "number":
        lines.append(
            f'<div class="field">'
            f"<label>{label}{req_mark}</label>{info_html}{hint_html}"
            f'<input type="number" {read_only}/>'
            f"</div>"
        )

    elif field_type == "name":
        lines.append(
            f'<div class="field">'
            f"<label>{label}{req_mark}</label>{info_html}{hint_html}"
            f'<div class="field-row">'
            f'<input type="text" placeholder="First Name" {read_only}/>'
            f'<input type="text" placeholder="Last Name" {read_only}/>'
            f"</div></div>"
        )

    elif field_type == "address":
        lines.append(
            f'<div class="field">'
            f"<label>{label}{req_mark}</label>{info_html}{hint_html}"
            f'<input type="text" placeholder="Street Address" {read_only}/>'
            f'<div class="field-row">'
            f'<input type="text" placeholder="City" {read_only}/>'
            f'<input type="text" placeholder="State" {read_only}/>'
            f'<input type="text" placeholder="Postal Code" {read_only}/>'
            f"</div></div>"
        )

    elif field_type == "radio":
        opts_html = "".join(
            f'<label class="option"><input type="radio" name="{label}" {read_only}/> '
            f'{_escape(o.get("value", ""))}</label>'
            for o in options
        )
        lines.append(
            f'<div class="field">'
            f"<label>{label}{req_mark}</label>{info_html}{hint_html}"
            f'<div class="options">{opts_html}</div>'
            f"</div>"
        )

    elif field_type == "checkbox":
        if options:
            opts_html = "".join(
                f'<label class="option"><input type="checkbox" {read_only}/> '
                f'{_escape(o.get("value", ""))}</label>'
                for o in options
            )
            lines.append(
                f'<div class="field">'
                f"<label>{label}{req_mark}</label>{info_html}{hint_html}"
                f'<div class="options">{opts_html}</div>'
                f"</div>"
            )
        else:
            lines.append(
                f'<div class="field">'
                f'<label class="option"><input type="checkbox" {read_only}/> '
                f"{label}{req_mark}</label>{hint_html}"
                f"</div>"
            )

    elif field_type == "file":
        lines.append(
            f'<div class="field">'
            f"<label>{label}{req_mark}</label>{info_html}{hint_html}"
            f'<input type="file" {read_only}/>'
            f"</div>"
        )

    elif field_type == "image":
        image_url = settings.get("presigned_url") or settings.get("s3_uri", "")
        alt_text = _escape(settings.get("alt_text", "Form image"))
        if image_url and not image_url.startswith("s3://"):
            lines.append(
                f'<div class="field">'
                f"<label>{label}</label>"
                f'<img src="{_escape(image_url)}" alt="{alt_text}" class="form-image"/>'
                f"</div>"
            )
        else:
            lines.append(
                f'<div class="field">'
                f"<label>{label}</label>"
                f'<div class="placeholder">Image: {alt_text}</div>'
                f"</div>"
            )

    elif field_type == "label":
        img_match = (
            re.search(r'<img[^>]+src=["\']([^"\']+)["\']', info or "", re.IGNORECASE)
            if info
            else None
        )
        img_tag = ""
        if img_match:
            src = img_match.group(1)
            if not src.startswith("s3://"):
                img_tag = (
                    f'<img src="{_escape(src)}" alt="{label}" class="form-image"/>'
                )
        lines.append(
            f'<div class="field label-field"><strong>{label}</strong>{img_tag}</div>'
        )

    elif field_type == "link":
        lines.append(f'<div class="field"><a href="#">{label}</a></div>')

    elif field_type in ("date", "expiry_date"):
        lines.append(
            f'<div class="field">'
            f"<label>{label}{req_mark}</label>{info_html}{hint_html}"
            f'<input type="date" {read_only}/>'
            f"</div>"
        )

    else:
        lines.append(
            f'<div class="field">'
            f"<label>{label}{req_mark} <em>({_escape(field_type)})</em></label>"
            f'<input type="text" {read_only}/>'
            f"</div>"
        )

    if settings.get("attached_image"):
        attached = settings["attached_image"]
        url = attached.get("presigned_url") or attached.get("s3_uri", "")
        alt = _escape(attached.get("alt_text", "Attached image"))
        if url and not url.startswith("s3://"):
            lines.append(f'<img src="{_escape(url)}" alt="{alt}" class="form-image"/>')

    return "\n".join(lines)


def _render_section_html(section: Dict[str, Any]) -> str:
    title = _escape(section.get("title", "Untitled Section"))
    fields = sorted(section.get("fields", []), key=lambda f: f.get("sort_order", 0))
    fields_html = "\n".join(_render_field_html(f) for f in fields)
    return f"<fieldset><legend>{title}</legend>\n{fields_html}\n</fieldset>"


def form_json_to_html(form_json: Dict[str, Any]) -> str:
    """Convert a form JSON schema to a standalone HTML document."""
    title = _escape(form_json.get("title", "Untitled Form"))
    description = form_json.get("description", "")
    category = form_json.get("category", {}).get("title", "")

    if description:
        description = html.unescape(
            description.replace("<p>", "").replace("</p>", " ").replace("<br>", " ")
        ).strip()

    form_template = form_json.get("form_template", {})
    sections = sorted(
        form_template.get("sections", []),
        key=lambda s: s.get("sort_order", 0),
    )

    sections_html = "\n".join(_render_section_html(s) for s in sections)

    desc_html = (
        f'<p class="description">{_escape(description)}</p>' if description else ""
    )
    cat_html = (
        f'<p class="category">Category: {_escape(category)}</p>' if category else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>{title}</title>
<style>
  *, *::before, *::after {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    max-width: 900px; margin: 0 auto; padding: 2rem 1.5rem;
    color: #1a1a1a; background: #fff; line-height: 1.5;
  }}
  h1 {{ margin: 0 0 0.25rem; font-size: 1.75rem; }}
  .category {{ color: #666; font-size: 0.9rem; margin: 0 0 0.5rem; }}
  .description {{ color: #444; margin: 0 0 1.5rem; }}
  fieldset {{
    border: 1px solid #ddd; border-radius: 8px; padding: 1.25rem 1.5rem;
    margin: 0 0 1.5rem; background: #fafafa;
  }}
  legend {{
    font-weight: 600; font-size: 1.1rem; padding: 0 0.5rem;
    color: #333;
  }}
  .field {{ margin: 0.75rem 0; }}
  .field label {{ display: block; font-weight: 500; margin-bottom: 0.25rem; }}
  .field input[type="text"],
  .field input[type="number"],
  .field input[type="date"],
  .field textarea {{
    width: 100%; padding: 0.5rem 0.75rem; border: 1px solid #ccc;
    border-radius: 4px; font-size: 0.95rem; font-family: inherit;
  }}
  .field input[type="file"] {{ font-size: 0.9rem; }}
  .field-row {{ display: flex; gap: 0.75rem; }}
  .field-row input {{ flex: 1; }}
  .required {{ color: #e53e3e; }}
  .hint {{ font-size: 0.8rem; color: #888; margin: 0.15rem 0 0.35rem; }}
  .info {{ font-size: 0.85rem; color: #555; margin-bottom: 0.35rem; font-style: italic; }}
  .options {{ display: flex; flex-wrap: wrap; gap: 0.5rem 1.25rem; margin-top: 0.25rem; }}
  .option {{ display: flex; align-items: center; gap: 0.35rem; font-weight: normal; cursor: pointer; }}
  .label-field {{ font-size: 1rem; padding: 0.25rem 0; }}
  .form-image {{ max-width: 360px; height: auto; margin: 0.5rem 0; border-radius: 4px; }}
  .placeholder {{
    border: 2px dashed #ccc; padding: 1.5rem; text-align: center;
    color: #999; border-radius: 4px; font-size: 0.9rem;
  }}
  .submit-row {{ margin-top: 2rem; text-align: center; }}
  .submit-row button {{
    padding: 0.65rem 2.5rem; font-size: 1rem; border: none;
    border-radius: 6px; cursor: pointer; font-weight: 600;
  }}
  .btn-primary {{ background: #2563eb; color: #fff; }}
  .btn-primary:hover {{ background: #1d4ed8; }}
  @media print {{
    body {{ padding: 0; }}
    fieldset {{ break-inside: avoid; }}
    .submit-row {{ display: none; }}
  }}
</style>
</head>
<body>
<h1>{title}</h1>
{cat_html}
{desc_html}
<form>
{sections_html}
<div class="submit-row">
  <button type="submit" class="btn-primary">Submit</button>
</div>
</form>
</body>
</html>"""
