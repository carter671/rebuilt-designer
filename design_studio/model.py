"""Intake -> validated Project model. Every length is converted to inches here."""
import math
from dataclasses import dataclass, field
from .units import parse_length, UnitError
from . import asbuilt

class ModelError(ValueError):
    """Raised for input the engine refuses to draw (it never guesses)."""

@dataclass
class Opening:
    room: str
    side: str
    kind: str            # door | window | cased
    offset: float        # from the west/south end of the room side, interior face
    width: float
    height: float = 80.0
    sill: float = 0.0
    status: str = "existing"   # existing | new
    label: str = ""
    swing: str = "in-left"

@dataclass
class Removal:
    room: str
    side: str
    offset: float
    length: float

@dataclass
class Room:
    id: str
    name: str
    poly: list            # CCW list of (x, y) interior-face corners, inches
    ceiling: float = 96.0
    use: str = ""
    floor_level: str = "upper"   # 'grade' if floor within 44in of grade (egress)
    sides: dict = field(default_factory=dict)   # side name -> edge index
    story: str = ""             # empty: one plan. Rooms on different stories may overlap in plan.
    floor_z: float = 0.0        # finish floor, inches above the project's z=0. May be negative.

@dataclass
class Project:
    meta: dict
    trade: str
    rooms: list
    openings: list
    removals: list
    bearing: dict          # (room, side) -> yes|no|unknown
    ext_t: float
    int_t: float
    kitchen: dict
    bath: dict
    deck: dict
    roof: dict
    warnings: list
    raw: dict
    baths: list = field(default_factory=list)   # every bath (house can have several); .bath is baths[0]
    shared_gap: float = 8.0     # faces farther apart than this are two walls, not one partition

class _P:
    def __init__(self, unit):
        self.unit = unit
        self.warnings = []
    def L(self, v, field, allow_zero=False):
        try:
            inches, w = parse_length(v, self.unit, field)
        except UnitError as e:
            raise ModelError(str(e))
        self.warnings += w
        if inches == 0 and not allow_zero:
            raise ModelError(f"{field}: zero length")
        return inches

def load_project(d):
    p = _P(d.get("default_unit"))
    asbuilt.normalize_rows(d)
    meta = dict(d.get("project", {}))
    for k in ("name", "address", "client"):
        if not meta.get(k):
            raise ModelError(f"project.{k} is required for the title block")
    meta.setdefault("jurisdiction", "City of Columbus")
    meta.setdefault("designer", "Residential designer (example)")
    meta.setdefault("date", "2026-11-30")
    meta.setdefault("revision", "0")
    trade = d.get("trade")
    if trade not in ("kitchen", "bath", "deck", "roof", "addition", "house"):
        raise ModelError("trade must be kitchen, bath, deck, roof, addition or house")
    walls = d.get("walls", {})
    ext_t = p.L(walls.get("ext_thickness", "6.5in"), "walls.ext_thickness")
    int_t = p.L(walls.get("int_thickness", "4.5in"), "walls.int_thickness")
    if not (2 <= int_t <= 12 and 3 <= ext_t <= 18):
        raise ModelError("wall thickness out of range (interior 2-12in, exterior 3-18in)")
    shared_gap = 8.0
    if walls.get("shared_gap") not in (None, ""):
        shared_gap = p.L(walls.get("shared_gap"), "walls.shared_gap")
        if not (8.0 - 1e-6 <= shared_gap <= 24.0):
            raise ModelError("walls.shared_gap must be between 8 and 24 inches")

    rooms = {}
    pending = list(d.get("rooms", []))
    guard = 0
    while pending:
        guard += 1
        if guard > 200:
            raise ModelError("room attachments can't be resolved (circular or missing 'to')")
        r = pending.pop(0)
        rid = r.get("id")
        if not rid:
            raise ModelError("every room needs an id")
        if rid in rooms:
            raise ModelError(f"duplicate room id {rid}")
        ceiling = p.L(r.get("ceiling", "8'"), f"{rid}.ceiling")
        if "poly" in r:
            pts = [(p.L(x, f"{rid}.poly.x", True), p.L(y, f"{rid}.poly.y", True)) for x, y in r["poly"]]
            ox, oy = 0.0, 0.0
            if "at" in r:
                ox = p.L(r["at"][0], f"{rid}.at.x", True); oy = p.L(r["at"][1], f"{rid}.at.y", True)
            pts = [(x + ox, y + oy) for x, y in pts]
            sides = {}
        else:
            w = p.L(r.get("w"), f"{rid}.w"); dd = p.L(r.get("d"), f"{rid}.d")
            if "attach" in r:
                a = r["attach"]
                tgt = rooms.get(a.get("to"))
                if tgt is None:
                    pending.append(r); continue
                if not tgt.sides:
                    raise ModelError(f"{rid}: can only attach to a rectangular room")
                xs = [q[0] for q in tgt.poly]; ys = [q[1] for q in tgt.poly]
                off = p.L(a.get("offset", "0in"), f"{rid}.attach.offset", True)
                gap = p.L(a.get("wall", f"{int_t}in"), f"{rid}.attach.wall")
                side = a.get("side")
                if side == "E": x0, y0 = max(xs) + gap, min(ys) + off
                elif side == "W": x0, y0 = min(xs) - gap - w, min(ys) + off
                elif side == "N": x0, y0 = min(xs) + off, max(ys) + gap
                elif side == "S": x0, y0 = min(xs) + off, min(ys) - gap - dd
                else: raise ModelError(f"{rid}: attach.side must be N, S, E or W")
            else:
                at = r.get("at", [0, 0])
                x0 = p.L(at[0], f"{rid}.at.x", True); y0 = p.L(at[1], f"{rid}.at.y", True)
            pts = [(x0, y0), (x0 + w, y0), (x0 + w, y0 + dd), (x0, y0 + dd)]
            sides = {"S": 0, "E": 1, "N": 2, "W": 3}
        room = Room(rid, r.get("name", rid), pts, ceiling, r.get("use", ""), r.get("floor_level", "upper"), sides)
        room.story = str(r.get("story") or "")
        room.floor_z = _floor_z(r.get("floor_z", 0), f"{rid}.floor_z")
        _validate_poly(room)
        rooms[rid] = room
    _check_overlaps(list(rooms.values()))

    def side_ok(rid, side):
        if rid not in rooms:
            raise ModelError(f"unknown room {rid}")
        rm = rooms[rid]
        if side not in rm.sides:
            raise ModelError(f"{rid}: unknown side '{side}' (valid: {', '.join(rm.sides)})")

    openings = []
    for i, o in enumerate(d.get("openings", [])):
        side_ok(o.get("room"), o.get("side"))
        kind = o.get("type", "door")
        if kind not in ("door", "window", "cased"):
            raise ModelError(f"opening {i}: type must be door, window or cased")
        openings.append(Opening(o["room"], o["side"], kind,
                                p.L(o.get("offset"), f"opening {i}.offset", True),
                                p.L(o.get("width"), f"opening {i}.width"),
                                p.L(o.get("height", "80in" if kind != "window" else "48in"), f"opening {i}.height"),
                                p.L(o.get("sill", "0in" if kind != "window" else "36in"), f"opening {i}.sill", True),
                                o.get("status", "existing"), o.get("label", ""), o.get("swing", "in-left")))
    removals = []
    for i, r in enumerate(d.get("removals", [])):
        side_ok(r.get("room"), r.get("side"))
        removals.append(Removal(r["room"], r["side"], p.L(r.get("offset", "0in"), f"removal {i}.offset", True),
                                p.L(r.get("length"), f"removal {i}.length")))
    bearing = {}
    for b in d.get("bearing", []):
        side_ok(b.get("room"), b.get("side"))
        v = b.get("bearing", "yes")
        if v not in ("yes", "no", "unknown"):
            raise ModelError("bearing must be yes, no or unknown")
        bearing[(b["room"], b["side"])] = v

    def lens(sec, keys):
        out = dict(d.get(sec, {}) or {})
        for k in keys:
            if k in out and out[k] is not None:
                out[k] = p.L(out[k], f"{sec}.{k}", True)
        return out

    kitchen = d.get("kitchen", {}) or {}
    k2 = {"base_runs": [], "upper_runs": [], "island": None}
    for kind in ("base_runs", "upper_runs"):
        for i, run in enumerate(kitchen.get(kind, [])):
            side_ok(run.get("room"), run.get("side"))
            k2[kind].append({"room": run["room"], "side": run["side"],
                             "offset": p.L(run.get("offset", "0in"), f"kitchen.{kind}[{i}].offset", True),
                             "length": p.L(run.get("length"), f"kitchen.{kind}[{i}].length")})
    if kitchen.get("island"):
        isl = kitchen["island"]
        if isl.get("room") not in rooms:
            raise ModelError("kitchen.island.room unknown")
        k2["island"] = {"room": isl["room"], "x": p.L(isl.get("x"), "island.x", True), "y": p.L(isl.get("y"), "island.y", True),
                        "w": p.L(isl.get("w"), "island.w"), "d": p.L(isl.get("d"), "island.d")}
    if kitchen.get("sink"):
        sk = kitchen["sink"]; ri = int(sk.get("run", 0))
        if not (0 <= ri < len(k2["base_runs"])):
            raise ModelError(f"kitchen.sink.run {ri} is not a base run")
        cc = p.L(sk.get("center"), "kitchen.sink.center")
        if cc > k2["base_runs"][ri]["length"]:
            raise ModelError("kitchen.sink.center is past the end of its base run")
        k2["sink"] = {"run": ri, "center": cc}
    raw_baths = d.get("baths") or ([d["bath"]] if d.get("bath") else [])
    baths = []
    for j, bath in enumerate(raw_baths):
        if bath.get("room") and bath["room"] not in rooms:
            raise ModelError(f"baths[{j}].room '{bath['room']}' is not a room")
        b_ = {"room": bath.get("room"), "fixtures": []}
        for i, f in enumerate(bath.get("fixtures", [])):
            f2 = dict(f)
            if f2.get("type") not in ("toilet", "vanity", "shower", "tub"):
                raise ModelError(f"baths[{j}].fixtures[{i}].type must be toilet, vanity, shower or tub")
            for k in ("offset", "width", "depth"):
                if k in f2:
                    f2[k] = p.L(f2[k], f"bath.fixtures[{i}].{k}", True)
            if f2.get("type") == "tub":
                f2.setdefault("width", 60.0); f2.setdefault("depth", 30.0)
            if f2.get("side"):
                side_ok(bath.get("room"), f2["side"])
            b_["fixtures"].append(f2)
        baths.append(b_)
    b2 = baths[0] if baths else {"room": None, "fixtures": []}
    deck = lens("deck", ["width", "depth", "height", "cantilever", "post_spacing", "footing_dia", "footing_depth", "stair_width", "stair_offset"])
    roof = lens("roof", ["length", "width", "overhang"])
    asbuilt.normalize(d, list(rooms.values()))
    proj = Project(meta, trade, list(rooms.values()), openings, removals, bearing, ext_t, int_t,
                   k2, b2, deck, roof, p.warnings, d, baths, shared_gap)
    return proj

def _floor_z(value, field):
    """Finish-floor height in inches. Unlike other lengths, this may be negative (a basement)."""
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        if math.isnan(value) or math.isinf(value):
            raise ModelError(f"{field}: not a number")
        return float(value)
    text = str(value).strip()
    sign = 1.0
    if text.startswith("-"):
        sign = -1.0
        text = text[1:].strip()
    try:
        inches, _warnings = parse_length(text, "in", field)
    except UnitError as exc:
        raise ModelError(str(exc))
    return sign * inches

def _validate_poly(room):
    pts = room.poly
    n = len(pts)
    if n < 4:
        raise ModelError(f"{room.id}: a room needs at least 4 corners")
    # orientation -> CCW
    area2 = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    if abs(area2) < 1e-6:
        raise ModelError(f"{room.id}: zero area")
    if area2 < 0:
        pts.reverse()
        if room.sides:
            room.sides = {"S": 0, "E": 1, "N": 2, "W": 3}
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        if abs(a[0] - b[0]) > 1e-6 and abs(a[1] - b[1]) > 1e-6:
            raise ModelError(f"{room.id}: angled wall between corner {i+1} and {(i+1)%n+1}; only square (90 degree) corners are supported in v0.1")
        if abs(a[0] - b[0]) + abs(a[1] - b[1]) < 2:
            raise ModelError(f"{room.id}: wall segment {i+1} is under 2 inches; check the corner points")
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _seg_intersect(pts[i], pts[(i + 1) % n], pts[j], pts[(j + 1) % n]):
                raise ModelError(f"{room.id}: walls cross each other (segments {i+1} and {j+1})")
    if not room.sides:
        room.sides = {f"e{i+1}": i for i in range(n)}
    # collinear consecutive edges are fine but merge-worthy; leave as-is

def _seg_intersect(p1, p2, p3, p4):
    def orient(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)
    def on(a, b, c):
        return min(a[0], b[0]) - 1e-9 <= c[0] <= max(a[0], b[0]) + 1e-9 and min(a[1], b[1]) - 1e-9 <= c[1] <= max(a[1], b[1]) + 1e-9
    o1, o2, o3, o4 = orient(p1, p2, p3), orient(p1, p2, p4), orient(p3, p4, p1), orient(p3, p4, p2)
    if o1 != o2 and o3 != o4:
        return True
    if o1 == 0 and on(p1, p2, p3): return True
    if o2 == 0 and on(p1, p2, p4): return True
    if o3 == 0 and on(p3, p4, p1): return True
    if o4 == 0 and on(p3, p4, p2): return True
    return False

def poly_area(pts):
    n = len(pts)
    return abs(sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))) / 2

def point_in_poly(x, y, pts):
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xi:
                inside = not inside
    return inside

def _check_overlaps(rooms):
    for i, a in enumerate(rooms):
        for b in rooms[i + 1:]:
            if a.story != b.story:
                continue
            # sample: any vertex strictly inside the other, or edge crossings
            for (x, y) in a.poly:
                if point_in_poly(x, y, b.poly) and not _on_boundary(x, y, b.poly):
                    raise ModelError(f"rooms {a.id} and {b.id} overlap")
            for (x, y) in b.poly:
                if point_in_poly(x, y, a.poly) and not _on_boundary(x, y, a.poly):
                    raise ModelError(f"rooms {a.id} and {b.id} overlap")
            ax = [q[0] for q in a.poly]; ay = [q[1] for q in a.poly]
            bx = [q[0] for q in b.poly]; by = [q[1] for q in b.poly]
            cx = (max(min(ax), min(bx)) + min(max(ax), max(bx))) / 2
            cy = (max(min(ay), min(by)) + min(max(ay), max(by))) / 2
            if point_in_poly(cx, cy, a.poly) and point_in_poly(cx, cy, b.poly):
                raise ModelError(f"rooms {a.id} and {b.id} overlap")

def _on_boundary(x, y, pts):
    n = len(pts)
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        if min(x1, x2) - 1e-6 <= x <= max(x1, x2) + 1e-6 and min(y1, y2) - 1e-6 <= y <= max(y1, y2) + 1e-6:
            if abs((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) < 1e-6:
                return True
    return False
