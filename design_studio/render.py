"""Drawing sheets from the derived model. Every line comes from geometry."""
import math
from reportlab.pdfgen import canvas as rl
from reportlab.lib.colors import white
from .sheet import (View, INK, DARK, MUTED, POCHE, ACCENT, PT, PAGE_W, PAGE_H, FIELD_X0, FIELD_Y0, FIELD_X1, FIELD_Y1,
                    pick_scale, view_title, scale_bar, frame, wrap_block, simpleSplit, draw_table)
from .units import fmt_ftin, fmt_in
from .model import poly_area
from .geometry import extents, side_interval

M = 0.30 * PT     # inner margin of the drawing field

def _segments(p, gaps):
    """Solid wall intervals of a piece after cutting gaps (openings/removals)."""
    segs = [(p.lo - p.ext_lo, p.hi + p.ext_hi)]
    for (a, b) in sorted(gaps):
        new = []
        for (u, v) in segs:
            if b <= u or a >= v: new.append((u, v)); continue
            if a > u: new.append((u, a))
            if b < v: new.append((b, v))
        segs = new
    return segs

def draw_walls(v, pieces, phase):
    for p in pieces:
        gaps = [(lo, hi) for (_o, lo, hi) in p.openings]
        if phase == "proposed":
            gaps += p.removed
        for (u, w) in _segments(p, gaps if phase == "proposed" else gaps + p.removed):
            v.rect(*p.rect(u, w), w=1.2, fill=POCHE)
        if phase == "existing":
            for (lo, hi) in p.removed:
                demo_hatch(v, *p.rect(lo, hi))
        else:
            for (lo, hi) in p.removed:
                x0, y0, x1, y1 = p.rect(lo - 6, hi + 6)
                if p.axis == "h":
                    v.line(x0, p.center - 1.75, x1, p.center - 1.75, w=0.6, dash=([6, 2, 1, 2], 0))
                    v.line(x0, p.center + 1.75, x1, p.center + 1.75, w=0.6, dash=([6, 2, 1, 2], 0))
                else:
                    v.line(p.center - 1.75, y0, p.center - 1.75, y1, w=0.6, dash=([6, 2, 1, 2], 0))
                    v.line(p.center + 1.75, y0, p.center + 1.75, y1, w=0.6, dash=([6, 2, 1, 2], 0))
        for (o, lo, hi) in p.openings:
            draw_opening(v, p, o, lo, hi)

def demo_hatch(v, x0, y0, x1, y1):
    """Wall-to-remove symbol: dashed outline + 45 degree hatch, clipped to the wall."""
    c = v.c; a, b = v.P(x0, y0); d, e = v.P(x1, y1)
    c.saveState(); pth = c.beginPath(); pth.rect(a, b, d - a, e - b); c.clipPath(pth, stroke=0, fill=0)
    c.setStrokeColor(INK); c.setLineWidth(0.35)
    span = (d - a) + (e - b); t = -span
    while t < span:
        c.line(a + t, b, a + t + (e - b), e); t += 2.6
    c.restoreState()
    v.rect(x0, y0, x1, y1, w=0.8, dash=([2.5, 2], 0))

def wall_tag(v, p, lo=None, hi=None):
    """Tag a wall by id (W6) so notes and checks that name it can be found on the plan."""
    lo = p.lo if lo is None else lo; hi = p.hi if hi is None else hi
    t = lo + (hi - lo) * 0.82
    tx, ty = (t, p.center) if p.axis == "h" else (p.center, t)
    a, b = v.P(tx, ty)
    ox, oy = (0, 16) if p.axis == "h" else (16, 0)
    X, Y = v.free_spot(a + ox, b + oy, 22, 11)
    c = v.c; c.setStrokeColor(INK); c.setLineWidth(0.45); c.line(a, b, X, Y)
    c.setFillColor(white); c.setLineWidth(0.8)
    pth = c.beginPath(); w2, h2 = 11, 5.5
    pth.moveTo(X - w2, Y); pth.lineTo(X - w2 + 4, Y + h2); pth.lineTo(X + w2 - 4, Y + h2); pth.lineTo(X + w2, Y); pth.lineTo(X + w2 - 4, Y - h2); pth.lineTo(X - w2 + 4, Y - h2); pth.close()
    c.drawPath(pth, stroke=1, fill=1)
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 6.4); c.drawCentredString(X, Y - 2.2, p.id)
    v.boxes.append((X - w2, Y - h2, X + w2, Y + h2))

def north_arrow(c, x, y, r=11):
    c.setStrokeColor(INK); c.setLineWidth(0.6); c.circle(x, y, r, stroke=1, fill=0)
    c.setFillColor(INK); pth = c.beginPath(); pth.moveTo(x, y + r - 1); pth.lineTo(x - 4.5, y - r + 4); pth.lineTo(x, y - r + 7); pth.close(); c.drawPath(pth, stroke=0, fill=1)
    pth = c.beginPath(); pth.moveTo(x, y + r - 1); pth.lineTo(x + 4.5, y - r + 4); pth.lineTo(x, y - r + 7); pth.close(); c.setFillColor(white); c.drawPath(pth, stroke=1, fill=1)
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 7); c.drawCentredString(x, y + r + 3, "N")
    c.setFont("Helvetica-Oblique", 6); c.setFillColor(DARK); c.drawRightString(x - r - 4, y - 2, "Plan north; confirm true north on site")

def draw_opening(v, p, o, lo, hi):
    c0, c1 = p.center - p.t / 2, p.center + p.t / 2
    ref = next((r for r in p.refs if r[0] == o.room and r[1] == o.side), p.refs[0])
    face, inward = ref[2], -ref[3]
    if o.kind == "window":
        for f in (0.2, 0.5, 0.8):
            cc = c0 + p.t * f
            if p.axis == "h": v.line(lo, cc, hi, cc, w=0.4)
            else: v.line(cc, lo, cc, hi, w=0.4)
    if o.kind in ("window", "cased"):
        if p.axis == "h": v.line(lo, c0, lo, c1, w=0.7); v.line(hi, c0, hi, c1, w=0.7)
        else: v.line(c0, lo, c1, lo, w=0.7); v.line(c0, hi, c1, hi, w=0.7)
        return
    hinge, other = (lo, hi) if "left" in o.swing else (hi, lo)
    if p.axis == "h":
        hx, hy = hinge, face
        tip = (hx, hy + inward * o.width)
        a_leaf = 90 if inward > 0 else 270
        a_jamb = 0 if other > hinge else 180
    else:
        hx, hy = face, hinge
        tip = (hx + inward * o.width, hy)
        a_leaf = 0 if inward > 0 else 180
        a_jamb = 90 if other > hinge else 270
    v.line(hx, hy, tip[0], tip[1], w=0.8)
    ext = ((a_jamb - a_leaf + 180) % 360) - 180
    _arc(v, hx, hy, o.width, a_leaf, ext)
    if p.axis == "h": v.line(lo, c0, lo, c1, w=0.7); v.line(hi, c0, hi, c1, w=0.7)
    else: v.line(c0, lo, c1, lo, w=0.7); v.line(c0, hi, c1, hi, w=0.7)

def _arc(v, cx, cy, r, start, extent):
    a, b = v.P(cx - r, cy - r); d, e = v.P(cx + r, cy + r)
    c = v.c; c.setLineWidth(0.35); c.setStrokeColor(INK); c.setDash([1.5, 1.5], 0)
    c.arc(a, b, d, e, start, extent); c.setDash([], 0)

def label_rooms(v, project, avoid=()):
    from .items import fixture_rects, overlap
    avoid = list(avoid) + [r for (_n, r) in fixture_rects(project)]
    for r in project.rooms:
        xs = [q[0] for q in r.poly]; ys = [q[1] for q in r.poly]
        X0, Y0, X1, Y1 = min(xs), min(ys), max(xs), max(ys)
        cx, cy = (X0 + X1) / 2, (Y0 + Y1) / 2
        hw, hh = 34 / v.k * 1.0, 16 / v.k     # label box half-size in model inches (paper-fixed)
        best = None
        for i in range(1, 12):
            for j in range(1, 12):
                x = X0 + (X1 - X0) * i / 12; y = Y0 + (Y1 - Y0) * j / 12
                box = (x - hw, y - hh, x + hw, y + hh)
                if box[0] < X0 or box[2] > X1 or box[1] < Y0 or box[3] > Y1: continue
                if any(overlap(box, a_, 0) for a_ in avoid): continue
                dd = (x - cx) ** 2 + (y - cy) ** 2
                if best is None or dd < best[0]: best = (dd, x, y)
        if best: cx, cy = best[1], best[2]
        dims = f"{fmt_ftin(X1 - X0)} x {fmt_ftin(Y1 - Y0)}" if len(r.poly) == 4 else "irregular"
        v.text(cx, cy + 4 / v.k, r.name.upper(), size=7.2, font="Helvetica-Bold")
        v.text(cx, cy - 6 / v.k, dims, size=6.3)
        v.text(cx, cy - 14 / v.k, f"{poly_area(r.poly)/144:.0f} sf", size=6.0, color=DARK)

def _closing_marks(pieces, axis, lo_edge, hi_edge):
    xs = set()
    for p in pieces:
        if p.axis == axis: continue
        r0x, r0y, r1x, r1y = p.rect()
        if axis == "h": xs |= {round(r0x, 3), round(r1x, 3)}
        else: xs |= {round(r0y, 3), round(r1y, 3)}
    return sorted(x for x in xs if lo_edge - 0.01 <= x <= hi_edge + 0.01)

def dimension_plan(v, project, pieces):
    x0, y0, x1, y1 = extents(pieces)
    # overall outside dimensions
    v.dim((x0, y1), (x1, y1), +1, 36, fmt_ftin(x1 - x0))
    v.dim((x0, y0), (x0, y1), -1, 36, fmt_ftin(y1 - y0))
    # closing chains: wall, room, wall ... adds up to the overall (top and left)
    top = [p for p in pieces if p.axis == "v" and p.rect()[3] >= y1 - project.ext_t - 0.01]
    mx = _closing_marks(top, "h", x0, x1)
    for a, b in zip(mx, mx[1:]):
        if b - a > 0.2: v.dim((a, y1), (b, y1), +1, 22, fmt_ftin(b - a))
    left = [p for p in pieces if p.axis == "h" and p.rect()[0] <= x0 + project.ext_t + 0.01]
    my = _closing_marks(left, "v", y0, y1)
    for a, b in zip(my, my[1:]):
        if b - a > 0.2: v.dim((x0, a), (x0, b), -1, 22, fmt_ftin(b - a))
    # per room interior dims + opening chains on exterior sides
    for r in project.rooms:
        if not r.sides or "S" not in r.sides:
            continue
        for side in ("N", "S", "E", "W"):
            e = side_interval(project, r.id, side)
            ps = [p for p in pieces if any(rr == r.id and ss == side for (rr, ss, _f, _n) in p.refs)]
            ext = any(p.exterior for p in ps)
            ops = sorted([(lo, hi) for p in ps for (o, lo, hi) in p.openings] +
                         [(lo, hi) for p in ps for (lo, hi) in p.removed])
            if not ext and not ops:
                continue
            busy = {run["room"] for run in (project.kitchen or {}).get("base_runs", [])} | {b_.get("room") for b_ in (project.baths or [project.bath or {}])}
            if not ext:
                others = [rr for p in ps for (rr, _s, _f, _n) in p.refs if rr != r.id]
                prefer_other = r.id in busy and any(o not in busy for o in others)
                if prefer_other or (not (r.id in busy) and any(o not in busy and o < r.id for o in others)):
                    continue   # shared wall: chain drawn once, in the less cluttered room
            if ext and side in ("N", "W") or (ext and side in ("S", "E") and True):
                outer = e.face + e.normal * project.ext_t
                off_room, off_chain = 22, 10
                base = outer
                sgn = e.normal
            else:
                base = e.face - e.normal * 10; sgn = -e.normal; off_room, off_chain = 0, 0
            marks = [e.lo] + [m for ab in ops for m in ab] + [e.hi]
            if e.axis == "h":
                if len(marks) > 2:
                    for a, b in zip(marks, marks[1:]):
                        if b - a > 0.5: v.dim((a, base), (b, base), sgn, off_chain, fmt_ftin(b - a))
                if ext and side != "N": v.dim((e.lo, base), (e.hi, base), sgn, off_room, fmt_ftin(e.hi - e.lo))
            else:
                if len(marks) > 2:
                    for a, b in zip(marks, marks[1:]):
                        if b - a > 0.5: v.dim((base, a), (base, b), sgn, off_chain, fmt_ftin(b - a))
                if ext and side != "W": v.dim((base, e.lo), (base, e.hi), sgn, off_room, fmt_ftin(e.hi - e.lo))

def draw_kitchen_items(v, project):
    k = project.kitchen
    for run in k["base_runs"]:
        e = side_interval(project, run["room"], run["side"])
        a, b = e.lo + run["offset"], e.lo + run["offset"] + run["length"]
        inn = -e.normal
        if e.axis == "h":
            v.rect(a, e.face, b, e.face + inn * 24, w=0.7)
            v.line(a, e.face + inn * 25.5, b, e.face + inn * 25.5, w=0.4)
            v.text((a + b) / 2, e.face + inn * 12 - 2, "BASE + COUNTER", size=6.0, color=DARK)
        else:
            v.rect(e.face, a, e.face + inn * 24, b, w=0.7)
            v.line(e.face + inn * 25.5, a, e.face + inn * 25.5, b, w=0.4)
            v.text(e.face + inn * 12, (a + b) / 2, "BASE + COUNTER", size=6.0, color=DARK, rot=90)
    for run in k["upper_runs"]:
        e = side_interval(project, run["room"], run["side"])
        a, b = e.lo + run["offset"], e.lo + run["offset"] + run["length"]
        inn = -e.normal
        if e.axis == "h": v.rect(a, e.face, b, e.face + inn * 12, w=0.4, dash=([3, 2], 0))
        else: v.rect(e.face, a, e.face + inn * 12, b, w=0.4, dash=([3, 2], 0))
    isl = k.get("island")
    if isl:
        room = next(r for r in project.rooms if r.id == isl["room"])
        x0 = min(q[0] for q in room.poly) + isl["x"]; y0 = min(q[1] for q in room.poly) + isl["y"]
        v.rect(x0, y0, x0 + isl["w"], y0 + isl["d"], w=0.8)
        v.text(x0 + isl["w"] / 2, y0 + isl["d"] / 2 + 1, "ISLAND", size=6.4, font="Helvetica-Bold")
        v.text(x0 + isl["w"] / 2, y0 + isl["d"] / 2 - 7, f"{fmt_ftin(isl['w'])} x {fmt_ftin(isl['d'])}", size=6.0)
        # island clearances: aisle to each counter it faces, else to the wall
        X1i, Y1i = x0 + isl["w"], y0 + isl["d"]
        rx = [q[0] for q in room.poly]; ry = [q[1] for q in room.poly]
        faces = {"S": min(ry), "N": max(ry), "W": min(rx), "E": max(rx)}
        for run in k["base_runs"]:
            if run["room"] != isl["room"]: continue
            faces[run["side"]] = faces[run["side"]] + (25.5 if run["side"] in ("S", "W") else -25.5)
        cxm, cym = (x0 + X1i) / 2, (y0 + Y1i) / 2
        v.dim((cxm + 8, faces["S"]), (cxm + 8, y0), +1, 0, fmt_ftin(y0 - faces["S"]))
        v.dim((x0, cym + 6), (faces["W"], cym + 6), +1, 0, fmt_ftin(x0 - faces["W"])) if False else v.dim((faces["W"], cym + 6), (x0, cym + 6), +1, 0, fmt_ftin(x0 - faces["W"]))
        if faces["N"] - Y1i < 120: v.dim((cxm - 8, Y1i), (cxm - 8, faces["N"]), +1, 0, fmt_ftin(faces["N"] - Y1i))
        return (x0, y0, x0 + isl["w"], y0 + isl["d"])

def draw_bath_items(v, project, b=None):
    b = b or project.bath
    room = next(r for r in project.rooms if r.id == b["room"])
    xs = [q[0] for q in room.poly]; ys = [q[1] for q in room.poly]
    X0, Y0, X1, Y1 = min(xs), min(ys), max(xs), max(ys)
    for f in b["fixtures"]:
        t = f.get("type")
        if t in ("toilet", "vanity"):
            e = side_interval(project, room.id, f["side"])
            inn = -e.normal
            if t == "toilet":
                c = e.lo + f["offset"]
                if e.axis == "h":
                    v.rect(c - 10, e.face, c + 10, e.face + inn * 8, w=0.6)
                    v.c.setLineWidth(0.6); a, bb = v.P(c - 7.5, e.face + inn * 8); d, ee = v.P(c + 7.5, e.face + inn * 28)
                    v.c.ellipse(a, bb, d, ee)
                else:
                    v.rect(e.face, c - 10, e.face + inn * 8, c + 10, w=0.6)
                    a, bb = v.P(e.face + inn * 8, c - 7.5); d, ee = v.P(e.face + inn * 28, c + 7.5); v.c.setLineWidth(0.6); v.c.ellipse(a, bb, d, ee)
                v.line(c, e.face, c, e.face + inn * 34, w=0.3, dash=([4, 1, 1, 1], 0)) if e.axis == "h" else v.line(e.face, c, e.face + inn * 34, c, w=0.3, dash=([4, 1, 1, 1], 0))
            else:
                a0, a1 = e.lo + f["offset"], e.lo + f["offset"] + f["width"]
                dep = f.get("depth") or 21
                if e.axis == "h":
                    v.rect(a0, e.face, a1, e.face + inn * dep, w=0.7)
                    a, bb = v.P((a0 + a1) / 2 - 8, e.face + inn * 5); d, ee = v.P((a0 + a1) / 2 + 8, e.face + inn * 17)
                else:
                    v.rect(e.face, a0, e.face + inn * dep, a1, w=0.7)
                    a, bb = v.P(e.face + inn * 5, (a0 + a1) / 2 - 8); d, ee = v.P(e.face + inn * 17, (a0 + a1) / 2 + 8)
                v.c.setLineWidth(0.5); v.c.ellipse(a, bb, d, ee)
                # label by leader into the room so it never sits on the sink bowl
                tx_, ty_ = ((a0 + a1) / 2 + 9, e.face + inn * dep) if e.axis == "h" else (e.face + inn * dep, (a0 + a1) / 2 + 9)
                pa, pb = v.P(tx_, ty_)
                dx, dy = ((0, 26 * inn) if e.axis == "h" else (18 * inn, -22))
                v.leader(tx_, ty_, pa + dx, pb + dy, f"VANITY {fmt_ftin(f['width'])}")
        if t in ("shower", "tub"):
            w, d = f["width"], f["depth"]; corner = f.get("corner", "NE")
            sx0 = X1 - w if "E" in corner else X0; sy0 = Y1 - d if "N" in corner else Y0
            v.rect(sx0, sy0, sx0 + w, sy0 + d, w=0.9)
            if t == "shower":
                v.line(sx0, sy0, sx0 + w, sy0 + d, w=0.3); v.line(sx0, sy0 + d, sx0 + w, sy0, w=0.3)
            else:
                v.rect(sx0 + 3, sy0 + 3, sx0 + w - 3, sy0 + d - 3, w=0.4)
            v.text(sx0 + w / 2, sy0 + d / 2 - 10, f"{'SHOWER' if t == 'shower' else 'TUB/SHOWER'} {fmt_ftin(w)} x {fmt_ftin(d)}", size=6.0)

def plan_view(c, project, pieces, phase, title, num, sheet_no, items=True):
    x0, y0, x1, y1 = extents(pieces)
    pad = 60  # model inches for dimensions
    box_w = (FIELD_X1 - FIELD_X0) - 2 * M; box_h = (FIELD_Y1 - FIELD_Y0) - 2 * M - 42
    s, label = pick_scale(x1 - x0, y1 - y0, box_w - 110, box_h - 100)
    k = s * PT / 12
    L, T_, Rr, B = 58, 58, 40, 40         # paper bands for dimension strings
    cx = (FIELD_X0 + FIELD_X1) / 2 - ((x1 - x0) * k + L + Rr) / 2 + L
    cy = FIELD_Y0 + 42 + M + (box_h - ((y1 - y0) * k + T_ + B)) / 2 + B
    v = View(c, s, x0, y0, cx, cy)
    draw_walls(v, pieces, phase)
    avoid = []
    if items and phase == "proposed":
        if project.trade in ("kitchen", "house"):
            b = draw_kitchen_items(v, project)
            if b: avoid.append(b)
        if project.trade in ("bath", "house"):
            for b_ in (project.baths or [project.bath]):
                if b_.get("room"): draw_bath_items(v, project, b_)
    label_rooms(v, project, avoid)
    dimension_plan(v, project, pieces)
    # wall tags for any wall a note or check names (removals, bearing, new openings)
    for p in pieces:
        if p.removed or any(o.status == "new" for (o, _a, _b) in p.openings):
            wall_tag(v, p)
    # beam / removal callouts
    for p in pieces:
        for (lo, hi) in p.removed:
            mx = (lo + hi) / 2
            tx, ty = (mx, p.center) if p.axis == "h" else (p.center, mx)
            a, b = v.P(tx, ty)
            if phase == "existing":
                v.leader(tx, ty, a + 26, b - 40, f"REMOVE {fmt_ftin(hi - lo)} OF WALL {p.id}\nbearing: {p.bearing}" + (" \u2192 PE to confirm" if p.bearing != "no" else ""))
            else:
                v.leader(tx, ty, a + 26, b - 40, "NEW FLUSH BEAM ABOVE\nSIZE BY OHIO PE" if p.bearing != "no" else "WALL REMOVED\n(non-bearing per field check)")
    qual = "dimensions to face of finished wall; overall to outside face" + ("; existing + demolition" if phase == "existing" else "")
    view_title(c, FIELD_X0 + M, FIELD_Y0 + 22, num, sheet_no, title, label, qual)
    sb = scale_bar(c, FIELD_X1 - M - 4 * s * PT - 6, FIELD_Y0 + 14, s)
    # north / legend
    north_arrow(c, FIELD_X1 - M - 10, FIELD_Y1 - M - 4)
    has_rm = any(p.removed for p in pieces)
    has_tag = any(p.removed or any(o.status == "new" for (o, _a, _b) in p.openings) for p in pieces)
    legend(c, FIELD_X0 + M, FIELD_Y1 - M + 6, phase, has_rm, has_tag)
    return v, s, sb

def legend(c, x, y, phase, has_rm=True, has_tag=True):
    items = [("fill", "Existing wall to remain")]
    if has_rm: items.append(("dash", "Wall to remove") if phase == "existing" else ("dashdot", "Beam above (by PE)"))
    if has_tag: items.append(("tag", "Wall tag (see notes)"))
    c.setFont("Helvetica", 6.2)
    for i, (kind, txt) in enumerate(items):
        X = x + i * 110
        if kind == "fill": c.setFillColor(POCHE); c.setStrokeColor(INK); c.setLineWidth(0.8); c.rect(X, y - 3, 14, 5, stroke=1, fill=1)
        elif kind == "dash":
            c.saveState(); pth = c.beginPath(); pth.rect(X, y - 3, 14, 5); c.clipPath(pth, stroke=0, fill=0); c.setLineWidth(0.35)
            for t in range(-6, 16, 3): c.line(X + t, y - 3, X + t + 5, y + 2)
            c.restoreState(); c.setDash([2.5, 2], 0); c.setLineWidth(0.8); c.rect(X, y - 3, 14, 5, stroke=1, fill=0); c.setDash([], 0)
        elif kind == "tag":
            c.setLineWidth(0.8); c.setStrokeColor(INK); pth = c.beginPath(); pth.moveTo(X, y); pth.lineTo(X + 3, y + 3.5); pth.lineTo(X + 11, y + 3.5); pth.lineTo(X + 14, y); pth.lineTo(X + 11, y - 3.5); pth.lineTo(X + 3, y - 3.5); pth.close(); c.drawPath(pth, stroke=1, fill=0)
            c.setFont("Helvetica-Bold", 4.5); c.setFillColor(INK); c.drawCentredString(X + 7, y - 1.5, "W#"); c.setFont("Helvetica", 6.2)
        else: c.setDash([6, 2, 1, 2], 0); c.setLineWidth(0.6); c.line(X, y - 1, X + 14, y - 1); c.line(X, y + 1.5, X + 14, y + 1.5); c.setDash([], 0)
        c.setFillColor(INK); c.drawString(X + 18, y - 2, txt)

def _elev_view(c, L, Hc):
    box_w = (FIELD_X1 - FIELD_X0) - 2 * M - 140; box_h = (FIELD_Y1 - FIELD_Y0) - 2 * M - 42 - 60
    s, label = pick_scale(L, Hc, box_w - 70, box_h - 40)
    k_ = s * PT / 12
    x0 = (FIELD_X0 + FIELD_X1) / 2 - L * k_ / 2 - 30
    y0 = FIELD_Y0 + 42 + M + 50 + (box_h - Hc * k_) / 2
    return View(c, s, 0, 0, x0, y0), s, label

def elevation_kitchen(c, project, num, sheet_no):
    k = project.kitchen
    run = k["base_runs"][0]
    e = side_interval(project, run["room"], run["side"])
    room = next(r for r in project.rooms if r.id == run["room"])
    L, Hc = e.hi - e.lo, room.ceiling
    flip = run["side"] in ("S", "E")          # interior elevation: viewed from inside the room
    X = (lambda a: L - a) if flip else (lambda a: a)
    v, s, label = _elev_view(c, L, Hc)
    v.line(-12, 0, L + 12, 0, w=1.2); v.line(0, 0, 0, Hc, w=1.2); v.line(L, 0, L, Hc, w=1.2); v.line(0, Hc, L, Hc, w=0.75)
    a, b = sorted((X(run["offset"]), X(run["offset"] + run["length"])))
    n = max(1, math.ceil((b - a) / 36)); bw = (b - a) / n
    for i in range(n):
        v.rect(a + i * bw, 4, a + (i + 1) * bw, 34.5, w=0.6)
    v.rect(a, 34.5, b, 36, w=0.6, fill=POCHE)
    v.line(a, 4, b, 4, w=0.4)
    for up in k["upper_runs"]:
        if up["room"] == run["room"] and up["side"] == run["side"]:
            ua, ub = sorted((X(up["offset"]), X(up["offset"] + up["length"])))
            nu = max(1, math.ceil((ub - ua) / 36)); uw = (ub - ua) / nu
            for i in range(nu):
                v.rect(ua + i * uw, 54, ua + (i + 1) * uw, 84, w=0.6)
    for o in project.openings:
        if o.room == run["room"] and o.side == run["side"]:
            oa, ob = sorted((X(o.offset), X(o.offset + o.width)))
            v.rect(oa, o.sill, ob, o.sill + o.height, w=0.8)
            if o.kind == "window": v.line(oa, o.sill + o.height / 2, ob, o.sill + o.height / 2, w=0.4)
            v.dim((oa, o.sill + o.height), (ob, o.sill + o.height), +1, 8, fmt_ftin(o.width))
    v.dim((0, 0), (L, 0), -1, 18, fmt_ftin(L))
    v.dim((a, 0), (b, 0), -1, 34, fmt_ftin(b - a) + " base run")
    v.dim((L, 0), (L, 36), +1, 14, fmt_ftin(36))
    v.dim((L, 36), (L, 54), +1, 14, fmt_ftin(18))
    v.dim((L, 54), (L, 84), +1, 14, fmt_ftin(30))
    v.dim((0, 0), (0, Hc), -1, 16, fmt_ftin(Hc) + " clg")
    P = v.P(L, 20); v.leader(b - bw / 2, 20, P[0] + 46, P[1] - 10, f"BASE CABINETS\n{n} boxes shown;\nwidths per supplier")
    P = v.P(L, 35.25); v.leader(b - 2, 35.25, P[0] + 46, P[1] + 14, "QUARTZ TOP @ 36\"")
    view_title(c, FIELD_X0 + M, FIELD_Y0 + 22, num, sheet_no, f"Elevation \u2014 {room.name} {run['side']} wall", label,
               "viewed from inside the room; finish floor to ceiling; cabinet sizes nominal")
    scale_bar(c, FIELD_X1 - M - 4 * s * PT - 6, FIELD_Y0 + 14, s)
    return v, s

def elevation_bath(c, project, num, sheet_no):
    bt = project.bath
    room = next(r for r in project.rooms if r.id == bt["room"])
    van = next((f for f in bt["fixtures"] if f.get("type") == "vanity"), None)
    side = van["side"] if van else "N"
    e = side_interval(project, room.id, side)
    L, Hc = e.hi - e.lo, room.ceiling
    flip = side in ("S", "E")
    X = (lambda q: L - q) if flip else (lambda q: q)
    v, s, label = _elev_view(c, L, Hc)
    v.line(-12, 0, L + 12, 0, w=1.2); v.line(0, 0, 0, Hc, w=1.2); v.line(L, 0, L, Hc, w=1.2); v.line(0, Hc, L, Hc, w=0.75)
    for f in bt["fixtures"]:
        t = f.get("type")
        if t == "vanity" and f.get("side") == side:
            va, vz = sorted((X(f["offset"]), X(f["offset"] + f["width"])))
            v.rect(va, 4, vz, 34, w=0.7); v.line(va, 4, vz, 4, w=0.4); v.rect(va, 34, vz, 35.5, w=0.6, fill=POCHE)
            v.rect(va + 3, 42, vz - 3, 72, w=0.5); v.text((va + vz) / 2, 56, "MIRROR", size=5.5, color=DARK)
            v.dim((va, 0), (vz, 0), -1, 30, fmt_ftin(vz - va) + " vanity")
            v.dim((vz, 0), (vz, 35.5), +1, 10, fmt_ftin(35.5))
        if t == "toilet" and f.get("side") == side:
            cc = X(f["offset"]); v.rect(cc - 10, 15, cc + 10, 30, w=0.5); v.rect(cc - 8, 0, cc + 8, 15, w=0.5)
        if t == "shower" and side in f.get("corner", "NE"):
            corner = f.get("corner", "NE")
            if side in ("N", "S"): wv = f["width"]; s0 = L - wv if "E" in corner else 0
            else: wv = f["depth"]; s0 = L - wv if "N" in corner else 0
            xa, xb = sorted((X(s0), X(s0 + wv)))
            v.rect(xa, 0, xb, 84, w=0.6, dash=([2, 1.5], 0)); v.text((xa + xb) / 2, 70, 'TILE TO 84"', size=5.5)
            v.dim((xa, 0), (xb, 0), -1, 16, fmt_ftin(wv) + " shower")
            v.dim((xb, 0), (xb, 84), +1, 22, fmt_ftin(84))
    for o in project.openings:
        if o.room == room.id and o.side == side:
            oa, ob = sorted((X(o.offset), X(o.offset + o.width)))
            v.rect(oa, o.sill, ob, o.sill + o.height, w=0.8)
            v.dim((oa, o.sill + o.height), (ob, o.sill + o.height), +1, 8, fmt_ftin(o.width))
            v.dim((ob, 0), (ob, o.sill), +1, 40, fmt_ftin(o.sill) + " sill")
    v.dim((0, 0), (L, 0), -1, 46, fmt_ftin(L))
    v.dim((0, 0), (0, Hc), -1, 16, fmt_ftin(Hc) + " clg")
    view_title(c, FIELD_X0 + M, FIELD_Y0 + 22, num, sheet_no, f"Elevation \u2014 {room.name} {side} wall", label, "viewed from inside the room; finish floor to ceiling")
    scale_bar(c, FIELD_X1 - M - 4 * s * PT - 6, FIELD_Y0 + 14, s)
    return v, s

def deck_framing(c, project, info, num, sheet_no):
    d = project.deck
    W, D = d["width"], d["depth"]; cant = d.get("cantilever", 0) or 0; sp = int(d.get("spacing", 16))
    box_w = (FIELD_X1 - FIELD_X0) - 2 * M; box_h = (FIELD_Y1 - FIELD_Y0) - 2 * M - 42
    run_len = ((info["n_ris"] - 1) * info["tread"] + 36) if info["n_ris"] else 0
    s, label = pick_scale(W, D + run_len, box_w - 230, box_h - 70)
    k_ = s * PT / 12
    v = View(c, s, 0, -run_len, FIELD_X0 + M + 70, FIELD_Y0 + 42 + M + 20)
    # house wall at y = D (top)
    v.rect(-24, D, W + 24, D + 6.5, w=1.2, fill=POCHE)
    v.text(W / 2, D + 14, "EXISTING HOUSE (exterior wall)", size=6, color=DARK)
    v.rect(0, D - 1.5, W, D, w=0.9)               # ledger
    v.rect(0, 0, W, 1.5, w=0.9)                  # front rim
    v.rect(0, 0, 1.5, D, w=0.9); v.rect(W - 1.5, 0, W, D, w=0.9)
    n = info["n_j"]
    xs = [min(i * sp, W - 0.75) for i in range(n)]
    if xs[-1] < W - 1.5: xs.append(W - 0.75)
    for x in xs[1:-1]:
        v.line(x, 1.5, x, D - 1.5, w=0.45)
    by = cant + 1.5
    v.rect(0, by - 1.5, W, by + 1.5, w=0.9, dash=([5, 1.5], 0))
    ps = d.get("post_spacing", 96); npst = info["n_posts"]
    step = (W - 5.5) / (npst - 1) if npst > 1 else 0
    fd = d.get("footing_dia", 16)
    for i in range(npst):
        px = 2.75 + i * step
        v.rect(px - 2.75, by - 2.75, px + 2.75, by + 2.75, w=0.8, fill=POCHE)
        a, b = v.P(px, by); v.c.setDash([2.5, 2], 0); v.c.setLineWidth(0.5); v.c.circle(a, b, fd / 2 * v.k, stroke=1, fill=0); v.c.setDash([], 0)
    if info["n_ris"]:
        sw = d.get("stair_width", 48); so = d.get("stair_offset", (W - sw) / 2)
        run = (info["n_ris"] - 1) * info["tread"]
        v.rect(so, -run, so + sw, 0, w=0.8)
        for i in range(1, info["n_ris"] - 1):
            v.line(so, -i * info["tread"], so + sw, -i * info["tread"], w=0.4)
        v.text(so + sw / 2, -run / 2, f"STAIR {info['n_ris']}R DN", size=6.2, font="Helvetica-Bold")
        v.dim((so, 0), (so + sw, 0), +1, 6, fmt_ftin(sw))
        # landing at the bottom (RCO R311.7.6: 36in deep, at least stair width)
        v.rect(so - 6, -run - 36, so + sw + 6, -run, w=0.7, dash=([4, 2], 0))
        v.text(so + sw / 2, -run - 20, 'CONCRETE LANDING 36" DEEP', size=6.0)
        v.dim((so + sw + 6, -run - 36), (so + sw + 6, -run), +1, 8, fmt_ftin(36))
        v.dim((so - 6, -run - 36), (so + sw + 6, -run - 36), -1, 10, fmt_ftin(sw + 12))
    # guard along the open sides (not the house side, not the stair opening)
    if info["guard"]:
        g = 3.0
        segs = [((0, 0), (0, D)), ((W, 0), (W, D))]
        if info["n_ris"]:
            segs += [((0, 0), (so, 0)), ((so + sw, 0), (W, 0))]
        else:
            segs += [((0, 0), (W, 0))]
        for (a_, b_) in segs:
            (xa, ya), (xb, yb) = a_, b_
            if ya == yb:
                v.line(xa, ya - g, xb, ya - g, w=1.0); v.line(xa, ya + 0.5, xb, ya + 0.5, w=0.5)
            else:
                sg = -1 if xa == 0 else 1
                v.line(xa + sg * g, ya, xb + sg * g, yb, w=1.0); v.line(xa - sg * 0.5, ya, xb - sg * 0.5, yb, w=0.5)
        v.leader(0, D * 0.35, v.P(0, 0)[0] - 24, v.P(0, D * 0.35)[1], 'GUARD 36" MIN.\n4" sphere rule\n(RCO R312.1)')
    if info["n_ris"]:
        c.setFont("Helvetica", 6.4); c.setFillColor(INK)
        tot_run = (info["n_ris"] - 1) * info["tread"]
        c.drawString(FIELD_X0 + M, FIELD_Y0 + 50, f"STAIR: total rise {fmt_ftin(d['height'])} = {info['n_ris']} risers @ {info['riser']:.2f}\" (max {fmt_in(info['riser_max'])}, {info['code']}); "
                     f"{info['n_ris'] - 1} treads @ {info['tread']:.0f}\" = total run {fmt_ftin(tot_run)}; 36\" landing at bottom.")
    v.dim((0, D), (W, D), +1, 40, fmt_ftin(W))
    v.dim((W, 0), (W, D), +1, 26, fmt_ftin(D))
    v.dim((0, 0), (0, by), -1, 14, fmt_ftin(by))
    if len(xs) > 2: v.dim((xs[1], D), (xs[2], D), +1, 20, f'{sp}" o.c.')
    if npst > 1: v.dim((2.75, by), (2.75 + step, by), +1, 16, fmt_ftin(step) + " post spacing")
    LX = v.P(W, 0)[0] + 64
    jx = xs[-2]
    v.leader(jx, D * 0.6, LX, v.P(0, D * 0.6)[1], f"{d.get('joist','2x8')} PT JOISTS @ {sp}\" o.c.\n{d.get('species','SP')} No. 2, span {fmt_ftin(info['span'])}")
    v.leader(W - 20, by, LX, v.P(0, by)[1] + 18, "2-PLY BEAM\nsize per DCA 6 Table 3 / PE")
    v.leader(W - 30, D - 0.75, LX, v.P(0, D)[1] - 6, "PT LEDGER, flashed,\nbolted per DCA 6")
    v.leader(2.75 + step * (npst - 1), by - 6, LX, v.P(0, by)[1] - 16, f"6x6 PT POST on {fd:.0f}\" dia footing\n(dashed), {npst} total")
    view_title(c, FIELD_X0 + M, FIELD_Y0 + 22, num, sheet_no, "Deck framing plan", label, "outside of rim; footings dashed")
    scale_bar(c, FIELD_X1 - M - 4 * s * PT - 6, FIELD_Y0 + 14, s)
    return v, s

def deck_section(c, project, info, num, sheet_no):
    d = project.deck
    D, H = d["depth"], d["height"]; fd = d.get("footing_depth", 36); cant = d.get("cantilever", 0) or 0
    box_w = (FIELD_X1 - FIELD_X0) - 2 * M; box_h = (FIELD_Y1 - FIELD_Y0) - 2 * M - 42
    nr, tr = info["n_ris"], info["tread"]
    srun = (nr - 1) * tr if nr else 0
    s, label = pick_scale(D + srun + 80, H + fd + 42, box_w - 170, box_h - 80)
    k_ = s * PT / 12
    cw, ch = (D + srun + 48) * k_, (H + fd + 66) * k_          # drawing extent; ~170pt of callouts to the right
    base_y = FIELD_Y0 + 42 + M + 40; avail_h = FIELD_Y1 - M - base_y
    px = FIELD_X0 + M + 10 + max(0, (box_w - 170 - cw) / 2); py = base_y + max(0, (avail_h - ch) / 2)
    v = View(c, s, -srun - 40, -fd - 6, px, py)
    v.line(-srun - 40, 0, D + 40, 0, w=0.75); v.text(D * 0.55, 3, "GRADE", size=6.0, align="l")
    v.rect(D, -10, D + 8, H + 60, w=1.2, fill=POCHE)    # house wall at right
    if nr:
        x, y = 0, H
        for i in range(nr):
            v.line(x, y, x, y - info["riser"], w=0.8); y -= info["riser"]
            if i < nr - 1:
                v.line(x, y, x - tr, y, w=0.8); x -= tr
        v.dim((-srun, 0), (-srun, info["riser"]), -1, 8, f'{info["riser"]:.2f}" R')
        v.dim((-srun, info["riser"]), (-srun + tr, info["riser"]), +1, 18, f'{tr:.0f}" T')
        v.dim((-srun, 0), (0, 0), -1, 12, fmt_ftin(srun) + " stair run")
        v.rect(-srun - 36, -4, -srun, 0, w=0.8, fill=POCHE)
        v.text(-srun - 18, -12, 'LANDING 36"', size=6.0)
        if nr >= 4:
            v.line(-srun, info["riser"] + 36, 0, H + 36, w=0.6)
            P = v.P(-srun / 2, (info["riser"] + H) / 2 + 36); v.leader(-srun / 2, (info["riser"] + H) / 2 + 36, P[0] - 10, P[1] + 40, 'HANDRAIL 34-38"\nabove nosings')
    jd = {"2x6": 5.5, "2x8": 7.25, "2x10": 9.25, "2x12": 11.25}.get(d.get("joist", "2x8"), 7.25)
    top = H; v.rect(0, top - 1, D, top, w=0.6, fill=POCHE)   # decking
    v.rect(0, top - 1 - jd, D, top - 1, w=0.9)                # joist
    v.rect(D - 1.5, top - 1 - jd, D, top - 1, w=0.9, fill=POCHE)  # ledger
    bx = cant
    v.rect(bx, top - 1 - jd - 9.25, bx + 3, top - 1 - jd, w=0.9)    # beam
    v.rect(bx + 1.5 - 2.75 + 0.0, -fd + 6, bx + 1.5 + 2.75, top - 1 - jd - 9.25, w=0.8)   # post
    fdia = d.get("footing_dia", 16)
    v.rect(bx + 1.5 - fdia / 2, -fd, bx + 1.5 + fdia / 2, -fd + 6, w=1.2, fill=POCHE)
    v.rect(bx + 1.5 - fdia / 2, -fd + 6, bx + 1.5 + fdia / 2, 0, w=0.5, dash=([2, 2], 0))
    if info["guard"]:
        v.rect(-1.5, top, 0.5, top + 36, w=0.8); v.line(-1.5, top + 36, 6, top + 36, w=0.8)
        v.dim((-6, top), (-6, top + 36), -1, 8, fmt_ftin(36) + " guard")
    v.dim((D + 24, 0), (D + 24, top), +1, 6, fmt_ftin(top) + " to grade")
    v.dim((D + 24, -fd), (D + 24, 0), +1, 6, fmt_ftin(fd))
    v.line(bx + 1.5 + fdia / 2, -fd, D + 26, -fd, w=0.3, dash=([1, 1.5], 0))
    v.dim((0, -fd - 2), (D, -fd - 2), -1, 14, fmt_ftin(D))
    LX = v.P(D + 40, 0)[0] + 30
    v.leader(D - 0.75, top - 4, LX, v.P(0, top + 30)[1], "LEDGER: flashing +\n1/2\" bolts per DCA 6")
    v.leader(D * 0.7, top - 1 - jd / 2, LX, v.P(0, top + 4)[1], f"{d.get('joist','2x8')} PT JOIST + decking")
    v.leader(bx + 3, top - 1 - jd - 5, LX, v.P(0, top - jd - 20)[1], "2-PLY BEAM on 6x6 PT post,\npost cap; size per DCA 6 / PE")
    v.leader(bx + 1.5 + fdia / 2, -fd + 3, LX, v.P(0, -fd + 3)[1], f"{fdia:.0f}\" dia concrete footing,\nbottom {fd:.0f}\" below grade\n(frost: {project.meta.get('jurisdiction')})")
    c.setFont("Helvetica", 6.4); c.setFillColor(INK)
    c.drawString(FIELD_X0 + M, FIELD_Y0 + 50, f"RISE / RUN: {nr} risers @ {info['riser']:.2f}\" = {fmt_ftin(H)} total rise; {max(nr - 1, 0)} treads @ {tr:.0f}\" = {fmt_ftin(srun)} total run. Riser max {fmt_in(info['riser_max'])} ({info['code']}), tread min 9\".")
    view_title(c, FIELD_X0 + M, FIELD_Y0 + 22, num, sheet_no, "Typical deck section", label, "beam, post and footing sizes confirmed by the engineer")
    scale_bar(c, FIELD_X1 - M - 4 * s * PT - 6, FIELD_Y0 + 14, s)
    return v, s

def roof_plan(c, project, info, num, sheet_no):
    r = project.roof
    L, Wd, ov = r["length"], r["width"], r.get("overhang", 12) or 0
    Lo, Wo = info["Lo"], info["Wo"]
    box_w = (FIELD_X1 - FIELD_X0) - 2 * M; box_h = (FIELD_Y1 - FIELD_Y0) - 2 * M - 42 - 80
    g = info.get("garage_roof") if project.trade == "house" else None
    gx0 = gx1 = 0
    if g:
        living = [rm for rm in project.rooms if rm.id != info.get("gar")]
        ox = min(q[0] for rm in living for q in rm.poly) - project.ext_t - ov; oy = min(q[1] for rm in living for q in rm.poly) - project.ext_t - ov
        gx0, gx1, gy0, gy1 = g["x0"] - ox, g["x1"] - ox, g["y0"] - oy, g["y1"] - oy
    TL = max(Lo, gx1)
    s, label = pick_scale(TL, Wo, box_w - 70, box_h - 70)
    k_ = s * PT / 12
    v = View(c, s, 0, 0, (FIELD_X0 + FIELD_X1) / 2 - TL * k_ / 2, FIELD_Y0 + 42 + M + 92 + (box_h - 70 - Wo * k_) / 2)
    if g:
        v.rect(gx0, gy0, gx1, gy1, w=1.0)
        v.line(Lo, (gy0 + gy1) / 2, gx1, (gy0 + gy1) / 2, w=0.8)
        v.text((Lo + gx1) / 2, gy0 + (gy1 - gy0) * 0.25, f"GARAGE {g['pitch']:g}:12", size=6.5, font="Helvetica-Bold")
        v.text((Lo + gx1) / 2, gy0 + (gy1 - gy0) * 0.25 - 14, f"{g['sq']:.1f} sq", size=6.2)
        v.dim((gx0, gy1), (gx1, gy1), +1, 30, fmt_ftin(gx1 - gx0) + " garage roof")
    v.rect(0, 0, Lo, Wo, w=1.2)
    v.rect(ov, ov, Lo - ov, Wo - ov, w=0.5, dash=([2.5, 2], 0))
    if r.get("style", "gable") == "hip":
        h = Wo / 2
        v.line(h, h, Lo - h, h, w=0.9)
        for (a, b, cc, dd) in [(0, 0, h, h), (0, Wo, h, h), (Lo, 0, Lo - h, h), (Lo, Wo, Lo - h, h)]:
            v.line(a, b, cc, dd, w=0.7)
    else:
        v.line(0, Wo / 2, Lo, Wo / 2, w=0.9)
    pitch = float(r.get("pitch", 6))
    for (yy, rot) in [(Wo * 0.25, 0), (Wo * 0.75, 0)]:
        v.text(Lo * 0.35, yy, f"{pitch:g}:12", size=7, font="Helvetica-Bold")
    v.dim((0, Wo), (Lo, Wo), +1, 30, fmt_ftin(Lo) + " incl. overhang")
    v.dim((0, 0), (0, Wo), -1, 30, fmt_ftin(Wo) + " incl. overhang")
    v.dim((ov, 0), (Lo - ov, 0), -1, 18, fmt_ftin(L) + " walls")
    v.dim((Lo, ov), (Lo, Wo - ov), +1, 18, fmt_ftin(Wd) + " walls")
    if r.get("style") == "hip" and info["ridge"] > 0:
        v.dim((Wo / 2, Wo / 2), (Lo - Wo / 2, Wo / 2), +1, 10, fmt_ftin(info["ridge"]) + " ridge")
    view_title(c, FIELD_X0 + M, FIELD_Y0 + 22, num, sheet_no, "Roof plan", label, "outside of overhang; walls dashed")
    scale_bar(c, FIELD_X1 - M - 4 * s * PT - 6, FIELD_Y0 + 14, s)
    # key quantities table (codes match the takeoff and the estimate)
    wpct = round((info["waste"] - 1) * 100)
    rows = [("", "Plan area incl. overhang", f"{info['Lo'] * info['Wo'] / 144:,.0f}", "sf", f"{fmt_ftin(Lo)} x {fmt_ftin(Wo)}"),
            ("", "Slope factor", f"{info['slope_factor']:.3f}", "", f"{pitch:g}:12 pitch"),
            ("", "Roof surface area", f"{info['roof_sf']:,.0f}", "sf", "plan area x slope factor"),
            ("SHINGLE", f"Shingles incl. {wpct}% waste", f"{info['sq'] * info['waste']:,.2f}", "sq", f"{info['sq']:.2f} sq x {info['waste']:.2f} ({r.get('style', 'gable')} waste factor)"),
            ("RIDGECAP", "Ridge + hip cap", f"{info['ridge'] / 12 + info['hips_lf']:,.1f}", "lf", f"ridge {info['ridge']/12:.1f} + hips {info['hips_lf']:.1f}"),
            ("DRIP", "Drip edge (eaves + rakes)", f"{info['eave_lf'] + info['rake_lf']:,.1f}", "lf", f"eaves {info['eave_lf']:.1f} + rakes {info['rake_lf']:.1f}")]
    if g:
        rows = [(cd, d_ + (" (house)" if cd in ("", "SHINGLE") and "Slope" not in d_ else ""), q, u, h) for cd, d_, q, u, h in rows]
        rows += [("SHINGLE", "Garage roof shingles incl. 10% waste", f"{g['sq'] * 1.10:,.2f}", "sq", f"{fmt_ftin(g['Lo'])} x {fmt_ftin(g['Wo'])} x {g['slope_factor']:.3f} / 100 x 1.10"),
                 ("GTRUSS", "Garage roof trusses @ 24in", f"{g['trusses']}", "ea", f"{fmt_ftin(g['Lw'])} / 24in + 1"),
                 ("WALLFLASH", "Step + counter flashing at house wall", f"{g['wall_flash_lf']:,.1f}", "lf", "both garage slopes where they meet the house")]
    draw_table(c, FIELD_X0 + M, FIELD_Y0 + 104 + (27 if g else 0), [58, 160, 48, 26, 220], ["CODE", "KEY QUANTITY", "QTY", "UNIT", "HOW MEASURED"], rows, size=6.4, lead=9, right=(2,))
    return v, s

TAGS = {"pass": "OK", "warn": "CHECK", "fail": "FIX", "flag": "ENGINEER"}

def cover_sheet(c, project, checks, notes, ai_log, sheets):
    x = FIELD_X0 + M; y = FIELD_Y1 - M
    c.setFont("Helvetica-Bold", 12); c.setFillColor(INK); c.drawString(x, y, project.meta["name"].upper()); y -= 13
    c.setFont("Helvetica", 7); c.drawString(x, y, f"{project.meta['client']} \u00b7 {project.meta['address']}"); y -= 9
    from .trades import juris
    J = juris(project)
    c.setFillColor(DARK); c.drawString(x, y, f"Jurisdiction: {project.meta['jurisdiction']} \u00b7 code basis: {J['code']} (stair riser max {fmt_in(J['riser_max'])})"); y -= 16
    colw = (FIELD_X1 - FIELD_X0 - 2 * M - 14) / 2
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 8.5); c.drawString(x, y, "GENERAL NOTES"); c.drawString(x + colw + 14, y, "DESIGN CHECKS")
    c.setFont("Helvetica-Oblique", 6.0); c.setFillColor(DARK); c.drawString(x + colw + 14, y - 8, "A design aid, not a code review. The building department has the final say.")
    y0 = y - 12
    wrap_block(c, x, y0, colw, notes, size=6.6, lead=7.8, numbered=True)
    yy = y0 - 10
    for i, ch in enumerate(checks):
        if yy < FIELD_Y0 + 70:
            c.setFont("Helvetica-Bold", 6.6); c.setFillColor(INK)
            c.drawString(x + colw + 14, yy, f"Continued on sheet G-1.1: {len(checks) - i} more check(s).")
            return i
        c.setFont("Helvetica-Bold", 6.2); c.setFillColor(ACCENT if ch["level"] == "pass" else INK)
        c.drawString(x + colw + 14, yy, TAGS[ch["level"]]); c.setFillColor(INK)
        yy = wrap_block(c, x + colw + 14 + 40, yy, colw - 40, [ch["text"] + (f" ({ch['ref']})" if ch["ref"] else "")], size=6.4, lead=7.6)
    return None

def cover_overflow(project, checks, notes):
    """Dry-run the cover on a scratch canvas; index of the first check that did not fit, or None."""
    import io
    from reportlab.pdfgen import canvas as _rl
    return cover_sheet(_rl.Canvas(io.BytesIO(), pagesize=(PAGE_W, PAGE_H)), project, checks, notes, None, [])

def cover_continued(c, project, checks, start):
    x = FIELD_X0 + M; y = FIELD_Y1 - M
    c.setFont("Helvetica-Bold", 8.5); c.setFillColor(INK); c.drawString(x, y, "DESIGN CHECKS (CONTINUED FROM G-1)")
    c.setFont("Helvetica-Oblique", 6.0); c.setFillColor(DARK); c.drawString(x + 190, y, "A design aid, not a code review. The building department has the final say.")
    colw = (FIELD_X1 - FIELD_X0 - 2 * M - 14) / 2
    col, yy = 0, y - 14
    for ch in checks[start:]:
        if yy < FIELD_Y0 + 30:
            if col == 1: break
            col, yy = 1, y - 14
        cx = x + col * (colw + 14)
        c.setFont("Helvetica-Bold", 6.2); c.setFillColor(ACCENT if ch["level"] == "pass" else INK); c.drawString(cx, yy, TAGS[ch["level"]]); c.setFillColor(INK)
        yy = wrap_block(c, cx + 40, yy, colw - 40, [ch["text"] + (f" ({ch['ref']})" if ch["ref"] else "")], size=6.4, lead=7.6)

def takeoff_sheet(c, takeoff, r=None):
    x = FIELD_X0 + M; y = FIELD_Y1 - M
    c.setFont("Helvetica-Bold", 8.5); c.setFillColor(INK); c.drawString(x, y, "KEY QUANTITIES")
    c.setFont("Helvetica-Oblique", 6.4); c.setFillColor(DARK)
    c.drawString(x + 80, y, "Measured from the drawing model. Item codes match the estimate. Verify on site before ordering.")
    full = len(takeoff)
    if r and r["project"].trade == "house":
        KEY = ("EXCAV", "FTG", "FWALL", "SLABH", "SLABG", "EXTWALL", "INTWALL", "HEADER", "SHEATH", "TRUSS", "GTRUSS", "SHINGLE", "WIN", "ENTRY",
               "OHDOOR", "SIDING", "INSWALL", "INSATTIC", "DRYWALL", "INTDOOR", "CABBASE", "CABUP", "QUARTZ", "FLOORLVP", "TILEFLR", "PAINT", "PLROUGH",
               "PLSET", "TUBSHWR", "RECEPT", "SWITCH", "LIGHT", "DEDCKT", "FURNACE", "DUCT", "DRIVEWAY")
        takeoff = [t for t in takeoff if t["code"] in KEY]
        c.setFont("Helvetica-Bold", 6.6); c.setFillColor(INK)
        c.drawString(x, FIELD_Y0 + 10, f"Key quantities only ({len(takeoff)} of {full} lines). The full takeoff by trade, with waste and how each item was measured, is the separate Takeoff PDF.")
    rows = [(t["code"], t["desc"], f"{t['qty']:,.2f}", t["unit"], t["basis"]) for t in takeoff if t["qty"] > 0]
    draw_table(c, x, y - 16, [62, 210, 50, 32, FIELD_X1 - M - x - 354], ["CODE", "ITEM", "QTY", "UNIT", "HOW MEASURED"], rows, right=(2,))
