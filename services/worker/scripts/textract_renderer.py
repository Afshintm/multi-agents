import json
import argparse
from pathlib import Path

from reportlab.lib.pagesizes import A4, LETTER
from reportlab.pdfgen import canvas
from reportlab.pdfbase.pdfmetrics import stringWidth


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def textract_json_to_pdf(
    input_json: Path, output_pdf: Path, page_size_name: str = "A4"
):
    # Select page size
    page_size = A4 if page_size_name.upper() == "A4" else LETTER
    page_width, page_height = page_size

    data = json.loads(Path(input_json).read_text(encoding="utf-8"))

    # Fallbacks if structure differs
    pages = data.get("pages") or data.get("Pages") or []
    if not pages:
        raise ValueError("No pages found in Textract JSON (expected key 'pages').")

    c = canvas.Canvas(str(output_pdf), pagesize=page_size)

    # Simple font; for wide unicode support, register a TTF instead
    font_name = "Helvetica"

    for page in pages:
        lines = page.get("lines", [])
        # Draw each line using its bounding box to approximate layout
        for ln in lines:
            text = ln.get("text", "")
            bbox = ln.get("bbox") or ln.get("BoundingBox")
            if not text or not bbox:
                continue

            # Textract coords are normalized [0,1]; Top is from top, Left from left
            left = float(bbox.get("Left", 0.0))
            top = float(bbox.get("Top", 0.0))
            width = float(bbox.get("Width", 0.0))
            height = float(bbox.get("Height", 0.0))

            # Convert to PDF coords (origin bottom-left)
            x = _clamp(left * page_width, 0, page_width)
            # y for text baseline: invert Y and shift by bbox height
            y_top_from_top = top * page_height
            y = _clamp(
                page_height - y_top_from_top - (height * page_height), 0, page_height
            )

            # Heuristic font size from bbox height; shrink to fit bbox width
            target_h = max(height * page_height, 6)
            font_size = _clamp(target_h * 0.9, 6, 20)

            if width > 0:
                max_w = max(width * page_width, 20)
                # Reduce font size until it fits, or until a small minimum
                while (
                    stringWidth(text, font_name, font_size) > max_w and font_size > 5.0
                ):
                    font_size -= 0.5

            c.setFont(font_name, font_size)
            # Draw text; no wrapping to keep speed and simplicity
            c.drawString(x, y, text)

        c.showPage()

    c.save()
    return output_pdf


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Render AWS Textract JSON (lines + bboxes) to a PDF."
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to Textract JSON (e.g., Output/textact_output.json)",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Path to write PDF (e.g., Output/textract_render.pdf)",
    )
    parser.add_argument(
        "--page",
        default="A4",
        choices=["A4", "LETTER"],
        help="PDF page size (default A4)",
    )
    args = parser.parse_args()

    out = textract_json_to_pdf(Path(args.input), Path(args.output), args.page)
    print(f"Wrote: {out}")
