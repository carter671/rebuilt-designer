import math
"""Takeoff -> internal cost quote -> client quote.

The client quote is a *projection*: it is built only from whitelisted fields
(section, description, sell price). Internal cost, labor rate, markup and
margin never enter the client object, so they can't leak into its PDF.
"""
import datetime as dt
from dataclasses import dataclass, field, asdict

SECTION_ORDER = ["General", "Sitework & foundation", "Demolition", "Structure", "Framing", "Exterior", "Insulation & drywall", "Mechanical", "Cabinets & tops", "Finishes", "Plumbing", "Electrical", "Deck", "Roofing"]

@dataclass
class InternalLine:
    code: str
    section: str
    desc: str
    qty: float
    unit: str
    basis: str
    material_unit: float
    labor_hr_unit: float
    labor_rate: float
    cost: float
    markup: float
    price: float
    price_source: str
    flags: list = field(default_factory=list)
    sub_unit: float = 0.0        # subcontract price per unit (whole-house book)
    kind: str = ""               # self | sub | mixed | mat | fee | allow | pct
    division: str = ""
    waste: float = 0.0
    net: float = 0.0
    est: bool = False

@dataclass
class ClientLine:          # whitelist: nothing else may be added here
    section: str
    code: str               # same code as the Q-1 sheet and the internal sheet
    desc: str
    qty_text: str
    price: float
    allowance: bool = False

@dataclass
class ClientQuote:
    lines: list
    sections: list          # [(section, price)]
    total: float
    status: str             # "ready" | "draft: <reason>"
    valid_days: int
    included: list
    not_included: list
    est_no: str = ""
    addons: list = field(default_factory=list)      # [(code, desc, price)] optional, not in total
    payment: list = field(default_factory=list)     # [(label, pct, amount)]
    tax_note: str = ""
    warranty: str = ""

def internal_quote(takeoff, book, today=None, prev_book=None):
    today = today or dt.date.fromisoformat("2026-11-30")
    lines, warnings = [], []
    as_of = dt.date.fromisoformat(book.get("as_of", "1970-01-01"))
    age = (today - as_of).days
    stale = age > book.get("max_age_days", 60)
    if stale:
        warnings.append(f"Price book is {age} days old (limit {book.get('max_age_days', 60)}). Client quote held as DRAFT until prices are refreshed.")
    rate = float(book["labor_rate"])
    for t in takeoff:
        if t["qty"] <= 0:
            continue
        item = book["items"].get(t["code"])
        flags = []
        if item is None:
            lines.append(InternalLine(t["code"], "General", t["desc"], t["qty"], t["unit"], t["basis"], 0, 0, rate, 0, 0, 0, "MISSING", ["no price in book: [price to add]"]))
            warnings.append(f"No price for {t['code']} ({t['desc']}); client quote held as DRAFT.")
            continue
        if item.get("unit") and item["unit"] != t["unit"]:
            flags.append(f"unit mismatch: takeoff {t['unit']} vs book {item['unit']}")
            warnings.append(f"{t['code']}: takeoff unit {t['unit']} but price book unit {item['unit']}; line held.")
        if prev_book and t["code"] in prev_book.get("items", {}):
            old = prev_book["items"][t["code"]]
            o = old["material"] + old.get("labor_hr", 0) * float(prev_book["labor_rate"])
            n = item["material"] + item.get("labor_hr", 0) * rate
            if o > 0 and abs(n - o) / o > 0.20:
                flags.append(f"price moved {100 * (n - o) / o:+.0f}% since last book")
                warnings.append(f"{t['code']}: unit cost moved {100 * (n - o) / o:+.0f}% vs the previous price book; confirm.")
        mat, lab = float(item["material"]), float(item.get("labor_hr", 0))
        cost = t["qty"] * (mat + lab * rate)
        mk = float(book["markup"].get(item["section"], book["markup"].get("default", 0.25)))
        lines.append(InternalLine(t["code"], item["section"], item.get("client_desc", t["desc"]), t["qty"], t["unit"], t["basis"], mat, lab, rate,
                                  round(cost, 2), mk, round(cost * (1 + mk), 2), item.get("source", "EXAMPLE price book"), flags))
    cost = sum(l.cost for l in lines); price = sum(l.price for l in lines)
    return {"lines": lines, "cost": round(cost, 2), "price": round(price, 2), "profit": round(price - cost, 2),
            "margin": round((price - cost) / price, 4) if price else 0, "warnings": warnings, "stale": stale}

def client_quote(iq, scope, show_qty=True, book=None, trade=None, est_no=""):
    blocked = [w for w in iq["warnings"] if "held" in w or "DRAFT" in w]
    lines, raw = [], {}
    for l in iq["lines"]:
        if l.price_source == "MISSING" or any("unit mismatch" in f for f in l.flags):
            continue
        q = (f"{l.qty:,.1f} {l.unit}" if l.unit in ("lf", "sq") else f"{l.qty:,.0f} {l.unit}") if l.unit in ("sf", "lf", "sq") else (f"{l.qty:g} {l.unit}" if l.unit in ("ea", "bag", "roll") else (f"{math.ceil(l.qty - 1e-9):.0f} {l.unit}s" if l.unit == "sheet" else ""))
        allow = bool(((book or {}).get("items", {}).get(l.code) or {}).get("allowance"))
        sec = "Allowances" if allow else l.section
        lines.append(ClientLine(sec, l.code, l.desc, q if show_qty else "", round(l.price, 0), allow))
        raw[sec] = raw.get(sec, 0) + l.price
    secs = raw
    order = sorted(secs, key=lambda s: SECTION_ORDER.index(s) if s in SECTION_ORDER else (98 if s == "Allowances" else 99))
    total = round(sum(secs.values()), 0)
    incl = [s for s in scope if not s.startswith("NOT included")]
    notincl = [s for s in scope if s.startswith("NOT included")]
    terms = (book or {}).get("terms", {})
    pay, acc = [], 0
    sched = terms.get("payment", [])
    for i, (lab, pct) in enumerate(sched):
        amt = round(total * pct) if i < len(sched) - 1 else total - acc
        acc += amt; pay.append((lab, pct, amt))
    addons = [(a["code"], a["desc"], a["price"]) for a in (book or {}).get("addons", {}).get(trade, [])]
    return ClientQuote(lines, [(s, round(secs[s], 0)) for s in order], total,
                       "ready" if not blocked else "draft: " + blocked[0], 30, incl, notincl,
                       est_no, addons, pay, terms.get("tax_note", ""), terms.get("warranty", ""))

INTERNAL_WORDS = ("cost", "markup", "margin", "profit", "labor rate", "labor_hr", "per hour", "/hr")

def leak_check(iq, cq_text, cq):
    """Return a list of leaks: internal numbers or words found in the client text."""
    leaks = []
    for lab, pct, amt in getattr(cq, "payment", []):      # payment-schedule percentages are not markups
        cq_text = cq_text.replace(f"{pct*100:.0f}% ${amt:,.0f}", "")
    low = cq_text.lower()
    for w in INTERNAL_WORDS:
        if w in low:
            leaks.append(f"internal word '{w}' in client quote")
    shown = {f"{v:,.0f}" for v in [cq.total] + [p for _, p in cq.sections] + [l.price for l in cq.lines]}
    for l in iq["lines"]:
        for v in (l.cost, l.material_unit, l.labor_rate, l.cost / l.qty if l.qty else 0):
            if v <= 0:
                continue
            for s in {f"{v:,.2f}", f"{v:,.0f}"}:
                if s in shown or len(s.replace(",", "")) < 3:
                    continue
                if ("$" + s) in cq_text:
                    leaks.append(f"internal value ${s} ({l.code}) in client quote")
        if l.markup and f"{l.markup*100:.0f}%" in cq_text:
            leaks.append(f"markup {l.markup*100:.0f}% in client quote")
    for f in ClientLine.__dataclass_fields__:
        if f not in ("section", "code", "desc", "qty_text", "price", "allowance"):
            leaks.append(f"ClientLine has non-whitelisted field {f}")
    return leaks
