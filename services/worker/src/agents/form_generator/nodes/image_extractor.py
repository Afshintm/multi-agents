"""
Enhanced Image Extraction Node - Extracts images from PDF and uploads to S3

Responsibilities:
- Extract images from PDF using PyMuPDF (fitz)
- Upload images to S3 with organized structure
- Generate metadata with S3 URLs and bounding boxes
- Update state with image references for Claude

S3 Structure:
  customer/user/job-id/images/page1_img0.png
  customer/user/job-id/images/page2_img1.png
  customer/user/job-id/images/metadata.json
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Optional, List, Dict, Any, Set

try:
    import fitz  # PyMuPDF

    PYMUPDF_AVAILABLE = True
except ImportError:
    PYMUPDF_AVAILABLE = False

import logging

# Configure logging
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


from agents.form_generator.state import FormGeneratorState
from common.providers.s3 import get_s3_client


def _file_ext(key: Optional[str]) -> Optional[str]:
    """Extract lowercase file extension from S3 key."""
    if not key:
        return None
    lower = key.lower()
    if "." not in lower:
        return None
    return lower.rsplit(".", 1)[-1]


def normalize_bbox(
    bbox: List[float], page_width: float, page_height: float
) -> Dict[str, float]:
    """
    Convert PyMuPDF pixel coordinates to Textract normalized coordinates.

    Args:
        bbox: [x0, y0, x1, y1] in pixel coordinates
        page_width: Page width in pixels
        page_height: Page height in pixels

    Returns:
        Dict with normalized bbox compatible with Textract format:
        {
            "Left": normalized_x,
            "Top": normalized_y,
            "Width": normalized_width,
            "Height": normalized_height
        }
    """
    x0, y0, x1, y1 = bbox

    return {
        "Left": x0 / page_width,
        "Top": y0 / page_height,
        "Width": (x1 - x0) / page_width,
        "Height": (y1 - y0) / page_height,
    }


def extract_images_from_pdf(
    pdf_path: str | Path,
    output_dir: str | Path,
    dpi: int = 150,
    min_width: int = 50,
    min_height: int = 50,
) -> List[Dict[str, Any]]:
    """
    Extract images from PDF and save to output directory.

    Args:
        pdf_path: Path to PDF file
        output_dir: Directory to save extracted images
        dpi: DPI for image extraction (150 is good balance of quality/size)
        min_width: Minimum width to consider as meaningful image
        min_height: Minimum height to consider as meaningful image

    Returns:
        List of dicts with image metadata:
        [
            {
                "page": 1,
                "image_index": 0,
                "bbox": [x0, y0, x1, y1],  # Pixel coordinates
                "bbox_normalized": {...},   # Textract-compatible normalized coordinates
                "width": 200,
                "height": 150,
                "filename": "page1_img0.png",
                "local_path": "/path/to/page1_img0.png"
            }
        ]
    """
    if not PYMUPDF_AVAILABLE:
        raise ImportError("PyMuPDF (fitz) not available. Install: pip install PyMuPDF")

    pdf_path = Path(pdf_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(str(pdf_path))
    extracted_images = []
    seen_bbox_tuples: List[tuple] = []
    seen_content_hashes: Set[str] = set()

    def _already_seen(pg: int, x0: float, y0: float, x1: float, y1: float) -> bool:
        # Type-1 blocks and xref rects can report different coordinates for the
        # same image. Use overlap detection: if >50% of the area overlaps with
        # a previously extracted rect on the same page, it's a duplicate.
        area = max((x1 - x0) * (y1 - y0), 1)
        for s in seen_bbox_tuples:
            if s[0] != pg:
                continue
            ix0, iy0 = max(s[1], x0), max(s[2], y0)
            ix1, iy1 = min(s[3], x1), min(s[4], y1)
            if ix0 < ix1 and iy0 < iy1:
                intersection = (ix1 - ix0) * (iy1 - iy0)
                if intersection / area > 0.5:
                    return True
        return False

    def _is_duplicate_content(image_bytes: bytes) -> bool:
        # Same image can be stored under different xrefs/bboxes in a PDF.
        # Hash the content to catch duplicates regardless of location.
        h = hashlib.md5(image_bytes).hexdigest()
        if h in seen_content_hashes:
            return True
        seen_content_hashes.add(h)
        return False

    for page_num, page in enumerate(doc, start=1):
        page_rect = page.rect
        page_width = page_rect.width
        page_height = page_rect.height
        blocks = page.get_text("dict")["blocks"]
        try:
            page_imgs = page.get_images(full=True)
        except Exception:
            page_imgs = []
        try:
            doc_page_imgs = doc.get_page_images(page_num - 1)
        except Exception:
            doc_page_imgs = []
        image_index = 0

        for block in blocks:
            if block.get("type") != 1:
                continue
            x0, y0, x1, y1 = block["bbox"]
            width = x1 - x0
            height = y1 - y0
            if width < min_width or height < min_height:
                continue
            try:
                rect = fitz.Rect(x0, y0, x1, y1)
                pix = page.get_pixmap(clip=rect, dpi=dpi)
            except Exception as e:
                logger.warning(
                    f"Image extract: page {page_num} type1 block get_pixmap failed: {e}"
                )
                continue
            png_bytes = pix.tobytes("png")
            if _is_duplicate_content(png_bytes):
                continue
            filename = f"page{page_num}_img{image_index}.png"
            filepath = output_dir / filename
            filepath.write_bytes(png_bytes)
            bbox_normalized = normalize_bbox([x0, y0, x1, y1], page_width, page_height)
            extracted_images.append(
                {
                    "page": page_num,
                    "image_index": image_index,
                    "bbox": [x0, y0, x1, y1],
                    "bbox_normalized": bbox_normalized,
                    "width": int(width),
                    "height": int(height),
                    "filename": filename,
                    "local_path": str(filepath),
                    "page_width": page_width,
                    "page_height": page_height,
                }
            )
            seen_bbox_tuples.append((page_num, x0, y0, x1, y1))
            image_index += 1

        # Fallback: images from page.get_images() or doc.get_page_images() (Form XObjects, etc.)
        # Prefer full tuples from page, then add any xrefs from doc not already in page list
        seen_xrefs_this_page = {img[0] for img in page_imgs}
        imgs_to_try = list(page_imgs)
        for item in doc_page_imgs:
            if item[0] not in seen_xrefs_this_page:
                seen_xrefs_this_page.add(item[0])
                imgs_to_try.append(item)
        # For images with no rects we still extract and use a fallback bbox (stacked vertically)
        no_rect_y_cursor = 0.0
        for img in imgs_to_try:
            xref = img[0]
            rects = []
            try:
                rects = page.get_image_rects(xref)
            except Exception:
                pass
            if not rects and hasattr(page, "get_image_bbox"):
                try:
                    bbox = page.get_image_bbox(img)
                    if bbox is not None and not bbox.is_empty:
                        rects = [bbox]
                except Exception:
                    pass
            # No rects (common for Form XObjects): extract image anyway and use fallback bbox
            if not rects:
                base = None
                try:
                    base = doc.extract_image(xref)
                except Exception:
                    pass
                if base is None:
                    try:
                        pix = fitz.Pixmap(doc, xref)
                        if pix.width > 0 and pix.height > 0:
                            base = {
                                "image": pix.tobytes("png"),
                                "width": pix.width,
                                "height": pix.height,
                                "ext": "png",
                            }
                        pix = None  # free
                    except Exception:
                        continue
                if base is None:
                    continue
                # Tuple from get_page_images: (xref, smask, width, height, ...); or use extracted
                img_w = img[2] if len(img) > 3 else base.get("width", 100)
                img_h = img[3] if len(img) > 3 else base.get("height", 100)
                if img_w < min_width or img_h < min_height:
                    continue
                x0, y0 = 0.0, no_rect_y_cursor
                x1, y1 = x0 + img_w, y0 + img_h
                no_rect_y_cursor = y1 + 10.0
                if _already_seen(page_num, x0, y0, x1, y1):
                    continue
                if _is_duplicate_content(base["image"]):
                    continue
                ext = base.get("ext", "png")
                if ext.lower() == "jpg":
                    ext = "jpeg"
                filename = f"page{page_num}_img{image_index}.{ext}"
                filepath = output_dir / filename
                filepath.write_bytes(base["image"])
                bbox_normalized = normalize_bbox(
                    [x0, y0, x1, y1], page_width, page_height
                )
                extracted_images.append(
                    {
                        "page": page_num,
                        "image_index": image_index,
                        "bbox": [x0, y0, x1, y1],
                        "bbox_normalized": bbox_normalized,
                        "width": int(img_w),
                        "height": int(img_h),
                        "filename": filename,
                        "local_path": str(filepath),
                        "page_width": page_width,
                        "page_height": page_height,
                    }
                )
                seen_bbox_tuples.append((page_num, x0, y0, x1, y1))
                image_index += 1
                continue
            # Rects are in PDF points; use lower threshold so small form images (e.g. 46x55) are included
            min_rect = min(min_width, min_height, 25)
            for r in rects:
                x0, y0, x1, y1 = r.x0, r.y0, r.x1, r.y1
                w, h = x1 - x0, y1 - y0
                if w < min_rect or h < min_rect:
                    continue
                if _already_seen(page_num, x0, y0, x1, y1):
                    continue
                # Strategy: prefer get_pixmap (renders with correct orientation)
                # but fall back to extract_image if the rendered region is blank.
                # Some images live in Form XObjects or layers that don't render
                # at their reported rect, while extract_image gives raw bytes
                # that may be rotated but at least contain the actual image data.
                image_bytes = None
                ext = "png"
                try:
                    clip = fitz.Rect(x0, y0, x1, y1)
                    pix = page.get_pixmap(clip=clip, dpi=dpi)
                    # Check if the rendered region is blank (all same color)
                    samples = pix.samples
                    if len(set(samples[::pix.n])) > 1:
                        image_bytes = pix.tobytes("png")
                except Exception:
                    pass
                if image_bytes is None:
                    try:
                        base = doc.extract_image(xref)
                        image_bytes = base["image"]
                        ext = base.get("ext", "png")
                        if ext.lower() == "jpg":
                            ext = "jpeg"
                    except Exception:
                        continue
                if _is_duplicate_content(image_bytes):
                    continue
                filename = f"page{page_num}_img{image_index}.{ext}"
                filepath = output_dir / filename
                filepath.write_bytes(image_bytes)
                bbox_normalized = normalize_bbox(
                    [x0, y0, x1, y1], page_width, page_height
                )
                extracted_images.append(
                    {
                        "page": page_num,
                        "image_index": image_index,
                        "bbox": [x0, y0, x1, y1],
                        "bbox_normalized": bbox_normalized,
                        "width": int(w),
                        "height": int(h),
                        "filename": filename,
                        "local_path": str(filepath),
                        "page_width": page_width,
                        "page_height": page_height,
                    }
                )
                seen_bbox_tuples.append((page_num, x0, y0, x1, y1))
                image_index += 1

        # Fallback: images in annotations (e.g. form field appearances, stamps)
        try:
            for annot in page.annots() or []:
                try:
                    r = annot.rect
                    if r is None or r.is_empty:
                        continue
                    x0, y0, x1, y1 = r.x0, r.y0, r.x1, r.y1
                    w, h = x1 - x0, y1 - y0
                    if (
                        w < min_width
                        or h < min_height
                        or _already_seen(page_num, x0, y0, x1, y1)
                    ):
                        continue
                    pix = annot.get_pixmap()
                    if pix is None or pix.width <= 0 or pix.height <= 0:
                        continue
                    filename = f"page{page_num}_img{image_index}.png"
                    filepath = output_dir / filename
                    pix.save(str(filepath))
                    bbox_normalized = normalize_bbox(
                        [x0, y0, x1, y1], page_width, page_height
                    )
                    extracted_images.append(
                        {
                            "page": page_num,
                            "image_index": image_index,
                            "bbox": [x0, y0, x1, y1],
                            "bbox_normalized": bbox_normalized,
                            "width": int(w),
                            "height": int(h),
                            "filename": filename,
                            "local_path": str(filepath),
                            "page_width": page_width,
                            "page_height": page_height,
                        }
                    )
                    seen_bbox_tuples.append((page_num, x0, y0, x1, y1))
                    image_index += 1
                except Exception:
                    pass
        except Exception:
            pass

    doc.close()
    return extracted_images


def merge_images_into_textract_result(
    textract_normalized: Dict[str, Any],
    extracted_images: List[Dict[str, Any]],
    placeholder_type: str = "IMAGE",
) -> Dict[str, Any]:
    """
    Merge extracted images into Textract result as placeholders.

    This function adds image blocks to the Textract result at the appropriate
    positions based on normalized bounding boxes. Each image becomes a
    placeholder that can be filled in later.

    Args:
        textract_normalized: Textract normalized result with pages/lines structure
        extracted_images: List of image metadata with bbox_normalized
        placeholder_type: Type identifier for image placeholders (default: "IMAGE")

    Returns:
        Updated textract_normalized with image placeholders added
    """
    # Create a copy to avoid modifying original
    result = json.loads(json.dumps(textract_normalized))

    # Group images by page
    images_by_page = {}
    for img in extracted_images:
        page = img["page"]
        if page not in images_by_page:
            images_by_page[page] = []
        images_by_page[page].append(img)

    # Add images as special blocks to each page
    for page_data in result.get("pages", []):
        page_num = page_data["page"]

        if page_num not in images_by_page:
            continue

        # Initialize images array if not present
        if "images" not in page_data:
            page_data["images"] = []

        # Add each image as a placeholder
        for img in images_by_page[page_num]:
            image_placeholder = {
                "type": placeholder_type,
                "image_index": img["image_index"],
                "bbox": img["bbox_normalized"],
                "bbox_pixels": img["bbox"],  # Keep original pixel coords for reference
                "width": img["width"],
                "height": img["height"],
                "filename": img["filename"],
                "s3_uri": img.get("s3_uri"),
                "s3_key": img.get("s3_key"),
                "s3_url": img.get("s3_url"),
                "page_dimensions": {
                    "width": img.get("page_width"),
                    "height": img.get("page_height"),
                },
            }

            page_data["images"].append(image_placeholder)

        # Sort images by vertical position (top to bottom)
        page_data["images"].sort(key=lambda x: x["bbox"]["Top"])

    return result


def upload_images_to_s3(
    images: List[Dict[str, Any]],
    s3_client,
    base_key: str,
) -> List[Dict[str, Any]]:
    """
    Upload extracted images to S3 and generate URLs.

    Args:
        images: List of image metadata from extract_images_from_pdf()
        s3_client: S3Client instance
        base_key: Base S3 key (e.g., "customer/user/job-id/images/")

    Returns:
        Updated list with S3 URLs added to each image dict
    """
    base_key = base_key.rstrip("/") + "/"

    for img in images:
        local_path = img["local_path"]
        filename = img["filename"]
        s3_key = f"{base_key}{filename}"

        # Upload to S3
        success = s3_client.upload_file(local_path, s3_key)

        if success:
            # Generate presigned URL (valid for 7 days - typical form completion time)
            presigned_url = s3_client.generate_presigned_download_url(
                key=s3_key, expires_in_seconds=7 * 24 * 3600  # 7 days
            )

            img["s3_key"] = s3_key
            img["s3_url"] = presigned_url
            img["s3_uri"] = f"s3://{s3_client.bucket_name}/{s3_key}"
        else:
            img["upload_error"] = "Failed to upload to S3"

    return images


def extract_images(state: FormGeneratorState) -> FormGeneratorState:
    """
    Extract images from PDF and upload to S3.

    This node:
    1. Downloads PDF from S3 (if needed)
    2. Extracts images using PyMuPDF
    3. Uploads images to S3
    4. Stores metadata in state for Claude to reference
    5. Merges images into Textract result as placeholders
    """
    logger.info("=== IMAGE EXTRACTOR NODE CALLED ===")

    if state.validation_errors:
        logger.info(
            f"Image Extractor: Validation errors found, returning state: {state.validation_errors}"
        )
        return state

    # Only process PDFs
    ext = _file_ext(state.s3_key)
    if ext != "pdf":
        state.messages.append(f"Image extraction skipped: not a PDF (ext={ext})")
        return state

    # Check if PyMuPDF is available
    if not PYMUPDF_AVAILABLE:
        state.messages.append(
            "⚠️  PyMuPDF not available - images will not be extracted. "
            "Install: pip install PyMuPDF"
        )
        return state

    bucket = state.s3_bucket
    key = state.s3_key
    job_id = state.job_id
    customer_id = state.customer_id
    user_id = state.user_id

    if not all([bucket, key, job_id]):
        state.validation_errors = "Missing required fields for image extraction"
        return state

    try:
        # Download PDF from S3

        s3_client = get_s3_client(bucket_name=bucket)
        local_pdf = Path("downloaded") / f"{job_id}.pdf"
        local_pdf.parent.mkdir(parents=True, exist_ok=True)

        s3_client.download_file(key, str(local_pdf))
        logger.info(
            f"Image Extractor: Downloaded PDF for image extraction: {local_pdf}"
        )
        state.messages.append(
            f"Downloaded PDF for image extraction: {key} and saved to {local_pdf}"
        )

        # Extract images
        image_output_dir = Path("downloaded") / job_id / "images"
        images = extract_images_from_pdf(
            pdf_path=local_pdf,
            output_dir=image_output_dir,
            dpi=150,  # Good balance of quality and file size
            min_width=50,
            min_height=50,
        )
        logger.info(f"Image Extractor: Extracted {len(images)} images from PDF")

        if not images:
            logger.info("Image Extractor: No images found in PDF")
            state.messages.append("No images found in PDF")
            state.extracted_images = []
            return state

        state.messages.append(f"Extracted {len(images)} images from PDF")

        # Upload images to S3
        base_s3_key = f"{customer_id}/{user_id}/{job_id}/images"
        images_with_urls = upload_images_to_s3(
            images=images,
            s3_client=s3_client,
            base_key=base_s3_key,
        )

        # Merge images into Textract result
        if state.textract_normalized:
            state.textract_normalized = merge_images_into_textract_result(
                textract_normalized=state.textract_normalized,
                extracted_images=images_with_urls,
                placeholder_type="IMAGE",
            )
            logger.info(
                f"Image Extractor: Merged {len(images_with_urls)} images into Textract result as placeholders"
            )
            state.messages.append(
                f"Merged {len(images_with_urls)} images into Textract result as placeholders"
            )

        # Save metadata to S3
        metadata = {
            "job_id": job_id,
            "source_pdf": key,
            "total_images": len(images_with_urls),
            "images": images_with_urls,
        }

        metadata_key = f"{base_s3_key}/metadata.json"

        s3_client.upload_file_content(
            json.dumps(metadata, indent=2),
            metadata_key,
            content_type="application/json",
        )

        state.messages.append(
            f"Uploaded {len(images_with_urls)} images to S3: {base_s3_key}/"
        )

        # Store in state for Claude to use
        state.extracted_images = images_with_urls
        state.images_metadata_s3_key = metadata_key
        message = f"Uploaded {len(images_with_urls)} images to S3: {base_s3_key} and Stored metadata in S3: {metadata_key}"
        logger.info(f"Image Extractor: {message}")
        state.messages.append(message)
        return state

    except Exception as e:
        state.validation_errors = f"Image extraction failed: {str(e)}"
        state.messages.append(f"❌ Image extraction error: {e}")
        logger.error(f"Image Extractor: Error extracting images: {e}")
        return state


# Convenience function for testing
def extract_images_from_docx(
    docx_path: str | Path,
    output_dir: str | Path,
) -> List[Dict[str, Any]]:
    """
    Extract embedded images from DOCX file.

    Note: This extracts the original embedded images, not rendered layout.
    For layout-preserving extraction, convert DOCX→PDF first, then use
    extract_images_from_pdf().
    """
    try:
        from docx import Document
    except ImportError:
        raise ImportError("python-docx not available. Install: pip install python-docx")

    docx_path = Path(docx_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    doc = Document(docx_path)
    images = []

    for rel in doc.part.rels.values():
        if "image" in rel.reltype:
            image_part = rel.target_part
            name = Path(image_part.partname).name
            filepath = output_dir / name
            filepath.write_bytes(image_part.blob)

            images.append(
                {
                    "filename": name,
                    "local_path": str(filepath),
                    "source": "docx_embedded",
                }
            )

    return images
