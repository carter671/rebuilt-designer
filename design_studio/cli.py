"""python -m design_studio.cli samples/deck.json -> sample-output/<name>-{drawings,internal,client}.pdf"""
import json, sys, os, shutil, subprocess
from .derive import derive, drawing_pdf
from .quotes_pdf import internal_pdf, client_pdf


def _pdftoppm(pdf, out_root, dpi, page=None, crop=None, single=False):
    """pdftoppm -png, or the same files from pypdfium2 when poppler is not installed (Windows)."""
    if shutil.which("pdftoppm"):
        args = ["pdftoppm", "-png", "-r", str(dpi)]
        if page:
            args += ["-f", str(page), "-l", str(page)]
        if crop:
            args += ["-x", "0", "-y", "0", "-W", str(crop[0]), "-H", str(crop[1])]
        if single:
            args.append("-singlefile")
        subprocess.run(args + [pdf, out_root], check=True)
        return
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    try:
        count = len(doc)
        pages = [page] if page else list(range(1, count + 1))
        digits = len(str(count))
        for number in pages:
            image = doc[number - 1].render(scale=dpi / 72.0).to_pil()
            if crop:
                image = image.crop((0, 0, min(crop[0], image.width), min(crop[1], image.height)))
            name = out_root + ".png" if single else f"{out_root}-{number:0{digits}d}.png"
            image.save(name)
    finally:
        doc.close()

def run(path, outdir, book_path=None, prev_book_path=None, png=True):
    d = json.load(open(path, encoding="utf-8"))
    default_book = "pricebook.house.EXAMPLE.json" if d.get("trade") == "house" else "pricebook.example.json"
    book = json.load(open(book_path or os.path.join(os.path.dirname(__file__), "..", "samples", default_book), encoding="utf-8"))
    prev = json.load(open(prev_book_path, encoding="utf-8")) if prev_book_path else None
    brand = json.load(open(os.path.join(os.path.dirname(__file__), "..", "samples", "contractor.sample.json"), encoding="utf-8"))
    r = derive(json.load(open(path, encoding="utf-8")), book, prev, brand=brand)
    base = os.path.join(outdir, os.path.splitext(os.path.basename(path))[0])
    os.makedirs(outdir, exist_ok=True)
    drawing_pdf(r, base + "-drawings.pdf")
    if "divisions" not in r["iq"]: internal_pdf(r, base + "-INTERNAL-cost.pdf")
    from .derive import sheet_list
    names = [n for n, _ in sheet_list(r)]
    pg = next((i + 1 for i, n in enumerate(names) if n == "A-1"), None) or next((i + 1 for i, n in enumerate(names) if n == "S-1"), 1)
    thumb = base + "-thumb"
    _pdftoppm(base + "-drawings.pdf", thumb, 60, page=pg, crop=(468, 455), single=True)
    house = "divisions" in r["iq"]
    if house:
        from .house_quote import takeoff_pdf, internal_house_pdf, customer_house_pdf
        takeoff_pdf(r, base + "-takeoff.pdf"); internal_house_pdf(r, base + "-INTERNAL-cost.pdf", book)
        customer_house_pdf(r, base + "-client-quote.pdf", thumb=thumb + ".png")
    else:
        client_pdf(r, base + "-client-quote.pdf", thumb=thumb + ".png")
    from .model3d import export_all
    r["model3d"] = export_all(r, base)
    if png:
        _pdftoppm(base + "-drawings.pdf", base + "-drawings", 80)
        _pdftoppm(base + "-client-quote.pdf", base + "-client-quote", 80)
        if house:
            for k in ("takeoff", "INTERNAL-cost", "trade-scopes"):
                _pdftoppm(base + f"-{k}.pdf", base + f"-{k}", 80)
    return r, base

if __name__ == "__main__":
    for p in sys.argv[1:]:
        r, base = run(p, "sample-output")
        print(base, f"{r['ms']:.0f} ms", r["cq"].status, f"client ${r['cq'].total:,.0f}", f"internal price ${r['iq']['price']:,.0f}")
        for c in r["checks"]:
            print("   ", c["level"], c["text"][:110])
