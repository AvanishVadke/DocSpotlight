"""Create a small, realistic-looking folder of documents for testing."""
import os, sys, io
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
import docx, openpyxl
from pptx import Presentation
import pymupdf
from PIL import Image, ImageDraw


def pdf(path, pages):
    c = canvas.Canvas(path, pagesize=A4)
    for lines in pages:
        y = 800
        for ln in lines:
            c.drawString(60, y, ln); y -= 20
        c.showPage()
    c.save()


def build(root):
    prop = os.path.join(root, "Documents", "Property"); os.makedirs(prop, exist_ok=True)
    os.makedirs(os.path.join(root, "Downloads"), exist_ok=True)
    os.makedirs(os.path.join(root, "Documents", "Bank"), exist_ok=True)
    os.makedirs(os.path.join(root, "node_modules", "junk"), exist_ok=True)
    os.makedirs(os.path.join(root, "AppData", "Local"), exist_ok=True)

    filler = ["This agreement is made between the parties named herein."] * 3
    pdf(os.path.join(prop, "Property_Agreement_2022.pdf"), [
        ["Page one: definitions and parties."] + filler,
        ["Page two: schedule of the apartment and parking."] + filler,
        ["The parties acknowledge that the payment towards the purchase of the property was",
         "received prior to the registration of the agreement.", "Signed in Pune."],
    ])
    pdf(os.path.join(prop, "Builder_Letter.pdf"), [[
        "Dear Sir, the builder has refused possession of the flat until the final instalment",
        "is cleared. Please treat this as formal notice."]])
    d = docx.Document(); d.add_heading("Legal notice to developer", 1)
    d.add_paragraph("Our advocate has advised that the transaction of 12 March 2022 be disputed.")
    t = d.add_table(rows=2, cols=2); t.cell(0, 0).text = "Reference"; t.cell(0, 1).text = "KALPATARU-7731"
    d.save(os.path.join(prop, "Notice.docx"))
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Expenses"
    ws.append(["Item", "Amount"]); ws.append(["Electricity bill", 2450]); ws.append(["Plumber visit", 800])
    wb.save(os.path.join(root, "Documents", "Bank", "Household_Budget.xlsx"))
    pr = Presentation(); s = pr.slides.add_slide(pr.slide_layouts[1]); s.shapes.title.text = "Family reunion plan"
    s.placeholders[1].text = "Book the venue in Mysore"; pr.save(os.path.join(root, "Downloads", "Reunion.pptx"))
    open(os.path.join(root, "Documents", "notes.txt"), "w").write("Remember to renew the insurance policy before April.\n")
    open(os.path.join(root, "Documents", "old_report.doc"), "wb").write(b"\xd0\xcf\x11\xe0 legacy word file")
    # a scanned PDF: only an image of text, no text layer
    from PIL import ImageFont
    font = ImageFont.load_default()
    for fp in ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", r"C:\Windows\Fonts\times.ttf", r"C:\Windows\Fonts\arial.ttf"):
        try:
            font = ImageFont.truetype(fp, 34); break
        except Exception:
            continue
    def scan_image(lines):
        img = Image.new("L", (1700, 120 + 70 * len(lines)), 245); d = ImageDraw.Draw(img)
        for i, ln in enumerate(lines):
            d.text((60, 50 + 70 * i), ln, fill=30, font=font)
        buf = io.BytesIO(); img.convert("RGB").save(buf, "JPEG", quality=70); return buf.getvalue()
    doc = pymupdf.open(); pg = doc.new_page(width=595, height=250)
    pg.insert_image(pg.rect, stream=scan_image(["SALE DEED", "Registered at the Haveli sub registrar office in Pune.", "Consideration paid by cheque before registration."]))
    doc.save(os.path.join(prop, "Scanned_Sale_Deed.pdf")); doc.close()
    open(os.path.join(root, "Downloads", "photo_of_letter.png"), "wb").write(
        (lambda b: (Image.open(io.BytesIO(b)).save(os.path.join(root, "Downloads", "photo_of_letter.png"), "PNG"), b"")[1])(
            scan_image(["Electricity connection transferred to new owner."])) or b"")
    # a software project folder: must be skipped
    proj = os.path.join(root, "Desktop", "MyApp"); os.makedirs(proj, exist_ok=True)
    open(os.path.join(proj, "package.json"), "w").write("{}")
    open(os.path.join(proj, "notes.txt"), "w").write("projectclutterword")
    # things that must be ignored
    open(os.path.join(root, "node_modules", "junk", "readme.txt"), "w").write("secret internal junk text")
    open(os.path.join(root, "AppData", "Local", "cache.txt"), "w").write("appdata cache text")
    open(os.path.join(root, "Documents", "~$Notice.docx"), "w").write("lock file")
    open(os.path.join(root, "Documents", "corrupt.pdf"), "wb").write(b"%PDF-1.4 this is not really a pdf")


if __name__ == "__main__":
    build(sys.argv[1])
