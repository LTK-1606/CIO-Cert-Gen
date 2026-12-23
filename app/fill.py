"""Fill a template's named form fields with text and flatten the result.

The template's form fields act as placeholders: each field's box, alignment (left,
centre, right), maximum font size and colour come from the field itself. Text is drawn
in the bundled font, shrunk to fit the box, then every form field is removed so the
certificate cannot be edited.
"""
import io
import re
import threading

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, NameObject
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from . import settings
from .errors import PermanentError

MIN_FONT_SIZE = 6
DEFAULT_MAX_FONT_SIZE = 36
PADDING = 2

_font_lock = threading.Lock()
_fonts = None  # list of (reportlab font name, set of supported code points)


def _load_fonts():
    global _fonts
    with _font_lock:
        if _fonts is None:
            fonts = []
            for name, path in (("CertMain", settings.FONT_PATH), ("CertFallback", settings.FALLBACK_FONT_PATH)):
                try:
                    tt = TTFont(name, path)
                except Exception:
                    if name == "CertMain":
                        raise
                    continue  # fallback font is optional
                pdfmetrics.registerFont(tt)
                fonts.append((name, set(tt.face.charToGlyph.keys())))
            _fonts = fonts
    return _fonts


def _pick_font(text):
    needed = {ord(c) for c in text if not c.isspace()}
    for name, supported in _load_fonts():
        if needed <= supported:
            return name
    missing = sorted({chr(cp) for cp in needed - _load_fonts()[0][1]})
    raise PermanentError(f"no installed font supports these characters: {''.join(missing)!r}")


def clean_text(value):
    text = "" if value is None else str(value)
    text = re.sub(r"[\u200b-\u200d\ufeff]", "", text)  # zero-width characters
    return re.sub(r"\s+", " ", text).strip()


# --- reading form fields --------------------------------------------------------------

def _inherited(widget, key):
    node = widget
    while node is not None:
        if key in node:
            return node[key]
        node = node.get("/Parent")
        node = node.get_object() if node is not None else None
    return None


def _full_name(widget):
    parts, node = [], widget
    while node is not None:
        if "/T" in node:
            parts.append(str(node["/T"]))
        node = node.get("/Parent")
        node = node.get_object() if node is not None else None
    return ".".join(reversed(parts))


def _parse_da(da):
    size, color = 0.0, (0, 0, 0)
    if not da:
        return size, color
    da = str(da)
    m = re.search(r"([\d.]+)\s+Tf", da)
    if m:
        size = float(m.group(1))
    m = re.search(r"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+rg", da)
    if m:
        color = tuple(float(v) for v in m.groups())
    else:
        m = re.search(r"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+k", da)
        if m:
            c, mg, y, k = (float(v) for v in m.groups())
            color = ((1 - c) * (1 - k), (1 - mg) * (1 - k), (1 - y) * (1 - k))
        else:
            m = re.search(r"([\d.]+)\s+g\b", da)
            if m:
                color = (float(m.group(1)),) * 3
    return size, color


def read_fields(reader):
    """Return {field name: [placement, ...]}; a field can appear in several places."""
    acroform = reader.trailer["/Root"].get("/AcroForm")
    acroform = acroform.get_object() if acroform is not None else {}
    default_da = acroform.get("/DA")
    fields = {}
    for page_index, page in enumerate(reader.pages):
        for annot in page.get("/Annots") or []:
            widget = annot.get_object()
            if widget.get("/Subtype") != "/Widget":
                continue
            name = _full_name(widget)
            if not name:
                continue
            x1, y1, x2, y2 = (float(v) for v in widget["/Rect"])
            size, color = _parse_da(_inherited(widget, "/DA") or default_da)
            fields.setdefault(name, []).append({
                "page": page_index,
                "rect": (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)),
                "align": int(_inherited(widget, "/Q") or 0),  # 0 left, 1 centre, 2 right
                "max_size": size,
                "color": color,
            })
    return fields


def field_names(template_bytes):
    return set(read_fields(PdfReader(io.BytesIO(template_bytes))))


# --- drawing ----------------------------------------------------------------------

def _draw(c, text, placement):
    x1, y1, x2, y2 = placement["rect"]
    width, height = x2 - x1, y2 - y1
    font = _pick_font(text)
    size = placement["max_size"] or min(height * 0.7, DEFAULT_MAX_FONT_SIZE)
    available = max(width - 2 * PADDING, 1)
    text_width = pdfmetrics.stringWidth(text, font, size)
    if text_width > available:
        size = max(size * available / text_width, MIN_FONT_SIZE)
    ascent, descent = pdfmetrics.getAscentDescent(font, size)
    baseline = y1 + (height - (ascent - descent)) / 2 - descent
    c.setFont(font, size)
    c.setFillColorRGB(*placement["color"])
    align = placement["align"]
    if align == 1:
        c.drawCentredString(x1 + width / 2, baseline, text)
    elif align == 2:
        c.drawRightString(x2 - PADDING, baseline, text)
    else:
        c.drawString(x1 + PADDING, baseline, text)


def fill_pdf(template_bytes, values):
    """values: {form field name: text}. Returns the flattened certificate PDF bytes.

    Raises PermanentError if a field in `values` does not exist in the template.
    Form fields that get no value are removed and left blank.
    """
    reader = PdfReader(io.BytesIO(template_bytes))
    fields = read_fields(reader)
    unknown = sorted(set(values) - set(fields))
    if unknown:
        raise PermanentError(f"template has no form field named {', '.join(unknown)} "
                             f"(fields found: {', '.join(sorted(fields)) or 'none'})")

    writer = PdfWriter(clone_from=reader)
    for page_index, page in enumerate(writer.pages):
        jobs = [(clean_text(values[name]), p) for name, placements in fields.items() if name in values
                for p in placements if p["page"] == page_index]
        jobs = [(text, p) for text, p in jobs if text]
        if jobs:
            box = page.mediabox
            buf = io.BytesIO()
            c = canvas.Canvas(buf, pagesize=(float(box.right), float(box.top)))
            for text, placement in jobs:
                _draw(c, text, placement)
            c.save()
            page.merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])

        # Remove the form fields themselves (flatten).
        annots = page.get("/Annots")
        if annots is not None:
            kept = ArrayObject(a for a in annots.get_object() if a.get_object().get("/Subtype") != "/Widget")
            if kept:
                page[NameObject("/Annots")] = kept
            else:
                del page["/Annots"]
    if "/AcroForm" in writer._root_object:
        del writer._root_object["/AcroForm"]

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
