"""Deterministic wall geometry: rooms -> merged wall pieces, openings, removals.

Rooms are interior-face polygons (CCW). Each room edge becomes one or more wall
pieces: shared with a neighbour (interior partition, thickness = gap between
faces) or exterior (exterior thickness). Openings and removals are mapped onto
pieces by interval. Everything is in inches; nothing here is approximate.
"""
from dataclasses import dataclass, field
from .model import ModelError

TOL = 0.01
MAX_SHARED_GAP = 8.0

@dataclass
class Edge:
    room: str
    side: str
    idx: int
    axis: str       # 'h' (runs along x) or 'v' (runs along y)
    face: float     # y for h, x for v (interior face line)
    lo: float
    hi: float
    normal: int     # +1 / -1 outward along the perpendicular axis

@dataclass
class Piece:
    id: str
    axis: str
    center: float
    lo: float
    hi: float
    t: float
    exterior: bool
    refs: list = field(default_factory=list)       # [(room, side, face, normal)]
    bearing: str = "no"
    ext_lo: float = 0.0
    ext_hi: float = 0.0
    openings: list = field(default_factory=list)   # Opening objects mapped (abs lo, hi)
    removed: list = field(default_factory=list)    # (abs lo, abs hi)

    def rect(self, lo=None, hi=None):
        a = self.lo - self.ext_lo if lo is None else lo
        b = self.hi + self.ext_hi if hi is None else hi
        c0, c1 = self.center - self.t / 2, self.center + self.t / 2
        if self.axis == "h":
            return (a, c0, b, c1)
        return (c0, a, c1, b)

    @property
    def length(self):
        return self.hi - self.lo

def room_edges(room):
    pts = room.poly
    n = len(pts)
    inv = {v: k for k, v in room.sides.items()}
    out = []
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        if abs(y1 - y2) < TOL:
            # CCW polygon: moving +x means interior is above -> outward normal -y
            normal = -1 if x2 > x1 else 1
            out.append(Edge(room.id, inv[i], i, "h", y1, min(x1, x2), max(x1, x2), normal))
        else:
            normal = 1 if y2 > y1 else -1
            out.append(Edge(room.id, inv[i], i, "v", x1, min(y1, y2), max(y1, y2), normal))
    return out

def _subtract(intervals, lo, hi):
    out = []
    for a, b in intervals:
        if hi <= a + TOL or lo >= b - TOL:
            out.append((a, b)); continue
        if lo > a + TOL: out.append((a, lo))
        if hi < b - TOL: out.append((hi, b))
    return out

def build_walls(project):
    rooms = {r.id: r for r in project.rooms}
    edges = [e for r in project.rooms for e in room_edges(r)]
    # Default 8in. A project can raise it (walls.shared_gap) so a measured brick wall
    # still joins as one partition. Walls are only shared inside one story.
    limit = getattr(project, "shared_gap", None) or MAX_SHARED_GAP
    pieces = []
    shared_done = set()
    for e in edges:
        free = [(e.lo, e.hi)]
        for f in edges:
            if f.room == e.room or f.axis != e.axis or f.normal != -e.normal:
                continue
            if rooms[f.room].story != rooms[e.room].story:
                continue
            gap = (f.face - e.face) * e.normal
            if gap <= TOL or gap > limit:
                continue
            lo, hi = max(e.lo, f.lo), min(e.hi, f.hi)
            if hi - lo <= TOL:
                continue
            free = _subtract(free, lo, hi)
            key = tuple(sorted([(e.room, e.side), (f.room, f.side)])) + (round(lo, 2), round(hi, 2))
            if key in shared_done:
                continue
            shared_done.add(key)
            pieces.append(Piece("", e.axis, e.face + e.normal * gap / 2, lo, hi, gap, False,
                                [(e.room, e.side, e.face, e.normal), (f.room, f.side, f.face, f.normal)]))
        shared_t = [pc.t for pc in pieces if not pc.exterior and any(rf[0] == e.room and rf[1] == e.side for rf in pc.refs)]
        for a, b in free:
            if b - a <= TOL:
                continue
            # A short free piece between two shared stretches of the same edge is a T-junction where
            # a partition meets this wall (found in the full-house run). It is interior, not exterior.
            if shared_t and a > e.lo + TOL and b < e.hi - TOL and (b - a) <= limit + TOL:
                t_ = max(shared_t)
                pieces.append(Piece("", e.axis, e.face + e.normal * t_ / 2, a, b, t_, False, [(e.room, e.side, e.face, e.normal)]))
                continue
            pieces.append(Piece("", e.axis, e.face + e.normal * project.ext_t / 2, a, b, project.ext_t, True,
                                [(e.room, e.side, e.face, e.normal)]))
    pieces.sort(key=lambda p: (p.axis, round(p.center, 2), p.lo))
    for i, p in enumerate(pieces):
        p.id = f"W{i+1}"
        p.bearing = "yes" if p.exterior else "unknown"
        for (rid, side, _f, _n) in p.refs:
            v = project.bearing.get((rid, side))
            if v:
                p.bearing = v
    _extend_corners(project, pieces, rooms)
    _map_openings(project, pieces)
    _map_removals(project, pieces)
    return pieces

def _piece_at(pieces, rid, side, pos):
    for p in pieces:
        for (r, s, _f, _n) in p.refs:
            if r == rid and s == side and p.lo - TOL <= pos <= p.hi + TOL:
                return p
    return None

def _extend_corners(project, pieces, rooms):
    for p in pieces:
        for end in ("lo", "hi"):
            coord = p.lo if end == "lo" else p.hi
            ext = 0.0
            for (rid, side, face, normal) in p.refs:
                room = rooms[rid]
                n = len(room.poly)
                for vi, (vx, vy) in enumerate(room.poly):
                    on = (abs(vx - coord) < TOL and abs(vy - face) < TOL) if p.axis == "h" else (abs(vy - coord) < TOL and abs(vx - face) < TOL)
                    if not on:
                        continue
                    a = room.poly[vi - 1]; b = room.poly[(vi + 1) % n]
                    cross = (vx - a[0]) * (b[1] - vy) - (vy - a[1]) * (b[0] - vx)
                    if cross <= 0:
                        continue   # concave corner: neighbour wall covers it
                    # the other edge at this vertex
                    other_idx = vi if room.sides and _edge_axis(room, vi) != p.axis else (vi - 1) % n
                    inv = {v: k for k, v in room.sides.items()}
                    oside = inv[other_idx]
                    q = _piece_at(pieces, rid, oside, vy if p.axis == "h" else vx)
                    if q is not None:
                        ext = max(ext, q.t)
            if end == "lo": p.ext_lo = ext
            else: p.ext_hi = ext

def _edge_axis(room, i):
    (x1, y1), (x2, y2) = room.poly[i], room.poly[(i + 1) % len(room.poly)]
    return "h" if abs(y1 - y2) < TOL else "v"

def side_interval(project, rid, side):
    room = next(r for r in project.rooms if r.id == rid)
    e = next(e for e in room_edges(room) if e.side == side)
    return e

def _map_openings(project, pieces):
    for i, o in enumerate(project.openings):
        e = side_interval(project, o.room, o.side)
        lo, hi = e.lo + o.offset, e.lo + o.offset + o.width
        if hi > e.hi + TOL:
            raise ModelError(f"opening {i+1} ({o.kind} on {o.room} {o.side}) runs {hi - e.hi:.2f}in past the end of the wall")
        p = _piece_at(pieces, o.room, o.side, (lo + hi) / 2)
        if p is None or lo < p.lo - TOL or hi > p.hi + TOL:
            raise ModelError(f"opening {i+1} ({o.kind} on {o.room} {o.side}) straddles a wall corner or junction")
        if o.kind == "window" and not p.exterior:
            raise ModelError(f"opening {i+1}: window on an interior wall ({o.room} {o.side})")
        for (_o, a, b) in p.openings:
            if lo < b - TOL and hi > a + TOL and _vertical_overlap(o, _o):
                raise ModelError(f"opening {i+1} overlaps another opening on wall {p.id}")
        room = next(r for r in project.rooms if r.id == o.room)
        # An as-built record keeps the measured window even when the head is in the wall above the ceiling.
        if o.kind == "window" and o.sill + o.height > room.ceiling - 6 and not project.raw.get("as_built"):
            raise ModelError(f"opening {i+1}: window head at {o.sill + o.height:.1f}in leaves under 6in to the ceiling for a header")
        p.openings.append((o, lo, hi))


def _vertical_overlap(a, b):
    """True when two openings occupy the same height. A transom above a window does not."""
    def span(opening):
        sill = opening.sill if opening.kind == "window" else 0.0
        return sill, sill + opening.height
    a0, a1 = span(a)
    b0, b1 = span(b)
    return a0 < b1 - TOL and b0 < a1 - TOL

def _map_removals(project, pieces):
    for i, r in enumerate(project.removals):
        e = side_interval(project, r.room, r.side)
        lo, hi = e.lo + r.offset, e.lo + r.offset + r.length
        if hi > e.hi + TOL:
            raise ModelError(f"removal {i+1} runs past the end of {r.room} {r.side}")
        p = _piece_at(pieces, r.room, r.side, (lo + hi) / 2)
        if p is None or lo < p.lo - TOL or hi > p.hi + TOL:
            raise ModelError(f"removal {i+1} crosses a wall junction; split it")
        for (_o, a, b) in p.openings:
            if lo < b - TOL and hi > a + TOL:
                raise ModelError(f"removal {i+1} overlaps an opening on {p.id}; remove the opening from the model first")
        p.removed.append((lo, hi))

def extents(pieces, extra=None):
    xs, ys = [], []
    for p in pieces:
        x0, y0, x1, y1 = p.rect()
        xs += [x0, x1]; ys += [y0, y1]
    if extra:
        for (x, y) in extra:
            xs.append(x); ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)
