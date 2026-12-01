"""python -m design_studio.cli samples/deck.json -> sample-output/<name>-{drawings,internal,client}.pdf"""
import json, sys, os, subprocess
from .derive import derive, drawing_pdf
from .quotes_pdf import internal_pdf, client_pdf

def run(path, outdir, book_path=None, prev_book_path=None, png=True):
    d = json.load(open(path))
    default_book = "pricebook.house.EXAMPLE.json" if d.get("trade") == "house" else "pricebook.example.json"
    book = json.load(open(book_path or os.path.join(os.path.dirname(__file__), "..", "samples", default_book)))
    prev = json.load(open(prev_book_path)) if prev_book_path else None
    brand = json.load(open(os.path.join(os.path.dirname(__file__), "..", "samples", "contractor.sample.json")))
    r = derive(json.load(open(path)), book, prev, brand=brand)
    base = os.path.join(outdir, os.path.splitext(os.path.basename(path))[0])
    os.makedirs(outdir, exist_ok=True)
    drawing_pdf(r, base + "-drawings.pdf")
    if "divisions" not in r["iq"]: internal_pdf(r, base + "-INTERNAL-cost.pdf")
    from .derive import sheet_list
    names = [n for n, _ in sheet_list(r)]
    pg = next((i + 1 for i, n in enumerate(names) if n == "A-1"), None) or next((i + 1 for i, n in enumerate(names) if n == "S-1"), 1)
    thumb = base + "-thumb"
    subprocess.run(["pdftoppm", "-png", "-r", "60", "-f", str(pg), "-l", str(pg), "-x", "0", "-y", "0", "-W", "468", "-H", "455", "-singlefile", base + "-drawings.pdf", thumb], check=True)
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
        subprocess.run(["pdftoppm", "-png", "-r", "80", base + "-drawings.pdf", base + "-drawings"], check=True)
        subprocess.run(["pdftoppm", "-png", "-r", "80", base + "-client-quote.pdf", base + "-client-quote"], check=True)
        if house:
            for k in ("takeoff", "INTERNAL-cost", "trade-scopes"):
                subprocess.run(["pdftoppm", "-png", "-r", "80", base + f"-{k}.pdf", base + f"-{k}"], check=True)
    return r, base

if __name__ == "__main__":
    for p in sys.argv[1:]:
        r, base = run(p, "sample-output")
        print(base, f"{r['ms']:.0f} ms", r["cq"].status, f"client ${r['cq'].total:,.0f}", f"internal price ${r['iq']['price']:,.0f}")
        for c in r["checks"]:
            print("   ", c["level"], c["text"][:110])
