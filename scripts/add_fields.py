"""Add named form fields to a PDF template without Acrobat (local helper; uses PyMuPDF).

Usage:
    python scripts/add_fields.py IN.pdf OUT.pdf FIELDS.json

FIELDS.json is a list of fields. Coordinates are in points from the page's TOP-LEFT
corner (1 pt = 1/72 inch; A4 is 595 x 842):
    [{"name": "name", "rect": [60, 330, 536, 372], "align": "center",
      "max_size": 28, "color": "#a76000", "page": 0}]
"align" is left/center/right, "max_size" 0 means "fit the box", "page" defaults to 0.
"""
import json
import sys

import fitz  # PyMuPDF (pip install pymupdf)

ALIGN = {"left": 0, "center": 1, "centre": 1, "right": 2}


def hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))


def main(src, dst, spec_path):
    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    doc = fitz.open(src)
    for field in spec:
        page = doc[field.get("page", 0)]
        w = fitz.Widget()
        w.field_type = fitz.PDF_WIDGET_TYPE_TEXT
        w.field_name = field["name"]
        w.rect = fitz.Rect(*field["rect"])
        w.text_fontsize = field.get("max_size", 0)
        w.text_color = hex_to_rgb(field.get("color", "#000000"))
        w.field_flags = 0
        w.border_width = 0
        annot = page.add_widget(w)
        # PyMuPDF has no alignment property on creation; set /Q directly.
        doc.xref_set_key(annot.xref, "Q", str(ALIGN[field.get("align", "center")]))
    doc.save(dst, garbage=3, deflate=True)
    print(f"Wrote {dst} with fields: {', '.join(f['name'] for f in spec)}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
