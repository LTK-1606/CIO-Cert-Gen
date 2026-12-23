# Deploy and set up (one time)

Runs on **Google Cloud Run** in project `top-brain-300`, region `asia-southeast1` (Singapore), with a
**Cloud Tasks** queue. At your volumes it stays within the free tiers. Billing must still be enabled
on the project.

The service runs *as* `tb300-cert-bot@top-brain-300.iam.gserviceaccount.com`, so it needs **no key
file**. Once this is deployed, delete the existing JSON key (step 9).

All commands are PowerShell.

## 0. Install and sign in

Install the Google Cloud CLI (https://cloud.google.com/sdk/docs/install), then:

```powershell
gcloud auth login
```
```powershell
gcloud config set project top-brain-300
```

Set these for the commands below. Re-run them if you open a new window.

```powershell
$SA = "tb300-cert-bot@top-brain-300.iam.gserviceaccount.com"; $REGION = "asia-southeast1"
```

## 1. Turn on the APIs

```powershell
gcloud services enable run.googleapis.com cloudtasks.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com drive.googleapis.com sheets.googleapis.com iamcredentials.googleapis.com
```

## 2. Create the queue

These settings allow 5 certs/second, at most 10 at once, and 10 attempts with backoff from
10 s to 10 min. 50,000 certs take about 3 hours. Raise `--max-dispatches-per-second` later if
Drive keeps up; Drive rate errors are retried, not lost.

```powershell
gcloud tasks queues create cert-gen --location=$REGION --max-dispatches-per-second=5 --max-concurrent-dispatches=10 --max-attempts=10 --min-backoff=10s --max-backoff=600s
```

## 3. Permissions for the service account

The first command lets it add tasks to the queue. The second lets it sign the queue's calls back
to the service.

```powershell
gcloud projects add-iam-policy-binding top-brain-300 --member="serviceAccount:$SA" --role=roles/cloudtasks.enqueuer
```
```powershell
gcloud iam service-accounts add-iam-policy-binding $SA --member="serviceAccount:$SA" --role=roles/iam.serviceAccountUser
```

## 4. Shared drive

1. Make sure the service account is a **Content manager** on the shared drive.
2. Create the folders `_Templates`, `_Config` and `Certs` at the drive root. The generator would
   create `Certs` itself, but you need it now for the next step.
3. **Link access for parents:** set `Certs` to *Anyone with the link → Viewer*. Files inside
   inherit it. If your Workspace admin blocks link sharing outside the organisation on shared
   drives, this option is greyed out; ask them to allow it for this drive.
   (Alternative: set `SET_PUBLIC_LINK=true` to share each file one by one. That is slower and
   uses more Drive quota.)
4. Upload `topbrain300.pdf`, with its form fields, to `_Templates`.
5. In `_Config`, create a Google Sheet named `cert-config` with two tabs:
   - **templates**, with header row `template_key | template_link | template_filename | filename_pattern | folder_pattern | output_attribute`
   - **fields**, with header row `template_key | form_field | attribute | required`

   Fill them in as in `docs/TEAM-GUIDE.md`. `samples/config.example.json` has the same content.
   Copy the Sheet's ID from its URL: `https://docs.google.com/spreadsheets/d/<THIS PART>/edit`.

## 5. Secrets

Make a webhook secret: a long random string that cio sends with every call. Then store it and
your cio **Track API** credentials (cio → Settings → API credentials → Track API keys).

```powershell
$WEBHOOK_SECRET = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N"); $WEBHOOK_SECRET
```
```powershell
$WEBHOOK_SECRET | gcloud secrets create webhook-secret --data-file=-
```
```powershell
"PASTE_SITE_ID" | gcloud secrets create cio-site-id --data-file=-
```
```powershell
"PASTE_TRACK_API_KEY" | gcloud secrets create cio-api-key --data-file=-
```

The team uses this password to open the template preview page (`/preview`):

```powershell
"CHOOSE_A_TEAM_PASSWORD" | gcloud secrets create preview-password --data-file=-
```
```powershell
foreach ($s in "webhook-secret","cio-site-id","cio-api-key","preview-password") { gcloud secrets add-iam-policy-binding $s --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor }
```

## 6. Deploy

Run from the project folder. `--max-instances 1` is deliberate: one instance shares its caches,
and two jobs can never race to create the same folder. One instance easily handles the queue's
5/s rate and cio's webhook bursts.

```powershell
gcloud run deploy cert-gen --source . --region $REGION --service-account $SA --allow-unauthenticated --max-instances 1 --concurrency 40 --cpu 2 --memory 1Gi --timeout 300 --set-env-vars "CONFIG_SHEET_ID=PASTE_SHEET_ID,TASKS_LOCATION=$REGION,TASKS_QUEUE=cert-gen,TASKS_SA_EMAIL=$SA,CIO_REGION=us" --set-secrets "WEBHOOK_SECRET=webhook-secret:latest,CIO_SITE_ID=cio-site-id:latest,CIO_API_KEY=cio-api-key:latest,PREVIEW_PASSWORD=preview-password:latest"
```

Then tell the service its own URL. The queue calls it there, and it checks calls are addressed to it.

```powershell
$URL = gcloud run services describe cert-gen --region $REGION --format "value(status.url)"; gcloud run services update cert-gen --region $REGION --update-env-vars "SERVICE_URL=$URL"; $URL
```

`--allow-unauthenticated` only means cio can reach the service. `/enqueue` still requires the
webhook secret, and `/generate` accepts only signed calls from your queue.

To redeploy after code changes, run the same `gcloud run deploy` command. Env vars and secrets are kept.

## 7. cio webhook

In each campaign, add a **Send webhook** action:

- **Method / URL:** `POST https://<your service URL>/enqueue`
- **Headers:** `Authorization: Bearer <WEBHOOK_SECRET>` and `Content-Type: application/json`
- **Body** (rename the attributes to match your workspace):

```json
{
  "template_key": "topbrain300",
  "id": "{{customer.id}}",
  "attributes": {
    "name": "{{customer.name}}",
    "level": "{{customer.level}}",
    "school": "{{customer.school}}",
    "year_term": "{{customer.term}}"
  }
}
```

The keys inside `attributes` are what the config Sheet's `attribute` column refers to.

The service answers `202` straight away; the cert follows within seconds, or hours for a large
batch. Then:

- **Wait until** `topbrain300_cert_id` exists, with a time limit (e.g. 1 day for big batches).
- **Then** send the cert email, with the link
  `https://drive.google.com/file/d/{{customer.topbrain300_cert_id}}/view`.
  People who time out are the ones whose cert failed; failures are not written to cio, so check the logs.

⚠️ A name containing a double quote (`"`) would break this JSON. Test with such a name, and
JSON-escape the values with Liquid if your workspace supports it.

## 8. Test

1. Trigger the campaign for one test person.
2. Check that a cert appears in `Certs/topbrain300/<term>/` and that the person gets `topbrain300_cert_id`.
3. Then trigger about 500 people and check the speed and the logs.

Logs: Cloud Console → Cloud Run → cert-gen → Logs. Search for `cert failed` or a person's ID.
Queue backlog: Cloud Console → Cloud Tasks → cert-gen.

## 9. Delete the old key

Once step 8 works, delete the JSON key that was created earlier. Its ID starts with `41cb861e`.

```powershell
gcloud iam service-accounts keys list --iam-account $SA
```
```powershell
gcloud iam service-accounts keys delete 41cb861ecffeb29efe49a90d60bc1bd8340c46c8 --iam-account $SA
```

Then delete `service_account.json` from `Desktop\E-Cert-Generator`. Your old Python app in that
folder uses this key and will stop working.

## Local testing (optional, no key file)

Sign in as yourself and act as the service account. You need the **Service Account Token Creator**
role on it.

```powershell
gcloud auth application-default login --impersonate-service-account=$SA
```

This runs everything except the queue: it makes real certs in Drive, but only logs the cio update.

```powershell
$env:ENQUEUE_MODE="inline"; $env:CIO_DRY_RUN="true"; $env:WEBHOOK_SECRET="local"; $env:CONFIG_SHEET_ID="PASTE_SHEET_ID"; python main.py
```

In a second window:

```powershell
Invoke-RestMethod http://localhost:8080/enqueue -Method Post -Headers @{Authorization="Bearer local"} -ContentType "application/json" -Body '{"template_key":"topbrain300","id":"test-1","attributes":{"name":"Tan Wei Ling","level":"Primary 4","school":"Rosyth School","year_term":"Term 4, 2026."}}'
```

Install the Python packages first with `python -m pip install -r requirements.txt`.

## Chinese names (fallback font)

Charis SIL has no Chinese characters, so those names currently fail (logged as `no installed font supports these characters`).
To support them, put a TrueType Chinese font at `fonts/fallback.ttf` and redeploy. It must be a
`.ttf` with TrueType outlines; most `.otf` files won't load. The generator uses it automatically
for any value the main font can't draw. Tamil needs text shaping, which this PDF library doesn't
do, so Tamil names won't render correctly even with a font.
