"""Plan-space rectangles for fixtures, cabinets and door swings (one source for drawing + checks)."""
from .geometry import side_interval

def fixture_rects(project):
    out = []
    k = project.kitchen or {}
    for i, run in enumerate(k.get("base_runs", [])):
        e = side_interval(project, run["room"], run["side"]); a, b = e.lo + run["offset"], e.lo + run["offset"] + run["length"]
        f2 = e.face - e.normal * 24   # cabinet box depth (counter overhang ignored for clashes)
        out.append((f"base run {i+1}", _r(e, a, b, e.face, f2)))
    isl = k.get("island")
    if isl:
        room = next(r for r in project.rooms if r.id == isl["room"])
        x0 = min(q[0] for q in room.poly) + isl["x"]; y0 = min(q[1] for q in room.poly) + isl["y"]
        out.append(("island", (x0, y0, x0 + isl["w"], y0 + isl["d"])))
    for b in (getattr(project, "baths", None) or ([project.bath] if (project.bath or {}).get("room") else [])):
      if b.get("room"):
        room = next(r for r in project.rooms if r.id == b["room"])
        xs = [q[0] for q in room.poly]; ys = [q[1] for q in room.poly]
        for f in b.get("fixtures", []):
            t = f.get("type")
            if t == "toilet":
                e = side_interval(project, room.id, f["side"]); c = e.lo + f["offset"]
                out.append(("toilet", _r(e, c - 10, c + 10, e.face, e.face - e.normal * 28)))
            elif t == "vanity":
                e = side_interval(project, room.id, f["side"]); a = e.lo + f["offset"]
                out.append(("vanity", _r(e, a, a + f["width"], e.face, e.face - e.normal * (f.get("depth") or 21))))
            elif t in ("shower", "tub"):
                w, d = f["width"], f["depth"]; corner = f.get("corner", "NE")
                sx = max(xs) - w if "E" in corner else min(xs); sy = max(ys) - d if "N" in corner else min(ys)
                out.append((t, (sx, sy, sx + w, sy + d)))
    return out

def swing_rects(project):
    out = []
    for o in project.openings:
        if o.kind != "door":
            continue
        e = side_interval(project, o.room, o.side)
        a = e.lo + o.offset
        out.append((o, _r(e, a, a + o.width, e.face, e.face - e.normal * o.width)))
    return out

def _r(e, a, b, f1, f2):
    if e.axis == "h":
        return (min(a, b), min(f1, f2), max(a, b), max(f1, f2))
    return (min(f1, f2), min(a, b), max(f1, f2), max(a, b))

def overlap(r1, r2, tol=0.5):
    return r1[0] < r2[2] - tol and r2[0] < r1[2] - tol and r1[1] < r2[3] - tol and r2[1] < r1[3] - tol
