import json
import logging
import re
from typing import Dict, Any, List, Optional, Set

from agents.form_generator.state import FormGeneratorState
from common.tools import dump_json_to_file
from common.providers.s3 import get_s3_client

logger = logging.getLogger(__name__)


def _build_image_url_map(
    extracted_images: List[Dict[str, Any]],
    s3_client: Optional[Any] = None,
) -> Dict[str, str]:
    """Build mapping from filename stem to fresh presigned URL."""
    url_map: Dict[str, str] = {}
    if not extracted_images:
        return url_map

    for img in extracted_images:
        filename = img.get("filename", "")
        s3_key = img.get("s3_key", "")
        if not filename:
            continue

        presigned_url = None
        if s3_key and s3_client:
            try:
                presigned_url = s3_client.generate_presigned_download_url(
                    key=s3_key,
                    expires_in_seconds=7 * 24 * 3600,
                )
            except Exception as exc:
                logger.warning(
                    f"Failed to regenerate presigned URL for {s3_key}: {exc}"
                )

        if not presigned_url:
            presigned_url = img.get("s3_url", "")

        if presigned_url:
            url_map[filename] = presigned_url
            stem = filename.rsplit(".", 1)[0] if "." in filename else filename
            url_map[stem] = presigned_url

    return url_map


def _resolve_url(reference: str, url_map: Dict[str, str]) -> Optional[str]:
    """Resolve an image reference to the correct presigned URL."""
    if reference in url_map:
        return url_map[reference]

    for filename, url in url_map.items():
        if filename in reference:
            return url

    match = re.search(r"(page\d+_img\d+)", reference)
    if match:
        pattern = match.group(1)
        for filename, url in url_map.items():
            if pattern in filename:
                return url

    return None


def _collect_referenced_filenames(form_json: Dict[str, Any]) -> Set[str]:
    """Return the set of image filenames already referenced in the form JSON."""
    referenced: Set[str] = set()
    sections = form_json.get("form_template", {}).get("sections", [])
    for section in sections:
        for field in section.get("fields", []):
            info = field.get("info") or ""
            if info:
                for m in re.finditer(r"(page\d+_img\d+)", info):
                    referenced.add(m.group(1))

            settings = field.get("settings") or {}
            for key in ("presigned_url", "s3_url", "s3_uri", "image_id"):
                val = settings.get(key, "")
                if val:
                    for m in re.finditer(r"(page\d+_img\d+)", str(val)):
                        referenced.add(m.group(1))

            attached = settings.get("attached_image")
            if isinstance(attached, dict):
                for key in ("presigned_url", "s3_uri", "image_id"):
                    val = attached.get(key, "")
                    if val:
                        for m in re.finditer(r"(page\d+_img\d+)", str(val)):
                            referenced.add(m.group(1))

    return referenced


def _fix_image_urls_in_form(
    form_json: Dict[str, Any],
    url_map: Dict[str, str],
) -> int:
    """Replace image references in form JSON with correct presigned URLs.

    Mutates *form_json* in place. Returns count of URLs replaced.
    """
    replaced = 0
    sections = form_json.get("form_template", {}).get("sections", [])

    for section in sections:
        for field in section.get("fields", []):
            info = field.get("info") or ""
            if info and "<img" in info.lower():
                match = re.search(
                    r'<img[^>]+src=["\']([^"\']+)["\']',
                    info,
                    re.IGNORECASE,
                )
                if match:
                    old_src = match.group(1)
                    new_url = _resolve_url(old_src, url_map)
                    if new_url and new_url != old_src:
                        field["info"] = info.replace(old_src, new_url)
                        replaced += 1

            settings = field.get("settings") or {}

            if field.get("type") == "image":
                for key in ("presigned_url", "s3_url"):
                    val = settings.get(key, "")
                    if val:
                        new_url = _resolve_url(val, url_map)
                        if new_url and new_url != val:
                            settings[key] = new_url
                            replaced += 1

            attached = settings.get("attached_image")
            if isinstance(attached, dict):
                for key in ("presigned_url", "s3_uri"):
                    val = attached.get(key, "")
                    if val:
                        new_url = _resolve_url(val, url_map)
                        if new_url and new_url != val:
                            attached[key] = new_url
                            replaced += 1

    return replaced


def _inject_missing_images(
    form_json: Dict[str, Any],
    extracted_images: List[Dict[str, Any]],
    url_map: Dict[str, str],
) -> int:
    """Insert label fields for extracted images that Claude omitted or that
    weren't actually replaced (e.g. reference was plain text, not <img src>).

    Groups images by page and inserts them into the section whose
    sort_order best matches. Falls back to the first section.
    Returns count of images injected.
    """
    referenced = _collect_referenced_filenames(form_json)
    form_str = json.dumps(form_json)

    missing_images = []
    for img in extracted_images:
        filename = img.get("filename", "")
        stem = filename.rsplit(".", 1)[0] if "." in filename else filename
        presigned_url = url_map.get(filename) or url_map.get(stem, "")
        if not presigned_url:
            continue
        # Inject if not referenced by LLM, or if referenced but URL never made it into the form
        if stem in referenced or filename in referenced:
            if presigned_url in form_str:
                continue  # Already in form (we replaced it)
        missing_images.append(img)

    if not missing_images:
        return 0

    sections = form_json.get("form_template", {}).get("sections", [])
    if not sections:
        return 0

    injected = 0
    for img in missing_images:
        filename = img.get("filename", "")
        stem = filename.rsplit(".", 1)[0] if "." in filename else filename
        presigned_url = url_map.get(filename) or url_map.get(stem, "")
        if not presigned_url:
            continue

        width = img.get("width", 200)
        height = img.get("height", 150)
        label = stem.replace("_", " ").title()
        page = img.get("page", 1)

        target_section = sections[0]
        if len(sections) > 1:
            section_idx = min(page - 1, len(sections) - 1)
            target_section = sections[section_idx]

        fields = target_section.get("fields", [])
        max_sort = max((f.get("sort_order", 0) for f in fields), default=0)

        img_field = {
            "sort_order": max_sort + 1,
            "name": None,
            "settings": None,
            "help_text": "",
            "help_tip": "",
            "info": (
                f'<p><img src="{presigned_url}" '
                f'width="{width}" height="{height}" '
                f'alt="{label}"/></p>'
            ),
            "label": label,
            "read_only": False,
            "required": False,
            "type": "label",
            "options": [],
        }

        fields.append(img_field)
        target_section["fields"] = sorted(
            fields,
            key=lambda f: f.get("sort_order", 0),
        )
        injected += 1

    return injected


def _parse_llm_response(text: str) -> Optional[Dict[str, Any]]:
    """Parse LLM response, stripping markdown fences."""
    text = text.strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()
    try:
        parsed = json.loads(text)
        if (
            isinstance(parsed, list)
            and len(parsed) == 1
            and isinstance(parsed[0], dict)
        ):
            parsed = parsed[0]
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _ensure_form_template_sections(form_json: Dict[str, Any]) -> None:
    """Ensure form_json has form_template.sections so image injection has a target."""
    if "form_template" not in form_json or not isinstance(
        form_json["form_template"], dict
    ):
        form_json["form_template"] = {}
    ft = form_json["form_template"]
    if "sections" not in ft or not isinstance(ft["sections"], list):
        ft["sections"] = []
    if not ft["sections"]:
        ft["sections"] = [{"title": "Form", "fields": [], "sort_order": 0}]


def validate_output(state: FormGeneratorState) -> FormGeneratorState:
    """Validate LLM output, fix image URLs, and inject missing images."""
    if not state.llm_response:
        logger.warning("No LLM response found")
        return state

    form_json = _parse_llm_response(state.llm_response)
    if form_json:
        dump_json_to_file(form_json, "output_validator_llm_response.json")

    if form_json and state.extracted_images:
        try:
            num_images = len(state.extracted_images)
            s3_client = (
                get_s3_client(bucket_name=state.s3_bucket) if state.s3_bucket else None
            )
            url_map = _build_image_url_map(state.extracted_images, s3_client)
            logger.info(
                f"Output validator: {num_images} extracted image(s), "
                f"url_map has {len(url_map)} entries"
            )

            if not url_map and num_images:
                logger.warning(
                    "Output validator: url_map is empty; images may lack s3_key/s3_url. "
                    "Injection will be skipped."
                )

            if url_map:
                _ensure_form_template_sections(form_json)
                mutated = False
                replaced = _fix_image_urls_in_form(form_json, url_map)
                if replaced:
                    mutated = True
                    logger.info(f"Replaced {replaced} image URL(s) in form JSON")

                injected = _inject_missing_images(
                    form_json,
                    state.extracted_images,
                    url_map,
                )
                if injected:
                    mutated = True
                    logger.info(f"Injected {injected} missing image(s) into form JSON")

                if mutated:
                    state.llm_response = json.dumps(
                        form_json,
                        ensure_ascii=False,
                    )
                    state.messages.append(
                        f"Image post-processing: fixed {replaced} URL(s), "
                        f"injected {injected} missing image(s)"
                    )
        except Exception as exc:
            logger.warning(f"Image URL fixup failed (non-fatal): {exc}")

    return state
