# Document Spotlight

One search box that finds documents on this PC: by file name, by words inside the document, or by what you remember.
Everything stays on the computer. No cloud, no accounts.

![logo](assets/icon_64.png)

## Run it from source (Windows 10/11)
1. Install **Python 3.11 or 3.12** from python.org (tick *Add python.exe to PATH*). Only needed once.
2. Double-click **run.bat**. The first start installs the libraries (needs internet once).
3. Optional: **Create Desktop Shortcut.bat** puts an icon on the Desktop.

## Standalone app (no Python on her PC)
**Easiest:** let GitHub build it. In the repo go to **Actions -> Build Windows app -> Run workflow**, wait a few minutes, then
download the `DocumentSpotlight-windows` zip from the finished run. Unzip it anywhere on her PC and run `DocumentSpotlight.exe`.
(Windows SmartScreen may warn the first time because the app isn't code-signed: *More info -> Run anyway*.)

Or build it on your own PC: double-click **build_exe.bat** -> `dist\DocumentSpotlight`.

## What it does
- On first start it lists file names across **C:** (a minute or two) and reads document contents in the background,
  **Documents / Desktop / Downloads / OneDrive first**. You can search straight away; the bar at the bottom shows progress.
- After that it only re-checks what changed (every start, and every 45 minutes while open).
- Skipped on purpose: Windows, Program Files, ProgramData, AppData, the recycle bin, and software-project folders
  (anything with a `package.json`, `.git`, `requirements.txt` ...).

| Read by content | Found by file name only |
|---|---|
| PDF (page numbers), DOCX, PPTX (slide numbers), XLSX, TXT, CSV, RTF, ODT/ODS/ODP | DOC, XLS, PPT (old Office formats), pictures unless enabled in Settings |
| **Scanned PDFs, via OCR** (runs last, in the background) | |

## Searching
- Words are combined with AND and match word starts (`regist` finds *registration*).
- Plain-English questions work: filler words are dropped, and if nothing contains every word you still get the best partial
  matches (marked "Matches only some of your words").
- Small built-in synonym list (flat/apartment, lawyer/advocate, payment/transaction...). Edit `docspotlight/query.py`.
- Typos are corrected when nothing is found. "last month", "last year", "this week" filter by modified date.
- `"quotes"` search for an exact phrase. Up/Down choose a result, **Enter** opens it, **Esc** clears.

## Scanned documents (OCR)
Uses RapidOCR (offline, installed by `run.bat`). A scanned PDF is read page by page after normal indexing finishes, roughly
1-3 seconds per page on a laptop. Results from scans are marked *"Read from a scan"* because OCR can misread characters,
especially in numbers, stamps, faded or crooked pages. **Handwriting is not supported.** The model is English/Latin-script oriented;
Indian-language scans may read poorly. Settings has an option to also read text inside pictures (off by default).
RapidOCR does not install on Python 3.13 yet; the app still works there without OCR.

## Known limits
- Opening a PDF does not jump to the matching page (the page number is shown).
- No global hotkey yet; old .doc/.xls are not read.
- Written and tested on Linux; the Windows-only parts (opening files, Show in folder, packaging) are tested by the GitHub workflow
  and by using it. Please report anything odd.

## For developers
- `docspotlight/engine.py` scanning, reading, OCR queue, search · `extract.py` readers · `ocr.py` OCR worker · `query.py` query parsing
- `docspotlight/app.py` the window · `db.py` SQLite schema · `assets/logo.svg` the logo (PNG/ICO are rendered from it)
- Tests: `pip install -r tests/requirements-dev.txt` then `python tests/test_engine.py`
- Index lives in `%LOCALAPPDATA%\DocSpotlight\index.db`. Settings -> Start over rebuilds it.
