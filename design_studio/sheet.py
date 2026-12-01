"""Sheet frame and drawing helpers (vector, true scale).

Layout pattern reused from the existing construction-sheet rules Carter's team
already uses (11 x 8.5 landscape, title column on the right, title strip along
the bottom, view bubbles + titles + scale + qualifier, legend, WHAT'S INCLUDED
ending with NOT included, TO CONFIRM, sheet index, revisions). Branding here is
neutral and belongs to this new product only.
"""
from reportlab.lib.colors import HexColor, white
from reportlab.lib.utils import simpleSplit

INK = HexColor("#262626"); DARK = HexColor("#555555"); MUTED = HexColor("#8A8A8A")
POCHE = HexColor("#BDBDBD"); PAPER = HexColor("#F4F2EE"); ACCENT = HexColor("#1F6F5C"); WARN = HexColor("#B4432F")
PT = 72.0
PAGE_W, PAGE_H = 11 * PT, 8.5 * PT
FRAME = 0.25 * PT
TITLE_W = 2.70 * PT
STRIP_H = 0.62 * PT
FIELD_X0 = FRAME; FIELD_Y0 = FRAME + STRIP_H
FIELD_X1 = PAGE_W - FRAME - TITLE_W; FIELD_Y1 = PAGE_H - FRAME
STD_SCALES = [(1.0, '1" = 1\'-0"'), (0.75, '3/4" = 1\'-0"'), (0.5, '1/2" = 1\'-0"'), (0.375, '3/8" = 1\'-0"'),
              (0.25, '1/4" = 1\'-0"'), (0.1875, '3/16" = 1\'-0"'), (0.125, '1/8" = 1\'-0"'), (0.09375, '3/32" = 1\'-0"'), (0.0625, '1/16" = 1\'-0"')]
DISCLAIMER = "Prepared by a residential designer, not a registered architect or engineer. Not for construction."
T_TITLE, T_HEAD, T_BODY, T_SMALL, T_MIN = 12, 8.5, 7.0, 6.4, 6.0     # one type scale for every sheet
BANNERS = {"draft-quote": ("DRAFT", "FOR CLIENT QUOTE", "NOT FOR CONSTRUCTION"),
           "permit": ("PERMIT", "FOR PERMIT REVIEW", "NOT FOR CONSTRUCTION"),
           "review": ("REVIEW", "FOR CLIENT + ENGINEER", "NOT FOR CONSTRUCTION")}
DISCIPLINE = {"G": "General", "D": "Demolition", "A": "Architectural", "S": "Structural", "Q": "Quantities"}

def pick_scale(w_in, h_in, box_w_pt, box_h_pt):
    """Largest standard architectural scale that fits model extents (inches)."""
    for s, label in STD_SCALES:
        if (w_in / 12) * s * PT <= box_w_pt and (h_in / 12) * s * PT <= box_h_pt:
            return s, label
    from .model import ModelError
    raise ModelError("drawing is too large for one 11 x 8.5 sheet even at 1/16\" = 1'-0\"; split it into match-lined views (not supported yet)")

class View:
    """Maps model inches to paper points at a true architectural scale."""
    def __init__(self, c, s, x0_model, y0_model, x0_pt, y0_pt):
        self.c, self.s = c, s
        self.k = s * PT / 12.0          # points per model inch
        self.mx, self.my, self.px, self.py = x0_model, y0_model, x0_pt, y0_pt
        self.dims = []                  # recorded for the scale-accuracy test
        self.boxes = []                 # paper-space text boxes, for collision avoidance
    def free_spot(self, x, y, w, h, step=9, tries=14):
        """Nearest spot (searching down then up) where a w x h label doesn't hit placed text."""
        for i in range(tries):
            for sgn in (1, -1):
                yy = y - sgn * i * step
                box = (x - w / 2, yy - h / 2, x + w / 2, yy + h / 2)
                if not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in self.boxes):
                    return x, yy
        return x, y
    def P(self, x, y):
        return self.px + (x - self.mx) * self.k, self.py + (y - self.my) * self.k
    def line(self, x1, y1, x2, y2, w=0.5, dash=None, color=INK):
        c = self.c; c.setStrokeColor(color); c.setLineWidth(w); c.setDash(*(dash or ([], 0)))
        a, b = self.P(x1, y1); d, e = self.P(x2, y2); c.line(a, b, d, e); c.setDash([], 0)
    def rect(self, x0, y0, x1, y1, w=0.5, fill=None, dash=None, color=INK, stroke=True):
        c = self.c; a, b = self.P(min(x0, x1), min(y0, y1)); d, e = self.P(max(x0, x1), max(y0, y1))
        c.setStrokeColor(color); c.setLineWidth(w); c.setDash(*(dash or ([], 0)))
        if fill is not None: c.setFillColor(fill)
        c.rect(a, b, d - a, e - b, stroke=1 if stroke else 0, fill=1 if fill is not None else 0); c.setDash([], 0)
    def text(self, x, y, s, size=6.5, font="Helvetica", align="c", color=INK, rot=0):
        c = self.c; a, b = self.P(x, y); c.saveState(); c.translate(a, b); c.rotate(rot)
        c.setFillColor(color); c.setFont(font, size)
        {"c": c.drawCentredString, "l": c.drawString, "r": c.drawRightString}[align](0, 0, s); c.restoreState()
    def dim(self, p1, p2, side, off_pt, text, ext_from=None):
        """Axis-aligned dimension. side: +1/-1 offset direction (model axes). off_pt: paper offset."""
        c = self.c
        (x1, y1), (x2, y2) = p1, p2
        a1 = self.P(x1, y1); a2 = self.P(x2, y2)
        horiz = abs(y1 - y2) < 1e-6
        if horiz:
            yl = a1[1] + side * off_pt
            L = ((a1[0], yl), (a2[0], yl)); ext = [((a1[0], a1[1] + side * 2), (a1[0], yl + side * 3)), ((a2[0], a2[1] + side * 2), (a2[0], yl + side * 3))]
        else:
            xl = a1[0] + side * off_pt
            L = ((xl, a1[1]), (xl, a2[1])); ext = [((a1[0] + side * 2, a1[1]), (xl + side * 3, a1[1])), ((a2[0] + side * 2, a2[1]), (xl + side * 3, a2[1]))]
        c.setStrokeColor(INK); c.setLineWidth(0.4)
        for (u, v) in ext: c.line(u[0], u[1], v[0], v[1])
        c.line(L[0][0], L[0][1], L[1][0], L[1][1])
        c.setLineWidth(1.0)
        for (u, v) in L:
            c.line(u - 2.2, v - 2.2, u + 2.2, v + 2.2)
        mx, my = (L[0][0] + L[1][0]) / 2, (L[0][1] + L[1][1]) / 2
        c.saveState(); c.translate(mx, my)
        if not horiz: c.rotate(90)
        c.setFont("Helvetica-Bold", 6.6); c.setFillColor(INK)
        length_pt = abs(L[1][0] - L[0][0]) + abs(L[1][1] - L[0][1])
        tw = c.stringWidth(text, "Helvetica-Bold", 6.6)
        if tw + 4 > length_pt:        # short dimension: text outside the line
            c.drawString(length_pt / 2 + 3, 1.6, text); x0t, x1t = length_pt / 2 + 3, length_pt / 2 + 3 + tw
        else:
            c.drawCentredString(0, 1.6, text); x0t, x1t = -tw / 2, tw / 2
        c.restoreState()
        self.boxes.append((mx + x0t, my, mx + x1t, my + 8) if horiz else (mx - 8, my + x0t, mx, my + x1t))
        self.dims.append({"p1": p1, "p2": p2, "text": text, "line_pt": L, "k": self.k})
    def leader(self, tx, ty, lx_pt, ly_pt, txt, size=6.4):
        """Leader from a model target to an absolute paper label point."""
        c = self.c; a, b = self.P(tx, ty)
        lines = txt.split("\n"); tw = max(c.stringWidth(l, "Helvetica", size) for l in lines); th = len(lines) * (size + 1.5)
        cxl = lx_pt + 2 + tw / 2 if lx_pt >= a else lx_pt - 2 - tw / 2
        _x, ly2 = self.free_spot(cxl, ly_pt - th / 2 + size / 2, tw + 4, th + 2)
        ly_pt = ly2 + th / 2 - size / 2
        self.boxes.append((cxl - tw / 2 - 2, ly_pt - th + size / 2, cxl + tw / 2 + 2, ly_pt + size))
        c.setStrokeColor(INK); c.setLineWidth(0.45); c.line(a, b, lx_pt, ly_pt)
        c.setFillColor(ACCENT); c.circle(a, b, 1.4, stroke=0, fill=1)
        c.setFillColor(INK); c.setFont("Helvetica", size)
        for i, ln in enumerate(txt.split("\n")):
            if lx_pt >= a: c.drawString(lx_pt + 2, ly_pt - 2 - i * (size + 1.5), ln)
            else: c.drawRightString(lx_pt - 2, ly_pt - 2 - i * (size + 1.5), ln)

def view_title(c, x, y, num, sheet_no, title, scale_label, qualifier, width=3.6 * PT):
    c.setStrokeColor(INK); c.setLineWidth(0.75); c.circle(x + 9, y + 2, 9, stroke=1, fill=0)
    c.line(x, y + 2, x + 18, y + 2)
    c.setFont("Helvetica-Bold", 7); c.setFillColor(INK); c.drawCentredString(x + 9, y + 4.5, str(num))
    c.setFont("Helvetica", 5); c.drawCentredString(x + 9, y - 4, sheet_no)
    c.setFont("Helvetica-Bold", 8.5); c.drawString(x + 24, y + 4, _spaced(title.upper()))
    c.setLineWidth(0.75); c.line(x + 24, y + 1, x + 24 + width, y + 1)
    c.setFont("Helvetica-Oblique", 6.8); c.drawString(x + 24, y - 8, f"{scale_label}  \u00b7  {qualifier}")

def _spaced(s):
    return " ".join(s)

def scale_bar(c, x, y, s, feet=4):
    k = s * PT
    c.setStrokeColor(INK); c.setLineWidth(0.5)
    for i in range(feet):
        c.setFillColor(INK if i % 2 == 0 else white)
        c.rect(x + i * k, y, k, 3, stroke=1, fill=1)
    c.setFont("Helvetica", 5.5); c.setFillColor(INK)
    for i in range(feet + 1):
        c.drawCentredString(x + i * k, y + 5, f"{i}'")
    return {"x0": x, "x1": x + feet * k, "feet": feet}

import os
ROOT = os.path.join(os.path.dirname(__file__), "..")

def brand_colors(brand):
    col = (brand or {}).get("colors", {})
    return (HexColor(col.get("navy", "#1F6F5C")), HexColor(col.get("sky", "#8AB8A8")), HexColor(col.get("terracotta", "#B4432F")))

def contractor_block(c, x, y_top, w, brand, logo_h=0.62 * PT):
    """Contractor logo + name + sample contact lines. Returns the y below the block."""
    navy, sky, terra = brand_colors(brand)
    lp = os.path.join(ROOT, brand["logo"]) if brand.get("logo") else None
    y = y_top
    if lp and os.path.exists(lp):
        from reportlab.lib.utils import ImageReader
        img = ImageReader(lp); iw, ih = img.getSize(); lw = logo_h * iw / ih
        c.drawImage(img, x, y - logo_h, lw, logo_h, mask="auto")
        tx = x + lw + 6; tw = w - lw - 6
        c.setFillColor(navy); c.setFont("Helvetica-Bold", 8.6)
        yy = y - 10
        for ln in simpleSplit(brand["name"], "Helvetica-Bold", 8.6, tw):
            c.drawString(tx, yy, ln); yy -= 9.5
        c.setFillColor(INK); c.setFont("Helvetica", 6.0)
        for ln in [brand.get("phone", ""), brand.get("email", ""), brand.get("license", "")]:
            if ln: c.drawString(tx, yy, ln); yy -= 7
        c.setFillColor(terra); c.setFont("Helvetica-Oblique", 6.0); c.drawString(tx, yy, brand.get("sample_label", ""))
        y = min(y - logo_h, yy) - 4
    else:
        c.setFillColor(navy); c.setFont("Helvetica-Bold", 11); c.drawString(x, y - 10, brand["name"]); y -= 18
    c.setStrokeColor(terra); c.setLineWidth(1.2); c.line(x, y, x + w, y)
    c.setStrokeColor(sky); c.setLineWidth(0.6); c.line(x, y - 2.2, x + w, y - 2.2)
    return y - 12

def frame(c, meta, sheet, n_of, sheets, status, included, to_confirm, revisions, brand=None):
    c.setFillColor(white); c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    draft_stamp(c, status, meta["date"])
    c.setStrokeColor(INK); c.setLineWidth(1); c.rect(FRAME, FRAME, PAGE_W - 2 * FRAME, PAGE_H - 2 * FRAME)
    tx = PAGE_W - FRAME - TITLE_W
    c.setFillColor(PAPER); c.rect(tx, FRAME, TITLE_W, PAGE_H - 2 * FRAME, stroke=0, fill=1)
    c.setStrokeColor(INK); c.line(tx, FRAME, tx, PAGE_H - FRAME); c.line(FRAME, FRAME + STRIP_H, tx, FRAME + STRIP_H)
    x = tx + 12; w = TITLE_W - 24
    band = ACCENT
    if brand:
        band, _sky, _terra = brand_colors(brand)
        y = contractor_block(c, x, PAGE_H - FRAME - 10, w, brand)
    else:
        y = PAGE_H - FRAME - 22
        c.setFillColor(ACCENT); c.setFont("Helvetica-Bold", 12); c.drawString(x, y, "Rebuilt Designer")
        y -= 26
    y = _label(c, x, y, w, "PROJECT")
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 9.5)
    for ln in simpleSplit(f"{meta['client']} \u2014 {meta['name']}", "Helvetica-Bold", 9.5, w):
        c.drawString(x, y, ln); y -= 11
    c.setFont("Helvetica", 7.5)
    for ln in simpleSplit(meta["address"], "Helvetica", 7.5, w):
        c.drawString(x, y, ln); y -= 9
    y -= 4
    head, l1, l2 = BANNERS[status]
    c.setFillColor(band if status != "review" else white); c.setStrokeColor(band)
    c.rect(x, y - 34, w, 36, stroke=1, fill=1)
    c.setFillColor(white if status != "review" else band)
    c.setFont("Helvetica-Bold", 12); c.drawCentredString(x + w / 2, y - 12, _spaced(head))
    c.setFont("Helvetica-Bold", 6.3); c.drawCentredString(x + w / 2, y - 21, l1); c.drawCentredString(x + w / 2, y - 29, l2)
    y -= 46
    y = _label(c, x, y, w, "WHAT'S INCLUDED")
    y = _bullets(c, x, y, w, included, square=True, max_lines=13)
    y -= 4
    y = _label(c, x, y, w, "TO CONFIRM")
    y = _bullets(c, x, y, w, to_confirm or ["Nothing open."], square=False, max_lines=16, floor=FRAME + 160)
    if len(sheets) > 1:
        y -= 4; y = _label(c, x, y, w, "SHEET INDEX")
        for no, title in sheets:
            c.setFont("Helvetica-Bold" if no == sheet[0] else "Helvetica", 6.6); c.setFillColor(INK)
            c.drawString(x, y, f"{no}   {title}"); y -= 8.5
    # revisions table: REV | DATE | DESCRIPTION | BY
    rows = revisions or [(meta.get("revision", "0"), meta["date"], "First issue for client quote", meta.get("designer_initials", "RD"))]
    ry = FRAME + 14 + 9 * (len(rows) + 1)
    _label(c, x, ry + 14, w, "REVISIONS")
    colx = [x, x + 22, x + 72, x + w - 16]
    c.setFont("Helvetica-Bold", 5.8); c.setFillColor(DARK)
    for cx_, h in zip(colx, ["REV", "DATE", "DESCRIPTION", "BY"]): c.drawString(cx_, ry, h)
    c.setStrokeColor(MUTED); c.setLineWidth(0.4); c.line(x, ry - 2.5, x + w, ry - 2.5)
    c.setFont("Helvetica", 6.2); c.setFillColor(INK)
    for i, row in enumerate(rows):
        yy = ry - 10 - 9 * i
        for cx_, val in zip(colx, row): c.drawString(cx_, yy, str(val))
        c.line(x, yy - 2.5, x + w, yy - 2.5)
    # platform credit: separate from the contractor brand, small and neutral
    c.setFillColor(MUTED); c.setFont("Helvetica", 5.6)
    c.drawString(x, FRAME + 5, "Plans made with Rebuilt Designer")
    # title strip
    sx = FRAME; c.setFillColor(INK); c.rect(sx, FRAME, 0.9 * PT, STRIP_H, stroke=0, fill=1)
    c.setFillColor(PAPER); c.setFont("Helvetica", 6.0); c.drawString(sx + 6, FRAME + STRIP_H - 9, "S H E E T")
    c.setFont("Helvetica-Bold", 17); c.drawString(sx + 6, FRAME + 15, sheet[0])
    c.setFont("Helvetica", 6.0); c.drawString(sx + 6, FRAME + 5, n_of)
    cols = [(1.0, "TITLE", sheet[1], DISCIPLINE.get(sheet[0][0], "")), (3.25, "DATE", meta["date"], ""), (4.15, "REV", meta.get("revision", "0") if meta.get("revision", "0") != "0" else "\u2014", ""),
            (4.7, "PREPARED BY", meta.get("designer", ""), DISCLAIMER)]
    for (cx, lab, val, sub) in cols:
        X = FRAME + cx * PT
        c.setFillColor(MUTED); c.setFont("Helvetica", 6.0); c.drawString(X, FRAME + STRIP_H - 9, _spaced(lab))
        c.setFillColor(INK); c.setFont("Helvetica", 8.5); c.drawString(X, FRAME + 22, val)
        if sub:
            c.setFont("Helvetica-Oblique", 6.0)
            for j, ln in enumerate(simpleSplit(sub, "Helvetica-Oblique", 6.0, PAGE_W - FRAME - TITLE_W - X - 6)[:2]):
                c.drawString(X, FRAME + 13 - j * 7, ln)

def draft_stamp(c, status, date):
    """Faint diagonal watermark under the drawing so a printed draft can't pass as an issued set."""
    if status == "issued": return
    head = BANNERS.get(status, BANNERS["draft-quote"])[0]
    c.saveState()
    cx, cy = (FIELD_X0 + FIELD_X1) / 2, (FIELD_Y0 + FIELD_Y1) / 2
    c.translate(cx, cy); c.rotate(28)
    c.setFillColor(WARN); c.setFillAlpha(0.07); c.setFont("Helvetica-Bold", 120); c.drawCentredString(0, -40, head)
    c.setFillAlpha(0.16); c.setFont("Helvetica-Bold", 13); c.drawCentredString(0, -66, f"FOR QUOTE ONLY \u00b7 NOT FOR CONSTRUCTION \u00b7 {date}")
    c.restoreState()

def _label(c, x, y, w, txt):
    c.setFillColor(DARK); c.setFont("Helvetica", 6.2); c.drawString(x, y, _spaced(txt))
    c.setStrokeColor(DARK); c.setLineWidth(0.5); c.line(x, y - 3, x + w, y - 3)
    return y - 13

def _bullets(c, x, y, w, items, square=True, max_lines=12, floor=0):
    c.setFont("Helvetica", 6.6); c.setFillColor(INK); n = 0
    for it in items:
        lines = simpleSplit(it, "Helvetica", 6.6, w - 10)
        if n + len(lines) > max_lines or y - 8 * len(lines) < floor:
            c.setFont("Helvetica-Oblique", 6.3); c.drawString(x + 10, y, f"+ {len(items) - items.index(it)} more on G-1"); y -= 9
            c.setFont("Helvetica", 6.6)
            break
        if square: c.rect(x, y + 0.5, 3.6, 3.6, stroke=0, fill=1)
        else:
            c.setLineWidth(0.5); c.rect(x, y, 5, 5, stroke=1, fill=0)
        for ln in lines:
            c.drawString(x + 10, y, ln); y -= 8; n += 1
        y -= 1.5
    return y

def wrap_block(c, x, y, w, lines, size=6.8, font="Helvetica", lead=8.4, numbered=False, floor=FIELD_Y0 + 6):
    c.setFont(font, size); c.setFillColor(INK)
    for i, t in enumerate(lines):
        pre = f"{i+1}. " if numbered else ""
        for j, ln in enumerate(simpleSplit(pre + t, font, size, w)):
            if y < floor: return y
            c.drawString(x + (0 if j == 0 else (8 if numbered else 0)), y, ln); y -= lead
        y -= 1.5
    return y


def draw_table(c, x, y, widths, header, rows, size=6.6, lead=10, right=(), floor=None, zebra=True):
    """Gridded table. right: column indexes to right-align. Returns y below the table."""
    W = sum(widths); floor = FIELD_Y0 + 10 if floor is None else floor
    c.setFillColor(INK); c.rect(x, y - 3, W, lead, stroke=0, fill=1)
    c.setFillColor(white); c.setFont("Helvetica-Bold", size - 0.4)
    cx = x
    for i, (h, w) in enumerate(zip(header, widths)):
        (c.drawRightString(cx + w - 3, y, h) if i in right else c.drawString(cx + 3, y, h)); cx += w
    y -= lead
    c.setFont("Helvetica", size)
    for n, row in enumerate(rows):
        if y < floor:
            c.setFillColor(DARK); c.setFont("Helvetica-Oblique", size); c.drawString(x + 3, y, f"+ {len(rows) - n} more rows"); return y - lead
        if zebra and n % 2: c.setFillColor(PAPER); c.rect(x, y - 3, W, lead, stroke=0, fill=1)
        c.setFillColor(INK); cx = x
        for i, (val, w) in enumerate(zip(row, widths)):
            txt = str(val)
            while c.stringWidth(txt, "Helvetica", size) > w - 5 and len(txt) > 3: txt = txt[:-2] + "\u2026" if not txt.endswith("\u2026") else txt[:-2] + "\u2026"
            (c.drawRightString(cx + w - 3, y, txt) if i in right else c.drawString(cx + 3, y, txt)); cx += w
        c.setStrokeColor(POCHE); c.setLineWidth(0.4); c.line(x, y - 3, x + W, y - 3)
        y -= lead
    c.setStrokeColor(INK); c.setLineWidth(0.6); c.rect(x, y + lead - 3, W, (len(rows) + 1) * lead, stroke=1, fill=0)
    return y
