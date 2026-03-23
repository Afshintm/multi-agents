# Image and Textract Coordinate Merging - Solution Documentation

## Problem
We had two separate datasets:
1. **Textract results** with normalized coordinates (0.0 to 1.0)
2. **PyMuPDF extracted images** with pixel coordinates (large numbers)

We needed to merge them so images appear as placeholders in your Textract result.

## Solution Overview

The key insight is that both coordinate systems represent the same physical locations on the PDF page, just in different units:

### Coordinate Systems Comparison

| System | Format | Example |
|--------|--------|---------|
| **Textract** | Normalized (0-1) | `Left: 0.147, Top: 0.115, Width: 0.130, Height: 0.120` |
| **PyMuPDF** | Pixels | `[62.55, 71.45, 118.10, 145.85]` (x0, y0, x1, y1) |

### Conversion Formula

To convert PyMuPDF pixel coordinates to Textract normalized coordinates:

```python
# PyMuPDF gives: [x0, y0, x1, y1]
# Page dimensions: page_width, page_height (in pixels)

normalized_bbox = {
    "Left": x0 / page_width,
    "Top": y0 / page_height,
    "Width": (x1 - x0) / page_width,
    "Height": (y1 - y0) / page_height
}
```

### Example Conversion

For the first image in your PDF:
- **Pixel coordinates**: `[62.55, 71.45, 118.10, 145.85]`
- **Page dimensions**: `426.08 x 619.69` pixels
- **Normalized coordinates**:
  ```
  Left   = 62.55 / 426.08 = 0.147
  Top    = 71.45 / 619.69 = 0.115
  Width  = (118.10 - 62.55) / 426.08 = 0.130
  Height = (145.85 - 71.45) / 619.69 = 0.120
  ```

## Implementation

### 1. Updated `image_extractor.py`

The main changes to your `image_extractor.py` file:

#### Added `normalize_bbox()` function:
```python
def normalize_bbox(bbox: List[float], page_width: float, page_height: float) -> Dict[str, float]:
    """Convert PyMuPDF pixel coordinates to Textract normalized coordinates."""
    x0, y0, x1, y1 = bbox
    return {
        "Left": x0 / page_width,
        "Top": y0 / page_height,
        "Width": (x1 - x0) / page_width,
        "Height": (y1 - y0) / page_height,
    }
```

## Merged Result Structure

The merged result has the following structure:

```json
{
  "textract_normalized": {
    "textract_version": "document_analysis",
    "page_count": 2,
    "pages": [
      {
        "page": 1,
        "lines": [
          {
            "text": "Corporate Apparel Order Form",
            "confidence": 99.97,
            "bbox": { "Left": 0.096, "Top": 0.034, "Width": 0.572, "Height": 0.018 }
          }
          // ... more text lines
        ],
        "images": [
          {
            "type": "IMAGE",
            "image_index": 0,
            "bbox": {
              "Left": 0.147,
              "Top": 0.115,
              "Width": 0.130,
              "Height": 0.120
            },
            "bbox_pixels": [62.55, 71.45, 118.10, 145.85],
            "width": 55,
            "height": 74,
            "filename": "page1_img0.png",
            "s3_uri": "s3://bucket/path/page1_img0.png",
            "page_dimensions": {
              "width": 426.08,
              "height": 619.69
            }
          }
          // ... more images
        ]
      }
      // ... more pages
    ]
  }
}
```

## How to Use the Merged Result

### 1. Layout Reconstruction
Now you can reconstruct the page layout by:
- Sorting all elements (text lines + images) by their `Top` coordinate
- Placing elements in their correct positions

```python
def get_all_page_elements(page_data):
    elements = []
    
    # Add text lines
    for line in page_data.get("lines", []):
        elements.append({
            "type": "TEXT",
            "bbox": line["bbox"],
            "content": line["text"]
        })
    
    # Add images
    for img in page_data.get("images", []):
        elements.append({
            "type": "IMAGE",
            "bbox": img["bbox"],
            "content": f"[IMAGE: {img['filename']}]"
        })
    
    # Sort by vertical position (top to bottom)
    elements.sort(key=lambda x: x["bbox"]["Top"])
    
    return elements
```

### 2. Form Field Detection with Images
When detecting form fields, you can now:
- Identify if a text label is near an image
- Associate images with their corresponding form fields
- Handle image-based form elements (checkboxes, product images, etc.)

```python
def find_nearby_image(text_bbox, images, threshold=0.05):
    """Find image near a text element"""
    text_bottom = text_bbox["Top"] + text_bbox["Height"]
    
    for img in images:
        img_top = img["bbox"]["Top"]
        # Check if image is within threshold distance below text
        if abs(img_top - text_bottom) < threshold:
            return img
    return None
```


## Key Benefits

1. **Unified Coordinate System**: Everything uses the same 0-1 normalized coordinates
2. **Preserved Spatial Relationships**: You know exactly where images are relative to text
3. **Flexible Processing**: Can work with either pixel or normalized coordinates
4. **Bidirectional**: Can convert back to pixels when needed for rendering

## Page Dimension Inference

If you don't have page dimensions from PyMuPDF, the script can infer them:
- Looks at the maximum x and y coordinates from all images
- Matches to standard PDF sizes (US Letter: 612x792, A4: 595x842)
- Falls back to adding 10% margin if no standard size matches

