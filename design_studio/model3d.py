"""3D model from the SAME derived model the plans and quote use (rooms -> wall pieces -> openings).

Every element carries: trade layer, type, name, quote code (only if that code is in this job's
takeoff), info, and phase (existing / new / removed). MEP routing is SCHEMATIC design intent:
not engineered, not sized, not a substitute for the trade's own layout.
Units: model inches, x east, y north, z up. Export converts to glTF metres, Y-up.
"""
import json, math, struct, base64
from .model import poly_area
from .units import fmt_ftin
from .items import fixture_rects
from .geometry import side_interval
from .asbuilt import plan_y_down

TRADES = ["Architecture", "Framing", "Concrete", "Roofing", "Electrical", "Plumbing", "HVAC", "Finishes"]
SCHEMATIC = "Schematic design intent only: not engineered or sized; final routing by the licensed trade."
COL = {"wall": (0.93, 0.92, 0.88), "ext": (0.86, 0.84, 0.80), "removed": (0.85, 0.15, 0.12), "stud": (0.86, 0.69, 0.45),
       "header": (0.72, 0.52, 0.30), "beam": (0.62, 0.40, 0.20), "slab": (0.70, 0.70, 0.70), "roof": (0.33, 0.35, 0.40),
       "truss": (0.80, 0.62, 0.38), "glass": (0.55, 0.78, 0.95), "door": (0.55, 0.42, 0.30), "elec": (0.95, 0.75, 0.10),
       "wire": (0.85, 0.10, 0.10), "fix": (0.97, 0.97, 0.97), "cold": (0.15, 0.40, 0.95), "hot": (0.95, 0.25, 0.20),
       "dwv": (0.35, 0.35, 0.35), "hvac": (0.55, 0.60, 0.65), "duct": (0.70, 0.75, 0.80), "reg": (0.25, 0.30, 0.35),
       "lvp": (0.72, 0.58, 0.42), "tile": (0.82, 0.84, 0.86), "cab": (0.12, 0.24, 0.42), "quartz": (0.94, 0.93, 0.90),
       "splash": (0.80, 0.86, 0.90), "deck": (0.55, 0.42, 0.32), "guard": (0.15, 0.15, 0.15), "concrete": (0.66, 0.66, 0.64),
       "stair": (0.45, 0.32, 0.22), "screen": (0.62, 0.78, 0.74), "chimney": (0.42, 0.26, 0.22), "trim": (0.78, 0.76, 0.70)}

# --------------------------------------------------------------------------- geometry helpers
def box_tris(x0, y0, z0, x1, y1, z1):
    x0, x1 = sorted((x0, x1)); y0, y1 = sorted((y0, y1)); z0, z1 = sorted((z0, z1))
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    return _hexa(v)

def _hexa(v):
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return [(v[a], v[b], v[c]) for a, b, c in f]

def member_tris(p0, p1, w, h):
    """Oriented rectangular member from p0 to p1 (centre line), width w (horizontal), depth h."""
    dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    L = math.sqrt(dx * dx + dy * dy + dz * dz) or 1e-9
    a = (dx / L, dy / L, dz / L)
    up = (0, 0, 1) if abs(a[2]) < 0.95 else (1, 0, 0)
    s = _norm(_cross(a, up)); u = _cross(s, a)
    pts = []
    for P in (p0, p1):
        for (i, j) in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            pts.append(tuple(P[k] + s[k] * i * w / 2 + u[k] * j * h / 2 for k in range(3)))
    v = [pts[0], pts[1], pts[2], pts[3], pts[4], pts[5], pts[6], pts[7]]
    return [(v[a_], v[b_], v[c_]) for a_, b_, c_ in [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6), (0, 4, 5), (0, 5, 1), (1, 5, 6), (1, 6, 2), (2, 6, 7), (2, 7, 3), (3, 7, 4), (3, 4, 0)]]

def _cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def _norm(a):
    L = math.sqrt(sum(x * x for x in a)) or 1e-9
    return tuple(x / L for x in a)

class Model3D:
    def __init__(self, name):
        self.name = name; self.elements = []; self.issues = []
        self.y_down = False   # plan +y drawn downward (genome as-builts): the GLB mirrors to match the plan
    def add(self, trade, typ, name, color, tris=None, lines=None, code=None, phase="new", info=None, schematic=False, opacity=1.0):
        e = {"id": f"E{len(self.elements)+1}", "trade": trade, "type": typ, "name": name, "code": code, "phase": phase,
             "color": color, "tris": tris or [], "lines": lines or [], "info": info or {}, "schematic": schematic, "opacity": opacity}
        if schematic: e["info"]["note"] = SCHEMATIC
        self.elements.append(e); return e
    def bbox(self, pred=lambda e: True):
        pts = [p for e in self.elements if pred(e) for t in e["tris"] for p in t] + [p for e in self.elements if pred(e) for ln in e["lines"] for p in ln]
        if not pts: return None
        return tuple(min(p[i] for p in pts) for i in range(3)) + tuple(max(p[i] for p in pts) for i in range(3))

# --------------------------------------------------------------------------- build
def build(r):
    p = r["project"]; pieces = r["pieces"]; codes = {t["code"] for t in r["takeoff"] if t["qty"]}
    m = Model3D(p.meta["name"])
    m.y_down = plan_y_down(p.raw)
    C = lambda code: code if code in codes else None
    remodel = p.trade in ("kitchen", "bath")
    # A story id means the rooms are stacked: each keeps its own ceiling and floor height.
    # Projects with no story (the ranch, a kitchen) keep the single wall height they had.
    multi = any(getattr(rm, "story", "") for rm in p.rooms)
    wall_h = r["info"].get("wall_h") if p.trade == "house" else None
    ceil = {rm.id: (rm.ceiling if multi else (wall_h or rm.ceiling)) for rm in p.rooms}
    if p.rooms:
        _walls(m, p, pieces, ceil, remodel, C)
        _floors(m, p, C, remodel)
        _fittings(m, p, C)
        _framing(m, p, pieces, ceil, remodel, C)
        _items(m, p, C)
        _mep(m, p, pieces, ceil, r, C, remodel)
    if p.trade == "house":
        _house_extra(m, p, pieces, r, C)
    if p.trade == "roof":
        _roof(m, p, r["info"], 96.0, 0, 0, C, existing_walls=True)
    if p.trade == "deck":
        _deck(m, p, r["info"], C)
    m.issues += _issues(p, r)
    return m

def _floor_z(p, rid):
    for rm in p.rooms:
        if rm.id == rid:
            return float(getattr(rm, "floor_z", 0.0) or 0.0)
    return 0.0

def _span(p, refs, ceil):
    """Absolute z of a wall: from the lowest finish floor it touches to the highest ceiling."""
    ids = [rf[0] for rf in refs]
    z0 = min(_floor_z(p, rid) for rid in ids)
    z1 = max(_floor_z(p, rid) + float(ceil[rid]) for rid in ids)
    if z1 < z0 + 1:
        z1 = z0 + 1
    return z0, z1

def _opening_z(p, opening):
    """Sill and head in absolute inches. A door sill is the finish floor of its room."""
    base = _floor_z(p, opening.room)
    sill = base + (opening.sill if opening.kind == "window" else 0.0)
    return sill, sill + opening.height

def _piece_limits(p, pc, ceil, pieces):
    """Wall top and bottom. Surveyed shell walls can run past the room ceiling (brick above a porch roof)."""
    z0, z1 = _span(p, pc.refs, ceil)
    match = None
    for shell in p.raw.get("shell_walls") or []:
        if shell.get("axis") != pc.axis:
            continue
        face = float(shell.get("face") or 0)
        thick = float(shell.get("t") or 0)
        if abs(face - pc.center) > max(pc.t, thick) / 2 + 3:
            continue
        if min(pc.hi, float(shell["hi"])) - max(pc.lo, float(shell["lo"])) < 12:
            continue
        if match is None or float(shell["z1"]) > float(match["z1"]):
            match = shell
    if match:
        above = []
        for other in pieces:
            if other is pc or other.axis != pc.axis or abs(other.center - pc.center) > 4:
                continue
            if min(pc.hi, other.hi) - max(pc.lo, other.lo) < 12:
                continue
            other_z = min(_floor_z(p, ref[0]) for ref in other.refs)
            if other_z > z0 + 12:
                above.append(other_z)
        cap = min(above) if above else float(match["z1"])
        z0 = min(z0, float(match["z0"]))
        z1 = max(z1, min(float(match["z1"]), cap))
    for (opening, _lo, _hi) in pc.openings:
        _sill, head = _opening_z(p, opening)
        if head > z1:
            z1 = head
    return z0, z1

def _walls(m, p, pieces, ceil, remodel, C):
    for pc in pieces:
        z0, z1 = _piece_limits(p, pc, ceil, pieces)
        H = z1 - z0
        a0, a1 = pc.lo - pc.ext_lo, pc.hi + pc.ext_hi
        c0, c1 = pc.center - pc.t / 2, pc.center + pc.t / 2
        cuts = sorted([(lo, hi, o) for (o, lo, hi) in pc.openings], key=lambda q: q[0])
        rem = sorted(pc.removed)
        R = lambda u0, u1, z0, z1: box_tris(u0, c0, z0, u1, c1, z1) if pc.axis == "h" else box_tris(c0, u0, z0, c1, u1, z1)
        tris, ghost = [], []
        edges = [a0] + [x for (lo, hi, _o) in cuts for x in (lo, hi)] + [x for (lo, hi) in rem for x in (lo, hi)] + [a1]
        edges = sorted(set(edges))
        for u0, u1 in zip(edges, edges[1:]):
            mid = (u0 + u1) / 2
            if any(lo - 0.01 <= mid <= hi + 0.01 for (lo, hi) in rem):
                ghost += R(u0, u1, z0, z1); continue
            op = next((o for (lo, hi, o) in cuts if lo - 0.01 <= mid <= hi + 0.01), None)
            if op is None: tris += R(u0, u1, z0, z1)
            else:
                sill, head = _opening_z(p, op)
                if sill > z0 + 0.01: tris += R(u0, u1, z0, sill)
                if head < z1 - 0.01: tris += R(u0, u1, head, z1)
        kind = "exterior" if pc.exterior else "interior"
        m.add("Architecture", "wall", f"Wall {pc.id} ({kind}, {fmt_ftin(pc.t)} thick, {fmt_ftin(H)} high)", COL["ext" if pc.exterior else "wall"], tris,
              phase="existing" if remodel else "new", info={"wall": pc.id, "length": fmt_ftin(a1 - a0), "thickness": fmt_ftin(pc.t), "height": fmt_ftin(H), "bearing": pc.bearing},
              code=C("EXTWALL" if pc.exterior else "INTWALL"))
        if ghost:
            span = sum(hi - lo for lo, hi in rem)
            m.add("Architecture", "wall-removed", f"Wall {pc.id}: {fmt_ftin(span)} to remove (bearing: {pc.bearing})", COL["removed"], ghost,
                  phase="removed", info={"wall": pc.id, "removed": fmt_ftin(span)}, code=C("DEMOWALL"))
        for (lo, hi, o) in cuts:
            sill, head = _opening_z(p, o)
            mid_c = pc.center
            if o.kind == "window":
                t = box_tris(lo, mid_c - 0.5, sill, hi, mid_c + 0.5, head) if pc.axis == "h" else box_tris(mid_c - 0.5, lo, sill, mid_c + 0.5, hi, head)
                m.add("Architecture", "window", f"Window {fmt_ftin(o.width)} x {fmt_ftin(o.height)}, sill {fmt_ftin(sill)}" + (f" ({o.label})" if o.label else ""), COL["glass"], t,
                      phase="new" if o.status == "new" else "existing", code=C("WIN"), opacity=0.45, info={"room": o.room, "side": o.side, "offset": fmt_ftin(o.offset), "lo": round(lo, 2), "hi": round(hi, 2)})
            elif o.kind == "door":
                base = _floor_z(p, o.room)
                t = box_tris(lo, mid_c - 0.9, base, hi, mid_c + 0.9, base + o.height) if pc.axis == "h" else box_tris(mid_c - 0.9, lo, base, mid_c + 0.9, hi, base + o.height)
                gid = (p.raw.get("house") or {}).get("garage") if p.trade == "house" else None
                if o.width >= 120: code = C("OHDOOR")
                elif pc.exterior: code = C("EXTDOOR") or (C("PATIO") if o.width >= 60 else C("GARSVC") if gid and o.room == gid else C("ENTRY"))
                else: code = (C("FIREDOOR") if "garage" in (o.label or "").lower() else None) or C("INTDOOR")
                m.add("Architecture", "door", f"Door {fmt_ftin(o.width)} x {fmt_ftin(o.height)}" + (f" ({o.label})" if o.label else ""), COL["door"], t,
                      phase="new" if o.status == "new" else "existing", code=code, info={"room": o.room, "side": o.side, "lo": round(lo, 2), "hi": round(hi, 2)})

def _poly_prism(poly, z0, z1):
    """Extrude a room outline, notch and all. A rectangle's box is the same as the old floor plate."""
    pts = [(float(x), float(y)) for x, y in poly]
    if len(pts) < 3:
        return []
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if area < 0:
        pts.reverse()
    ears = _ears(pts)
    if not ears:
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        return box_tris(min(xs), min(ys), z0, max(xs), max(ys), z1)
    out = []
    for a, b, c in ears:
        out.append([(a[0], a[1], z0), (b[0], b[1], z0), (c[0], c[1], z0)])
        out.append([(a[0], a[1], z1), (c[0], c[1], z1), (b[0], b[1], z1)])
    return out

def _ears(pts):
    idx = list(range(len(pts)))
    out = []
    guard = 0
    while len(idx) > 3 and guard < 800:
        guard += 1
        n = len(idx)
        clipped = False
        for i in range(n):
            i0, i1, i2 = idx[(i - 1) % n], idx[i], idx[(i + 1) % n]
            a, b, c = pts[i0], pts[i1], pts[i2]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            if cross <= 1e-4:
                continue
            if any(_in_tri(pts[idx[j]], a, b, c) for j in range(n) if idx[j] not in (i0, i1, i2)):
                continue
            out.append((a, b, c))
            del idx[i]
            clipped = True
            break
        if not clipped:
            return []
    if len(idx) == 3:
        out.append((pts[idx[0]], pts[idx[1]], pts[idx[2]]))
    return out

def _in_tri(p, a, b, c):
    def side(u, v, w):
        return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])
    d1, d2, d3 = side(a, b, p), side(b, c, p), side(c, a, p)
    return (d1 > 1e-4 and d2 > 1e-4 and d3 > 1e-4) or (d1 < -1e-4 and d2 < -1e-4 and d3 < -1e-4)

def _floors(m, p, C, remodel):
    wet = lambda rm: any(k in rm.name.lower() for k in ("bath", "laundry"))
    for rm in p.rooms:
        xs = [q[0] for q in rm.poly]; ys = [q[1] for q in rm.poly]
        if "garage" in rm.name.lower():
            continue
        code = C("TILEFLR") if wet(rm) else C("FLOORLVP")
        if remodel and code is None: continue
        z = _floor_z(p, rm.id)
        tris = _poly_prism(rm.poly, z, z + 0.5)
        m.add("Finishes", "floor", f"{rm.name} floor ({'tile' if wet(rm) else 'LVP'}), {poly_area(rm.poly)/144:.0f} sf", COL["tile" if wet(rm) else "lvp"],
              tris, code=code, info={"room": rm.id, "w": fmt_ftin(max(xs) - min(xs)), "d": fmt_ftin(max(ys) - min(ys)), "x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys)})

def _framing(m, p, pieces, ceil, remodel, C):
    for pc in pieces:
        z0, z1 = _piece_limits(p, pc, ceil, pieces)
        H = z1 - z0
        a0, a1 = pc.lo - pc.ext_lo, pc.hi + pc.ext_hi
        sd = pc.t - 1.0                   # stud depth: wall less 1/2in drywall each face (2x4 = 3.5, 2x6 = 5.5)
        c0 = pc.center - sd / 2; c1 = pc.center + sd / 2
        B = lambda u0, u1, z0, z1: box_tris(u0, c0, z0, u1, c1, z1) if pc.axis == "h" else box_tris(c0, u0, z0, c1, u1, z1)
        rem = list(pc.removed); cuts = [(lo, hi, o) for (o, lo, hi) in pc.openings]
        tris, rtris, hdr = [], [], []
        tris += B(a0, a1, z0, z0 + 1.5) + B(a0, a1, z1 - 3, z1)          # bottom plate, double top plate
        n = 0; u = a0
        while u <= a1 - 1.5 + 0.01:
            mid = u + 0.75
            if any(lo - 0.01 <= mid <= hi + 0.01 for lo, hi in rem): rtris += B(u, u + 1.5, z0 + 1.5, z1 - 3)
            elif not any(lo - 1.5 < mid < hi + 1.5 for lo, hi, _o in cuts): tris += B(u, u + 1.5, z0 + 1.5, z1 - 3); n += 1
            u += 16
        tris += B(a1 - 1.5, a1, z0 + 1.5, z1 - 3); n += 1
        for lo, hi, o in cuts:
            sill, head = _opening_z(p, o)
            tris += B(lo - 3, lo - 1.5, z0 + 1.5, z1 - 3) + B(hi + 1.5, hi + 3, z0 + 1.5, z1 - 3)          # king studs
            tris += B(lo - 1.5, lo, z0 + 1.5, head) + B(hi, hi + 1.5, z0 + 1.5, head)                    # jack studs
            if o.kind == "window": tris += B(lo, hi, sill - 1.5, sill)                     # rough sill
            hdr += B(lo - 1.5, hi + 1.5, head, head + 11.25)
            n += 4
        m.add("Framing", "wall-framing", f"Wall {pc.id} framing: 2x{6 if pc.t > 5.5 else 4} studs @ 16\" o.c., plates", COL["stud"], tris,
              phase="existing" if remodel else "new", code=C("EXTWALL" if pc.exterior else "INTWALL"),
              info={"wall": pc.id, "studs": n, "stud": f"2x{6 if pc.t > 5.5 else 4}", "spacing": "16in o.c.", "plates": "1 bottom + 2 top"})
        if hdr:
            m.add("Framing", "header", f"Headers in wall {pc.id} ({len(cuts)})", COL["header"], hdr, phase="new", code=None,
                  info={"size": "per RCO Table R602.7(1) or PE (not sized in this tool)", "count": len(cuts)})
        if rtris:
            m.add("Framing", "framing-removed", f"Wall {pc.id} studs to remove", COL["removed"], rtris, phase="removed", code=C("DEMOWALL"))
        for lo, hi in rem:
            bt = B(lo - 12, hi + 12, H - 11.25, H) if True else []
            m.add("Framing", "beam", f"New flush beam over {fmt_ftin(hi - lo)} opening in {pc.id} (size by Ohio PE)", COL["beam"], bt, phase="new", code=C("BEAM"),
                  info={"span": fmt_ftin(hi - lo), "bearing": "12in each end (assumed)", "size": "by PE", "posts": "by PE"})

def _items(m, p, C):
    k = p.kitchen or {}
    for name, (x0, y0, x1, y1) in fixture_rects(p):
        if name.startswith("base run"):
            m.add("Finishes", "cabinet-base", f"Base cabinets, {name}", COL["cab"], box_tris(x0, y0, 0.5, x1, y1, 34.5), code=C("CABBASE"), info={"length": fmt_ftin(max(x1 - x0, y1 - y0)), "height": "34-1/2in", "depth": "24in"})
            m.add("Finishes", "countertop", f"Quartz top, {name}", COL["quartz"], box_tris(x0, y0, 34.5, x1, y1, 36), code=C("QUARTZ"), info={"thickness": "1-1/2in (3 cm assumed)"})
        elif name == "island":
            m.add("Finishes", "cabinet-island", "Island cabinets", COL["cab"], box_tris(x0, y0, 0.5, x1, y1, 34.5), code=C("CABISL"), info={"w": fmt_ftin(x1 - x0), "d": fmt_ftin(y1 - y0)})
            m.add("Finishes", "countertop", "Island quartz top", COL["quartz"], box_tris(x0 - 1, y0 - 1, 34.5, x1 + 1, y1 + 1, 36), code=C("QUARTZ"))
        elif name == "toilet":
            m.add("Plumbing", "fixture", "Toilet", COL["fix"], box_tris(x0, y0, 0.5, x1, y1, 30), code=C("TOILET") or C("PLSET") or C("PLUMBFIX"), info={"rough": "12in from finished wall (typical)"})
        elif name == "vanity":
            m.add("Plumbing", "fixture", "Vanity with top", COL["fix"], box_tris(x0, y0, 0.5, x1, y1, 34), code=C("VANITY") or C("PLUMBFIX"))
        elif name == "tub":
            m.add("Plumbing", "fixture", "Tub/shower 60x30", COL["fix"], box_tris(x0, y0, 0.5, x1, y1, 18), code=C("TUBSHWR") or C("PLUMBFIX"), info={"size": f"{fmt_ftin(x1 - x0)} x {fmt_ftin(y1 - y0)}"})
            m.add("Finishes", "tile", "Tub surround tile to 84in", COL["tile"], box_tris(x0, y1 - 0.5, 18, x1, y1, 84), code=C("TILEWALL"))
        elif name == "shower":
            m.add("Plumbing", "fixture", "Shower", COL["fix"], box_tris(x0, y0, 0.5, x1, y1, 4), code=C("VALVE") or C("PLUMBFIX"))
            m.add("Finishes", "tile", "Shower wall tile to 84in", COL["tile"], box_tris(x0, y1 - 0.5, 4, x1, y1, 84) + box_tris(x1 - 0.5, y0, 4, x1, y1, 84), code=C("TILEWALL"))
    for i, run in enumerate(k.get("upper_runs", [])):
        e = side_interval(p, run["room"], run["side"]); a, b = e.lo + run["offset"], e.lo + run["offset"] + run["length"]
        f2 = e.face - e.normal * 12
        x0, y0, x1, y1 = (min(a, b), min(e.face, f2), max(a, b), max(e.face, f2)) if e.axis == "h" else (min(e.face, f2), min(a, b), max(e.face, f2), max(a, b))
        m.add("Finishes", "cabinet-upper", f"Upper cabinets, run {i+1}", COL["cab"], box_tris(x0, y0, 54, x1, y1, 84), code=C("CABUP"), info={"length": fmt_ftin(run["length"]), "bottom": "54in AFF"})
    for i, run in enumerate(k.get("base_runs", [])):
        e = side_interval(p, run["room"], run["side"]); a, b = e.lo + run["offset"], e.lo + run["offset"] + run["length"]
        f2 = e.face - e.normal * 0.5
        t = box_tris(a, min(e.face, f2), 36, b, max(e.face, f2), 54) if e.axis == "h" else box_tris(min(e.face, f2), a, 36, max(e.face, f2), b, 54)
        m.add("Finishes", "backsplash", f"Tile backsplash, run {i+1}", COL["splash"], t, code=C("SPLASH"))

def _sink(p):
    """Sink centre (x, y, wall normal). Not in the model: assumed centred on a window over the first base run, else run centre."""
    k = p.kitchen or {}
    if not k.get("base_runs"): return None
    sk = k.get("sink") or {}
    run = k["base_runs"][int(sk.get("run", 0))]; e = side_interval(p, run["room"], run["side"])
    a, b = e.lo + run["offset"], e.lo + run["offset"] + run["length"]
    c = (a + b) / 2
    if sk.get("center") is not None:
        cc = float(sk["center"])
        return (((a + cc, e.face - e.normal * 12) if e.axis == "h" else (e.face - e.normal * 12, a + cc)), e)
    for o in p.openings:
        if o.room == run["room"] and o.side == run["side"] and o.kind == "window":
            w0, w1 = e.lo + o.offset, e.lo + o.offset + o.width
            if a <= (w0 + w1) / 2 <= b: c = (w0 + w1) / 2
    face = e.face - e.normal * 12
    return ((c, face) if e.axis == "h" else (face, c)), e

def _mep(m, p, pieces, ceil, r, C, remodel):
    house = p.trade == "house"
    info = r["info"]
    # panel / supply / HVAC origin
    mech = next((rm for rm in p.rooms if "mech" in rm.name.lower()), None)
    if mech:
        xs = [q[0] for q in mech.poly]; ys = [q[1] for q in mech.poly]
        panel = (min(xs) + 2, (min(ys) + max(ys)) / 2, 60)
        m.add("Electrical", "panel", "200A panel (location by electrician)", COL["elec"], box_tris(min(xs), panel[1] - 7, 48, min(xs) + 4, panel[1] + 7, 78), code=C("ELECSVC"), schematic=True)
    else:
        door = next((o for o in p.openings if o.kind == "door"), None)
        e = side_interval(p, door.room, door.side) if door else None
        panel = ((e.lo + door.offset, e.face, 90) if e.axis == "h" else (e.face, e.lo + door.offset, 90)) if e else (0, 0, 90)
        m.issues.append("Existing panel location isn't in the model; wire runs end at a 'to existing panel' point at the first door.")
    # devices: receptacles (6-ft rule), counter receptacles, switches, lights
    from .house import receptacles
    rec = receptacles(p, pieces)
    wires = []
    k = p.kitchen or {}
    counter_pts = []
    for run in k.get("base_runs", []):
        e = side_interval(p, run["room"], run["side"]); a = e.lo + run["offset"]; L = run["length"]
        n = max(2, math.ceil(L / 48) + 1)
        for i in range(n):
            u = a + 12 + (L - 24) * i / (n - 1)
            counter_pts.append(((u, e.face - e.normal * 1) if e.axis == "h" else (e.face - e.normal * 1, u), 44))
    def dev(name, xy, z, code, typ="receptacle", info=None):
        x, y = xy
        m.add("Electrical", typ, name, COL["elec"], box_tris(x - 1.5, y - 1.5, z - 2, x + 1.5, y + 1.5, z + 2), code=code, info=info or {"height AFF": fmt_ftin(z)})
        wires.append([(x, y, z), (x, y, 92), (panel[0], y, 92), (panel[0], panel[1], 92), (panel[0], panel[1], panel[2])])
    for (xy, z) in counter_pts:
        dev("Countertop receptacle (GFCI)", xy, z, C("RECEPT") or C("GFCI"), info={"height AFF": "44in", "spacing": "no point on counter > 24in from a receptacle (NEC 210.52(C))"})
    if house:
        for (rid, axis, fixed, pos, inward, wet) in rec["pts"]:
            xy = (pos, fixed + inward * 1) if axis == "h" else (fixed + inward * 1, pos)
            dev(("GFCI receptacle" if wet else "Receptacle"), xy, 16, C("GFCI") if wet else C("RECEPT"), info={"height AFF": "16in", "rule": "6-ft rule, NEC 210.52(A)"})
    for o in p.openings:
        if o.kind != "door" or o.width >= 120: continue
        e = side_interval(p, o.room, o.side); u = e.lo + o.offset + o.width + 4
        xy = (u, e.face - e.normal * 1) if e.axis == "h" else (e.face - e.normal * 1, u)
        dev(f"Switch at door ({o.room})", xy, 48, C("SWITCH"), typ="switch", info={"height AFF": "48in", "note": "latch side assumed; swing side not checked"})
    if house and info.get("lights"):
        names = {rm.id: rm.name for rm in p.rooms}
        LP = [(rid, x, y, typ) for (rid, x, y, typ) in info["lights"]]
    else:
        LP = []
        for rm in p.rooms:
            xs = [q[0] for q in rm.poly]; ys = [q[1] for q in rm.poly]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            pts = [(cx, cy)] if not ("kitchen" in rm.name.lower() and p.trade in ("kitchen", "house")) else [(min(xs) + (max(xs) - min(xs)) * i / 3, min(ys) + (max(ys) - min(ys)) * j / 3) for i in (1, 2) for j in (1, 2)]
            LP += [(rm.id, x, y, "recessed / surface (to select)") for (x, y) in pts]
        names = {rm.id: rm.name for rm in p.rooms}
    for (rid, x, y, typ) in LP:
        H = ceil[rid]; zb = H - (18 if typ == "pendant" else 1.5)
        m.add("Electrical", "light", f"Ceiling light ({typ}), {names[rid]}", COL["elec"], box_tris(x - 3, y - 3, zb, x + 3, y + 3, H), code=C("LIGHT") or C("ELECWIRE"), info={"type": typ, "fixture": "by allowance" if C("LIGHTALW") else "to select"})
        wires.append([(x, y, H), (x, y, H + 4), (panel[0], y, H + 4), (panel[0], panel[1], H + 4)])
    if house:
        for rm in p.rooms:
            if rm.use == "bedroom" or rm.name.lower().startswith("hall"):
                xs = [q[0] for q in rm.poly]; ys = [q[1] for q in rm.poly]
                x, y = (min(xs) + max(xs)) / 2 + 24, (min(ys) + max(ys)) / 2
                m.add("Electrical", "alarm", f"Smoke alarm, {rm.name}" + (" + CO" if rm.name.lower().startswith("hall") else ""), COL["fix"], box_tris(x - 3, y - 3, ceil[rm.id] - 1.5, x + 3, y + 3, ceil[rm.id]), code=C("SMOKE"), info={"code": "RCO R314.3 / R315.2, interconnected"})
    m.add("Electrical", "wire-runs", f"Rough wire runs, schematic ({len(wires)} home runs drawn)", COL["wire"], lines=wires, code=C("ELECWIRE"), schematic=True, info={"runs": len(wires), "routing": "up to ceiling, square to the panel"})
    # plumbing
    sup, dwv, fx = [], [], []
    s = _sink(p)
    if s:
        (sx, sy), e = s
        m.add("Plumbing", "fixture", ("Kitchen sink" if (p.kitchen or {}).get("sink") else "Kitchen sink (location assumed: centred on window over run 1)"), COL["fix"], box_tris(sx - 15, sy - 9, 30, sx + 15, sy + 9, 36.2), code=C("SINKHOOK") or C("PLUMBFIX"),
              info={"note": "sink centre from intake (kitchen.sink)" if (p.kitchen or {}).get("sink") else "sink location is not in the intake; assumed", "scope": "excluded in the kitchen remodel scope" if p.trade == "kitchen" else ""})
        dx, dy = (30, 0) if e.axis == "h" else (0, 30)
        m.add("Plumbing", "fixture", "Dishwasher (next to sink)", COL["fix"], box_tris(sx + dx - 12, sy + dy - 12, 0.5, sx + dx + 12, sy + dy + 12, 34), code=C("DWHOOK") or C("PLUMBFIX"))
        fx.append((sx, sy, 18))
    for name, (x0, y0, x1, y1) in fixture_rects(p):
        if name in ("toilet", "vanity", "shower", "tub"): fx.append(((x0 + x1) / 2, (y0 + y1) / 2, 12 if name not in ("shower", "tub") else 2))
    lau = next((rm for rm in p.rooms if "laundry" in rm.name.lower()), None)
    if lau:
        xs = [q[0] for q in lau.poly]; ys = [q[1] for q in lau.poly]
        m.add("Plumbing", "fixture", "Washer box + dryer space", COL["fix"], box_tris(min(xs) + 3, max(ys) - 30, 0.5, min(xs) + 30, max(ys), 38), code=C("PLROUGH") or C("PLUMBFIX"))
        fx.append((min(xs) + 16, max(ys) - 4, 40))
    wh = None
    if mech:
        xs = [q[0] for q in mech.poly]; ys = [q[1] for q in mech.poly]
        wh = (max(xs) - 14, max(ys) - 14)
        m.add("Plumbing", "equipment", "Water heater, 50 gal", COL["fix"], box_tris(wh[0] - 11, wh[1] - 11, 0.5, wh[0] + 11, wh[1] + 11, 60), code=C("WH"))
    src = (wh[0], wh[1], 60) if wh else (fx[0][0], fx[0][1], -6) if fx else None
    if src:
        zt = 100 if house else -6   # slab house: PEX overhead in attic; remodel: from below/existing
        main_y = max((q[1] for rm in p.rooms for q in rm.poly), default=0) + 12   # building drain exits north wall (assumed)
        for (x, y, z) in fx:
            sup.append([(src[0], src[1], src[2]), (src[0], src[1], zt), (x, src[1], zt), (x, y, zt), (x, y, z + 6)])
            dwv.append([(x, y, z), (x, y, -12), (x, main_y, -12)])
        m.add("Plumbing", "supply", "Supply rough runs (hot + cold, schematic)", COL["cold"], lines=sup, code=C("PLROUGH") or C("PLUMBFIX"), schematic=True,
              info={"fixtures": len(fx), "routing": "overhead PEX in attic (slab house)" if house else "from existing supply below floor (verify)"})
        m.add("Plumbing", "dwv", "Drain/waste rough runs (schematic; vents not shown)", COL["dwv"], lines=dwv, code=C("PLROUGH") or C("PLUMBFIX"), schematic=True,
              info={"routing": "under slab to building drain at north wall (assumed)" if house else "to existing stack (location not in model)", "slope": "1/4in per ft (not modeled)"})
    # HVAC
    if mech:
        xs = [q[0] for q in mech.poly]; ys = [q[1] for q in mech.poly]
        fur = (min(xs) + 40, (min(ys) + max(ys)) / 2)
        m.add("HVAC", "equipment", "Furnace + AC coil (size by Manual J/S)", COL["hvac"], box_tris(fur[0] - 12, fur[1] - 15, 0.5, fur[0] + 12, fur[1] + 15, 60), code=C("FURNACE") or C("HVAC"), schematic=True)
        hall = next((rm for rm in p.rooms if rm.name.lower().startswith("hall")), None)
        H = ceil[hall.id] if hall else 96
        hy = ((min(q[1] for q in hall.poly) + max(q[1] for q in hall.poly)) / 2) if hall else fur[1]
        hx0 = min(q[0] for q in hall.poly) if hall else 0; hx1 = max(q[0] for rm in p.rooms if rm.id != info.get("gar") for q in rm.poly)
        m.add("HVAC", "duct", "Supply trunk in attic, 8x16 (schematic)", COL["duct"], box_tris(hx0, hy - 8, H + 4, hx1 - 60, hy + 8, H + 12), code=C("DUCT") or C("HVAC"), schematic=True)
        runs = []
        for rm in p.rooms:
            if rm.id in (info.get("gar"),) or rm is hall: continue
            xs = [q[0] for q in rm.poly]; ys = [q[1] for q in rm.poly]
            rx = (min(xs) + max(xs)) / 2; ry = min(ys) + 18 if rm.poly and min(ys) < 10 else max(ys) - 18
            m.add("HVAC", "register", f"Supply register, {rm.name}", COL["reg"], box_tris(rx - 6, ry - 3, ceil[rm.id] - 0.75, rx + 6, ry + 3, ceil[rm.id]), code=C("REGISTER") or C("HVAC"), schematic=True)
            runs.append([(rx, ry, ceil[rm.id]), (rx, ry, H + 8), (min(max(rx, hx0), hx1 - 60), hy, H + 8)])
        if hall:
            m.add("HVAC", "register", "Central return, hall", COL["reg"], box_tris(hx0 + 60, hy - 7, H - 0.75, hx0 + 84, hy + 7, H), code=C("REGISTER") or C("HVAC"), schematic=True)
        m.add("HVAC", "duct", f"Flex supply runs ({len(runs)}, schematic)", COL["duct"], lines=runs, code=C("DUCT") or C("HVAC"), schematic=True)
    else:
        for rm in p.rooms:
            xs = [q[0] for q in rm.poly]; ys = [q[1] for q in rm.poly]
            z = _floor_z(p, rm.id)
            m.add("HVAC", "register", f"Existing floor register, {rm.name} (verify; relocate if under cabinets)", COL["reg"], box_tris((min(xs) + max(xs)) / 2 - 6, min(ys) + 30, z + 0.5, (min(xs) + max(xs)) / 2 + 6, min(ys) + 34, z + 1.2), phase="existing", code=None, schematic=True)
        m.issues.append("Existing HVAC isn't in the intake; registers are placeholders and nothing HVAC is in the quote.")

def _fittings(m, p, C):
    """Stairs, railings, posts, screens, chimneys, trim, fixtures and the other surveyed boxes."""
    kind_color = {
        "stair": "stair", "railing": "guard", "post": "trim", "screen": "screen",
        "chimney": "chimney", "trim": "trim", "fixture": "fix", "equipment": "hvac",
        "furnishing": "cab", "other": "beam",
    }
    for item in p.raw.get("components") or []:
        color = COL[kind_color.get(item.get("kind"), "trim")]
        x, y = float(item["x"]), float(item["y"])
        w, d, h = float(item["w"]), float(item["d"]), float(item["h"])
        z = float(item["z"])
        if w < 0.2 or d < 0.2 or h < 0.2:
            continue
        m.add("Architecture", item.get("kind") or "component", item.get("name") or item.get("id") or "piece", color,
              box_tris(x, y, z, x + w, y + d, z + h), phase="existing",
              info={"id": item.get("id"), "kind": item.get("kind"), "story": item.get("story")})
    for slab in p.raw.get("slabs") or []:
        poly = slab.get("poly") or []
        if len(poly) < 3:
            continue
        top = float(slab.get("z") or 0)
        thick = float(slab.get("thickness") or 4)
        m.add("Concrete", "slab", slab.get("name") or slab.get("id") or "slab", COL["concrete"],
              _poly_prism(poly, top - thick, top), phase="existing",
              info={"id": slab.get("id"), "story": slab.get("story")})

def _explicit_roof_meshes(m, p, C):
    for roof in p.raw.get("roofs") or []:
        tris = _roof_plane(roof)
        if not tris:
            continue
        pitch = roof.get("pitch")
        m.add("Roofing", "roof", f"{roof.get('name') or roof.get('id')} ({pitch:g}:12 {roof.get('form')})", COL["roof"], tris,
              code=C("SHINGLE"), info={"id": roof.get("id"), "pitch": f"{pitch:g}:12", "form": roof.get("form"), "plate": roof.get("plate_z")})

def _roof_plane(roof):
    fp = [(float(x), float(y)) for x, y in (roof.get("footprint") or [])]
    if len(fp) < 3:
        return []
    area = sum(fp[i][0] * fp[(i + 1) % len(fp)][1] - fp[(i + 1) % len(fp)][0] * fp[i][1] for i in range(len(fp)))
    roles = list(roof.get("edges") or [])
    if area < 0:
        fp = [fp[0]] + list(reversed(fp[1:]))
        roles = ([roles[-1]] + list(reversed(roles[:-1]))) if roles else []
    n = len(fp)
    while len(roles) < n:
        roles.append("")
    ov = float(roof.get("overhang") or 0)
    rake = float(roof.get("rake_overhang") or 0)
    offsets = []
    for role in roles[:n]:
        if role == "eave":
            offsets.append(ov)
        elif role == "rake":
            offsets.append(rake)
        else:
            offsets.append(0.0)
    corners = _offset_polygon(fp, offsets)
    pitch = float(roof.get("pitch") or 0) / 12
    plate = float(roof.get("plate_z") or 0)
    form = roof.get("form") or "gable"
    eave_idxs = [i for i, role in enumerate(roles[:n]) if role in ("eave", "flush-eave")]
    if form == "shed" or len(eave_idxs) < 2:
        eave_i = roles[:n].index("eave") if "eave" in roles[:n] else 0
        heights = [plate + _inward_dist(corners[i], fp[eave_i], fp[(eave_i + 1) % n], fp) * pitch for i in range(n)]
    else:
        heights = []
        for point in corners:
            dist = min(_inward_dist(point, fp[i], fp[(i + 1) % n], fp) for i in eave_idxs)
            heights.append(plate + dist * pitch)
    # two-sided fan from the first corner
    tris = []
    for i in range(1, n - 1):
        a, b, c = 0, i, i + 1
        pa = (corners[a][0], corners[a][1], heights[a])
        pb = (corners[b][0], corners[b][1], heights[b])
        pc = (corners[c][0], corners[c][1], heights[c])
        tris.append((pa, pb, pc))
        tris.append((pa, pc, pb))
    return tris

def _offset_polygon(pts, offsets):
    n = len(pts)
    lines = []
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy) or 1
        ox, oy = dy / length * offsets[i], -dx / length * offsets[i]
        lines.append((a[0] + ox, a[1] + oy, dx, dy))
    corners = []
    for i in range(n):
        corners.append(_line_intersect(lines[i], lines[(i + 1) % n], pts[(i + 1) % n]))
    return corners

def _line_intersect(line_a, line_b, fallback):
    ax, ay, adx, ady = line_a
    bx, by, bdx, bdy = line_b
    det = adx * bdy - ady * bdx
    if abs(det) < 1e-6:
        return fallback
    t = ((bx - ax) * bdy - (by - ay) * bdx) / det
    return (ax + t * adx, ay + t * ady)

def _inward_dist(point, a, b, poly):
    """Signed distance from edge ab. Positive is toward the inside of a CCW polygon."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy) or 1
    nx, ny = -dy / length, dx / length
    return (point[0] - a[0]) * nx + (point[1] - a[1]) * ny

def _house_extra(m, p, pieces, r, C):
    info = r["info"]; wall_h = info["wall_h"]
    from .house import outline
    x0, y0, x1, y1 = outline(pieces)
    living = [rm for rm in p.rooms if rm.id != info.get("gar")]
    hx0 = min(q[0] for rm in living for q in rm.poly) - p.ext_t; hy0 = min(q[1] for rm in living for q in rm.poly) - p.ext_t
    # slab + footings
    for pc in pieces:
        if pc.exterior:
            a, b, c_, d = pc.rect()
            m.add("Concrete", "footing", f"Footing + frost wall under {pc.id}", COL["concrete"],
                  box_tris(a, b, -32, c, d, 0) if False else box_tris(a, b, -32, c_, d, -0.5) + (box_tris(a - 4.75, b - 4.75, -40, c_ + 4.75, d + 4.75, -32)),
                  code=C("FTG") or C("FWALL"), info={"footing": "16 x 8 in", "frost wall": "8 in to 32 in below grade (Columbus)"})
    g = info.get("garage_roof")
    if g and C("SLABH"):
        m.add("Concrete", "slab", "4in house slab on vapor retarder + R-10 edge", COL["slab"], box_tris(x0, y0, -4.5, g["x0"], y1, -0.5), code=C("SLABH"))
        m.add("Concrete", "slab", "4in garage slab (sloped to door)", COL["slab"], box_tris(g["x0"], y0, -4.5, x1, y1, -0.5), code=C("SLABG"))
    else:
        m.add("Concrete", "slab", "4in slab on vapor retarder (house + garage)", COL["slab"], box_tris(x0, y0, -4.5, x1, y1, -0.5), code=C("SLAB") or C("SLABH"))
    # Surveyed planes replace the single gable. A house with no roof list keeps that gable.
    if p.raw.get("roofs"):
        _explicit_roof_meshes(m, p, C)
    else:
        plate = wall_h
        if any(getattr(rm, "story", "") for rm in p.rooms):
            plate = max(_floor_z(p, rm.id) + rm.ceiling for rm in p.rooms)
        _roof(m, p, info, plate, hx0, hy0, C)
    if g:
        _garage_roof(m, g, wall_h, C)
    # flatwork: driveway in front of the overhead door (size from the site intake, EXAMPLE assumption)
    site = p.raw.get("site", {}) or {}
    ohd = next((o for o in p.openings if o.kind == "door" and o.width >= 120), None)
    if ohd and C("DRIVEWAY"):
        e = side_interval(p, ohd.room, ohd.side); w = 288.0; ln = float(site.get("driveway_sf", 576)) * 144 / w
        u0 = e.lo + ohd.offset + ohd.width / 2 - w / 2; f = e.face + e.normal * p.ext_t
        if e.axis == "h":
            ya, yb = sorted((f, f + e.normal * ln)); t = box_tris(u0, ya, -4, u0 + w, yb, -0.5)
        else:
            xa, xb = sorted((f, f + e.normal * ln)); t = box_tris(xa, u0, -4, xb, u0 + w, -0.5)
        m.add("Concrete", "driveway", f"Concrete driveway {fmt_ftin(w)} x {fmt_ftin(ln)} (size assumed; no site plan)", COL["concrete"], t, code=C("DRIVEWAY"), info={"area": f"{site.get('driveway_sf', 576)} sf", "source": "site intake, EXAMPLE assumption"})

def _garage_roof(m, g, plate, C):
    """Separate lower gable over the garage, ridge east-west, dying into the house's east gable wall."""
    pitch, ov = g["pitch"], g["ov"]
    X0, X1, Y0, Y1 = g["x0"], g["x1"], g["y0"], g["y1"]
    wy0, wy1 = Y0 + ov, Y1 - ov; ym = (Y0 + Y1) / 2
    zE = plate - ov * pitch / 12; zR = plate + (wy1 - wy0) / 2 * pitch / 12
    a, b = (X0, ym, zR), (X1, ym, zR)
    c00, c10, c11, c01 = (X0, Y0, zE), (X1, Y0, zE), (X1, Y1, zE), (X0, Y1, zE)
    xe = X1 - ov
    tris = [(c00, c10, b), (c00, b, a), (c11, c01, a), (c11, a, b), ((xe, wy0, plate), (xe, ym, zR), (xe, wy1, plate))]
    tris += [(t[0], t[2], t[1]) for t in tris]
    m.add("Roofing", "roof", f"Garage {pitch:g}:12 gable, {g['sq']:.1f} sq", COL["roof"], tris, code=C("SHINGLE"),
          info={"pitch": f"{pitch:g}:12", "plan": f"{fmt_ftin(X1 - X0)} x {fmt_ftin(Y1 - Y0)} incl. overhang", "squares": round(g["sq"], 2), "meets house": "step + counter flashing (WALLFLASH)"})
    tr = []
    for i in range(g["trusses"]):
        x = min(X0 + 1 + i * 24, xe - 0.75)
        tr += member_tris((x, Y0, zE - 3), (x, ym, zR - 3), 1.5, 3.5) + member_tris((x, ym, zR - 3), (x, Y1, zE - 3), 1.5, 3.5) + member_tris((x, wy0, plate + 1.75), (x, wy1, plate + 1.75), 1.5, 3.5)
    m.add("Framing", "trusses", f"Garage roof trusses @ 24in o.c. ({g['trusses']})", COL["truss"], tr, code=C("GTRUSS"), schematic=True, info={"count": g["trusses"], "design": "by truss manufacturer (RCO R802.10.1)"})

def _roof(m, p, info, plate, ox, oy, C, existing_walls=False):
    r = p.roof; L, W, ov = r["length"], r["width"], r.get("overhang", 12) or 0
    pitch = float(r.get("pitch", 6)); style = r.get("style", "gable"); rise_w = (W / 2) * pitch / 12
    X0, X1, Y0, Y1 = ox - ov, ox + L + ov, oy - ov, oy + W + ov
    zE = plate - ov * pitch / 12; zR = plate + rise_w; ym = oy + W / 2
    if existing_walls:
        m.add("Architecture", "wall", "Existing house walls (outline only)", COL["ext"], box_tris(ox, oy, 0, ox + 6.5, oy + W, plate) + box_tris(ox + L - 6.5, oy, 0, ox + L, oy + W, plate) + box_tris(ox, oy, 0, ox + L, oy + 6.5, plate) + box_tris(ox, oy + W - 6.5, 0, ox + L, oy + W, plate), phase="existing")
    if style == "hip":
        h = min(W / 2 + ov, (X1 - X0) / 2)
        a, b = (X0 + h, ym, zR), (X1 - h, ym, zR)
        c00, c10, c11, c01 = (X0, Y0, zE), (X1, Y0, zE), (X1, Y1, zE), (X0, Y1, zE)
        tris = [(c00, c10, b), (c00, b, a), (c11, c01, a), (c11, a, b), (c10, c11, b), (c01, c00, a)]
    else:
        a, b = (X0, ym, zR), (X1, ym, zR)
        c00, c10, c11, c01 = (X0, Y0, zE), (X1, Y0, zE), (X1, Y1, zE), (X0, Y1, zE)
        g0, g1 = (ox, oy, plate), (ox, oy + W, plate); g2, g3 = (ox + L, oy, plate), (ox + L, oy + W, plate)
        tris = [(c00, c10, b), (c00, b, a), (c11, c01, a), (c11, a, b), (g0, g1, (ox, ym, zR)), (g2, (ox + L, ym, zR), g3)]
    tris += [(t[0], t[2], t[1]) for t in tris]      # double-sided
    m.add("Roofing", "roof", f"{pitch:g}:12 {style} roof, {info['sq']:.1f} sq", COL["roof"], tris, code=C("SHINGLE"), info={"pitch": f"{pitch:g}:12", "plan": f"{fmt_ftin(X1 - X0)} x {fmt_ftin(Y1 - Y0)} incl. overhang", "squares": round(info["sq"], 2)})
    if p.trade != "roof":
        tr = []
        n = int(L // 24) + 1
        for i in range(n + 1):
            x = ox + min(i * 24, L - 0.75)
            tr += member_tris((x, oy - ov, zE - 3), (x, ym, zR - 3), 1.5, 3.5) + member_tris((x, ym, zR - 3), (x, oy + W + ov, zE - 3), 1.5, 3.5) + member_tris((x, oy, plate + 1.75), (x, oy + W, plate + 1.75), 1.5, 3.5)
            tr += member_tris((x, oy + W / 4, plate + 1.75), (x, ym, zR - 5), 1.5, 3.5) + member_tris((x, oy + 3 * W / 4, plate + 1.75), (x, ym, zR - 5), 1.5, 3.5)
        m.add("Framing", "trusses", f"Roof trusses @ 24in o.c. ({n + 1}), Fink web shown (manufacturer design)", COL["truss"], tr, code=C("TRUSS"), schematic=True, info={"count": n + 1, "design": "by truss manufacturer (RCO R802.10.1)"})

def _deck(m, p, info, C):
    d = p.deck; W, D, H = d["width"], d["depth"], d["height"]; cant = d.get("cantilever", 0) or 0; sp = int(d.get("spacing", 16))
    jd = {"2x6": 5.5, "2x8": 7.25, "2x10": 9.25, "2x12": 11.25}.get(d.get("joist", "2x8"), 7.25)
    top = H; jt = H - 1.0; jb = jt - jd
    m.add("Architecture", "wall", "Existing house wall", COL["ext"], box_tris(-24, D, 0, W + 24, D + 6.5, H + 96), phase="existing")
    m.add("Framing", "ledger", "Ledger, flashed + bolted (DCA 6)", COL["beam"], box_tris(0, D - 1.5, jb, W, D, jt), code=C("LEDGER"))
    js = []
    xs = [min(i * sp, W - 0.75) for i in range(info["n_j"])]
    if xs[-1] < W - 1.5: xs.append(W - 0.75)
    for x in xs: js += box_tris(x - 0.75, 1.5, jb, x + 0.75, D - 1.5, jt)
    m.add("Framing", "joists", f"{d.get('joist','2x8')} joists @ {sp}in o.c. ({len(xs)})", COL["stud"], js, code=C("JOIST"), info={"count": len(xs), "span": fmt_ftin(D - cant - 1.5)})
    m.add("Framing", "rim", "Rim joists", COL["stud"], box_tris(0, 0, jb, W, 1.5, jt) + box_tris(0, 0, jb, 1.5, D, jt) + box_tris(W - 1.5, 0, jb, W, D, jt), code=C("RIM"))
    by = cant + 1.5
    m.add("Framing", "beam", "2-ply beam (size per DCA 6 / PE)", COL["beam"], box_tris(0, by - 1.5, jb - jd, W, by + 1.5, jb), code=C("BEAM_DECK"))
    npst = info["n_posts"]; step = (W - 5.5) / (npst - 1) if npst > 1 else 0; fdep = d.get("footing_depth", 36); fdia = d.get("footing_dia", 16)
    pt, ft = [], []
    for i in range(npst):
        px = 2.75 + i * step
        pt += box_tris(px - 2.75, by - 2.75, 0, px + 2.75, by + 2.75, jb - jd)
        ft += box_tris(px - fdia / 2, by - fdia / 2, -fdep, px + fdia / 2, by + fdia / 2, 0)
    m.add("Framing", "posts", f"6x6 posts ({npst})", COL["stud"], pt, code=C("POST"))
    m.add("Concrete", "footings", f"{fmt_ftin(fdia)} dia footings, {fmt_ftin(fdep)} deep ({npst})", COL["concrete"], ft, code=C("FOOTING"))
    m.add("Finishes", "decking", f"{d.get('decking','composite')} decking", COL["deck"], box_tris(0, 0, jt, W, D, top), code=C("DECKING"))
    if info["n_ris"]:
        sw = d.get("stair_width", 48); so = d.get("stair_offset", (W - sw) / 2); n = info["n_ris"]; rs = info["riser"]; tr = info["tread"]
        st = []
        for i in range(1, n):
            z = top - i * rs
            st += box_tris(so, -i * tr, z - 1, so + sw, -(i - 1) * tr, z)
        m.add("Finishes", "stairs", f"Stairs: {n} risers @ {rs:.2f}in, {n - 1} treads @ {tr:.0f}in", COL["deck"], st, code=C("STAIR"), info={"riser": round(rs, 2), "tread": tr, "max riser": info.get("riser_max")})
        run = (n - 1) * tr
        m.add("Concrete", "landing", "36in concrete landing", COL["concrete"], box_tris(so - 6, -run - 36, -4, so + sw + 6, -run, 0), code=C("LANDING"))
    if info["guard"]:
        g = []
        segs = [((0, 0), (0, D)), ((W, 0), (W, D))]
        sw = d.get("stair_width", 48); so = d.get("stair_offset", (W - sw) / 2)
        segs += [((0, 0), (so, 0)), ((so + sw, 0), (W, 0))] if info["n_ris"] else [((0, 0), (W, 0))]
        for (a, b) in segs:
            L = math.hypot(b[0] - a[0], b[1] - a[1]); n = max(1, int(L // 72))
            g += member_tris((a[0], a[1], top + 36), (b[0], b[1], top + 36), 3.5, 1.5)
            for i in range(n + 1):
                x = a[0] + (b[0] - a[0]) * i / n; y = a[1] + (b[1] - a[1]) * i / n
                g += box_tris(x - 1.75, y - 1.75, top, x + 1.75, y + 1.75, top + 36)
            k_ = int(L // 4)
            for i in range(1, k_):
                x = a[0] + (b[0] - a[0]) * i / k_; y = a[1] + (b[1] - a[1]) * i / k_
                g += box_tris(x - 0.375, y - 0.375, top + 2, x + 0.375, y + 0.375, top + 34)
        m.add("Finishes", "guard", "Guard 36in, balusters < 4in gap (RCO R312)", COL["guard"], g, code=C("GUARD"), info={"height": "36in", "baluster gap": "< 4in"})

def _issues(p, r):
    out = []
    if p.trade == "house":
        bath_rooms = {b.get("room") for b in (p.baths or [])}
        for rm in p.rooms:
            if "bath" in rm.name.lower() and rm.id not in bath_rooms:
                out.append(f"{rm.name} has no fixtures in the intake, so it's empty in 3D and missing from the quote.")
        out.append("Vent piping, DWV slopes, duct sizes and circuit grouping aren't modeled; MEP is schematic.")
    if p.trade in ("kitchen", "house") and not (p.kitchen or {}).get("sink"):
        out.append("Sink location isn't in the intake; assumed centred on a window over base run 1.")
    return out

# --------------------------------------------------------------------------- export
def _to_gl(pt, y_down=False):    # inches, z-up -> metres, y-up
    return (pt[0] * 0.0254, pt[2] * 0.0254, (pt[1] if y_down else -pt[1]) * 0.0254)

def to_glb(m, path):
    bin_ = bytearray(); bviews, accs, meshes, nodes, mats = [], [], [], [], []
    matidx = {}
    def mat(color, opacity):
        key = (tuple(round(c, 3) for c in color), round(opacity, 2))
        if key not in matidx:
            mm = {"pbrMetallicRoughness": {"baseColorFactor": list(key[0]) + [key[1]], "metallicFactor": 0.0, "roughnessFactor": 0.8}, "doubleSided": True}
            if key[1] < 1: mm["alphaMode"] = "BLEND"
            matidx[key] = len(mats); mats.append(mm)
        return matidx[key]
    def add_acc(floats, comps, target, kind="VEC3"):
        nonlocal bin_
        while len(bin_) % 4: bin_.append(0)
        off = len(bin_); bin_ += struct.pack(f"<{len(floats)}f", *floats)
        bviews.append({"buffer": 0, "byteOffset": off, "byteLength": len(floats) * 4, "target": target})
        n = len(floats) // comps
        acc = {"bufferView": len(bviews) - 1, "componentType": 5126, "count": n, "type": kind}
        if kind == "VEC3":
            acc["min"] = [min(floats[i::3]) for i in range(3)]; acc["max"] = [max(floats[i::3]) for i in range(3)]
        accs.append(acc); return len(accs) - 1
    for e in m.elements:
        prims = []
        if e["tris"]:
            pos, nor = [], []
            for t in e["tris"]:
                a, b, c = [_to_gl(q, m.y_down) for q in t]
                if m.y_down: b, c = c, b   # a mirror flips the winding; keep normals facing out
                n = _norm(_cross(tuple(b[i] - a[i] for i in range(3)), tuple(c[i] - a[i] for i in range(3))))
                if n == (0.0, 0.0, 0.0) or any(math.isnan(x) for x in n): n = (0.0, 1.0, 0.0)
                for q in (a, b, c): pos += q; nor += n
            prims.append({"attributes": {"POSITION": add_acc(pos, 3, 34962), "NORMAL": add_acc(nor, 3, 34962)}, "mode": 4, "material": mat(e["color"], e["opacity"])})
        if e["lines"]:
            pos = []
            for ln in e["lines"]:
                for a, b in zip(ln, ln[1:]): pos += _to_gl(a, m.y_down) + _to_gl(b, m.y_down)
            prims.append({"attributes": {"POSITION": add_acc(pos, 3, 34962)}, "mode": 1, "material": mat(e["color"], 1.0)})
        if not prims: continue
        meshes.append({"name": e["name"], "primitives": prims})
        ex = {k: e[k] for k in ("id", "trade", "type", "code", "phase", "schematic")}; ex["info"] = e["info"]; ex["name"] = e["name"]
        nodes.append({"name": e["id"] + " " + e["name"], "mesh": len(meshes) - 1, "extras": ex})
    gl = {"asset": {"version": "2.0", "generator": "Rebuilt Designer model3d"}, "scene": 0, "scenes": [{"name": m.name, "nodes": list(range(len(nodes))), "extras": {"issues": m.issues, "units": "metres, Y-up (model inches x 0.0254)"}}],
          "nodes": nodes, "meshes": meshes, "materials": mats, "accessors": accs, "bufferViews": bviews, "buffers": [{"byteLength": len(bin_)}]}
    js = json.dumps(gl, separators=(",", ":")).encode()
    while len(js) % 4: js += b" "
    while len(bin_) % 4: bin_.append(0)
    total = 12 + 8 + len(js) + 8 + len(bin_)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total)); f.write(struct.pack("<II", len(js), 0x4E4F534A)); f.write(js)
        f.write(struct.pack("<II", len(bin_), 0x004E4942)); f.write(bin_)
    return path

def to_obj(m, path):
    lines = [f"# {m.name} - Rebuilt Designer, units: inches, Z up", f"mtllib {path.rsplit('/', 1)[-1][:-4]}.mtl"]
    mtl = []; vi = 1; seen = {}
    for e in m.elements:
        if not e["tris"]: continue
        key = "m_" + "_".join(str(int(c * 255)) for c in e["color"])
        if key not in seen:
            seen[key] = 1; mtl += [f"newmtl {key}", "Kd " + " ".join(f"{c:.3f}" for c in e["color"]), f"d {e['opacity']:.2f}"]
        lines.append(f"o {e['id']}_{e['trade']}_{e['type']}"); lines.append(f"usemtl {key}")
        for t in e["tris"]:
            for q in t: lines.append(f"v {q[0]:.3f} {q[1]:.3f} {q[2]:.3f}")
            lines.append(f"f {vi} {vi+1} {vi+2}"); vi += 3
    with open(path, "w", encoding="utf-8") as f: f.write("\n".join(lines) + "\n")
    with open(path[:-4] + ".mtl", "w", encoding="utf-8") as f: f.write("\n".join(mtl) + "\n")
    return path

def elements_csv(m, path):
    import csv
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["id", "trade", "type", "name", "quote_code", "phase", "schematic", "info"])
        for e in m.elements: w.writerow([e["id"], e["trade"], e["type"], e["name"], e["code"] or "", e["phase"], "yes" if e["schematic"] else "", json.dumps(e["info"])])
    return path

# --------------------------------------------------------------------------- offline viewer
VIEWER_LIBS = ["build/three.min.js", "examples/js/controls/OrbitControls.js", "examples/js/loaders/GLTFLoader.js"]

def write_viewer(m, glb_path, html_path, three_dir=None):
    import os
    three_dir = three_dir or os.path.join(os.path.dirname(__file__), "..", "tools3d", "node_modules", "three")
    def _read(path, mode="r"):
        with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f: return f.read()
    libs = "\n".join(f"<script>/* three.js r147 (MIT) {l} */\n{_read(os.path.join(three_dir, l))}\n</script>" for l in VIEWER_LIBS)
    glb64 = base64.b64encode(_read(glb_path, "rb")).decode()
    trades = [t for t in TRADES if any(e["trade"] == t for e in m.elements)]
    meta = {"name": m.name, "issues": m.issues, "trades": trades, "schematic": SCHEMATIC if any(e["schematic"] and e["trade"] in ("Electrical", "Plumbing", "HVAC") for e in m.elements) else ""}
    html = VIEWER_HTML.replace("/*LIBS*/", libs).replace("__GLB__", glb64).replace("__META__", json.dumps(meta))
    with open(html_path, "w", encoding="utf-8") as f: f.write(html)
    return html_path

VIEWER_HTML = r"""<!doctype html><html><head><meta charset="utf-8"><title>Rebuilt Designer 3D</title>
<style>
body{margin:0;font:13px/1.35 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:#0A2C5A;overflow:hidden;background:#eef2f6}
#c{position:fixed;inset:0}
#ui{position:fixed;left:12px;top:12px;width:250px;background:#fffffff0;border-radius:10px;padding:12px 14px;box-shadow:0 2px 12px #0002;max-height:92vh;overflow:auto}
#ui h1{font-size:14px;margin:0 0 2px}#ui h2{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:#5AABE2;margin:12px 0 4px}
#ui label{display:block;margin:2px 0;cursor:pointer}.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
#info{position:fixed;right:12px;top:12px;width:300px;background:#fffffff0;border-radius:10px;padding:12px 14px;box-shadow:0 2px 12px #0002;display:none;max-height:80vh;overflow:auto}
#info table{border-collapse:collapse;width:100%}#info td{border-top:1px solid #e5e9ef;padding:3px 4px;vertical-align:top}#info td:first-child{color:#667;width:38%}
.note{font-size:11px;color:#CD5B36}.muted{color:#667;font-size:11px}select{width:100%}
</style></head><body><canvas id="c"></canvas>
<div id="ui"><h1 id="nm"></h1><div class="muted">Built from the same model as the plans and quote. Click any item to inspect.</div>
<h2>Phase</h2><select id="mode"><option value="proposed">Proposed</option><option value="existing">Existing</option></select>
<label><input type="checkbox" id="ghost" checked> Show removed walls (ghosted red)</label>
<h2>Section cut</h2><input type="range" id="cut" min="0.3" max="4" step="0.05" value="4" style="width:100%"><div class="muted" id="cutv">off</div>
<h2>Trade layers</h2><div id="layers"></div>
<h2>Notes</h2><div class="note" id="sch"></div><ul id="iss" class="muted" style="padding-left:16px;margin:4px 0"></ul></div>
<div id="info"></div>
/*LIBS*/
<script>
const META = __META__;
const COLORS = {Architecture:'#cfc8bb',Framing:'#d9a35f',Concrete:'#a8a8a3',Roofing:'#555a66',Electrical:'#f2bf1a',Plumbing:'#2666f2',HVAC:'#8c99a6',Finishes:'#1f3d6b'};
const q = new URLSearchParams(location.search);
document.getElementById('nm').textContent = META.name;
document.getElementById('sch').textContent = META.schematic ? 'MEP routing: ' + META.schematic : '';
META.issues.forEach(t => { const li = document.createElement('li'); li.textContent = t; document.getElementById('iss').appendChild(li); });
const hidden = new Set((q.get('hide') || '').split(',').filter(Boolean));
const only = (q.get('only') || '').split(',').filter(Boolean); if (only.length) META.trades.forEach(t => { if (!only.includes(t)) hidden.add(t); });
const layerBox = document.getElementById('layers');
META.trades.forEach(t => { const l = document.createElement('label'); l.innerHTML = `<input type="checkbox" data-t="${t}" ${hidden.has(t) ? '' : 'checked'}><span class="sw" style="background:${COLORS[t]}"></span>${t}${['Electrical','Plumbing','HVAC'].includes(t) ? ' <span class="muted">(schematic)</span>' : ''}`; layerBox.appendChild(l); });
if (q.get('mode')) document.getElementById('mode').value = q.get('mode');
const canvas = document.getElementById('c');
const renderer = new THREE.WebGLRenderer({canvas, antialias: true, preserveDrawingBuffer: true});
renderer.setPixelRatio(window.devicePixelRatio); renderer.setSize(innerWidth, innerHeight); renderer.localClippingEnabled = true;
const clip = new THREE.Plane(new THREE.Vector3(0, -1, 0), 99);
if (q.get('cut')) document.getElementById('cut').value = q.get('cut');
const scene = new THREE.Scene(); scene.background = new THREE.Color('#eef2f6');
const camera = new THREE.PerspectiveCamera(40, innerWidth / innerHeight, 0.05, 2000);
scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 0.85)); const sun = new THREE.DirectionalLight(0xffffff, 0.75); sun.position.set(30, 50, 20); scene.add(sun);
const controls = new THREE.OrbitControls(camera, renderer.domElement);
const items = []; let floorY = 0;
function b64(s){ const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer; }
new THREE.GLTFLoader().parse(b64('__GLB__'), '', g => {
  g.scene.traverse(o => { if ((o.isMesh || o.isLine) && o.parent) {
      const ex = o.userData.trade ? o.userData : (o.parent.userData.trade ? o.parent.userData : null); if (!ex) return;
      o.material = o.material.clone(); o.userData.base = {color: o.material.color.clone(), opacity: o.material.opacity, transparent: o.material.transparent};
      o.userData.ex = ex; items.push(o); } });
  scene.add(g.scene);
  const box = new THREE.Box3().setFromObject(g.scene), size = box.getSize(new THREE.Vector3()), ctr = box.getCenter(new THREE.Vector3());
  const r = Math.max(size.x, size.y, size.z); floorY = 0;
  const v = q.get('view') || 'iso';
  const dirs = {iso: [0.9, 0.75, 1.0], sw: [-0.8, 0.9, 1.0], nw: [-0.8, 0.9, -1.0], top: [0.001, 1, 0.001], front: [0, 0.35, 1], back: [0, 0.45, -1], inside: [0.35, 0.9, 0.55]};
  const d = new THREE.Vector3(...(dirs[v] || dirs.iso)).normalize(); const zoom = parseFloat(q.get('zoom') || '1');
  camera.position.copy(ctr).addScaledVector(d, r * 1.15 / zoom); controls.target.copy(ctr); controls.update();
  const grid = new THREE.GridHelper(Math.ceil(r * 1.6), Math.ceil(r * 1.6 / 0.3048), 0xc5ced8, 0xdde3ea); grid.position.set(ctr.x, box.min.y - 0.001, ctr.z); scene.add(grid);
  apply(); window.__ready = true;
});
function apply(){
  const mode = document.getElementById('mode').value, ghost = document.getElementById('ghost').checked;
  const cut = parseFloat(document.getElementById('cut').value); clip.constant = cut + floorY;
  document.getElementById('cutv').textContent = cut >= 3.99 ? 'off' : 'cut at ' + (cut / 0.3048).toFixed(1) + ' ft above floor';
  const on = new Set([...layerBox.querySelectorAll('input')].filter(i => i.checked).map(i => i.dataset.t));
  items.forEach(o => { const ex = o.userData.ex, b = o.userData.base, m = o.material; let vis = on.has(ex.trade);
    m.color.copy(b.color); m.opacity = b.opacity; m.transparent = b.transparent; m.depthWrite = true;
    if (ex.phase === 'removed') { if (mode === 'existing') { m.color.set(ex.trade === 'Framing' ? '#d9a35f' : '#dcd7cc'); m.opacity = 1; m.transparent = false; }
                                  else { vis = vis && ghost; m.opacity = 0.28; m.transparent = true; m.depthWrite = false; } }
    if (mode === 'existing' && ex.phase === 'new') vis = false;
    m.clippingPlanes = (ex.trade === 'Roofing' || cut >= 3.99) ? [] : [clip]; m.needsUpdate = true;
    o.visible = vis; });
}
document.getElementById('cut').oninput = apply; document.getElementById('mode').onchange = apply; document.getElementById('ghost').onchange = apply; layerBox.onchange = apply;
const ray = new THREE.Raycaster(); ray.params.Line.threshold = 0.05; const mouse = new THREE.Vector2(); let down;
canvas.addEventListener('pointerdown', e => down = [e.clientX, e.clientY]);
canvas.addEventListener('pointerup', e => { if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
  mouse.set(e.clientX / innerWidth * 2 - 1, -e.clientY / innerHeight * 2 + 1); ray.setFromCamera(mouse, camera);
  const hit = ray.intersectObjects(items.filter(o => o.visible), false)[0]; const box = document.getElementById('info');
  if (!hit) { box.style.display = 'none'; return; }
  showInfo(hit.object.userData.ex); });
function showInfo(ex) { const box = document.getElementById('info');
  const rows = [['Trade', ex.trade], ['Type', ex.type], ['Quote code', ex.code || 'not in this quote'], ['Phase', ex.phase]].concat(Object.entries(ex.info || {}));
  box.innerHTML = `<b>${ex.name}</b><table>${rows.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join('')}</table>` + (ex.schematic ? '<p class="note">Schematic design intent, not engineered.</p>' : '');
  box.style.display = 'block'; }
addEventListener('resize', () => { camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });
if (q.get('pick')) { const t = setInterval(() => { const o = items.find(o => o.userData.ex.type === q.get('pick') || o.userData.ex.id === q.get('pick')); if (o) { showInfo(o.userData.ex); clearInterval(t); } }, 100); }
(function loop(){ requestAnimationFrame(loop); renderer.render(scene, camera); })();
</script></body></html>"""

# --------------------------------------------------------------------------- per-trade scope sheets
TRADE_CODES = {
    "Framing": ["DEMOWALL", "PATCH", "DEMOKIT", "DEMOBATH", "PE", "BEAM", "EXTWALL", "INTWALL", "TRUSS", "ROOFSHTG", "INTDOOR", "TRIM", "LEDGER", "JOIST", "RIM", "BEAM_DECK", "POST", "HANGER"],
    "Concrete": ["SITEPREP", "FTG", "FWALL", "SLAB", "FOOTING", "CONCRETE", "LANDING"],
    "Roofing": ["TEAROFF", "SHINGLE", "UNDERLAY", "ICE", "DRIP", "STARTER", "RIDGECAP", "RIDGEVENT", "GUTTER"],
    "Architecture": ["SHEATH", "SIDING", "WIN", "EXTDOOR", "OHDOOR"],
    "Electrical": ["ELECSVC", "ELECWIRE", "RECEPT", "GFCI", "SMOKE", "FAN"],
    "Plumbing": ["PLUMBFIX", "WH", "TOILET", "VANITY", "VALVE"],
    "HVAC": ["HVAC"],
    "Finishes": ["CABBASE", "CABUP", "CABISL", "QUARTZ", "SPLASH", "FLOORLVP", "TILEFLR", "TILEWALL", "WPROOF", "INSWALL", "INSATTIC", "DRYWALL", "PAINT", "DECKING", "GUARD", "RAIL", "STAIR"],
}
TRADE_TITLE = {"Architecture": "Exterior + openings (windows, doors, siding)", "Framing": "Framing + demolition", "Concrete": "Concrete + foundation",
               "Roofing": "Roofing", "Electrical": "Electrical", "Plumbing": "Plumbing", "HVAC": "HVAC", "Finishes": "Finishes, cabinets + insulation"}

def trade_scopes_pdf(r, m, path):
    if "divisions" in r["iq"]:
        from .house_quote import house_scopes_pdf
        return house_scopes_pdf(r, m, path)
    from reportlab.pdfgen import canvas as rl
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.utils import simpleSplit
    from collections import Counter
    b = r.get("brand") or {}; NAVY = HexColor(b.get("colors", {}).get("navy", "#0A2C5A")); SKY = HexColor(b.get("colors", {}).get("sky", "#5AABE2")); TER = HexColor(b.get("colors", {}).get("terracotta", "#CD5B36"))
    W, H = letter; c = rl.Canvas(path, pagesize=letter); meta = r["project"].meta
    c.setTitle(f"Trade scope sheets - {meta['name']}")
    take = {t["code"]: t for t in r["takeoff"] if t["qty"]}
    used = set()
    pages = []
    for tr in TRADES:
        els = [e for e in m.elements if e["trade"] == tr]
        lines = [take[k] for k in TRADE_CODES.get(tr, []) if k in take]
        used |= {t["code"] for t in lines}
        if els or lines: pages.append((tr, els, lines))
    rest = [t for k, t in take.items() if k not in used]
    if rest: pages.append(("General", [], rest))
    for tr, els, lines in pages:
        c.setFillColor(NAVY); c.rect(0, H - 54, W, 54, stroke=0, fill=1); c.setFillColor(white)
        c.setFont("Helvetica-Bold", 14); c.drawString(36, H - 30, f"SCOPE SHEET: {TRADE_TITLE.get(tr, 'General conditions').upper()}")
        c.setFont("Helvetica", 8.5); c.drawString(36, H - 44, f"{b.get('name', 'Your Company (example)')} \u00b7 {meta['client']} \u2014 {meta['name']} \u00b7 {meta['address']} \u00b7 {meta['date']}")
        c.setFillColor(TER); c.rect(0, H - 57, W, 3, stroke=0, fill=1)
        y = H - 76; c.setFillColor(HexColor("#222222")); c.setFont("Helvetica-Oblique", 7.5)
        txt = "Quantities come from the same model as the drawings and the 3D. Verify on site. No prices: bid your own."
        if tr in ("Electrical", "Plumbing", "HVAC"): txt += " ROUTING IS SCHEMATIC DESIGN INTENT, NOT ENGINEERED: circuit, pipe and duct sizing, load calcs and final layout are yours."
        for ln in simpleSplit(txt, "Helvetica-Oblique", 7.5, W - 72): c.drawString(36, y, ln); y -= 9
        y -= 6; c.setFillColor(NAVY); c.setFont("Helvetica-Bold", 9.5); c.drawString(36, y, "QUANTITIES (codes match the plans, Q-1 and the estimate)"); y -= 4
        c.setStrokeColor(SKY); c.line(36, y, W - 36, y); y -= 11
        c.setFont("Helvetica-Bold", 7); c.setFillColor(HexColor("#667788"))
        for x, h in zip([36, 100, 330, 380, 420], ["CODE", "ITEM", "QTY", "UNIT", "HOW MEASURED"]): c.drawString(x, y, h)
        y -= 10; c.setFillColor(HexColor("#222222"))
        if not lines: c.setFont("Helvetica-Oblique", 7.5); c.drawString(36, y, "No lines for this trade in the current estimate (see items below)."); y -= 10
        for t in lines:
            c.setFont("Helvetica", 7.6)
            for x, v in zip([36, 100, 330, 380, 420], [t["code"], t["desc"][:44], f"{t['qty']:,.1f}", t["unit"], t["basis"][:42]]): c.drawString(x, y, v)
            y -= 9.5
        if els:
            y -= 8; c.setFillColor(NAVY); c.setFont("Helvetica-Bold", 9.5); c.drawString(36, y, "MODEL ITEMS (from the 3D, by type)"); y -= 4; c.line(36, y, W - 36, y); y -= 11
            cnt = Counter((e["type"], e["code"] or "not in quote") for e in els)
            for (typ, code), n in sorted(cnt.items()):
                ex = next(e for e in els if e["type"] == typ)
                c.setFont("Helvetica", 7.6); c.setFillColor(HexColor("#222222"))
                c.drawString(36, y, f"{n} x {typ}"); c.drawString(150, y, code); c.drawString(230, y, ex["name"][:70]); y -= 9.5
                if y < 90: break
        notes = [i for i in m.issues if (tr.lower() in i.lower()) or (tr == "Plumbing" and ("sink" in i.lower() or "bath" in i.lower() or "vent" in i.lower())) or (tr == "Roofing" and "roof" in i.lower()) or (tr == "Electrical" and "panel" in i.lower())]
        if notes:
            y -= 8; c.setFillColor(TER); c.setFont("Helvetica-Bold", 9); c.drawString(36, y, "OPEN ITEMS"); y -= 11; c.setFont("Helvetica", 7.6); c.setFillColor(HexColor("#222222"))
            for n_ in notes:
                for ln in simpleSplit("\u2022 " + n_, "Helvetica", 7.6, W - 72): c.drawString(36, y, ln); y -= 9.5
        c.setFont("Helvetica", 6.5); c.setFillColor(HexColor("#667788"))
        c.drawString(36, 24, f"Page {c.getPageNumber()} \u00b7 Trade scope sheets made with Rebuilt Designer \u00b7 drawings prepared by a residential designer, not a registered architect or engineer.")
        c.showPage()
    c.save(); return path, [p_[0] for p_ in pages]

def export_all(r, base, three_dir=None):
    """Write <base>-3d.glb, .obj/.mtl, -3d-viewer.html, -3d-elements.csv and -trade-scopes.pdf."""
    m = build(r)
    to_glb(m, base + "-3d.glb"); to_obj(m, base + "-3d.obj"); write_viewer(m, base + "-3d.glb", base + "-3d-viewer.html", three_dir)
    elements_csv(m, base + "-3d-elements.csv"); trade_scopes_pdf(r, m, base + "-trade-scopes.pdf")
    return m
