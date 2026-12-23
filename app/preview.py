"""/preview: the team fills a template with sample values and sees the real result.

It uses the same template fetch and fill code as real certificates, but saves nothing to
Drive and never calls cio. Protected by PREVIEW_PASSWORD (the browser asks for it; any
user name). Disabled when PREVIEW_PASSWORD is not set.
"""
import hmac

from flask import Blueprint, Response, abort, render_template_string, request

from . import config_store, log, settings, templates
from .errors import PermanentError
from .fill import field_names, fill_pdf

bp = Blueprint("preview", __name__)

SAMPLES = {
    "typical": {"name": "Tan Wei Ling", "level": "Primary 4", "school": "Rosyth School",
                "year_term": "Term 4, 2026."},
    "longest": {"name": "Muhammad Hafiz Bin Abdul Rahman Alexander-Wellington", "level": "Primary 6 Foundation",
                "school": "Anglo-Chinese School (Junior) Primary Section", "year_term": "Term 4, 2026."},
}


@bp.before_request
def _require_password():
    if not settings.PREVIEW_PASSWORD:
        abort(404)
    auth = request.authorization
    given = (auth.password or "") if auth else ""
    if not hmac.compare_digest(given.encode(), settings.PREVIEW_PASSWORD.encode()):
        return Response("Password required", 401, {"WWW-Authenticate": 'Basic realm="Cert preview"'})


def _source():
    """The template chosen on the page: a configured template_key, or a pasted Drive link."""
    key = (request.values.get("template_key") or "").strip()
    link = (request.values.get("link") or "").strip()
    if link:
        return None, {"template_link": link, "template_filename": ""}
    if key:
        return config_store.get_template(key), None
    return None, None


@bp.get("/preview")
def form():
    error, template, fields = None, None, []
    try:
        configs = config_store.load()
    except Exception as e:  # noqa: BLE001 - show any config problem on the page
        configs, error = {}, f"Could not read the config Sheet: {e}"
    try:
        cfg, adhoc = _source()
        if cfg or adhoc:
            template = templates.get(cfg or adhoc)
            in_pdf = field_names(template.data)
            mapped = {f["form_field"]: f for f in (cfg or {}).get("fields", [])}
            for name in [*mapped, *sorted(in_pdf - set(mapped))]:
                m = mapped.get(name)
                fields.append({
                    "name": name,
                    "attribute": m["attribute"] if m else None,
                    "required": bool(m and m["required"]),
                    "in_pdf": name in in_pdf,
                })
    except PermanentError as e:
        error = str(e)
    return render_template_string(
        PAGE, configs=sorted(configs), key=request.values.get("template_key", ""),
        link=request.values.get("link", ""), template=template, fields=fields, error=error,
        samples=SAMPLES,
    )


@bp.post("/preview")
def render():
    try:
        cfg, adhoc = _source()
        if not (cfg or adhoc):
            raise PermanentError("choose a template or paste a Drive link")
        template = templates.get(cfg or adhoc)
        in_pdf = field_names(template.data)
        values = {k[2:]: v for k, v in request.form.items() if k.startswith("f:") and k[2:] in in_pdf}
        pdf = fill_pdf(template.data, values)
    except PermanentError as e:
        return render_template_string(ERROR_PAGE, error=str(e)), 422
    log.info("preview rendered", template=template.name, template_version=template.version)
    filename = f"preview-{template.name}"
    return Response(pdf, mimetype="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{filename}"', "Cache-Control": "no-store"})


STYLE = """
<style>
  :root { --ink:#1f2328; --muted:#636c76; --line:#d8dee4; --accent:#a76000; --bg:#f6f8fa; }
  * { box-sizing:border-box; }
  body { font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; color:var(--ink); background:var(--bg);
         margin:0; padding:40px 16px; }
  main { max-width:640px; margin:0 auto; background:#fff; border:1px solid var(--line); border-radius:10px;
         padding:28px 32px; }
  h1 { font-size:22px; margin:0 0 4px; }
  h2 { font-size:16px; margin:28px 0 10px; }
  p.lead { color:var(--muted); margin:0 0 20px; }
  label { display:block; font-weight:600; margin:14px 0 4px; }
  .hint { font-weight:400; color:var(--muted); font-size:13px; }
  input[type=text], select { width:100%; padding:8px 10px; border:1px solid var(--line); border-radius:6px; font:inherit; }
  .row { display:flex; gap:10px; align-items:center; margin-top:16px; flex-wrap:wrap; }
  .or { color:var(--muted); text-align:center; margin:10px 0 0; font-size:13px; }
  button { font:inherit; padding:8px 16px; border-radius:6px; border:1px solid var(--line); background:#fff; cursor:pointer; }
  button.primary { background:var(--accent); border-color:var(--accent); color:#fff; font-weight:600; }
  .error { background:#fff1f0; border:1px solid #ffccc7; color:#a8071a; padding:10px 12px; border-radius:6px; margin:16px 0; }
  .warn { color:#a8071a; font-size:13px; }
  .meta { color:var(--muted); font-size:13px; }
</style>
"""

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Certificate preview</title>""" + STYLE + """
</head><body><main>
<h1>Certificate preview</h1>
<p class="lead">See exactly how a certificate will look, using the real generator.
Nothing is saved to Drive and nothing is sent to cio.</p>

{% if error %}<div class="error">{{ error }}</div>{% endif %}

<form method="get" action="/preview">
  <label for="template_key">Template from the config Sheet</label>
  <select id="template_key" name="template_key">
    <option value="">Choose…</option>
    {% for k in configs %}<option value="{{ k }}" {{ 'selected' if k == key and not link }}>{{ k }}</option>{% endfor %}
  </select>
  <p class="or">or</p>
  <label for="link">Drive link to a draft template <span class="hint">(not in the Sheet yet; it must be in the shared drive)</span></label>
  <input type="text" id="link" name="link" value="{{ link }}" placeholder="https://drive.google.com/file/d/…/view">
  <div class="row"><button type="submit">Load template</button></div>
</form>

{% if template %}
<h2>Sample values</h2>
<p class="meta">Template file: <b>{{ template.name }}</b> · version {{ template.version[:8] }}</p>
<form method="post" action="/preview" target="_blank">
  <input type="hidden" name="template_key" value="{{ key if not link else '' }}">
  <input type="hidden" name="link" value="{{ link }}">
  {% for f in fields %}
    <label for="f-{{ f.name }}">{{ f.name }}
      {% if f.attribute %}<span class="hint">← cio attribute <code>{{ f.attribute }}</code>{{ ', required' if f.required }}</span>
      {% else %}<span class="hint">(not mapped in the config Sheet)</span>{% endif %}
    </label>
    {% if f.in_pdf %}
      <input type="text" id="f-{{ f.name }}" name="f:{{ f.name }}" data-field="{{ f.name }}" value="{{ samples.typical.get(f.name, 'Sample text') }}">
    {% else %}
      <p class="warn">The config Sheet maps this field, but the PDF has no form field called "{{ f.name }}". Real certs will fail until it's added.</p>
    {% endif %}
  {% endfor %}
  {% if not fields %}<p class="warn">This PDF has no form fields.</p>{% endif %}
  <div class="row">
    <button type="button" onclick="fill('typical')">Typical values</button>
    <button type="button" onclick="fill('longest')">Longest values</button>
    <button type="submit" class="primary">Preview PDF</button>
  </div>
</form>
<script>
  const SAMPLES = {{ samples | tojson }};
  function fill(kind) {
    document.querySelectorAll('[data-field]').forEach(el => {
      el.value = SAMPLES[kind][el.dataset.field] ?? (kind === 'longest' ? 'A much longer sample text for this field' : 'Sample text');
    });
  }
</script>
{% endif %}
</main></body></html>"""

ERROR_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Preview failed</title>""" + STYLE + """
</head><body><main><h1>Preview failed</h1><div class="error">{{ error }}</div>
<p class="meta">Real certificates would fail with the same error. Close this tab, fix it, and try again.</p></main></body></html>"""
