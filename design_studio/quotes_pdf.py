"""Internal cost sheet (never sent) and branded client quote (projection only)."""
from reportlab.pdfgen import canvas as rl
from reportlab.lib.pagesizes import letter
from reportlab.lib.colors import HexColor, white
from reportlab.lib.utils import simpleSplit
import os
INK = HexColor("#262626"); ACCENT = HexColor("#1F6F5C"); MUTED = HexColor("#777777"); WARN = HexColor("#B4432F")
ROOT = os.path.join(os.path.dirname(__file__), "..")
DEFAULT_BRAND = {"name": "Your Company (example)", "colors": {"navy": "#1F6F5C", "sky": "#8AB8A8", "terracotta": "#B4432F"}}

def _brand(r):
    b = r.get("brand") or DEFAULT_BRAND
    col = b.get("colors", {})
    return b, HexColor(col.get("navy", "#1F6F5C")), HexColor(col.get("sky", "#8AB8A8")), HexColor(col.get("terracotta", "#B4432F"))

def internal_pdf(r, path):
    iq, meta = r["iq"], r["project"].meta
    c = rl.Canvas(path, pagesize=(792, 612)); W, H = 792, 612
    c.setFillColor(WARN); c.rect(18, H - 44, W - 36, 26, stroke=0, fill=1)
    c.setFillColor(white); c.setFont("Helvetica-Bold", 11)
    c.drawString(28, H - 35, "INTERNAL \u2014 COST SHEET \u2014 DO NOT SEND TO CLIENT")
    c.setFont("Helvetica", 8); c.drawRightString(W - 28, H - 35, f"{_brand(r)[0]['name']} \u00b7 {meta['client']} \u2014 {meta['name']} \u00b7 {meta['date']}")
    y = H - 70; c.setFillColor(INK)
    for i, (lab, val) in enumerate([("OUR COST", f"${iq['cost']:,.0f}"), ("CLIENT PRICE", f"${iq['price']:,.0f}"), ("PROFIT", f"${iq['profit']:,.0f}"),
                                    ("MARGIN", f"{iq['margin']*100:.1f}%"), ("MARKUP", f"{(iq['price']/iq['cost']-1)*100 if iq['cost'] else 0:.1f}% blended")]):
        x = 28 + i * 150; c.setFont("Helvetica", 6.5); c.setFillColor(MUTED); c.drawString(x, y, lab)
        c.setFont("Helvetica-Bold", 14); c.setFillColor(INK); c.drawString(x, y - 16, val)
    y -= 36
    cols = [28, 76, 290, 334, 362, 424, 480, 530, 596, 656, 712]
    hdr = ["CODE", "ITEM", "QTY", "UNIT", "UNIT COST", "COST", "MARKUP", "PRICE", "PROFIT", "MARGIN", "SOURCE"]
    c.setFont("Helvetica", 6.2); c.setFillColor(MUTED)
    for x, h in zip(cols, hdr): c.drawString(x, y, h)
    y -= 4; c.line(28, y, W - 28, y); y -= 10
    for l in iq["lines"]:
        uc = (l.material_unit + l.labor_hr_unit * l.labor_rate)
        vals = [l.code, l.desc[:40], f"{l.qty:,.2f}", l.unit, f"${uc:,.2f}", f"${l.cost:,.0f}", f"{l.markup*100:.0f}%", f"${l.price:,.0f}",
                f"${l.price-l.cost:,.0f}", f"{(l.price-l.cost)/l.price*100 if l.price else 0:.0f}%", l.price_source[:13]]
        c.setFont("Helvetica", 6.6); c.setFillColor(WARN if l.price_source == "MISSING" or l.flags else INK)
        for x, v in zip(cols, vals): c.drawString(x, y, v)
        y -= 9.5
        if y < 90: c.showPage(); y = H - 40
    y -= 8; c.setFillColor(INK); c.setFont("Helvetica-Bold", 7.5); c.drawString(28, y, "WARNINGS"); y -= 10
    c.setFont("Helvetica", 6.8)
    for w in iq["warnings"] or ["None."]:
        for ln in simpleSplit(w, "Helvetica", 6.8, W - 60): c.drawString(28, y, ln); y -= 8.5
    c.setFont("Helvetica-Oblique", 6.5); c.setFillColor(MUTED)
    c.drawString(28, 26, "All prices are EXAMPLE placeholders from samples/pricebook.example.json; replace with your own supplier pricing before use.")
    c.showPage(); c.save()

def client_text(r):
    """Key strings that go on the client quote (used by the editor preview and the leak check)."""
    cq, meta = r["cq"], r["project"].meta
    b = _brand(r)[0]
    t = [b["name"], b.get("sample_label", ""), b.get("phone", ""), b.get("email", ""), b.get("address", ""), b.get("license", ""),
         f"Estimate {cq.est_no}", f"{meta['client']}", meta["address"], f"{meta['name']}", f"Date {meta['date']}", f"Valid for {cq.valid_days} days"]
    if cq.status != "ready": t.append("DRAFT \u2014 not yet a firm price: " + cq.status[7:])
    for s_, p in cq.sections: t.append(f"{s_}  ${p:,.0f}")
    for l in cq.lines: t.append(f"{l.code} {l.desc} {l.qty_text} ${l.price:,.0f}" + (" (allowance)" if l.allowance else ""))
    t.append(f"Sales tax $0 \u2014 {cq.tax_note}")
    t.append(f"Total ${cq.total:,.0f}")
    t += ["Included: " + i for i in cq.included] + cq.not_included
    t += [f"Optional {c_} {d_} ${p_:,.0f}" for c_, d_, p_ in cq.addons]
    t += [f"{lab} {pct*100:.0f}% ${amt:,.0f}" for lab, pct, amt in cq.payment]
    t += CLOSING_TERMS
    return t

CLOSING_TERMS = [
    "Price is based on the attached drawings. Hidden conditions found after opening walls are handled by written change order before the work proceeds.",
    "Allowances are budget amounts. The final amount is billed at the actual price, up or down, by written change order.",
    "Engineering, permit fees and any work not listed are excluded unless shown above.",
    "Drawings prepared by a residential designer, not a registered architect or engineer.",
]

def _hdr(c, r, W, H, small=False):
    cq, meta = r["cq"], r["project"].meta
    b, NAVY, SKY, TERRA = _brand(r)
    lp = os.path.join(ROOT, b["logo"]) if b.get("logo") else None
    lh = 40 if small else 70; lx = 40
    if lp and os.path.exists(lp):
        from reportlab.lib.utils import ImageReader
        img = ImageReader(lp); iw, ih = img.getSize(); lw = lh * iw / ih
        c.drawImage(img, 40, H - 16 - lh, lw, lh, mask="auto"); lx = 40 + lw + 14
    c.setFillColor(NAVY); c.setFont("Helvetica-Bold", 12 if small else 15); c.drawString(lx, H - 36, b["name"])
    c.setFillColor(INK); c.setFont("Helvetica", 8)
    c.drawString(lx, H - 49, " \u00b7 ".join(x for x in [b.get("phone"), b.get("email"), b.get("license")] if x))
    if not small:
        c.drawString(lx, H - 60, b.get("address", ""))
        if b.get("sample_label"):
            c.setFillColor(TERRA); c.setFont("Helvetica-Oblique", 7.5); c.drawString(lx, H - 72, b["sample_label"] + " for demos; not a real company")
    c.setFillColor(NAVY); c.setFont("Helvetica-Bold", 11); c.drawRightString(W - 40, H - 36, "ESTIMATE & AGREEMENT")
    c.setFont("Helvetica", 8.5); c.setFillColor(INK); c.drawRightString(W - 40, H - 49, f"No. {cq.est_no}")
    yb = H - 22 - lh
    c.setFillColor(TERRA); c.rect(0, yb, W, 3, stroke=0, fill=1); c.setFillColor(SKY); c.rect(0, yb - 4, W, 2, stroke=0, fill=1)
    return yb - 18

def _foot(c, r, W, page, n):
    c.setFont("Helvetica", 6.5); c.setFillColor(MUTED)
    c.drawString(40, 24, f"{r['cq'].est_no} \u00b7 page {c.getPageNumber()} \u00b7 Estimate prepared with Rebuilt Designer. Prices shown are example data.")

def client_pdf(r, path, thumb=None):
    import datetime as dt
    cq, meta = r["cq"], r["project"].meta
    b, NAVY, SKY, TERRA = _brand(r)
    W, H = letter; c = rl.Canvas(path, pagesize=letter)
    c.setTitle(f"{b['name']} - estimate {cq.est_no} - {meta['name']}")
    y = _hdr(c, r, W, H)
    valid = (dt.date.fromisoformat(meta["date"]) + dt.timedelta(days=cq.valid_days)).isoformat()
    # project box + plan thumbnail
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 11); c.drawString(40, y, meta["name"])
    c.setFont("Helvetica", 8.5)
    for i, (k, v) in enumerate([("Prepared for", meta["client"]), ("Job site", meta["address"]), ("Estimate date", meta["date"]), ("Valid until", valid), ("Drawings", "attached plan set, same estimate number")]):
        c.setFillColor(MUTED); c.drawString(40, y - 14 - i * 11, k); c.setFillColor(INK); c.drawString(110, y - 14 - i * 11, v)
    if thumb and os.path.exists(thumb):
        from reportlab.lib.utils import ImageReader
        img = ImageReader(thumb); iw, ih = img.getSize(); tw = 190; th = tw * ih / iw
        c.drawImage(img, W - 40 - tw, y - th + 8, tw, th); c.setStrokeColor(SKY); c.setLineWidth(0.8); c.rect(W - 40 - tw, y - th + 8, tw, th)
        c.setFont("Helvetica-Oblique", 6.5); c.setFillColor(MUTED); c.drawRightString(W - 40, y - th, "Plan thumbnail; see the full drawing set")
        y = min(y - 72, y - th - 22)
    else:
        y -= 72
    if cq.status != "ready":
        c.setFillColor(TERRA); c.rect(40, y - 26, W - 80, 30, stroke=0, fill=1); c.setFillColor(white); c.setFont("Helvetica-Bold", 9)
        c.drawString(48, y - 10, "DRAFT \u2014 not yet a firm price")
        c.setFont("Helvetica", 7.5); c.drawString(48, y - 21, cq.status[7:][:120]); y -= 40
    # line items with amounts
    cols = [40, 100, 400, W - 40]
    c.setFillColor(NAVY); c.rect(40, y - 3, W - 80, 13, stroke=0, fill=1); c.setFillColor(white); c.setFont("Helvetica-Bold", 7.5)
    c.drawString(cols[0] + 4, y + 1, "CODE"); c.drawString(cols[1], y + 1, "ITEM"); c.drawString(cols[2], y + 1, "QTY"); c.drawRightString(cols[3] - 4, y + 1, "AMOUNT")
    y -= 15
    for s_, p in cq.sections:
        c.setFillColor(NAVY); c.setFont("Helvetica-Bold", 8.5); c.drawString(cols[0] + 4, y, s_ + (" (budget amounts, final by change order)" if s_ == "Allowances" else ""))
        c.drawRightString(cols[3] - 4, y, f"${p:,.0f}"); y -= 3; c.setStrokeColor(SKY); c.setLineWidth(0.6); c.line(40, y, W - 40, y); y -= 10
        for l in [l for l in cq.lines if l.section == s_]:
            c.setFillColor(MUTED); c.setFont("Helvetica", 7.5); c.drawString(cols[0] + 4, y, l.code)
            c.setFillColor(INK); c.setFont("Helvetica", 8.2); dl = simpleSplit(l.desc, "Helvetica", 8.2, cols[2] - cols[1] - 8); c.drawString(cols[1], y, dl[0])
            c.setFillColor(MUTED); c.drawString(cols[2], y, l.qty_text); c.setFillColor(INK); c.drawRightString(cols[3] - 4, y, f"${l.price:,.0f}")
            for extra in dl[1:]:
                y -= 9.5; c.setFont("Helvetica", 8.2); c.drawString(cols[1], y, extra)
            y -= 10.5
        y -= 3
        if y < 120: _foot(c, r, W, 1, 2); c.showPage(); y = _hdr(c, r, W, H, small=True)
    c.setStrokeColor(INK); c.setLineWidth(0.6); c.line(300, y + 4, W - 40, y + 4); y -= 8
    c.setFont("Helvetica", 8.5); c.setFillColor(INK)
    c.drawString(300, y, "Sales tax"); c.drawRightString(W - 44, y, "$0"); y -= 9
    c.setFont("Helvetica-Oblique", 6.6); c.setFillColor(MUTED)
    for ln in simpleSplit(cq.tax_note, "Helvetica-Oblique", 6.6, W - 340): c.drawString(300, y, ln); y -= 8
    y -= 4
    c.setFillColor(NAVY); c.rect(300, y - 18, W - 340, 22, stroke=0, fill=1); c.setFillColor(white)
    c.setFont("Helvetica-Bold", 11); c.drawString(308, y - 11, "Total"); c.drawRightString(W - 48, y - 11, f"${cq.total:,.0f}")
    _foot(c, r, W, 1, 2); c.showPage()
    # page 2: scope, exclusions, add-ons, payments, terms, signatures
    y = _hdr(c, r, W, H, small=True)
    def head(t):
        nonlocal y
        c.setFillColor(NAVY); c.setFont("Helvetica-Bold", 9.5); c.drawString(40, y, t); y -= 3
        c.setStrokeColor(SKY); c.setLineWidth(0.6); c.line(40, y, W - 40, y); y -= 11
    head("What's included")
    c.setFont("Helvetica", 8); c.setFillColor(INK)
    for it in cq.included:
        for ln in simpleSplit("\u2022 " + it, "Helvetica", 8, W - 90): c.drawString(46, y, ln); y -= 10
    y -= 4; head("Not included")
    c.setFont("Helvetica", 8); c.setFillColor(INK)
    for it in cq.not_included:
        for ln in simpleSplit("\u2022 " + (lambda t_: t_[:1].upper() + t_[1:])(it.replace("NOT included: ", "")), "Helvetica", 8, W - 90): c.drawString(46, y, ln); y -= 10
    if cq.addons:
        y -= 4; head("Optional add-ons (not in the total; initial to add)")
        for code, desc, price in cq.addons:
            c.setStrokeColor(INK); c.setLineWidth(0.6); c.rect(46, y - 1.5, 7, 7)
            c.setFillColor(MUTED); c.setFont("Helvetica", 7.5); c.drawString(60, y, code)
            c.setFillColor(INK); c.setFont("Helvetica", 8.2); c.drawString(110, y, desc); c.drawRightString(W - 120, y, f"${price:,.0f}")
            c.setStrokeColor(MUTED); c.line(W - 100, y - 1, W - 44, y - 1); c.setFont("Helvetica", 6); c.setFillColor(MUTED); c.drawString(W - 100, y - 8, "initials")
            y -= 15
    y -= 2; head("Payment schedule")
    for lab, pct, amt in cq.payment:
        c.setFillColor(INK); c.setFont("Helvetica", 8.2); c.drawString(46, y, lab); c.drawString(330, y, f"{pct*100:.0f}%"); c.drawRightString(W - 44, y, f"${amt:,.0f}"); y -= 11
    y -= 4; head("Terms")
    c.setFont("Helvetica", 7.6); c.setFillColor(INK)
    for t in CLOSING_TERMS + ([cq.warranty] if cq.warranty else []) + [f"This estimate is valid until {valid}. Signing below accepts this scope, price and payment schedule."]:
        for ln in simpleSplit("\u2022 " + t, "Helvetica", 7.6, W - 90): c.drawString(46, y, ln); y -= 9.5
    y -= 14; head("Acceptance")
    for i, who in enumerate([f"Client: {meta['client']}", f"Contractor: {b['name']}"]):
        X = 40 + i * (W - 80) / 2
        c.setStrokeColor(INK); c.setLineWidth(0.7); c.line(X, y - 18, X + 170, y - 18); c.line(X + 180, y - 18, X + 250, y - 18)
        c.setFont("Helvetica", 7); c.setFillColor(MUTED); c.drawString(X, y - 27, "Signature \u00b7 " + who); c.drawString(X + 180, y - 27, "Date")
    _foot(c, r, W, 2, 2); c.showPage(); c.save()
