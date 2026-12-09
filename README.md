# DawaScan — AI Prescription & Lab Report Decoder

Mobile-first web app that decodes prescriptions and lab reports into plain language (English & Roman Urdu), builds a daily dose timeline, generates a shareable WhatsApp Care Card, and exports `.ics` phone calendar reminders.

## Local Setup (Windows PowerShell)

All virtual environments and pip caches are kept on `T:\google\DawaScan`:

```powershell
cd T:\google\DawaScan
$env:PIP_CACHE_DIR = "T:\google\DawaScan\.pip_cache"
python -m venv T:\google\DawaScan\.venv
T:\google\DawaScan\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Run Locally

```powershell
$env:GOOGLE_GENAI_USE_VERTEXAI = "true"
$env:GOOGLE_CLOUD_PROJECT = "gdp-event-lfi6f3"
$env:GOOGLE_CLOUD_LOCATION = "us-central1"
T:\google\DawaScan\.venv\Scripts\uvicorn.exe main:app --host 0.0.0.0 --port 8080 --reload
```

Open `http://localhost:8080` in your browser. If Vertex AI credentials are not configured locally, `/api/decode` automatically returns a deterministic sample response so you can test the full UI and API flow.

## Deploy to Google Cloud Run

```powershell
gcloud config set project gdp-event-lfi6f3
gcloud run deploy dawascan `
  --source . `
  --region us-central1 `
  --allow-unauthenticated `
  --set-env-vars "GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_PROJECT=gdp-event-lfi6f3,GOOGLE_CLOUD_LOCATION=us-central1"
```
