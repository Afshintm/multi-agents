# Image Extractor: How It Works

How `image_extractor.py` extracts images from PDF files and the problems it solves.

---

## Overview

The image extractor runs as a node in the LangGraph pipeline. It downloads the PDF from S3, extracts all images, uploads them back to S3, and merges image metadata into the Textract result so Claude can reference them when generating the form JSON.

```mermaid
flowchart LR
    PDF[PDF in S3] --> Download
    Download --> Extract[Extract Images]
    Extract --> Upload[Upload to S3]
    Upload --> Merge[Merge into Textract Result]
    Merge --> Claude[Claude generates form JSON with image URLs]
```

---

## Three Extraction Paths

PDFs store images in different ways. A single extraction method can't catch them all, so the extractor uses three paths in priority order:

### Path 1: Type-1 Blocks (Primary)

```python
blocks = page.get_text("dict")["blocks"]
# block["type"] == 1 means embedded raster image
```

- Source: `get_text("dict")` returns text and image blocks
- Type 1 = embedded raster images (JPEG, PNG, etc.)
- Rendered via `page.get_pixmap(clip=rect, dpi=150)`
- Most reliable: renders image exactly as it appears on the page

### Path 2: Xref Fallback (For images missed by Path 1)

```python
page_imgs = page.get_images(full=True)
doc_page_imgs = doc.get_page_images(page_num - 1)
```

- Source: PDF cross-reference table (xref) lists all image objects
- Catches Form XObjects and images not reported as type-1 blocks
- Two sub-paths:
  - **With rects** (`get_image_rects(xref)` returns a position): try `get_pixmap` first, fall back to `extract_image` if blank
  - **Without rects** (no known position): use `extract_image(xref)` directly

### Path 3: Annotation Images

```python
for annot in page.annots():
    pix = annot.get_pixmap()
```

- Source: PDF annotations (form field appearances, stamps)
- Catches images embedded in interactive form elements

---

## Problems Solved

### 1. Vector Logos Not Detected

**Problem:** Many PDF logos are drawn as vector paths (shapes), not embedded images. They appear as type-3 blocks, which are only included when the `TEXT_COLLECT_VECTORS` flag is set.

**Solution (PR #34):** Added `TEXT_COLLECT_VECTORS` flag to `get_text("dict", flags=...)` and handled type-3 blocks by rendering their bbox region to PNG.

### 2. Images Extracted Upside Down

**Problem:** `doc.extract_image(xref)` returns raw image bytes as stored inside the PDF. PDFs can store images rotated/flipped and apply a transformation matrix in the content stream to display them correctly. The raw extraction ignores that transform.

**Solution:** In the xref-with-rects path, use `page.get_pixmap(clip=rect)` instead of `doc.extract_image(xref)`. This renders the page region as it visually appears, respecting all PDF transformations.

```python
# Before (raw bytes, may be rotated):
base = doc.extract_image(xref)
filepath.write_bytes(base["image"])

# After (rendered correctly):
pix = page.get_pixmap(clip=clip, dpi=dpi)
pix.save(str(filepath))
```

### 3. Blank Images from Form XObjects

**Problem:** Some images live in Form XObjects or PDF layers that don't render at their reported rect location. `get_pixmap(clip=rect)` produces a blank (all-white) image for these.

**Solution:** After rendering via `get_pixmap`, check if the result is blank. If it is, fall back to `doc.extract_image(xref)` which pulls the raw embedded bytes regardless of layer visibility.

```python
# Render first (correct orientation)
pix = page.get_pixmap(clip=clip, dpi=dpi)
samples = pix.samples
if len(set(samples[::pix.n])) > 1:
    image_bytes = pix.tobytes("png")  # not blank, use it

# Fall back if blank (Form XObject / layer issue)
if image_bytes is None:
    base = doc.extract_image(xref)
    image_bytes = base["image"]
```

### 4. Duplicate Images

**Problem:** The same image can be extracted multiple times because:
- Path 1 (type-1 block) and Path 2 (xref) both catch it with slightly different bboxes
- The same image content is stored under different xrefs in the PDF

**Solution:** Two layers of deduplication:

**a) Overlap detection (bbox-based):**
If a new image's bounding box overlaps >50% with an already-extracted image on the same page, skip it.

```python
def _already_seen(pg, x0, y0, x1, y1):
    # Compute intersection area between new rect and each seen rect
    # Skip if overlap > 50% of the new image's area
```

**b) Content hashing (byte-based):**
MD5 hash of the image bytes. If we've already saved an image with identical content, skip it -- regardless of bbox or xref.

```python
def _is_duplicate_content(image_bytes):
    h = hashlib.md5(image_bytes).hexdigest()
    if h in seen_content_hashes:
        return True  # exact same pixels, skip
    seen_content_hashes.add(h)
    return False
```

---

## Decision Flowchart

```mermaid
flowchart TD
    Start[Image found in PDF] --> SizeCheck{Width and Height >= minimum?}
    SizeCheck -->|No| Skip[Skip]
    SizeCheck -->|Yes| OverlapCheck{Overlaps >50% with existing?}
    OverlapCheck -->|Yes| Skip
    OverlapCheck -->|No| Render[Render with get_pixmap]
    Render --> BlankCheck{Is result blank?}
    BlankCheck -->|No| HashCheck1{Content already seen?}
    BlankCheck -->|Yes| RawExtract[Fall back to extract_image]
    RawExtract --> HashCheck2{Content already seen?}
    HashCheck1 -->|Yes| Skip
    HashCheck1 -->|No| Save[Save image]
    HashCheck2 -->|Yes| Skip
    HashCheck2 -->|No| Save
```

---

## S3 Output Structure

```
s3://bucket/{customer}/{user}/{job_id}/images/
├── page1_img0.png
├── page1_img1.png
├── page2_img0.jpeg
├── ...
└── metadata.json      # image metadata (bboxes, S3 URLs, dimensions)
```
