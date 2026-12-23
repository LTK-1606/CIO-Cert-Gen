# Team guide: certificate templates

Everything lives in the shared drive:

```
Shared drive/
├── _Templates/    the template PDFs
├── _Config/       "cert-config" Google Sheet
└── Certs/         generated certificates (made automatically)
```

## 1. Make a template

A template is the finished certificate design as a PDF, with an empty **text form field** wherever
personal details go. Field names must match the config Sheet exactly. The usual ones are:

| Field name | Example |
|---|---|
| `name` | Tan Wei Ling |
| `level` | Primary 4 |
| `school` | Rosyth School |
| `year_term` | Term 4, 2026 |

The field itself sets how the text looks:

- **Box size and position:** the text is centred vertically in the box. Long text shrinks to fit the width.
- **Alignment:** left, centre or right.
- **Font size:** the *largest* size to use. "Auto" means as large as the box allows.
- **Text colour.**
- **Font:** always Charis SIL Bold (built into the generator), whatever font the field says.

**With Acrobat Pro:** Tools → Prepare Form → Add text field. Draw the box, name it, then set
Properties → Appearance (font size, colour) and Options (alignment).

**Free Alternative:** [`https://www.pdfescape.com/online-pdf-editor/`] 1st Tab → Form Field. Add boxes, 
resize them accordingly. Then set Properties (settings icon in top left) to adjust form field properties (alignment).

**Preview it before using it.** Filling the form yourself in Acrobat or Chrome is misleading:
it uses the viewer's font, and long names don't shrink the way the generator shrinks them.
Use the preview page instead. It runs the real generator:

1. Upload the draft PDF to the shared drive (`_Templates/` is fine) and copy its link.
2. Open `https://cert-gen-qj4jzijava-as.a.run.app/preview` and enter the team password (leave user name blank).
3. Pick a template from the config Sheet, **or** paste the draft's Drive link, then click **Load template**.
4. Click **Typical values** or **Longest values** (or type your own), then **Preview PDF**.
   The certificate opens in a new tab.

Nothing is saved to Drive and nothing is sent to cio. The page also warns if the config Sheet maps
a field the PDF doesn't have. If the preview fails, real certificates would fail with the same error.

## 2. Add a new template

1. Upload the PDF to `_Templates/`.
2. In the config Sheet, on the **templates** tab, add a row:

| Column | Meaning | Example |
|---|---|---|
| `template_key` | Short ID that cio sends in the webhook | `topbrain500` |
| `template_link` | The PDF's Drive link (right-click → Share → Copy link) | `https://drive.google.com/file/d/…/view` |
| `template_filename` | The PDF's exact file name. A safety check: the generator refuses a link that points to a different file | `topbrain500.pdf` |
| `filename_pattern` | Name for each cert. Blank = `{year_term}-{id}-{name}` | |
| `folder_pattern` | Sub-folders under `Certs/`. Blank = `{template_key}/{year_term}` | |
| `output_attribute` | The cio attribute that receives the cert's Drive file ID. Blank = `<template_key>_cert_id` | `topbrain500_cert_id` |

   Patterns can use `{id}`, `{template_key}`, any form field name, or any attribute name from the webhook.

3. On the **fields** tab, add one row per form field:

| `template_key` | `form_field` | `attribute` | `required` |
|---|---|---|---|
| topbrain500 | name | first_name | TRUE |
| topbrain500 | level | level | FALSE |
| topbrain500 | school | school | FALSE |
| topbrain500 | year_term | term | TRUE |

   - `attribute` is the key in the webhook's `attributes` (see DEPLOY.md, step 7).
   - If a `required` field is empty, the cert is not made, and the person gets no cert ID.

4. In cio, set up the webhook for the new campaign with `"template_key": "topbrain500"`.

Config changes apply from the next certificate made. Nothing needs to be redeployed.

## 3. Replace a template (keep the same link)

In Drive, right-click the template → **File information → Manage versions → Upload new version**.

- ✅ This keeps the same file and link, and the generator uses the new version from the very next cert.
- ❌ **Don't** delete and re-upload, or drag a new file with the same name into the folder. Drive keeps
  both files, and the generator keeps using the old one, because the config points to its link.
- ⚠️ **Don't replace a template while a campaign is sending.** Certs made before the swap use the old
  design and certs after use the new one. Every cert records which version it was made from
  (`templateVersion`), so a developer can find and redo them if needed.

## 4. What cio receives

One attribute: the cert's Drive file ID, e.g. `topbrain300_cert_id` = `174nKZFJ8txTINvZEZ5Pwr2H0s5MuZ26_`.

In emails, build the link from it:
`https://drive.google.com/file/d/{{customer.topbrain300_cert_id}}/view`

In the campaign, *wait until* `topbrain300_cert_id` exists (with a time limit, e.g. 1 day for big
batches) before sending the email. Failures are not written to cio, so people still waiting
when the limit runs out are the ones whose cert failed.

## 5. Common failure reasons

Failures appear in the Cloud Run logs (search `cert failed` or the person's ID), not in cio.

| Log error says | Fix |
|---|---|
| `unknown template_key` | Add the template's row to the config Sheet, or fix the key in cio |
| `template link points to 'X', expected 'Y'` | Fix `template_link` or `template_filename` in the Sheet |
| `template has no form field named …` | The PDF is missing that field, or its name is spelled differently |
| `required attribute … is empty` | The person has no value in cio for that attribute |
| `no installed font supports these characters` | e.g. a Chinese name. A developer needs to add a fallback font |
| `gave up after 10 attempts` | Drive or cio was failing. Check the logs, then re-trigger the person |

A failed person can be re-triggered at any time. Re-running overwrites their cert in place.
