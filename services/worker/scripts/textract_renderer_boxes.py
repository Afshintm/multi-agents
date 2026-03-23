import json
import argparse
from pathlib import Path

from reportlab.lib.pagesizes import A4, LETTER
from reportlab.pdfgen import canvas
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.lib.colors import Color


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _bbox_to_rect(bbox, pw, ph):
    # Textract normalized coords [0..1], Top measured from top
    left = float(bbox.get("Left", 0.0))
    top = float(bbox.get("Top", 0.0))
    width = float(bbox.get("Width", 0.0))
    height = float(bbox.get("Height", 0.0))
    x = left * pw
    y = ph - (top + height) * ph
    w = width * pw
    h = height * ph
    return x, y, w, h


def textract_json_to_pdf(
    input_json: Path,
    output_pdf: Path,
    page_size_name: str = "A4",
    draw_lines: bool = True,
    draw_words: bool = False,
    draw_selections: bool = True,
    stroke_width: float = 0.5,
):
    page_size = A4 if page_size_name.upper() == "A4" else LETTER
    pw, ph = page_size

    data = json.loads(Path(input_json).read_text(encoding="utf-8"))
    pages = data.get("pages") or data.get("Pages") or []
    if not pages:
        raise ValueError("No pages found in Textract JSON (expected key 'pages').")

    c = canvas.Canvas(str(output_pdf), pagesize=page_size)

    # Colors
    col_line = Color(0.1, 0.4, 0.9)  # blue for lines
    col_word = Color(0.2, 0.7, 0.2)  # green for words
    col_sel = Color(0.9, 0.2, 0.2)  # red for selections

    font_name = "Helvetica"

    for page in pages:
        lines = page.get("lines", [])
        words = page.get("words", [])
        selections = page.get("selections", [])

        # Draw text positioned by line bbox
        for ln in lines:
            text = ln.get("text", "")
            bbox = ln.get("bbox") or ln.get("BoundingBox")
            if not text or not bbox:
                continue

            left = float(bbox.get("Left", 0.0))
            top = float(bbox.get("Top", 0.0))
            width = float(bbox.get("Width", 0.0))
            height = float(bbox.get("Height", 0.0))

            x = _clamp(left * pw, 0, pw)
            y_top_from_top = top * ph
            y = _clamp(ph - y_top_from_top - (height * ph), 0, ph)

            target_h = max(height * ph, 6)
            font_size = _clamp(target_h * 0.9, 6, 20)

            if width > 0:
                max_w = max(width * pw, 20)
                while (
                    stringWidth(text, font_name, font_size) > max_w and font_size > 5.0
                ):
                    font_size -= 0.5

            c.setFont(font_name, font_size)
            c.drawString(x, y, text)

        c.setLineWidth(stroke_width)

        # Optional: draw line boxes
        if draw_lines:
            c.setStrokeColor(col_line)
            for ln in lines:
                bbox = ln.get("bbox") or ln.get("BoundingBox")
                if not bbox:
                    continue
                x, y, w, h = _bbox_to_rect(bbox, pw, ph)
                c.rect(x, y, w, h, stroke=1, fill=0)

        # Optional: draw word boxes
        if draw_words:
            c.setStrokeColor(col_word)
            for wd in words:
                bbox = wd.get("bbox") or wd.get("BoundingBox")
                if not bbox:
                    continue
                x, y, w, h = _bbox_to_rect(bbox, pw, ph)
                c.rect(x, y, w, h, stroke=1, fill=0)

        # Optional: draw selection (checkbox) boxes (fill if SELECTED)
        if draw_selections:
            for sel in selections:
                bbox = sel.get("bbox") or sel.get("BoundingBox")
                if not bbox:
                    continue
                x, y, w, h = _bbox_to_rect(bbox, pw, ph)
                status = (sel.get("status") or sel.get("SelectionStatus") or "").upper()
                if status == "SELECTED":
                    c.setStrokeColor(col_sel)
                    c.setFillColor(col_sel)
                    c.rect(x, y, w, h, stroke=1, fill=1)
                else:
                    c.setStrokeColor(col_sel)
                    c.setFillColor(Color(1, 1, 1))
                    c.rect(x, y, w, h, stroke=1, fill=0)

        c.showPage()

    c.save()
    return output_pdf


if __name__ == "__main__":
    p = argparse.ArgumentParser(
        description="Render AWS Textract JSON (lines/words/selections) to a PDF."
    )
    p.add_argument(
        "--input",
        required=True,
        help="Path to Textract JSON (e.g., Output/textact_output.json)",
    )
    p.add_argument(
        "--output",
        required=True,
        help="Path to write PDF (e.g., Output/textract_render.pdf)",
    )
    p.add_argument(
        "--page",
        default="A4",
        choices=["A4", "LETTER"],
        help="PDF page size (default A4)",
    )
    p.add_argument(
        "--no-line-boxes", action="store_true", help="Do not draw line bounding boxes"
    )
    p.add_argument("--word-boxes", action="store_true", help="Draw word bounding boxes")
    p.add_argument(
        "--no-selection-boxes",
        action="store_true",
        help="Do not draw selection bounding boxes",
    )
    p.add_argument(
        "--stroke-width",
        type=float,
        default=0.5,
        help="Stroke width for boxes (default 0.5)",
    )
    args = p.parse_args()

    out = textract_json_to_pdf(
        Path(args.input),
        Path(args.output),
        args.page,
        draw_lines=not args.no_line_boxes,
        draw_words=args.word_boxes,
        draw_selections=not args.no_selection_boxes,
        stroke_width=args.stroke_width,
    )
    print(f"Wrote: {out}")
