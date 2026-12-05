"""One model -> everything. derive() is the only entry point the CLI, editor and tests use."""
import time, json, copy
from reportlab.pdfgen import canvas as rl
from .model import load_project
from .geometry import build_walls
from . import trades
from .pricing import internal_quote, client_quote
from .notes import build_notes
from .sheet import PAGE_W, PAGE_H, frame
from . import render

from . import house as house_mod
TRADE_FN = {"kitchen": trades.kitchen, "bath": trades.bath, "deck": trades.deck, "roof": trades.roof, "house": house_mod.house}

def derive(project_dict, book, prev_book=None, providers=None, today=None, brand=None):
    t0 = time.perf_counter()
    project = load_project(copy.deepcopy(project_dict))
    if project.trade not in TRADE_FN:
        from .model import ModelError
        raise ModelError(f"trade '{project.trade}' is accepted by intake but has no drawing set in v0.1 (kitchen, bath, deck, roof only)")
    pieces = build_walls(project) if project.rooms else []
    out = TRADE_FN[project.trade](project, pieces)
    T, C, S = out[:3]; info = out[3] if len(out) > 3 else {}
    checks = trades.common_checks(project, pieces) + C
    for w in project.warnings:
        checks.append({"level": "warn", "text": w, "ref": "input"})
    import hashlib
    est_no = "EST-" + project.meta["date"].replace("-", "") + "-" + project.trade[:1].upper() + hashlib.sha1((project.meta["name"] + project.meta["address"]).encode()).hexdigest()[:4].upper()
    if book.get("model") == "stacked":       # whole-house book: overhead, contingency and profit stacked on direct cost
        from .house_quote import price_house, client_house
        iq = price_house(T, book, today=today, info=out[3] if len(out) > 3 else {})
        cq = client_house(iq, S, book, est_no)
    else:
        iq = internal_quote(T, book, today=today, prev_book=prev_book)
        cq = client_quote(iq, S, book=book, trade=project.trade, est_no=est_no)
    fails = [c for c in checks if c["level"] == "fail"]
    if fails and cq.status == "ready":
        cq.status = "draft: " + f"{len(fails)} design check(s) failing, first: " + fails[0]["text"]
    if project.raw.get("as_built"):
        checks.append({"level": "warn", "text": "As-built record. Prices are sample-book placeholders, not a bid.", "ref": "as-built"})
        if cq.status == "ready":
            cq.status = "draft: as-built record; prices are sample-book placeholders, not a bid"
    notes, flags, log = build_notes(project, T, checks, providers)
    return {"project": project, "pieces": pieces, "takeoff": T, "checks": checks, "scope": S, "info": info,
            "iq": iq, "cq": cq, "brand": brand, "notes": notes, "flags": flags, "ai_log": log, "ms": (time.perf_counter() - t0) * 1000}

def sheet_list(r):
    L = _sheet_list(r)
    if "_cover_over" not in r:
        r["_cover_over"] = render.cover_overflow(r["project"], r["checks"], r["notes"])
    if r["_cover_over"] is not None:
        L.insert(1, ("G-1.1", "Design checks, continued"))
    return L

def _sheet_list(r):
    t = r["project"].trade
    if t == "kitchen":
        el = [("A-2", "Kitchen elevation")] if r["project"].kitchen.get("base_runs") else []
        return [("G-1", "Cover, notes + code checks"), ("D-1", "Existing + demolition plan"), ("A-1", "Proposed plan")] + el + [("Q-1", "Key quantities")]
    if t == "bath":
        return [("G-1", "Cover, notes + code checks"), ("D-1", "Existing plan"), ("A-1", "Proposed bath plan"),
                ("A-2", "Bath elevation"), ("Q-1", "Key quantities")]
    if t == "deck":
        return [("G-1", "Cover, notes + code checks"), ("S-1", "Deck framing plan"), ("S-2", "Deck section"), ("Q-1", "Key quantities")]
    if t == "roof":
        return [("G-1", "Cover, notes + code checks"), ("A-1", "Roof plan"), ("Q-1", "Key quantities")]
    if t == "house":
        return [("G-1", "Cover, notes + code checks"), ("S-1", "Foundation plan"), ("A-1", "Floor plan"), ("A-2", "Roof plan"),
                ("A-3", "Front + rear elevations"), ("A-3.1", "Side elevations"), ("A-4", "Wall section"), ("E-1", "Electrical + plumbing"), ("A-5", "Door + window schedules"), ("Q-1", "Key quantities")]
    raise ValueError(t)

def to_confirm(r):
    items = [c["text"] for c in r["checks"] if c["level"] in ("flag", "fail")]
    items += [c["text"] for c in r["checks"] if c["level"] == "warn"]
    return items

def drawing_pdf(r, path, status="draft-quote"):
    c = rl.Canvas(path, pagesize=(PAGE_W, PAGE_H))
    c.setTitle(f"{r['project'].meta['name']} drawings"); c.setAuthor("Rebuilt Designer")
    sheets = sheet_list(r); N = len(sheets); views = {}
    included = [s for s in r["scope"]]
    for i, (no, title) in enumerate(sheets):
        frame(c, r["project"].meta, (no, title), f"{i+1} of {N}", sheets, status, included, to_confirm(r), None, r.get("brand"))
        p, pcs, info = r["project"], r["pieces"], r["info"]
        if no == "G-1": render.cover_sheet(c, p, r["checks"], r["notes"], r["ai_log"], sheets)
        elif no == "G-1.1": render.cover_continued(c, p, r["checks"], r["_cover_over"])
        elif p.trade == "house" and no != "Q-1":
            H = house_mod
            if no == "S-1": H.foundation_plan(c, p, pcs, info, 1, no)
            elif no == "A-1": views[no] = render.plan_view(c, p, pcs, "proposed", "Floor plan", 1, no)
            elif no == "A-2": render.roof_plan(c, p, info, 1, no)
            elif no == "A-3": H.elevations(c, p, pcs, info, 1, no, ("S", "N"))
            elif no == "A-3.1": H.elevations(c, p, pcs, info, 1, no, ("E", "W"))
            elif no == "A-4": H.wall_section(c, p, info, 1, no)
            elif no == "E-1": H.mep_plan(c, p, pcs, info, 1, no)
            elif no == "A-5": H.schedules(c, p, pcs, 1, no)
        elif no == "D-1": views[no] = render.plan_view(c, p, pcs, "existing", "Existing + demolition plan", 1, no)
        elif no == "A-1" and p.trade in ("kitchen", "bath"): views[no] = render.plan_view(c, p, pcs, "proposed", "Proposed plan", 1, no)
        elif no == "A-2" and p.trade == "kitchen": views[no] = render.elevation_kitchen(c, p, 1, no)
        elif no == "A-2" and p.trade == "bath": views[no] = render.elevation_bath(c, p, 1, no)
        elif no == "S-1": views[no] = render.deck_framing(c, p, info, 1, no)
        elif no == "S-2": views[no] = render.deck_section(c, p, info, 1, no)
        elif no == "A-1" and p.trade == "roof": views[no] = render.roof_plan(c, p, info, 1, no)
        elif no == "Q-1": render.takeoff_sheet(c, r["takeoff"], r)
        c.showPage()
    c.save()
    return views
