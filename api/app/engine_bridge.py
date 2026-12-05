"""The web app talks to the geometry engine only through derive() and the PDF writers.

Quantities and prices are computed here, never guessed in the UI.
"""
import copy
import csv
import io
import os
import re
from datetime import datetime, timezone

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas as rl
from design_studio import asbuilt
from design_studio.derive import derive, drawing_pdf, sheet_list
from design_studio.geometry import room_edges, side_interval
from design_studio.model import ModelError
from design_studio.model3d import export_all
from design_studio.pricing import leak_check
from design_studio.quotes_pdf import client_pdf, internal_pdf

from .models import utcnow
from .safety import find_forbidden_keys

ROOT = os.environ.get("REPO_ROOT", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(ROOT, "data"))

DISCLAIMER = (
    "Drawings prepared by a residential designer, not a registered architect or engineer. Not for construction."
)
PE_RE = re.compile(r"\bPE\b|professional engineer|R602\.7|header size|truss", re.I)
SIGN_WORDS = re.compile(r"\b(cost|markup|margin|profit|labor)\b", re.I)


def brand_of(company):
    return {
        "name": company.name,
        "sample_label": company.sample_label or "",
        "logo": company.logo_path or "",
        "phone": company.phone or "",
        "email": company.email or "",
        "address": company.address or "",
        "license": company.license or "",
        "colors": company.colors or {"navy": "#0A2C5A", "sky": "#5AABE2", "terracotta": "#CD5B36"},
    }


def book_for(company, trade):
    raw = company.house_book if trade == "house" else company.remodel_book
    if not raw:
        raise ModelError("This company has no price book for that trade.")
    return copy.deepcopy(raw)


def run_derive(company, model):
    trade = (model or {}).get("trade")
    return derive(copy.deepcopy(model), book_for(company, trade), brand=brand_of(company))


def _fmt(inches):
    return f"{round(float(inches), 2)}in"


def _room(model, rid):
    for room in model.get("rooms", []):
        if room.get("id") == rid:
            return room
    raise ModelError(f"unknown room {rid}")


def apply_ops(model, ops):
    model = copy.deepcopy(model)
    if not isinstance(ops, list) or not ops:
        raise ModelError("expected a list of edits")
    for op in ops:
        if not isinstance(op, dict) or "op" not in op:
            raise ModelError("each edit needs an op")
        kind = op["op"]
        try:
            _apply_one(model, kind, op)
        except (IndexError, KeyError, TypeError) as exc:
            raise ModelError(f"edit '{kind}' does not match this project ({exc})") from exc
    return model


def _apply_one(model, kind, op):
    if kind == "set_room_dim":
        room = _room(model, op["room"])
        key = op["key"]
        if key not in ("w", "d"):
            raise ModelError("a wall edit changes width (w) or depth (d)")
        if key not in room:
            raise ModelError(f"{room.get('id')} is not a rectangular room")
        inches = float(op["inches"])
        if inches < 36 or inches > 1200:
            raise ModelError("room dimension must be between 3 ft and 100 ft")
        room[key] = _fmt(inches)
    elif kind == "set_opening":
        opening = model["openings"][int(op["index"])]
        if "offset" in op:
            opening["offset"] = _fmt(max(0, float(op["offset"])))
        if "width" in op:
            opening["width"] = _fmt(max(12, float(op["width"])))
    elif kind == "add_opening":
        typ = op.get("type", "door")
        if typ not in ("door", "window", "cased"):
            raise ModelError("opening type must be door, window or cased")
        row = {
            "room": op["room"],
            "side": op["side"],
            "type": typ,
            "offset": _fmt(op.get("offset", 12)),
            "width": _fmt(op.get("width", 32 if typ == "door" else 36)),
            "swing": op.get("swing", "in-left"),
            "status": op.get("status", "new"),
        }
        if typ == "window":
            row["height"] = _fmt(op.get("height", 48))
            row["sill"] = _fmt(op.get("sill", 36))
        model.setdefault("openings", []).append(row)
    elif kind == "delete_opening":
        model["openings"].pop(int(op["index"]))
    elif kind == "set_island":
        island = (model.get("kitchen") or {}).get("island")
        if not island:
            raise ModelError("this project has no island")
        for key in ("x", "y"):
            if key in op:
                island[key] = _fmt(max(0, float(op[key])))
        for key in ("w", "d"):
            if key in op:
                island[key] = _fmt(max(12, float(op[key])))
    elif kind == "set_run":
        which = op["which"]
        if which not in ("base_runs", "upper_runs"):
            raise ModelError("cabinet run must be base_runs or upper_runs")
        run = model["kitchen"][which][int(op["index"])]
        if "offset" in op:
            run["offset"] = _fmt(max(0, float(op["offset"])))
        if "length" in op:
            run["length"] = _fmt(max(12, float(op["length"])))
    elif kind == "add_run":
        which = op.get("which", "base_runs")
        if which not in ("base_runs", "upper_runs"):
            raise ModelError("cabinet run must be base_runs or upper_runs")
        model.setdefault("kitchen", {}).setdefault(which, []).append({
            "room": op["room"],
            "side": op["side"],
            "offset": _fmt(op.get("offset", 0)),
            "length": _fmt(op.get("length", 72)),
        })
    elif kind == "set_removal":
        removal = model["removals"][int(op["index"])]
        if "offset" in op:
            removal["offset"] = _fmt(max(0, float(op["offset"])))
        if "length" in op:
            removal["length"] = _fmt(max(6, float(op["length"])))
    elif kind == "add_removal":
        model.setdefault("removals", []).append({
            "room": op["room"],
            "side": op["side"],
            "offset": _fmt(op.get("offset", 12)),
            "length": _fmt(op.get("length", 96)),
        })
    elif kind == "delete_removal":
        model["removals"].pop(int(op["index"]))
    elif kind == "set_deck":
        deck = model.setdefault("deck", {})
        for key in ("width", "depth", "height"):
            if key in op:
                deck[key] = _fmt(float(op[key]))
    elif kind == "set_roof":
        roof = model.setdefault("roof", {})
        for key in ("length", "width"):
            if key in op:
                roof[key] = _fmt(float(op[key]))
        if "pitch" in op:
            roof["pitch"] = float(op["pitch"])
        if "existing_layers" in op:
            roof["existing_layers"] = int(op["existing_layers"])
    elif kind == "set_meta":
        meta = model.setdefault("project", {})
        for key in ("name", "client", "address", "jurisdiction"):
            if op.get(key):
                meta[key] = str(op[key])
    else:
        raise ModelError(f"unknown edit '{kind}'")


def _edge_rect(edge, a, b, depth):
    face2 = edge.face - edge.normal * depth
    if edge.axis == "h":
        return (min(a, b), min(edge.face, face2), max(a, b), max(edge.face, face2))
    return (min(edge.face, face2), min(a, b), max(edge.face, face2), max(a, b))


def _bounds(points, pad=36):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return {"minx": min(xs) - pad, "miny": min(ys) - pad, "maxx": max(xs) + pad, "maxy": max(ys) + pad}


def _stories(project):
    """Floors the editor can switch. Empty when every room is on the one default plan."""
    if not any(getattr(room, "story", "") for room in project.rooms):
        return []
    levels = project.raw.get("levels") or []
    meta = {str(item.get("id")): item for item in levels if isinstance(item, dict)}
    order = []
    for room in project.rooms:
        if room.story not in order:
            order.append(room.story)
    out = []
    for sid in order:
        info = meta.get(sid, {})
        rooms = [room for room in project.rooms if room.story == sid]
        elevation = info.get("elevation_in")
        if elevation is None and rooms:
            elevation = min(room.floor_z for room in rooms)
        out.append({
            "id": sid,
            "name": info.get("name") or sid or "Floor",
            "elevation": elevation,
            "note": info.get("note") or "",
            "rooms": len(rooms),
            "sublevels": _sublevels(info, rooms),
        })
    return out


def _sublevels(info, rooms):
    """Floor heights inside one story (the Hocking 2F addition and bedroom levels). Empty when there is one."""
    exact = {}
    for room in rooms:
        exact.setdefault(round(room.floor_z, 1), room.floor_z)
    heights = sorted(exact)
    if len(heights) < 2:
        return []
    named = [row for row in info.get("sublevels") or [] if isinstance(row, dict)]
    out = []
    for z in heights:
        match = min(named, key=lambda row: abs(float(row.get("elevation_in") or 0) - z)) if named else None
        if match is not None and abs(float(match.get("elevation_in") or 0) - z) <= 1.0:
            out.append({"id": str(match.get("id")), "name": match.get("name") or str(match.get("id")), "floor_z": z})
        else:
            out.append({"id": f"z{z:g}", "name": f"Level +{asbuilt.ftin(exact[z])}", "floor_z": z})
    return out


def geometry_view(result):
    project = result["project"]
    if project.trade == "deck":
        width = project.deck.get("width") or 0
        depth = project.deck.get("depth") or 0
        return {
            "trade": "deck",
            "bounds": {"minx": -36, "miny": -72, "maxx": width + 48, "maxy": depth + 36},
            "deck": {"width": width, "depth": depth, "height": project.deck.get("height") or 0},
            "roof": None,
            "rooms": [], "walls": [], "sides": [], "openings": [], "fixtures": [], "removals": [],
            "stories": [],
        }
    if project.trade == "roof" and not project.rooms:
        length = project.roof.get("length") or 0
        width = project.roof.get("width") or 0
        raw = project.raw.get("roof") or {}
        return {
            "trade": "roof",
            "bounds": {"minx": -36, "miny": -36, "maxx": length + 36, "maxy": width + 36},
            "roof": {
                "length": length,
                "width": width,
                "pitch": raw.get("pitch"),
                "layers": raw.get("existing_layers"),
            },
            "deck": None,
            "rooms": [], "walls": [], "sides": [], "openings": [], "fixtures": [], "removals": [],
            "stories": [],
        }

    points = []
    rooms = []
    story_of = {room.id: room.story for room in project.rooms}
    raw_rooms = {room.get("id"): room for room in project.raw.get("rooms", [])}
    for room in project.rooms:
        xs = [q[0] for q in room.poly]
        ys = [q[1] for q in room.poly]
        points.extend(room.poly)
        raw = raw_rooms.get(room.id, {})
        rooms.append({
            "id": room.id,
            "name": room.name,
            "label": raw.get("label") or room.name,
            "poly": [[round(x, 2), round(y, 2)] for x, y in room.poly],
            "minx": min(xs), "miny": min(ys), "maxx": max(xs), "maxy": max(ys),
            "w": round(max(xs) - min(xs), 2),
            "d": round(max(ys) - min(ys), 2),
            "attach": raw.get("attach"),
            "rectangular": "w" in raw and "d" in raw,
            "story": room.story,
            "floor_z": round(room.floor_z, 4),
        })

    walls = []
    for piece in result["pieces"]:
        rect = [round(v, 2) for v in piece.rect()]
        points.extend([(rect[0], rect[1]), (rect[2], rect[3])])
        walls.append({
            "id": piece.id,
            "rect": rect,
            "exterior": piece.exterior,
            "bearing": piece.bearing,
            "length": round(piece.length, 2),
            "axis": piece.axis,
            "refs": [[a, b] for a, b, *_rest in piece.refs],
            "story": story_of.get(piece.refs[0][0], "") if piece.refs else "",
        })

    openings = []
    for index, opening in enumerate(project.openings):
        rect = None
        for piece in result["pieces"]:
            for mapped, lo, hi in piece.openings:
                if mapped is opening:
                    rect = [round(v, 2) for v in piece.rect(lo, hi)]
        openings.append({
            "index": index,
            "room": opening.room,
            "side": opening.side,
            "kind": opening.kind,
            "offset": round(opening.offset, 2),
            "width": round(opening.width, 2),
            "rect": rect,
            "story": story_of.get(opening.room, ""),
        })

    sides = []
    for room in project.rooms:
        if not room.sides:
            continue
        for edge in room_edges(room):
            if edge.axis == "h":
                x1, y1, x2, y2 = edge.lo, edge.face, edge.hi, edge.face
            else:
                x1, y1, x2, y2 = edge.face, edge.lo, edge.face, edge.hi
            exterior = any(
                piece.exterior and any(ref[0] == room.id and ref[1] == edge.side for ref in piece.refs)
                for piece in result["pieces"]
            )
            sides.append({
                "room": room.id,
                "side": edge.side,
                "axis": edge.axis,
                "x1": round(x1, 2), "y1": round(y1, 2), "x2": round(x2, 2), "y2": round(y2, 2),
                "length": round(edge.hi - edge.lo, 2),
                "lo": round(edge.lo, 2),
                "exterior": exterior,
            })

    fixtures = []
    kitchen = project.kitchen or {}
    for index, run in enumerate(kitchen.get("base_runs") or []):
        edge = side_interval(project, run["room"], run["side"])
        a, b = edge.lo + run["offset"], edge.lo + run["offset"] + run["length"]
        rect = [round(v, 2) for v in _edge_rect(edge, a, b, 24)]
        fixtures.append({
            "kind": "base", "which": "base_runs", "index": index,
            "room": run["room"], "side": run["side"], "axis": edge.axis,
            "offset": round(run["offset"], 2), "length": round(run["length"], 2), "rect": rect,
        })
    for index, run in enumerate(kitchen.get("upper_runs") or []):
        edge = side_interval(project, run["room"], run["side"])
        a, b = edge.lo + run["offset"], edge.lo + run["offset"] + run["length"]
        rect = [round(v, 2) for v in _edge_rect(edge, a, b, 12)]
        fixtures.append({
            "kind": "upper", "which": "upper_runs", "index": index,
            "room": run["room"], "side": run["side"], "axis": edge.axis,
            "offset": round(run["offset"], 2), "length": round(run["length"], 2), "rect": rect,
        })
    island = kitchen.get("island")
    if island:
        room = next(item for item in project.rooms if item.id == island["room"])
        x0 = min(q[0] for q in room.poly) + island["x"]
        y0 = min(q[1] for q in room.poly) + island["y"]
        fixtures.append({
            "kind": "island", "room": island["room"],
            "x": round(island["x"], 2), "y": round(island["y"], 2),
            "w": round(island["w"], 2), "d": round(island["d"], 2),
            "rect": [round(x0, 2), round(y0, 2), round(x0 + island["w"], 2), round(y0 + island["d"], 2)],
        })
    for bath in project.baths or []:
        if not bath.get("room"):
            continue
        room = next(item for item in project.rooms if item.id == bath["room"])
        xs = [q[0] for q in room.poly]
        ys = [q[1] for q in room.poly]
        for index, fixture in enumerate(bath.get("fixtures") or []):
            kind = fixture.get("type")
            rect = None
            if kind in ("toilet", "vanity") and fixture.get("side"):
                edge = side_interval(project, room.id, fixture["side"])
                if kind == "toilet":
                    center = edge.lo + fixture["offset"]
                    rect = _edge_rect(edge, center - 10, center + 10, 28)
                else:
                    start = edge.lo + fixture["offset"]
                    rect = _edge_rect(edge, start, start + fixture["width"], fixture.get("depth") or 21)
            elif kind in ("shower", "tub"):
                w, d = fixture["width"], fixture["depth"]
                corner = fixture.get("corner", "NE")
                sx = max(xs) - w if "E" in corner else min(xs)
                sy = max(ys) - d if "N" in corner else min(ys)
                rect = (sx, sy, sx + w, sy + d)
            if rect:
                fixtures.append({
                    "kind": kind, "room": bath["room"], "index": index,
                    "rect": [round(v, 2) for v in rect],
                })

    removals = []
    for index, removal in enumerate(project.removals):
        edge = side_interval(project, removal.room, removal.side)
        lo, hi = edge.lo + removal.offset, edge.lo + removal.offset + removal.length
        rect = None
        for piece in result["pieces"]:
            if any(ref[0] == removal.room and ref[1] == removal.side for ref in piece.refs):
                if piece.lo - 1 <= (lo + hi) / 2 <= piece.hi + 1:
                    rect = [round(v, 2) for v in piece.rect(lo, hi)]
                    break
        removals.append({
            "index": index, "room": removal.room, "side": removal.side,
            "offset": round(removal.offset, 2), "length": round(removal.length, 2), "rect": rect,
        })
    if not points:
        points = [(0, 0), (120, 96)]
    components = _plan_components(project)
    return {
        "trade": project.trade,
        "bounds": _bounds(points),
        "deck": None,
        "roof": None,
        "rooms": rooms,
        "walls": walls,
        "sides": sides,
        "openings": openings,
        "fixtures": fixtures,
        "removals": removals,
        "stories": _stories(project),
        "components": components,
        "stair_runs": _stair_runs(components),
        "slabs": _plan_slabs(project),
        "roofs": _plan_roofs(project),
        "y_down": asbuilt.plan_y_down(project.raw),
        "layers": _plan_layers(project.raw, components),
    }


def _plan_layers(raw, components):
    """Toggleable plan layers, only the ones this project has. Rooms, walls and openings are always drawn."""
    configured = ((raw.get("plan") or {}).get("layers")) or asbuilt.LAYERS
    used = {item.get("layer") for item in components}
    if raw.get("slabs"):
        used.add("slabs")
    if raw.get("roofs"):
        used.add("roofs")
    return [dict(row) for row in configured if row.get("id") in used]


def _plan_components(project):
    rows = []
    for item in project.raw.get("components") or []:
        rows.append({
            "id": item.get("id"),
            "name": item.get("name") or item.get("id"),
            "kind": item.get("kind") or "other",
            "story": item.get("plan_story") or item.get("story") or "",
            "layer": item.get("layer") or asbuilt.KIND_LAYER.get(item.get("kind") or "other", "overhead"),
            "x": item.get("x"), "y": item.get("y"),
            "w": item.get("w"), "d": item.get("d"),
            "z": item.get("z"), "h": item.get("h"),
        })
    return rows


_STEP_RE = re.compile(r"\d+$")


def _stair_runs(components):
    """One walking line per stair (treads that share an id stem), drawn from the lowest tread up."""
    groups = {}
    for item in components:
        if item.get("layer") != "stairs" or item.get("x") is None:
            continue
        stem = _STEP_RE.sub("", str(item.get("id") or ""))
        groups.setdefault((stem, item.get("story")), []).append(item)
    runs = []
    for (stem, story), items in groups.items():
        if len(items) < 2:
            continue
        items.sort(key=lambda it: (float(it.get("z") or 0) + float(it.get("h") or 0), str(it.get("id"))))
        points = [
            [round(float(it["x"]) + float(it["w"]) / 2, 2), round(float(it["y"]) + float(it["d"]) / 2, 2)]
            for it in items
        ]
        runs.append({"id": stem, "story": story, "points": points, "treads": len(items)})
    return runs


def _plan_slabs(project):
    rows = []
    for slab in project.raw.get("slabs") or []:
        rows.append({
            "id": slab.get("id"),
            "name": slab.get("name") or slab.get("id"),
            "story": slab.get("story") or "",
            "layer": slab.get("layer") or "slabs",
            "poly": slab.get("poly") or [],
        })
    return rows


def _plan_roofs(project):
    rows = []
    for roof in project.raw.get("roofs") or []:
        rows.append({
            "id": roof.get("id"),
            "name": roof.get("name") or roof.get("id"),
            "story": roof.get("story") or "",
            "layer": roof.get("layer") or "roofs",
            "form": roof.get("form"),
            "pitch": roof.get("pitch"),
            "footprint": roof.get("footprint") or [],
        })
    return rows


def quote_public(cq):
    return {
        "status": cq.status,
        "ready": cq.status == "ready",
        "total": cq.total,
        "est_no": cq.est_no,
        "valid_days": cq.valid_days,
        "sections": [{"name": name, "price": price} for name, price in cq.sections],
        "lines": [
            {
                "section": line.section,
                "code": line.code,
                "desc": line.desc,
                "qty_text": line.qty_text,
                "price": line.price,
                "allowance": line.allowance,
            }
            for line in cq.lines
        ],
        "included": list(cq.included),
        "not_included": list(cq.not_included),
        "addons": [{"code": code, "desc": desc, "price": price} for code, desc, price in cq.addons],
        "payment": [{"label": label, "pct": pct, "amount": amount} for label, pct, amount in cq.payment],
        "tax_note": cq.tax_note,
        "warranty": cq.warranty,
        "disclaimer": DISCLAIMER,
    }


def summarize(result):
    checks = result["checks"]
    pe = []
    public_checks = []
    for check in checks:
        blob = check["text"] + " " + str(check.get("ref", ""))
        is_pe = bool(PE_RE.search(blob)) and check["level"] in ("flag", "fail", "warn")
        row = {"level": check["level"], "text": check["text"], "ref": check.get("ref", ""), "pe": is_pe}
        public_checks.append(row)
        if is_pe:
            pe.append({"level": check["level"], "text": check["text"], "ref": check.get("ref", "")})
    fails = [c for c in checks if c["level"] == "fail"]
    held = result["cq"].status != "ready"
    reason = ""
    if held:
        reason = result["cq"].status[7:] if result["cq"].status.startswith("draft:") else result["cq"].status
    return {
        "checks": public_checks,
        "summary": {
            "pass": sum(1 for c in checks if c["level"] == "pass"),
            "warn": sum(1 for c in checks if c["level"] == "warn"),
            "fail": len(fails),
            "flag": sum(1 for c in checks if c["level"] == "flag"),
        },
        "pe_flags": pe,
        "held": held,
        "hold_reason": reason,
        "takeoff": [
            {"code": row["code"], "desc": row["desc"], "qty": row["qty"], "unit": row["unit"], "basis": row["basis"]}
            for row in result["takeoff"]
            if row["qty"] > 0
        ],
        "quote": quote_public(result["cq"]),
        "sheets": [{"no": number, "title": title} for number, title in sheet_list(result)],
        "geometry": geometry_view(result),
        "ms": round(result["ms"], 1),
    }


def column_for(project):
    if project.signed_at:
        return "signed"
    if project.fail_count:
        return "hold"
    if (project.quote_status or "").startswith("draft"):
        return "estimating"
    if project.share_token:
        return "sent"
    return "ready"


def apply_result(project, result):
    project.quote_status = result["cq"].status
    project.client_total = float(result["cq"].total)
    project.est_no = result["cq"].est_no
    project.fail_count = sum(1 for c in result["checks"] if c["level"] == "fail")
    project.warn_count = sum(1 for c in result["checks"] if c["level"] == "warn")
    project.flag_count = sum(1 for c in result["checks"] if c["level"] == "flag")
    project.name = result["project"].meta["name"]
    project.client_name = result["project"].meta["client"]
    project.address = result["project"].meta["address"]
    project.trade = result["project"].trade
    project.column = column_for(project)
    project.updated_at = utcnow()


def project_card(project):
    return {
        "id": project.id,
        "name": project.name,
        "client": project.client_name,
        "address": project.address,
        "trade": project.trade,
        "column": project.column,
        "quote_status": project.quote_status,
        "client_total": project.client_total,
        "est_no": project.est_no,
        "fail_count": project.fail_count,
        "warn_count": project.warn_count,
        "flag_count": project.flag_count,
        "signed": bool(project.signed_at),
        "signed_name": project.signed_name or "",
        "signed_at": project.signed_at.isoformat() if project.signed_at else None,
        "updated_at": project.updated_at.isoformat() if project.updated_at else None,
        "has_share": bool(project.share_token),
    }


def contractor_view(company, project, result=None):
    result = result or run_derive(company, project.model)
    apply_result(project, result)
    view = summarize(result)
    view["project"] = project_card(project)
    view["model"] = project.model
    leaks = find_forbidden_keys({
        "quote": view["quote"],
        "takeoff": view["takeoff"],
        "checks": view["checks"],
        "geometry": view["geometry"],
        "project": view["project"],
    })
    if leaks:
        raise RuntimeError("contractor quote view contained internal keys: " + ", ".join(leaks))
    return view


def internal_view(result):
    iq = result["iq"]
    lines = []
    for line in iq["lines"]:
        lines.append({
            "code": line.code,
            "section": line.section,
            "desc": line.desc,
            "qty": line.qty,
            "unit": line.unit,
            "basis": line.basis,
            "material_unit": line.material_unit,
            "labor_hr_unit": line.labor_hr_unit,
            "labor_rate": line.labor_rate,
            "cost": line.cost,
            "markup": line.markup,
            "price": line.price,
            "price_source": line.price_source,
            "flags": list(line.flags or []),
            "sub_unit": line.sub_unit,
            "kind": line.kind,
        })
    payload = {
        "banner": "INTERNAL — do not send to the client",
        "cost": iq["cost"],
        "price": iq["price"],
        "profit": iq["profit"],
        "margin": iq["margin"],
        "warnings": list(iq.get("warnings") or []),
        "stale": bool(iq.get("stale")),
        "lines": lines,
    }
    for key in (
        "direct", "hard", "passthru", "overhead", "net_profit", "contingency",
        "material", "labor", "subcontract", "per_sf", "cost_per_sf", "rates", "divisions",
    ):
        if key in iq:
            payload[key] = iq[key]
    return payload


def share_view(company, project, result):
    brand = brand_of(company)
    payload = {
        "project": {
            "name": project.name,
            "client": project.client_name,
            "address": project.address,
            "trade": project.trade,
            "est_no": project.est_no,
        },
        "brand": {
            "name": brand["name"],
            "phone": brand["phone"],
            "email": brand["email"],
            "address": brand["address"],
            "license": brand["license"],
            "sample_label": brand["sample_label"],
            "colors": brand["colors"],
            "has_logo": bool(brand["logo"]) and os.path.exists(brand["logo"] if os.path.isabs(brand["logo"]) else os.path.join(ROOT, brand["logo"])),
        },
        "quote": quote_public(result["cq"]),
        "held": result["cq"].status != "ready",
        "hold_reason": result["cq"].status[7:] if result["cq"].status.startswith("draft:") else "",
        "signature": None,
        "disclaimer": DISCLAIMER,
    }
    if project.signed_at:
        payload["signature"] = {
            "name": project.signed_name,
            "signature": project.signed_text,
            "signed_at": project.signed_at.isoformat(),
        }
    leaks = find_forbidden_keys(payload)
    if leaks:
        raise RuntimeError("refusing client share with internal keys: " + ", ".join(leaks))
    from design_studio.quotes_pdf import client_text
    text_leaks = leak_check(result["iq"], "\n".join(client_text(result)), result["cq"])
    if text_leaks:
        raise RuntimeError("refusing client share that failed the leak check: " + "; ".join(text_leaks))
    return payload


def reprice_company(db, company):
    for project in list(company.projects):
        try:
            result = run_derive(company, project.model)
        except ModelError:
            continue
        apply_result(project, result)
    db.commit()


def _pdf_text(path):
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        return "\n".join((page.extract_text() or "") for page in pdf.pages)


def _remodel_takeoff_pdf(result, path):
    meta = result["project"].meta
    brand = (result.get("brand") or {}).get("name", "")
    c = rl.Canvas(path, pagesize=letter)
    width, height = letter
    c.setTitle(f"Takeoff - {meta['name']}")
    c.setFillColor(HexColor("#14233a"))
    c.rect(0, height - 48, width, 48, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, height - 30, "TAKEOFF — QUANTITIES (no prices)")
    c.setFont("Helvetica", 8)
    c.setFillColor(HexColor("#222222"))
    y = height - 68
    c.drawString(36, y, f"{brand}  ·  {meta['client']}  —  {meta['name']}")
    y -= 16
    c.setFont("Helvetica", 8)
    for row in result["takeoff"]:
        if row["qty"] <= 0:
            continue
        if y < 56:
            c.showPage()
            y = height - 48
        c.drawString(36, y, row["code"])
        c.drawString(100, y, str(row["desc"])[:42])
        c.drawRightString(400, y, f"{row['qty']:,.2f}")
        c.drawString(410, y, str(row["unit"]))
        c.drawString(450, y, str(row["basis"])[:36])
        y -= 12
    c.setFont("Helvetica", 7)
    c.setFillColor(HexColor("#5e584f"))
    c.drawString(36, 28, DISCLAIMER)
    c.save()


def _append_acceptance(path, project, result):
    packet = io.BytesIO()
    c = rl.Canvas(packet, pagesize=letter)
    width, height = letter
    c.setFillColor(HexColor("#14233a"))
    c.rect(0, height - 64, width, 64, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, height - 38, "ACCEPTANCE OF ESTIMATE")
    c.setFillColor(HexColor("#222222"))
    c.setFont("Helvetica", 10)
    y = height - 100
    lines = [
        f"Estimate {result['cq'].est_no}",
        f"Project: {project.name}",
        f"Client: {project.client_name}",
        f"Accepted total: ${result['cq'].total:,.0f}",
        "",
        f"Signed by {project.signed_name}",
        f"Typed signature: {project.signed_text}",
        f"Signed at {project.signed_at.strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "No payment is collected on this page.",
        DISCLAIMER,
    ]
    for line in lines:
        c.drawString(40, y, line)
        y -= 16
    c.save()
    packet.seek(0)
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for page in PdfReader(path).pages:
        writer.add_page(page)
    for page in PdfReader(packet).pages:
        writer.add_page(page)
    with open(path, "wb") as handle:
        writer.write(handle)


def _takeoff_csv(result, path):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["code", "description", "qty", "unit", "how_measured"])
        for row in result["takeoff"]:
            if row["qty"] <= 0:
                continue
            writer.writerow([row["code"], row["desc"], f"{row['qty']:.4f}", row["unit"], row["basis"]])


EXPORTS = {
    "drawings": ("application/pdf", "-drawings.pdf"),
    "takeoff-pdf": ("application/pdf", "-takeoff.pdf"),
    "takeoff-csv": ("text/csv", "-takeoff.csv"),
    "internal": ("application/pdf", "-INTERNAL-cost.pdf"),
    "client": ("application/pdf", "-client-quote.pdf"),
    "scopes": ("application/pdf", "-trade-scopes.pdf"),
    "glb": ("model/gltf-binary", "-3d.glb"),
    "elements-csv": ("text/csv", "-3d-elements.csv"),
}


def export_file(company, project, kind):
    if kind not in EXPORTS:
        raise ModelError(f"unknown export '{kind}'")
    result = run_derive(company, project.model)
    folder = os.path.join(DATA_DIR, "exports", str(project.id))
    os.makedirs(folder, exist_ok=True)
    media, suffix = EXPORTS[kind]
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", project.name).strip("-")[:48] or "project"
    path = os.path.join(folder, safe + suffix)
    house = "divisions" in result["iq"]
    book = book_for(company, project.trade)
    if kind == "drawings":
        drawing_pdf(result, path)
    elif kind == "internal":
        if house:
            from design_studio.house_quote import internal_house_pdf
            internal_house_pdf(result, path, book)
        else:
            internal_pdf(result, path)
    elif kind == "client":
        if house:
            from design_studio.house_quote import customer_house_pdf
            customer_house_pdf(result, path)
        else:
            client_pdf(result, path)
        text = _pdf_text(path)
        leaks = leak_check(result["iq"], text, result["cq"])
        if leaks:
            os.remove(path)
            raise RuntimeError("client PDF blocked by leak check: " + "; ".join(leaks))
        if project.signed_at:
            _append_acceptance(path, project, result)
            signed = _pdf_text(path)
            if SIGN_WORDS.search(signed.split("ACCEPTANCE OF ESTIMATE")[-1]):
                os.remove(path)
                raise RuntimeError("signature page used an internal word")
    elif kind == "takeoff-pdf":
        if house:
            from design_studio.house_quote import takeoff_pdf
            takeoff_pdf(result, path)
        else:
            _remodel_takeoff_pdf(result, path)
    elif kind == "takeoff-csv":
        _takeoff_csv(result, path)
    else:
        base = os.path.join(folder, "model3d")
        export_all(result, base)
        produced = {
            "scopes": base + "-trade-scopes.pdf",
            "glb": base + "-3d.glb",
            "elements-csv": base + "-3d-elements.csv",
        }[kind]
        path = produced
    filename = safe + suffix
    return path, media, filename
