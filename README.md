# Document Spotlight

One search box that finds documents on this PC — by file name, by words inside the document, or by what you remember.
Everything stays on the computer: no cloud, no accounts.

## Run it (Windows 10/11)
1. Install **Python 3.12** from python.org (tick *Add python.exe to PATH*). Only needed once.
2. Double-click **run.bat**. The first start installs two small libraries (needs internet once).
3. Optional: double-click **Create Desktop Shortcut.bat** so it's one click next time.

On first start it looks through the whole C: drive for file names (a minute or two) and reads the contents
of documents in the background, **Documents / Desktop / Downloads / OneDrive first**. You can search straight away;
the bar at the bottom shows progress. After that it only re-checks what changed (about once every 45 minutes while open,
and every time it starts).

## What it reads
| Searchable by content | Searchable by file name only |
|---|---|
| PDF (with page numbers), DOCX, PPTX (slide numbers), XLSX, TXT, CSV, RTF, ODT/ODS/ODP | DOC, XLS, PPT (old Office formats), JPG, PNG, TIFF, and **scanned PDFs** |

Skipped on purpose: Windows, Program Files, ProgramData, AppData, node_modules, recycle bin.

## Searching
- Words are combined with AND and match word starts (`regist` finds *registration*).
- Plain-English questions work: filler words are dropped, and if nothing contains *every* word you still get the
  best partial matches (marked "Matches only some of your words").
- Small built-in synonym list (flat/apartment, lawyer/advocate, payment/transaction…). Edit `docspotlight/query.py`.
- Typos are corrected when nothing is found. "last month", "last year", "this week" filter by modified date.
- `"quotes"` search for an exact phrase. ↑ ↓ choose a result, **Enter** opens it, **Esc** clears.

## Known limits (honest list)
- **Scanned PDFs / photos of documents have no text layer, so only their file names are searchable.** OCR is the main missing piece.
- Opening a PDF does not jump to the matching page (it shows the page number; Windows has no standard way to jump).
- No global hotkey yet; old .doc/.xls aren't read.
- Not yet run on a real Windows PC by the author of this code. The search engine itself is tested (`tests/test_engine.py`).

## Standalone .exe (optional)
Double-click **build_exe.bat**. It produces `dist\DocumentSpotlight\DocumentSpotlight.exe`.

## Files
- `docspotlight/engine.py` – scanning, reading, search · `extract.py` – readers per format · `query.py` – query parsing, synonyms, dates
- `docspotlight/app.py` – the window · `db.py` – SQLite schema
- Index lives in `%LOCALAPPDATA%\DocSpotlight\index.db`. Delete that folder (or Settings → Start over) to rebuild.
