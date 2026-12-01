"""Whole-house quote chain: takeoff -> internal cost sheet -> customer quote/agreement.

Pricing model ("stacked"): every takeoff line gets a direct cost (material + self-perform labor + subcontract).
Overhead and profit are applied to direct cost; City fees and allowances pass through at their face amount.
Contingency is a % of hard cost and is shown to the customer as its own line. The customer object is a
projection: it carries division totals, allowance amounts, city fees and the draw schedule, never costs.
"""
import datetime as dt, math, os
from reportlab.pdfgen import canvas as rl
from reportlab.lib.pagesizes import letter
from reportlab.lib.colors import HexColor, white
from reportlab.lib.utils import simpleSplit
from .pricing import InternalLine, ClientLine, ClientQuote
from .quotes_pdf import _brand, _hdr, _foot, INK, MUTED, WARN, ACCENT

PASS = ("fee", "allow")

def _divs(book):
    return [(d[0], d[1], d[2]) for d in book["divisions"]]

def price_house(T, book, today=None, info=None):
    today = today or dt.date.fromisoformat("2026-11-30")
    rate = float(book["labor_rate"]); oh, pr, ct = book["overhead"], book["profit"], book["contingency"]
    mk = (1 + oh) * (1 + pr) - 1
    lines, warnings = [], []
    age = (today - dt.date.fromisoformat(book.get("as_of", "1970-01-01"))).days
    stale = age > book.get("max_age_days", 60)
    if stale:
        warnings.append(f"Price book is {age} days old; customer quote held as DRAFT until prices are refreshed.")
    for t in T:
        it = book["items"].get(t["code"])
        if it is None:
            lines.append(InternalLine(t["code"], "MISSING", t["desc"], t["qty"], t["unit"], t["basis"], 0, 0, rate, 0, 0, 0, "MISSING", ["no price in book"]))
            warnings.append(f"No price for {t['code']} ({t['desc']}); customer quote held as DRAFT.")
            continue
        flags = []
        if it["unit"] != t["unit"]:
            flags.append(f"unit mismatch: takeoff {t['unit']} vs book {it['unit']}")
            warnings.append(f"{t['code']}: takeoff unit {t['unit']} but price book unit {it['unit']}; line held.")
        mat, lab, sub = float(it.get("material", 0)), float(it.get("labor_hr", 0)), float(it.get("sub", 0))
        cost = t["qty"] * (mat + lab * rate + sub)
        m = 0.0 if it["kind"] in PASS else mk
        lines.append(InternalLine(t["code"], it["div"], it["client_desc"], t["qty"], t["unit"], t["basis"], mat, lab, rate, round(cost, 2), m,
                                  round(cost * (1 + m), 2), it.get("basis", ""), flags, sub, it["kind"], it["div"], t.get("waste", 0) or 0,
                                  t.get("net", t["qty"]), bool(it.get("est"))))
    hard = sum(l.cost for l in lines if l.kind not in PASS and l.kind != "pct")
    for l in lines:
        if l.kind == "pct":
            l.cost = round(hard * book["builders_risk"], 2); l.price = round(l.cost * (1 + l.markup), 2); l.material_unit = l.cost
    hard = sum(l.cost for l in lines if l.kind not in PASS)
    direct = sum(l.cost for l in lines)
    passthru = sum(l.cost for l in lines if l.kind in PASS)
    overhead = oh * hard; profit = pr * (1 + oh) * hard
    cont = round(ct * hard, 2)
    price = sum(l.price for l in lines) + cont
    ext = lambda f: sum(f(l) for l in lines)
    mat_t = ext(lambda l: l.qty * l.material_unit if l.kind not in ("pct",) else l.cost)
    lab_t = ext(lambda l: l.qty * l.labor_hr_unit * l.labor_rate)
    sub_t = ext(lambda l: l.qty * l.sub_unit)
    divs = []
    for code, name, trade in _divs(book):
        ls = [l for l in lines if l.division == code]
        if not ls: continue
        divs.append({"code": code, "name": name, "trade": trade, "cost": sum(l.cost for l in ls), "price": sum(l.price for l in ls),
                     "mat": sum(l.qty * l.material_unit for l in ls if l.kind != "pct") + sum(l.cost for l in ls if l.kind == "pct"),
                     "lab": sum(l.qty * l.labor_hr_unit * l.labor_rate for l in ls), "sub": sum(l.qty * l.sub_unit for l in ls),
                     "codes": [l.code for l in ls]})
    info = info or {}
    gsf = info.get("gross_sf", 0) or 0; gar = info.get("gar_sf", 0) or 0
    return {"lines": lines, "cost": round(direct, 2), "price": round(price, 2), "profit": round(price - direct, 2),
            "margin": round((price - direct - cont) / price, 4) if price else 0, "warnings": warnings, "stale": stale,
            "direct": round(direct, 2), "hard": round(hard, 2), "passthru": round(passthru, 2), "overhead": round(overhead, 2),
            "net_profit": round(profit, 2), "contingency": cont, "markup": mk, "divisions": divs,
            "material": round(mat_t, 2), "labor": round(lab_t, 2), "subcontract": round(sub_t, 2),
            "self_cost": round(sum(l.qty * l.labor_hr_unit * l.labor_rate for l in lines), 2),
            "gross_sf": gsf, "garage_sf": gar, "per_sf": round(price / gsf, 2) if gsf else 0, "per_sf_roof": round(price / (gsf + gar), 2) if gsf else 0,
            "cost_per_sf": round(direct / gsf, 2) if gsf else 0, "rates": {"overhead": oh, "profit": pr, "contingency": ct}}

def client_house(iq, scope, book, est_no):
    blocked = [w for w in iq["warnings"] if "DRAFT" in w or "held" in w]
    lines, sections = [], []
    for d in iq["divisions"]:
        ls = [l for l in iq["lines"] if l.division == d["code"] and l.price_source != "MISSING" and not any("unit mismatch" in f for f in l.flags)]
        descs = []
        for l in ls:
            if l.desc not in descs: descs.append(l.desc)
        lines.append(ClientLine(d["name"], d["code"], "; ".join(descs), "", round(d["price"], 0), False))
        sections.append((d["name"], round(d["price"], 0)))
        for l in ls:
            if l.kind == "allow":
                q = f"{l.qty:g} {l.unit}" if l.qty != 1 else ""
                lines.append(ClientLine("Allowances", l.code, l.desc, q, round(l.price, 0), True))
            elif l.kind == "fee":
                q = f"{l.qty:g} {l.unit}" if l.qty != 1 else ""
                lines.append(ClientLine("City fees", l.code, l.desc, q, round(l.price, 0), False))
    sections.append(("Contingency for unknowns", round(iq["contingency"], 0)))
    total = round(sum(p for _, p in sections), 0)
    pay, acc = [], 0
    for i, (lab, pct) in enumerate(book["draws"]):
        amt = round(total * pct) if i < len(book["draws"]) - 1 else total - acc
        acc += amt; pay.append((lab, pct, amt))
    incl = [s for s in scope if not s.startswith("NOT included")]
    notincl = [s for s in scope if s.startswith("NOT included")]
    addons = [(a["code"], a["desc"], a["price"]) for a in book.get("addons", {}).get("house", [])]
    return ClientQuote(lines, sections, total, "ready" if not blocked else "draft: " + blocked[0], 30, incl, notincl, est_no, addons, pay,
                       book["terms"]["tax_note"], book["terms"]["warranty"])

# ------------------------------------------------------------------ shared drawing helpers
def _band(c, W, H, text, color):
    c.setFillColor(color); c.rect(18, H - 44, W - 36, 26, stroke=0, fill=1)
    c.setFillColor(white); c.setFont("Helvetica-Bold", 11); c.drawString(28, H - 35, text)

def _row(c, xs, y, vals, size=6.6, right=(), bold=False, color=INK):
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size); c.setFillColor(color)
    for i, (x, v) in enumerate(zip(xs, vals)):
        (c.drawRightString if i in right else c.drawString)(x, y, str(v))

def _money(v): return f"${v:,.0f}"

def _metrics(r):
    info, p = r["info"], r["project"]
    g = info.get("garage_roof") or {}
    fx = [f for b in (p.baths or []) for f in b["fixtures"]]
    return [("Conditioned area (gross, outside of walls)", f"{info['gross_sf']:,.0f} sf"), ("Conditioned area (net, inside rooms)", f"{info['net_sf']:,.0f} sf"),
            ("Garage", f"{info.get('gar_sf', 0):,.0f} sf"), ("Exterior wall length", f"{info['ext_lf']:,.1f} lf"), ("Interior partitions", f"{info['part_lf']:,.1f} lf"),
            ("Roof, house", f"{info['sq']:.1f} sq ({info['roof_sf']:,.0f} sf)"), ("Roof, garage", f"{g.get('sq', 0):.1f} sq ({g.get('roof_sf', 0):,.0f} sf)"),
            ("Bedrooms / baths", f"{sum(1 for x in p.rooms if x.use == 'bedroom')} / {len(p.baths or [])}"), ("Bath fixtures", f"{len(fx)}")]

# ------------------------------------------------------------------ (1) takeoff
def takeoff_pdf(r, path):
    meta = r["project"].meta; b = _brand(r)[0]; book_divs = r["iq"]["divisions"]
    W, H = 792, 612; c = rl.Canvas(path, pagesize=(W, H)); c.setTitle(f"Takeoff - {meta['name']}")
    def head():
        _band(c, W, H, "TAKEOFF \u2014 QUANTITIES BY TRADE (no prices)", ACCENT)
        c.setFont("Helvetica", 8); c.drawRightString(W - 28, H - 35, f"{b['name']} \u00b7 {meta['client']} \u2014 {meta['name']} \u00b7 {meta['date']}")
    head(); y = H - 62
    c.setFont("Helvetica-Oblique", 7); c.setFillColor(MUTED)
    c.drawString(28, y, "Measured from the same model as the drawings, the 3D and the estimate. Codes match all three. Order quantity = net x (1 + waste). Verify on site before ordering."); y -= 14
    for i, (k, v) in enumerate(_metrics(r)):
        x = 28 + (i % 3) * 250; yy = y - (i // 3) * 11
        c.setFont("Helvetica", 7); c.setFillColor(MUTED); c.drawString(x, yy, k); c.setFillColor(INK); c.setFont("Helvetica-Bold", 7.4); c.drawString(x + 150, yy, v)
    y -= 42
    xs = [28, 86, 330, 342, 420, 432, 470]
    T = {t["code"]: t for t in r["takeoff"]}
    def colhead():
        nonlocal y
        _row(c, xs, y, ["CODE", "ITEM", "NET QTY", "WASTE", "ORDER QTY", "UNIT", "HOW MEASURED"], size=6.2, right=(2, 4), color=MUTED); y -= 4
        c.setStrokeColor(MUTED); c.setLineWidth(0.4); c.line(28, y, W - 28, y); y -= 9
    colhead()
    for d in book_divs:
        if y < 70: c.showPage(); head(); y = H - 62; colhead()
        c.setFont("Helvetica-Bold", 7.6); c.setFillColor(ACCENT); c.drawString(28, y, f"{d['code']}  {d['name'].upper()}  \u00b7 scope: {d['trade']}"); y -= 10
        for code in d["codes"]:
            t = T.get(code)
            if not t: continue
            w = t.get("waste") or 0; net = t.get("net", t["qty"])
            _row(c, xs, y, [code, t["desc"][:52], f"{net:,.2f}", f"{w*100:.0f}%" if w else "\u2014", f"{t['qty']:,.2f}", t["unit"], t["basis"][:74]], right=(2, 4))
            y -= 9
            if y < 50: c.showPage(); head(); y = H - 62; colhead()
        y -= 3
    c.setFont("Helvetica-Oblique", 6.3); c.setFillColor(MUTED)
    c.drawString(28, 22, f"{len(T)} lines. ASSUMED quantities (no site plan yet): lot frontage, water/sewer service lengths, driveway, walk and stoop. Closets are not drawn; carried as an allowance.")
    c.showPage(); c.save()

# ------------------------------------------------------------------ (2) internal cost sheet
NAHB_MAP = {"Site work": ["01A", "02"], "Foundations": ["03"], "Framing": ["06A"], "Exterior finishes": ["07A", "08", "07B"],
            "Major systems rough-ins": ["22", "26", "23"], "Interior finishes": ["07C", "09A", "06B", "12", "09B", "09C", "11"], "Final steps": ["32A", "32B", "01B"]}

def sanity(r, book):
    iq = r["iq"]; s = book["sanity"]; v = iq["per_sf"]
    where = "inside" if s["low"] <= v <= s["high"] else ("below" if v < s["low"] else "above")
    return v, where, s

def internal_house_pdf(r, path, book):
    iq, meta = r["iq"], r["project"].meta; b = _brand(r)[0]
    W, H = 792, 612; c = rl.Canvas(path, pagesize=(W, H)); c.setTitle(f"INTERNAL cost sheet - {meta['name']}")
    def head(t="INTERNAL \u2014 COST SHEET \u2014 DO NOT SEND TO CUSTOMER"):
        _band(c, W, H, t, WARN); c.setFont("Helvetica", 8); c.drawRightString(W - 28, H - 35, f"{b['name']} \u00b7 {meta['client']} \u2014 {meta['name']} \u00b7 {meta['date']}")
    head(); y = H - 70
    gm = (iq["overhead"] + iq["net_profit"]) / iq["price"]
    tiles = [("DIRECT COST", _money(iq["direct"])), ("CUSTOMER PRICE", _money(iq["price"])), ("OVERHEAD + PROFIT", _money(iq["overhead"] + iq["net_profit"])),
             ("GROSS MARGIN", f"{gm*100:.1f}%"), ("NET PROFIT", f"{_money(iq['net_profit'])} ({iq['net_profit']/iq['price']*100:.1f}%)"),
             ("PRICE / SF", f"${iq['per_sf']:,.0f} conditioned")]
    for i, (k, v) in enumerate(tiles):
        x = 28 + i * 124; c.setFont("Helvetica", 6.3); c.setFillColor(MUTED); c.drawString(x, y, k); c.setFont("Helvetica-Bold", 12); c.setFillColor(INK); c.drawString(x, y - 15, v)
    y -= 34
    # stack
    rt = iq["rates"]
    stack = [("Direct cost (material + labor + subs + fees + allowances)", iq["direct"]), (f"  of which hard cost (marked up)", iq["hard"]), ("  of which city fees + allowances (pass-through, no markup)", iq["passthru"]),
             (f"Overhead {rt['overhead']*100:.0f}% of hard cost", iq["overhead"]), (f"Profit {rt['profit']*100:.0f}% of hard cost + overhead", iq["net_profit"]),
             (f"Contingency {rt['contingency']*100:.0f}% of hard cost (shown to customer as a line)", iq["contingency"]), ("Customer price", iq["price"])]
    c.setFont("Helvetica-Bold", 7.8); c.setFillColor(INK); c.drawString(28, y, "PRICE BUILD-UP"); c.drawString(420, y, "SPLIT AND PER-SF"); y -= 11
    y2 = y
    for k, v in stack:
        _row(c, [28, 340], y, [k, _money(v)], size=7, right=(1,), bold=k == "Customer price"); y -= 9.5
    split = [("Material (incl. fees, allowances, insurance)", iq["material"]), ("Self-perform labor (loaded $" + f"{iq['lines'][0].labor_rate:.0f}/hr)", iq["labor"]), ("Subcontracts", iq["subcontract"]),
             ("Direct cost per conditioned sf", iq["cost_per_sf"]), ("Price per conditioned sf", iq["per_sf"]), ("Price per sf under roof (incl. garage)", iq["per_sf_roof"])]
    for k, v in split:
        _row(c, [420, 700], y2, [k, f"${v:,.0f}" if v > 1000 else f"${v:,.2f}"], size=7, right=(1,)); y2 -= 9.5
    v, where, s = sanity(r, book)
    y = min(y, y2) - 6
    c.setFont("Helvetica-Bold", 7.8); c.drawString(28, y, f"SANITY CHECK: ${v:,.0f}/sf conditioned lands {where.upper()} the ${s['low']}-${s['high']}/sf range used for Columbus new construction (land excluded)"); y -= 10
    c.setFont("Helvetica", 6.6)
    for lab, val, src in s["basis"]:
        c.drawString(36, y, f"\u2022 {lab}: ${val}/sf  ({book['sources'][src][:95]})"); y -= 8.5
    y -= 6
    xs = [28, 66, 230, 290, 350, 410, 470, 530, 580, 600, 700]
    _row(c, xs, y, ["DIV", "DIVISION", "MATERIAL", "LABOR", "SUBS", "DIRECT", "PRICE", "% COST", "", "NAHB GROUP (for the share check below)", ""], size=6.2, color=MUTED, right=(2, 3, 4, 5, 6, 7)); y -= 4
    c.setStrokeColor(MUTED); c.setLineWidth(0.4); c.line(28, y, W - 28, y); y -= 9
    grp = {g: sum(d["cost"] for d in iq["divisions"] if d["code"] in codes) for g, codes in NAHB_MAP.items()}
    for d in iq["divisions"]:
        g = next(k for k, v_ in NAHB_MAP.items() if d["code"] in v_)
        _row(c, xs, y, [d["code"], d["name"][:30], _money(d["mat"]), _money(d["lab"]), _money(d["sub"]), _money(d["cost"]), _money(d["price"]), f"{d['cost']/iq['direct']*100:.1f}%", "", g, ""], right=(2, 3, 4, 5, 6, 7)); y -= 8.6
    _row(c, xs, y, ["", "Contingency", "", "", "", "", _money(iq["contingency"]), "", "", "", ""], right=(6,)); y -= 8.6
    _row(c, xs, y, ["", "TOTAL", _money(sum(d["mat"] for d in iq["divisions"])), _money(iq["labor"]), _money(iq["subcontract"]), _money(iq["direct"]), _money(iq["price"]), "100%", "", "", ""], right=(2, 3, 4, 5, 6, 7), bold=True)
    # NAHB comparison block
    yy = y - 14; c.setFont("Helvetica-Bold", 7.4); c.drawString(28, yy, "SHARE OF CONSTRUCTION COST vs NAHB 2024 national survey (cost-only categories)"); yy -= 9
    for i, (g, codes) in enumerate(NAHB_MAP.items()):
        c.setFont("Helvetica", 6.6); c.drawString(28 + (i % 4) * 190, yy - (i // 4) * 9, f"{g}: ours {grp[g]/iq['direct']*100:.1f}% \u00b7 NAHB {book['nahb_shares'][g]:.1f}%")
    c.setFont("Helvetica-Oblique", 6.2); c.setFillColor(MUTED); c.drawString(28, 22, "EXAMPLE pricing. City fees are cited; every other unit cost is an estimator assumption for central Ohio 2026. Replace with real bids.")
    c.showPage()
    # line detail
    head(); y = H - 60
    xs = [24, 70, 250, 256, 318, 362, 410, 460, 506, 552, 600, 608, 664, 714, 720]
    def colhead():
        nonlocal y
        _row(c, xs, y, ["CODE", "ITEM", "QTY", "UNIT", "MAT/U", "LAB $/U", "SUB/U", "MATERIAL", "LABOR", "SUBS", "DIRECT", "TYPE", "MU", "PRICE", "BASIS"], size=5.9, color=MUTED, right=(2, 4, 5, 6, 7, 8, 9, 10, 13)); y -= 4
        c.setStrokeColor(MUTED); c.line(24, y, W - 24, y); y -= 8.5
    colhead()
    for d in iq["divisions"]:
        c.setFont("Helvetica-Bold", 6.8); c.setFillColor(ACCENT); c.drawString(24, y, f"{d['code']} {d['name']}"); y -= 8.5
        for l in [l for l in iq["lines"] if l.division == d["code"]]:
            lu = l.labor_hr_unit * l.labor_rate
            typ = {"sub": "sub", "self": "self", "mixed": "mat+sub" if l.sub_unit else "mat+self", "mat": "mat", "fee": "fee", "allow": "allow", "pct": "%"}[l.kind]
            vals = [l.code, l.desc[:42], f"{l.qty:,.1f}", l.unit, f"{l.material_unit:,.2f}" if l.kind != "pct" else "", f"{lu:,.2f}" if lu else "", f"{l.sub_unit:,.2f}" if l.sub_unit else "",
                    _money(l.qty * l.material_unit if l.kind != "pct" else l.cost), _money(l.qty * lu) if lu else "", _money(l.qty * l.sub_unit) if l.sub_unit else "",
                    _money(l.cost), typ, f"{l.markup*100:.0f}%", _money(l.price), ("EST " if l.est else "") + (book["items"].get(l.code, {}).get("src") or "assumption")]
            _row(c, xs, y, vals, size=6.0, right=(2, 4, 5, 6, 7, 8, 9, 10, 13), color=WARN if (l.flags or l.est) else INK); y -= 8.2
            if y < 40: c.showPage(); head(); y = H - 60; colhead()
        y -= 2
    c.showPage()
    # sources, assumptions, gaps
    head("INTERNAL \u2014 PRICE BASIS, SOURCES AND GAPS"); y = H - 64
    def para(t, size=7, bold=False, ind=28):
        nonlocal y
        for ln in simpleSplit(t, "Helvetica-Bold" if bold else "Helvetica", size, W - ind - 30):
            c.setFont("Helvetica-Bold" if bold else "Helvetica", size); c.setFillColor(INK); c.drawString(ind, y, ln); y -= size + 2.2
    para("How the price is built", 8.5, True); para(book["stack_basis"]); para("Self-perform labor rate: " + book["labor_rate_basis"]); y -= 4
    para("Cited sources", 8.5, True)
    for k, u in book["sources"].items(): para(f"{k}: {u}", 6.6, ind=36)
    y -= 4; para("Lines carried as estimates (EST)", 8.5, True)
    para(", ".join(f"{l.code}" for l in iq["lines"] if l.est), 6.8, ind=36)
    y -= 4; para("Known gaps and open items", 8.5, True)
    for g in GAPS: para("\u2022 " + g, 6.8, ind=36)
    c.showPage(); c.save()

GAPS = ["No site plan or survey: frontage (60 ft), water and sewer service lengths (60 ft each), driveway (24 x 24 ft), walk and stoop are ASSUMED. Front-footage charges apply only if the lot was never assessed.",
        "Soils are not tested: footing size, frost wall and slab prices assume ordinary bearing soil, no rock or dewatering.",
        "Separate electrical, plumbing and mechanical permits are ASSUMED at the $275 1-3 family trade-permit rate; confirm with Columbus BZS whether the new-construction permit covers them.",
        "Driveway approach / right-of-way permit fee (Columbus Dept. of Public Service) is not priced; fee not verified.",
        "AEP Ohio service and Columbia Gas tap charges are excluded; both depend on the utility's job review.",
        "HVAC is sized by rule of thumb (2.5 ton) until the Manual J/S/D is done; price can move with the load calc.",
        "Closets are not drawn, so they are an allowance (framing, bi-fold door, shelving), not measured work.",
        "Headers are counted (1 per opening) but not sized; sizes come from RCO Table R602.7 or the PE at framing.",
        "Energy values (slab edge R-10, walls R-20, attic R-49) follow the prescriptive approach and need the REScheck to confirm.",
        "Unit costs other than city fees are estimator assumptions for central Ohio 2026, not supplier or sub quotes."]

# ------------------------------------------------------------------ (3) customer quote / agreement
TERMS = [
    "Price is fixed for the scope, drawings and allowances listed. Changes are made only by written change order, priced before the work proceeds.",
    "Allowances are budget amounts for items you select. The final amount is billed at the actual price, up or down, by change order.",
    "City fees are shown at the City of Columbus posted amounts in effect today; if the City changes a fee before it is paid, the difference is billed or credited.",
    "The contingency line covers unknowns found in the ground or during inspections. Its use is reported at each draw; any unused balance is credited at final.",
    "Draws are due within 5 days of each milestone. Lien waivers from subcontractors and suppliers are provided with each draw (Ohio mechanic's lien law, ORC Chapter 1311).",
    "Drawings prepared by a residential designer, not a registered architect or engineer. Truss and any engineered items are designed by their manufacturer or a licensed engineer.",
]

def customer_house_pdf(r, path, thumb=None):
    cq, meta = r["cq"], r["project"].meta
    b, NAVY, SKY, TERRA = _brand(r)
    W, H = letter; c = rl.Canvas(path, pagesize=letter); c.setTitle(f"{b['name']} - estimate and agreement {cq.est_no} - {meta['name']}")
    valid = (dt.date.fromisoformat(meta["date"]) + dt.timedelta(days=cq.valid_days)).isoformat()
    y = _hdr(c, r, W, H)
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 11); c.drawString(40, y, meta["name"]); c.setFont("Helvetica", 8.5)
    info = r["info"]
    rows = [("Prepared for", meta["client"]), ("Job site", meta["address"]), ("Home", f"{info['gross_sf']:,.0f} sf conditioned + {info.get('gar_sf', 0):,.0f} sf garage"),
            ("Estimate date", meta["date"]), ("Valid until", valid), ("Drawings", "attached plan set, same estimate number")]
    for i, (k, v) in enumerate(rows):
        c.setFillColor(MUTED); c.drawString(40, y - 14 - i * 11, k); c.setFillColor(INK); c.drawString(110, y - 14 - i * 11, v)
    if thumb and os.path.exists(thumb):
        from reportlab.lib.utils import ImageReader
        img = ImageReader(thumb); iw, ih = img.getSize(); tw = 150; th = tw * ih / iw
        c.drawImage(img, W - 40 - tw, y - th + 8, tw, th); c.setStrokeColor(SKY); c.rect(W - 40 - tw, y - th + 8, tw, th)
        y = min(y - 84, y - th + 2)
    else:
        y -= 84
    if cq.status != "ready":
        c.setFillColor(TERRA); c.rect(40, y - 22, W - 80, 26, stroke=0, fill=1); c.setFillColor(white); c.setFont("Helvetica-Bold", 9)
        c.drawString(48, y - 12, "DRAFT \u2014 not yet a firm price: " + cq.status[7:][:90]); y -= 34
    c.setFillColor(NAVY); c.rect(40, y - 3, W - 80, 13, stroke=0, fill=1); c.setFillColor(white); c.setFont("Helvetica-Bold", 7.5)
    c.drawString(44, y + 1, "DIVISION"); c.drawString(205, y + 1, "WHAT'S IN IT"); c.drawRightString(W - 44, y + 1, "AMOUNT"); y -= 14
    for l in [l for l in cq.lines if l.section not in ("Allowances", "City fees")]:
        dl = simpleSplit(l.desc, "Helvetica", 6.6, W - 205 - 110)
        c.setFillColor(INK); c.setFont("Helvetica-Bold", 8); c.drawString(44, y, l.section[:34]); c.drawRightString(W - 44, y, _money(l.price))
        c.setFont("Helvetica", 6.6); c.setFillColor(MUTED)
        for j, ln in enumerate(dl[:2]): c.drawString(205, y - j * 7.4, ln + (" \u2026" if j == 1 and len(dl) > 2 else ""))
        y -= max(1, min(2, len(dl))) * 7.4 + 4.6
        c.setStrokeColor(SKY); c.setLineWidth(0.3); c.line(40, y + 7.6, W - 40, y + 7.6)
        if y < 90: _foot(c, r, W, 1, 3); c.showPage(); y = _hdr(c, r, W, H, small=True)
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 8); c.drawString(44, y - 2, "Contingency for unknowns"); c.drawRightString(W - 44, y - 2, _money(dict(cq.sections)["Contingency for unknowns"]))
    c.setFont("Helvetica", 6.8); c.setFillColor(MUTED); c.drawString(205, y - 2, "Held for ground and inspection surprises; reported at each draw, unused balance credited at final."); y -= 16
    c.setFont("Helvetica", 7.6); c.setFillColor(INK); c.drawString(300, y, "Sales tax"); c.drawRightString(W - 44, y, "$0"); y -= 8
    c.setFont("Helvetica-Oblique", 6.2); c.setFillColor(MUTED)
    for ln in simpleSplit(cq.tax_note, "Helvetica-Oblique", 6.2, W - 340): c.drawString(300, y, ln); y -= 7.2
    y -= 4; c.setFillColor(NAVY); c.rect(300, y - 18, W - 340, 22, stroke=0, fill=1); c.setFillColor(white)
    c.setFont("Helvetica-Bold", 11); c.drawString(308, y - 11, "Contract price"); c.drawRightString(W - 48, y - 11, _money(cq.total))
    _foot(c, r, W, 1, 3); c.showPage()
    # page 2: allowances, city fees, included, not included
    y = _hdr(c, r, W, H, small=True)
    def head(t):
        nonlocal y
        c.setFillColor(NAVY); c.setFont("Helvetica-Bold", 9.5); c.drawString(40, y, t); y -= 3
        c.setStrokeColor(SKY); c.setLineWidth(0.6); c.line(40, y, W - 40, y); y -= 11
    head("Allowances (included in the price above; you pick the items)")
    for l in [l for l in cq.lines if l.section == "Allowances"]:
        c.setFont("Helvetica", 8); c.setFillColor(INK); c.drawString(46, y, l.desc); c.setFillColor(MUTED); c.drawString(360, y, l.qty_text); c.setFillColor(INK); c.drawRightString(W - 44, y, _money(l.price)); y -= 10.5
    y -= 4; head("City of Columbus fees (included above, at the City's posted amounts)")
    for l in [l for l in cq.lines if l.section == "City fees"]:
        c.setFont("Helvetica", 8); c.setFillColor(INK); c.drawString(46, y, l.desc[:72]); c.setFillColor(MUTED); c.drawString(380, y, l.qty_text); c.setFillColor(INK); c.drawRightString(W - 44, y, _money(l.price)); y -= 10.5
    c.setFont("Helvetica-Oblique", 6.5); c.setFillColor(MUTED); c.drawString(46, y, "Front-footage charges apply only if your lot was never assessed; lot frontage is estimated at 60 ft until the survey."); y -= 12
    head("What's included")
    c.setFont("Helvetica", 8); c.setFillColor(INK)
    for it in cq.included:
        for ln in simpleSplit("\u2022 " + it, "Helvetica", 8, W - 90): c.drawString(46, y, ln); y -= 10
    y -= 4; head("Not included")
    for it in cq.not_included:
        for ln in simpleSplit("\u2022 " + (lambda t: t[:1].upper() + t[1:])(it.replace("NOT included: ", "")), "Helvetica", 8, W - 90): c.setFont("Helvetica", 8); c.setFillColor(INK); c.drawString(46, y, ln); y -= 10
    if cq.addons:
        y -= 4; head("Optional add-ons (not in the price; initial to add)")
        for code, desc, price in cq.addons:
            c.setStrokeColor(INK); c.rect(46, y - 1.5, 7, 7); c.setFillColor(INK); c.setFont("Helvetica", 8); c.drawString(60, y, desc); c.drawRightString(W - 120, y, _money(price))
            c.setStrokeColor(MUTED); c.line(W - 100, y - 1, W - 44, y - 1); y -= 14
    _foot(c, r, W, 2, 3); c.showPage()
    # page 3: draws, terms, signatures
    y = _hdr(c, r, W, H, small=True)
    head("Draw schedule (new construction)")
    for lab, pct, amt in cq.payment:
        c.setFont("Helvetica", 8.2); c.setFillColor(INK); c.drawString(46, y, lab); c.drawString(380, y, f"{pct*100:.0f}%"); c.drawRightString(W - 44, y, _money(amt)); y -= 11.5
    c.setStrokeColor(INK); c.line(380, y + 6, W - 40, y + 6); c.setFont("Helvetica-Bold", 8.2); c.drawString(46, y - 2, "Total"); c.drawString(380, y - 2, "100%"); c.drawRightString(W - 44, y - 2, _money(sum(a for _, _, a in cq.payment))); y -= 18
    head("Terms")
    for t in TERMS + [cq.warranty, f"This estimate is valid until {valid}. Signing below accepts this scope, price, allowances and draw schedule."]:
        for ln in simpleSplit("\u2022 " + t, "Helvetica", 7.8, W - 90): c.setFont("Helvetica", 7.8); c.setFillColor(INK); c.drawString(46, y, ln); y -= 9.6
    y -= 16; head("Acceptance")
    for i, who in enumerate([f"Owner: {meta['client']}", f"Contractor: {b['name']}"]):
        X = 40 + i * (W - 80) / 2
        c.setStrokeColor(INK); c.setLineWidth(0.7); c.line(X, y - 22, X + 170, y - 22); c.line(X + 180, y - 22, X + 250, y - 22)
        c.setFont("Helvetica", 7); c.setFillColor(MUTED); c.drawString(X, y - 31, "Signature \u00b7 " + who); c.drawString(X + 180, y - 31, "Date")
        c.line(X, y - 52, X + 170, y - 52); c.drawString(X, y - 61, "Printed name")
    _foot(c, r, W, 3, 3); c.showPage(); c.save()

# ------------------------------------------------------------------ checks
def code_match(r):
    """Takeoff <-> internal <-> customer: every code priced once, every division total equals its lines."""
    tk_codes = [t["code"] for t in r["takeoff"]]; iq = r["iq"]; cq = r["cq"]
    in_codes = [l.code for l in iq["lines"]]
    problems = []
    if sorted(tk_codes) != sorted(in_codes): problems.append(f"takeoff vs internal codes differ: {set(tk_codes) ^ set(in_codes)}")
    if len(set(in_codes)) != len(in_codes): problems.append("a code is priced twice")
    divs = {l.code: l.price for l in cq.lines if l.section not in ("Allowances", "City fees")}
    for d in iq["divisions"]:
        if abs(divs.get(d["code"], -1) - round(d["price"])) > 0.5: problems.append(f"division {d['code']} total mismatch")
    covered = {c_ for d in iq["divisions"] for c_ in d["codes"]}
    if covered != set(in_codes): problems.append(f"codes outside a division: {set(in_codes) - covered}")
    if abs(cq.total - round(iq["price"])) > 25: problems.append(f"customer total {cq.total} vs internal price {iq['price']:.0f}")
    if sum(a for _, _, a in cq.payment) != cq.total: problems.append("draws do not sum to the contract price")
    return problems

# ------------------------------------------------------------------ per-trade (division) scope sheets for subs: no prices
def house_scopes_pdf(r, m, path):
    from collections import Counter
    b = r.get("brand") or {}; NAVY = HexColor(b.get("colors", {}).get("navy", "#0A2C5A")); SKY = HexColor(b.get("colors", {}).get("sky", "#5AABE2")); TER = HexColor(b.get("colors", {}).get("terracotta", "#CD5B36"))
    W, H = letter; c = rl.Canvas(path, pagesize=letter); meta = r["project"].meta; c.setTitle(f"Trade scope sheets - {meta['name']}")
    T = {t["code"]: t for t in r["takeoff"]}; iq = r["iq"]; names = []
    def top(d, cont=False):
        c.setFillColor(NAVY); c.rect(0, H - 54, W, 54, stroke=0, fill=1); c.setFillColor(white)
        c.setFont("Helvetica-Bold", 13.5); c.drawString(36, H - 30, f"SCOPE SHEET {d['code']}: {d['name'].upper()}" + (" (cont.)" if cont else ""))
        c.setFont("Helvetica", 8.2); c.drawString(36, H - 44, f"{b.get('name', 'Your Company (example)')} \u00b7 {meta['client']} \u2014 {meta['name']} \u00b7 {meta['address']} \u00b7 {meta['date']}")
        c.setFillColor(TER); c.rect(0, H - 57, W, 3, stroke=0, fill=1)
        c.setFont("Helvetica", 6.5); c.setFillColor(HexColor("#667788"))
        c.drawString(36, 24, f"Page {c.getPageNumber()} \u00b7 Scope sheets made with Rebuilt Designer \u00b7 no prices: bid your own \u00b7 drawings by a residential designer, not a registered architect or engineer.")
        return H - 76
    for d in iq["divisions"]:
        if d["code"] in ("01A",): continue          # permits and city fees are the GC's, not a sub's
        names.append(d["name"])
        y = top(d); c.setFillColor(HexColor("#222222")); c.setFont("Helvetica-Oblique", 7.4)
        txt = f"Who: {d['trade']}. Quantities come from the same model as the drawings, the 3D and the estimate (codes match). Order qty = net x (1 + waste). Verify on site."
        if d["code"] in ("22", "26", "23"): txt += " ROUTING IS SCHEMATIC DESIGN INTENT, NOT ENGINEERED: circuit, pipe and duct sizing, load calcs and final layout are yours."
        for ln in simpleSplit(txt, "Helvetica-Oblique", 7.4, W - 72): c.drawString(36, y, ln); y -= 9
        y -= 4; c.setFillColor(NAVY); c.setFont("Helvetica-Bold", 9.2); c.drawString(36, y, "SCOPE"); y -= 11
        seen = []
        for l in [l for l in iq["lines"] if l.division == d["code"]]:
            if l.desc not in seen: seen.append(l.desc)
        c.setFont("Helvetica", 7.6); c.setFillColor(HexColor("#222222"))
        for ln in simpleSplit("; ".join(seen) + ".", "Helvetica", 7.6, W - 72): c.drawString(36, y, ln); y -= 9.4
        y -= 6; c.setFillColor(NAVY); c.setFont("Helvetica-Bold", 9.2); c.drawString(36, y, "QUANTITIES"); y -= 4; c.setStrokeColor(SKY); c.line(36, y, W - 36, y); y -= 10
        xs = [36, 92, 286, 296, 350, 362, 394]
        hdr = lambda yy: _row(c, xs, yy, ["CODE", "ITEM", "NET", "WASTE", "ORDER", "UNIT", "HOW MEASURED"], size=6.6, right=(2, 4), color=HexColor("#667788"))
        hdr(y); y -= 10
        for code in d["codes"]:
            t = T[code]; w = t.get("waste") or 0
            _row(c, xs, y, [code, t["desc"][:38], f"{t.get('net', t['qty']):,.1f}", f"{w*100:.0f}%" if w else "\u2014", f"{t['qty']:,.1f}", t["unit"], t["basis"][:40]], size=7.0, right=(2, 4)); y -= 9.2
            if y < 60: c.showPage(); y = top(d, True); hdr(y); y -= 10
        els = [e for e in m.elements if e.get("code") in d["codes"]]
        if els and y > 120:
            y -= 8; c.setFillColor(NAVY); c.setFont("Helvetica-Bold", 9.2); c.drawString(36, y, "IN THE 3D MODEL (same codes)"); y -= 4; c.line(36, y, W - 36, y); y -= 10
            cnt = Counter((e["type"], e["code"]) for e in els)
            for (typ, code), n in sorted(cnt.items()):
                ex = next(e for e in els if e["type"] == typ and e["code"] == code)
                c.setFont("Helvetica", 7.4); c.setFillColor(HexColor("#222222")); c.drawString(36, y, f"{n} x {typ}"); c.drawString(150, y, code); c.drawString(220, y, ex["name"][:72]); y -= 9.2
                if y < 90: break
        kw = {"22": ("plumb", "sink", "bath", "vent"), "26": ("panel", "electr"), "23": ("hvac", "manual j"), "07A": ("roof",), "06A": ("header", "truss"), "03": ("soil", "footing")}.get(d["code"], ())
        notes = [i for i in m.issues if any(k in i.lower() for k in kw)] + [ch["text"] for ch in r["checks"] if ch["level"] in ("flag", "warn") and any(k in ch["text"].lower() for k in kw)]
        if notes and y > 80:
            y -= 8; c.setFillColor(TER); c.setFont("Helvetica-Bold", 9); c.drawString(36, y, "OPEN ITEMS"); y -= 11; c.setFont("Helvetica", 7.4); c.setFillColor(HexColor("#222222"))
            for n_ in notes[:6]:
                for ln in simpleSplit("\u2022 " + n_, "Helvetica", 7.4, W - 72): c.drawString(36, y, ln); y -= 9
                if y < 50: break
        c.showPage()
    c.save(); return path, names
