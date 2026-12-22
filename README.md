# LegalBridge AI 3.0

Local final-year academic project for cross-border contract screening.

## Run

Double-click `run_windows.bat`, or run `python launch.py` from this directory.
Open <http://127.0.0.1:8000>, register an account and try the sample agreement.
The launcher creates `.venv`, installs dependencies, checks server health and
opens the browser. It reuses an already running server. Python 3.14.6 on Windows
was verified; other supported Python versions use the flexible requirements.
Use `PORT` to choose a different local port. Stop with Ctrl+C.

## Included workflows

- PDF/DOCX extraction, clause segmentation, entities and jurisdiction detection.
- Evidence-based risk rules, missing-clause signals and experimental ML labels.
- Encrypted user-specific history, detailed PDF reports and dashboard.
- BM25 plus TF-IDF / optional embeddings, official-source links, contract context.
- Saved compliance checklist, review progress and knowledge relationships.
- PDF/DOCX NDA, freelance and service draft generation.
- Argon2/JWT sessions, logout revocation, background retention cleanup, audit log.
- Responsive desktop/mobile interface and automated integration tests.

## Advanced models

`python launch.py --advanced` installs optional packages and enables embeddings
and NLLB translation. Model downloads need internet, disk and sufficient RAM.
FAISS uses exact NumPy cosine search if its native runtime cannot load.
For local LegalBERT clause classification, run `RUN_LOCAL_LEGALBERT.bat`. It
downloads a public LegalBERT classifier trained on CUAD and LEDGAR and loads it
on the local computer. The model predicts clause type only. It does not replace
the existing rule-based risk findings. Its model card states US commercial
contract coverage and a custom license, so review the license and jurisdiction
limits before reuse. The supplied 55 synthetic examples train only an academic
TF-IDF/LogisticRegression baseline. No accuracy is claimed for LegalBridge's own
risk score.
Set `OLLAMA_MODEL` for a separately installed local Ollama model. Set `ENABLE_OCR=1`
and configure Tesseract/tessdata for scanned-PDF OCR. Optional integrations do
not silently produce fake translations or pretend to be LegalBERT.

## Verify

```powershell
.venv/Scripts/python.exe -m pytest -q
node --check frontend/app.js
```

Read `START_HERE.txt`, `PROJECT_GUIDE.txt` and `TEST_RESULTS.txt` for the demo,
architecture, security limits and exact verification status. Screenshots are
in `screenshots/`. OpenAPI specification: `/openapi.json`.

## Privacy and scope

Default inference is local. `private/` holds the SQLite database and local keys;
protect this folder. Raw uploads are not intentionally retained; extracted
analyses are encrypted and expire after 24 hours. While running, cleanup runs
once per minute. Account and contract deletion are available in the UI.
This is an academic prototype: curated legal summaries require current-law and
jurisdiction review. It is not legal advice, a compliance certificate, or a
production security certification. Detailed limitations are in the project guide.

On the prepared PC, the separate `START_LegalBridgeAI.bat` shortcut reuses the
verified environment and local model weights. For an existing permitted venv,
run its Python with `launch.py --advanced --use-current`. No OS policy changes
are made. The portable ZIP excludes large model weights and local runtimes.

