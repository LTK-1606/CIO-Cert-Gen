"""Make one certificate from a local template, without Drive or cio. For checking a template.

Usage:
    python scripts/local_test.py TEMPLATE.pdf OUT.pdf name="Tan Wei Ling" level="Primary 4" ...

Arguments are form_field=value. Prints the template's form field names first.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.fill import field_names, fill_pdf  # noqa: E402


def main(template_path, out_path, *pairs):
    data = Path(template_path).read_bytes()
    print("Form fields in template:", ", ".join(sorted(field_names(data))) or "none")
    values = dict(p.split("=", 1) for p in pairs)
    Path(out_path).write_bytes(fill_pdf(data, values))
    print("Wrote", out_path)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
