import os, sys, time, tempfile, shutil
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import make_samples
from docspotlight.engine import Engine

if __name__ == "__main__":
    tmp = tempfile.mkdtemp()
    home = os.path.join(tmp, "home"); data = os.path.join(tmp, "data")
    os.makedirs(home); os.makedirs(data)
    os.environ["HOME"] = home
    os.environ["USERPROFILE"] = home
    make_samples.build(home)
    e = Engine(data)

    def index(**kw):
        e.start_indexing([home], **kw)
        t0 = time.time()
        while e.running and time.time() - t0 < 120:
            time.sleep(0.2)
        return time.time() - t0

    took = index()
    import docspotlight.ocr as _ocr
    HAVE_OCR = _ocr.available()
    st = e.stats(); print("indexed in %.1fs" % took, st)
    assert st["running"] is False
    ok = 0
    def check(name, cond, extra=""):
        global ok
        print(("PASS " if cond else "FAIL ") + name, extra)
        ok += bool(cond)
        if not cond: check.failed.append(name)
    check.failed = []

    def names(q, **kw):
        r = e.search(q, **kw); return [x.name for x in r.results], r

    n, r = names("payment before registration")
    check("natural words find PDF page 3", n and n[0] == "Property_Agreement_2022.pdf" and r.results[0].page == 3, (n[:3], r.results[0].page if r.results else None))
    check("snippet highlights", r.results and "\x02" in r.results[0].snippet, r.results[0].snippet if r.results else "")
    n, _ = names("apartment"); check("synonym flat->apartment", "Builder_Letter.pdf" in names("flat")[0] and "Property_Agreement_2022.pdf" in n, names("flat")[0])
    n, _ = names("agreement 2022"); check("filename search", n and n[0] == "Property_Agreement_2022.pdf", n)
    n, r = names("agrement"); check("typo corrected", "Property_Agreement_2022.pdf" in n and r.corrected, (n, r.corrected))
    n, _ = names("find the letter where the builder refused possession"); check("natural language", n and n[0] == "Builder_Letter.pdf", n)
    n, _ = names("advocate"); check("docx content + synonym", "Notice.docx" in n, n)
    n, _ = names("KALPATARU-7731"); check("docx table content", "Notice.docx" in n, n)
    n, _ = names("plumber"); check("xlsx content", "Household_Budget.xlsx" in n, n)
    n, _ = names("Mysore"); check("pptx content", "Reunion.pptx" in n, n)
    n, _ = names("insurance policy"); check("txt content", "notes.txt" in n, n)
    n, _ = names("junk"); check("node_modules skipped", not n, n)
    n, _ = names("appdata cache"); check("AppData skipped", not n, n)
    n, _ = names("lock"); check("office lock files skipped", "~$Notice.docx" not in n, n)
    n, _ = names('"received prior to the registration"'); check("exact phrase", n == ["Property_Agreement_2022.pdf"], n)
    n, _ = names("agreement", ftype="Word"); check("type filter excludes pdf", "Property_Agreement_2022.pdf" not in n, n)
    n, _ = names("old_report"); check("legacy .doc found by name", n == ["old_report.doc"], n)
    n, _ = names("scanned deed"); check("scanned pdf findable by name", "Scanned_Sale_Deed.pdf" in n, n)
    if HAVE_OCR:
        n, r = names("sub registrar Haveli")
        check("OCR makes scanned PDF searchable", "Scanned_Sale_Deed.pdf" in n, n)
        check("OCR result is flagged", r.results and r.results[0].ocr, [x.ocr for x in r.results])
        check("no scanned PDFs left waiting", st["scanned_pdfs"] == 0 and st["ocr_done"] >= 1, (st["scanned_pdfs"], st["ocr_done"]))
        check("pictures are name-only by default", "photo_of_letter.png" not in names("electricity connection")[0])
    else:
        check("scanned pdf counted", st["scanned_pdfs"] == 1, st["scanned_pdfs"])
    n, _ = names("projectclutterword"); check("software project folders skipped", not n, n)
    check("corrupt pdf counted as failed, no crash", st["failed"] == 1, st["failed"])
    n, r = names("notes last year"); check("date phrase parsed", r.date_label == "last year" and not n, (n, r.date_label))
    n, r = names("this month"); check("date-only lists recent files", len(n) > 3, n)

    if HAVE_OCR:
        index(ocr_images=True)
        n, r = names("electricity connection transferred")
        check("picture OCR when enabled", "photo_of_letter.png" in n, n)

    # incremental: modify, add, delete
    time.sleep(1.1)
    open(os.path.join(home, "Documents", "notes.txt"), "w").write("The boiler warranty expires in June.\n")
    open(os.path.join(home, "Documents", "newfile.txt"), "w").write("zebra crossing permit\n")
    os.remove(os.path.join(home, "Documents", "Property", "Notice.docx"))
    index()
    check("modified file re-read", "notes.txt" in names("boiler")[0] and "notes.txt" not in names("insurance")[0])
    check("new file found", "newfile.txt" in names("zebra")[0])
    check("deleted file forgotten", "Notice.docx" not in names("advocate")[0] and "Notice.docx" not in names("notice")[0])
    e.stop()
    shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d checks passed, %d failed" % (ok, len(check.failed)), check.failed)
    sys.exit(1 if check.failed else 0)
