import json
import math
import os
import re
import time
from collections import defaultdict
import fitz

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUBSYS_PDF = os.path.join(BASE_DIR, "Process P&ID Native_2Jul26.pdf")
INDEX_PATH = os.path.join(BASE_DIR, "docs", "data", "pid_index.json")
OUT_FLOW_PATH = os.path.join(BASE_DIR, "docs", "data", "subsys_flow.json")

SVG_W = 2384.0
SVG_H = 1684.0

# ==============================================================================
# MASTER CPP TOPSIDE PFD EQUIPMENT HYDRAULIC TIER HIERARCHY
# Derived from official PFDs PQ-CPPT-PRO-PFD-MPC-00001-01 through 00010-01
# Higher tier -> Lower tier defines natural upstream-to-downstream process flow
# ==============================================================================
PFD_EQUIP_TIER = {
    # Main Gas Train 1 & 2 (PFD-00002 to PFD-00007)
    "R-3201": 980, "R-3202": 980, "R-3203": 980, "R-3204": 980, "R-3205": 980,
    "V-1001": 940, "V-2001": 940,
    "V-1102": 900, "V-2102": 900,
    "C-1101": 870, "C-2101": 870, "PK-1101": 870, "PK-2101": 870,
    "E-1102": 840, "E-2102": 840,
    "V-1202": 800, "V-2202": 800,
    "E-1202": 775, "E-2202": 775,
    "F-1202": 750, "F-2202": 750,
    "E-1302-01": 720, "E-1302-02": 710, "E-2302-01": 720, "E-2302-02": 710,
    "V-1302": 690, "V-2302": 690,
    "EXP-1301": 670, "EXP-2301": 670,
    "V-1303": 650, "V-2303": 650,
    "C-1301": 610, "C-2301": 610, "PK-1301": 610, "PK-2301": 610,
    "F-1401": 580, "F-2401": 580,
    "V-1401": 560, "V-2401": 560,
    "F-1402": 540, "F-2402": 540,
    "V-1501": 510, "V-2501": 510,
    "C-1501": 480, "C-2501": 480,
    "E-1501": 450, "E-2501": 450,
    "PK-3101": 420, "PK-3102": 420, "PK-3103": 420, "PK-3104": 410,
    "L-3301": 390,
    # Liquid Separation & Condensate Stabilization (PFD-00008 & PFD-00009)
    "E-1303": 635, "E-2303": 635,
    "V-3402": 360,
    "E-3405A-01": 330, "E-3405A-02": 330, "E-3405B-01": 330, "E-3405B-02": 330,
    "V-3404": 300,
    "E-3403": 280, "V-3405": 265, "P-3403A": 315, "P-3403B": 315,
    "P-3402A": 312, "P-3402B": 312, "E-3402A": 306, "E-3402B": 306,
    "E-3404": 240,
    "P-3501A": 225, "P-3501B": 225, "P-3501C": 225,
    "L-3302": 200,
    # Vapour Recovery Unit (PFD-00010)
    "V-3001-01": 250, "V-3002-01": 250,
    "C-3001-01": 260, "C-3002-01": 260,
    "E-3001-01": 255, "E-3002-01": 255,
    "V-3001-02": 252, "V-3002-02": 252,
    "C-3001-02": 960, "C-3002-02": 960,
    "E-3001-02": 950, "E-3002-02": 950,
    # Produced Water Treatment (PFD-00001)
    "P-3602A": 180, "P-3602B": 180, "P-3602C": 180,
    "P-3603A": 165, "P-3603B": 165, "P-3603C": 165,
    # Diesel Fuel System (System 54 — UFD-00008 / P&ID 00248-00250)
    "F-5402": 540,
    "T-5401": 520,
    "PK-5401": 500, "P-5401-01": 505, "CF-5401": 500, "P-5401-02": 495, "F-5401": 490,
    "T-5402": 475,
    "P-5401A": 465, "P-5401B": 465,
    "F-5403": 450,
    "CR-9101": 420, "CR-9102": 420,
    # Flare & Drain KO Drums (Sinks)
    "V-4201": 50, "V-4301": 50, "V-4701": 40,
}

EQUIP_TAG_RE = re.compile(r"\b(?:V|E|P|C|F|T|R|L|PK|EXP|ED|HC|CR)-\d{4}(?:[A-Z0-9-]+)?\b")
LINE_NO_RE = re.compile(r'\b\d+(?:\s*\d/\d)?["”]?-[A-Z]{1,4}-\d{4,5}-[A-Z0-9-]+\b')
INST_BUBBLE_RE = re.compile(
    r"^(?:FIT|FE|FQI|FI|FIC|PDIT|PDI|PDAH|PDAL|PIT|PI|PIC|PAHH|PALL|PAH|PAL|PT|"
    r"LIT|LI|LIC|LAHH|LALL|LAH|LAL|LG|TIT|TI|TIC|TG|TT|AT|AI|VT|VI|SI|HS|XL|XA|UA)$"
)
DEDICATED_DRAIN_VENT_SUBS = {"42", "43", "44", "47", "48"}


def pt_seg_proj(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-6:
        return math.hypot(px - x1, py - y1), 0.0, x1, y1
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    qx, qy = x1 + t * dx, y1 + t * dy
    return math.hypot(px - qx, py - qy), t, qx, qy


def poly_min_dist_to_pt(pts, px, py):
    best = 1e9
    for i in range(len(pts) - 1):
        d, _, _, _ = pt_seg_proj(px, py, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
        if d < best:
            best = d
    return best


def extract_page_cad_cues(page):
    """
    Extract native CAD vectors & P&ID symbols on one sheet in logical 2384 x 1684 coordinates:
      - check_arrows: CAD check-valve flapper arrows (VC-/VCH-) — HIGHEST PRIORITY (one-way physical law)
      - inline_arrows: Unpaired CAD filled/stroked pipe flow arrowheads directly on pipes
      - v_chevrons: Off-page connector arrowheads (8.5 x 17 pt)
      - inst_bubbles: Instrument sensing bubble centers (FIT, PDIT, PIT, LIT, LG, PG...)
      - dv_markers: Local Drain ('D'), Vent ('V'), Sample ('SC'/'SPSC') termination markers
      - nc_markers: Normally Closed ('NC', 'CSC', 'NNF') valve markers
      - equip_boxes: Equipment tag centers & tiers
      - text_spans: All text spans for FROM / TO / BUNKERING / FLARE / DRAIN / LINE NO
    """
    rot = page.rotation_matrix
    pw, ph = float(page.rect.width), float(page.rect.height)
    sx, sy = SVG_W / pw, SVG_H / ph

    drawings = page.get_drawings()
    raw_tris = []
    v_chevrons = []

    for d in drawings:
        r = fitz.Rect(d["rect"]) * rot
        r.normalize()
        w, h = r.width * sx, r.height * sy
        lines = [it for it in d.get("items", []) if it[0] == "l"]
        dtype = d.get("type")

        # 1. Off-page connector V-chevron (~ 8.5 x 17 pt)
        if len(lines) == 2 and ((6.0 <= w <= 13.0 and 12.5 <= h <= 23.0) or (12.5 <= w <= 23.0 and 6.0 <= h <= 13.0)):
            p1 = fitz.Point(lines[0][1]) * rot
            p2 = fitz.Point(lines[0][2]) * rot
            p3 = fitz.Point(lines[1][1]) * rot
            p4 = fitz.Point(lines[1][2]) * rot
            if math.hypot((p2.x - p3.x) * sx, (p2.y - p3.y) * sy) < 1.0:
                mx = ((p1.x + p4.x) * 0.5) * sx
                my = ((p1.y + p4.y) * 0.5) * sy
                ax, ay = p2.x * sx, p2.y * sy
                vx, vy = ax - mx, ay - my
                norm = math.hypot(vx, vy)
                if norm > 1.0:
                    v_chevrons.append((ax, ay, vx / norm, vy / norm))
            continue

        # 2. Small triangles (check-valve flapper arrows, inline pipe flow arrows, or valve cones)
        if 3 <= len(lines) <= 4 and 2.0 <= max(w, h) <= 16.5 and 1.4 <= min(w, h) <= 9.5:
            pts = []
            for it in lines:
                for p_raw in (it[1], it[2]):
                    p = fitz.Point(p_raw) * rot
                    px_s, py_s = p.x * sx, p.y * sy
                    if not any(math.hypot(px_s - q[0], py_s - q[1]) < 0.45 for q in pts):
                        pts.append((px_s, py_s))
            if len(pts) == 3:
                d01 = math.hypot(pts[0][0] - pts[1][0], pts[0][1] - pts[1][1])
                d12 = math.hypot(pts[1][0] - pts[2][0], pts[1][1] - pts[2][1])
                d20 = math.hypot(pts[2][0] - pts[0][0], pts[2][1] - pts[0][1])
                sides = sorted([(d01, 2, 0, 1), (d12, 0, 1, 2), (d20, 1, 2, 0)], key=lambda x: x[0])
                base_len, apex_i, b1_i, b2_i = sides[0]
                leg1, leg2 = sides[1][0], sides[2][0]
                if leg1 > 1.20 * base_len and abs(leg1 - leg2) < 2.6:
                    ax, ay = pts[apex_i]
                    bx = (pts[b1_i][0] + pts[b2_i][0]) * 0.5
                    by = (pts[b1_i][1] + pts[b2_i][1]) * 0.5
                    vx, vy = ax - bx, ay - by
                    norm = math.hypot(vx, vy)
                    if norm > 0.8:
                        is_check_flapper = (2.0 <= base_len <= 3.7 and 3.5 <= (leg1 + leg2) * 0.5 <= 5.6 and dtype == "s")
                        raw_tris.append({
                            "x": ax, "y": ay,
                            "cx": (ax + bx) * 0.5, "cy": (ay + by) * 0.5,
                            "dx": vx / norm, "dy": vy / norm,
                            "base": base_len, "leg": (leg1 + leg2) * 0.5,
                            "dtype": dtype,
                            "is_check": is_check_flapper,
                        })

    check_arrows = []
    inline_arrows = []
    for i, t1 in enumerate(raw_tris):
        if t1["is_check"]:
            check_arrows.append(t1)
            continue
        discard = False
        for j, t2 in enumerate(raw_tris):
            if i == j or t2["is_check"]:
                continue
            dist_apex = math.hypot(t1["x"] - t2["x"], t1["y"] - t2["y"])
            dot = t1["dx"] * t2["dx"] + t1["dy"] * t2["dy"]
            # Valve bow-tie (2 opposing or 3-way perpendicular cones meeting at apex)
            if dist_apex < 5.0 and (dot < -0.45 or (abs(dot) < 0.35 and abs(t1["leg"] - t2["leg"]) < 2.2)):
                discard = True
                break
            # Dimension line pair: two identical collinear arrows pointing opposite along same axis
            if 10.0 <= dist_apex <= 240.0 and dot < -0.96 and abs(t1["leg"] - t2["leg"]) < 0.8 and abs(t1["base"] - t2["base"]) < 0.6:
                vx_pair = (t2["cx"] - t1["cx"]) / dist_apex
                vy_pair = (t2["cy"] - t1["cy"]) / dist_apex
                if abs(vx_pair * t1["dx"] + vy_pair * t1["dy"]) > 0.985:
                    discard = True
                    break
        if not discard:
            inline_arrows.append(t1)

    td = page.get_text("dict")
    text_spans = []
    inst_bubbles = []   # [(cx, cy, tag)]
    dv_markers = []     # [(cx, cy, 'D'|'V'|'SC')]
    nc_markers = []     # [(cx, cy, 'NC'|'CSC'|'NNF')]
    line_numbers = []   # [(x0, y0, x1, y1, text, size_inch)]
    equip_tags = []     # [(cx, cy, tag, tier)]

    for b in td.get("blocks", []):
        if b.get("type") != 0:
            continue
        for ln in b.get("lines", []):
            txt = "".join(s["text"] for s in ln["spans"]).strip()
            if not txt:
                continue
            r = fitz.Rect(ln["bbox"]) * rot
            r.normalize()
            x0, y0, x1, y1 = r.x0 * sx, r.y0 * sy, r.x1 * sx, r.y1 * sy
            cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
            tu = txt.upper()

            # Ignore title block & notes area at bottom/margins when collecting D/V/NC/Equip symbols
            in_drawing_canvas = (65.0 <= cx <= 2315.0 and 60.0 <= cy <= 1465.0)
            text_spans.append((tu, x0, y0, x1, y1))

            if not in_drawing_canvas:
                continue

            if INST_BUBBLE_RE.match(tu):
                inst_bubbles.append((cx, cy, tu))
            elif tu in ("D", "V", "SC", "SPSC"):
                # Exclude grid row letters A-H on left/right border (x < 75 or x > 2310)
                if 90.0 <= cx <= 2290.0:
                    dv_markers.append((cx, cy, tu))
            elif tu in ("NC", "CSC", "NNF", "LC") and tu != "LC":
                nc_markers.append((cx, cy, tu))

            m_ln = LINE_NO_RE.search(tu)
            if m_ln:
                ln_str = m_ln.group(0)
                # Parse nominal pipe size in inches
                sz_m = re.match(r"^(\d+)(?:\s*(\d)/(\d))?", ln_str)
                sz_val = 2.0
                if sz_m:
                    sz_val = float(sz_m.group(1))
                    if sz_m.group(2) and sz_m.group(3):
                        sz_val += float(sz_m.group(2)) / float(sz_m.group(3))
                elif ln_str.startswith(("1/2", "3/4", "3/8")):
                    sz_val = 0.75
                line_numbers.append((x0, y0, x1, y1, ln_str, sz_val))

            for m_eq in EQUIP_TAG_RE.finditer(tu):
                etag = m_eq.group(0)
                # Skip top equipment schedule header (cy < 185) unless it's actually inside a vessel/crane box
                if cy < 155.0:
                    continue
                tier = PFD_EQUIP_TIER.get(etag)
                if tier is None and len(etag) > 6:
                    tier = PFD_EQUIP_TIER.get(etag[:-1])
                equip_tags.append((cx, cy, etag, tier))

    return {
        "inline_arrows": inline_arrows,
        "check_arrows": check_arrows,
        "v_chevrons": v_chevrons,
        "inst_bubbles": inst_bubbles,
        "dv_markers": dv_markers,
        "nc_markers": nc_markers,
        "line_numbers": line_numbers,
        "equip_tags": equip_tags,
        "text_spans": text_spans,
    }


def classify_loop(loop_pts, cues):
    """
    Classify closed polygon loop in 2384x1684 space:
      kind: 'offpage' | 'drain' | 'equip'
      role: 'source' | 'sink' | 'bidir' | None
      tier: PFD equipment tier if matched
    """
    xs = [p[0] for p in loop_pts]
    ys = [p[1] for p in loop_pts]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    bw, bh = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5

    # 1. Off-Page Connector Pentagon near left/right margins (NEVER use page-wide global_bidir!)
    if (x0 < 290.0 or x1 > 2090.0) and 68.0 <= bw <= 235.0 and 7.0 <= bh <= 42.0:
        is_bidir = False
        has_from = False
        has_to = False
        for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
            # Strictly check text directly attached to THIS off-page connector (within -16..+44 px vertically)
            if tx1 >= x0 - 25 and tx0 <= x1 + 35 and ty1 >= y0 - 16 and ty0 <= y1 + 44:
                if "TO/FROM" in tu or "FROM/TO" in tu or "TO / FROM" in tu or "TO AND FROM" in tu:
                    is_bidir = True
                elif re.search(r"\bFROM\b", tu):
                    has_from = True
                elif re.search(r"\bTO\b", tu):
                    has_to = True

        if is_bidir:
            return {"kind": "offpage", "bbox": (x0, y0, x1, y1), "role": "bidir", "tier": None}

        # CAD v_chevrons inside connector box give 100% true arrow direction!
        vx_sum = 0.0
        for ax, ay, vx, vy in cues["v_chevrons"]:
            if x0 - 14 <= ax <= x1 + 14 and y0 - 10 <= ay <= y1 + 10:
                vx_sum += vx

        is_left_margin = (cx < SVG_W * 0.5)
        role = None
        if abs(vx_sum) > 0.3:
            if is_left_margin:
                role = "source" if vx_sum > 0 else "sink"
            else:
                role = "sink" if vx_sum > 0 else "source"
        elif has_from and not has_to:
            role = "source"
        elif has_to and not has_from:
            role = "sink"
        else:
            mid_y = (y0 + y1) * 0.5
            tip_right = any(abs(p[0] - x1) < 2.5 and abs(p[1] - mid_y) < bh * 0.28 for p in loop_pts)
            tip_left = any(abs(p[0] - x0) < 2.5 and abs(p[1] - mid_y) < bh * 0.28 for p in loop_pts)
            if tip_right and not tip_left:
                role = "source" if is_left_margin else "sink"
            elif tip_left and not tip_right:
                role = "sink" if is_left_margin else "source"

        return {"kind": "offpage", "bbox": (x0, y0, x1, y1), "role": role, "tier": None}

    # 2. Small Drain Hub / Funnel
    if bw <= 45.0 and bh <= 45.0:
        for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
            if ("DRAIN" in tu or "DHH" in tu or "DTH" in tu) and abs((tx0 + tx1) * 0.5 - cx) < 90 and abs((ty0 + ty1) * 0.5 - cy) < 75:
                return {"kind": "drain", "bbox": (x0, y0, x1, y1), "role": "sink", "tier": 40}

    # 3. Equipment Vessel / Exchanger / Filter / Pump / Tank envelope — match PFD Equipment Tag inside/beside it!
    best_tier = None
    best_tag = None
    for ex, ey, etag, etier in cues["equip_tags"]:
        if x0 - 45 <= ex <= x1 + 45 and y0 - 45 <= ey <= y1 + 45:
            best_tag = etag
            if etier is not None:
                best_tier = etier
                break

    if best_tag is None and max(bw, bh) < 52.0:
        return {"kind": "symbol", "bbox": (x0, y0, x1, y1), "role": None, "tier": None, "tag": None}

    return {"kind": "equip", "bbox": (x0, y0, x1, y1), "role": None, "tier": best_tier, "tag": best_tag}


def clean_and_split_polylines(raw_polys, cues):
    pipe_chains = []
    loops = []

    for item in raw_polys:
        if item.get("t") not in ("poly", "gon"):
            continue
        raw_pts = item.get("pts", [])
        if len(raw_pts) < 2:
            continue

        pts = [(raw_pts[0][0] * SVG_W, raw_pts[0][1] * SVG_H)]
        for nx, ny in raw_pts[1:]:
            px, py = nx * SVG_W, ny * SVG_H
            if math.hypot(px - pts[-1][0], py - pts[-1][1]) >= 1.2:
                pts.append((px, py))
        if len(pts) < 2:
            continue

        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bw, bh = max(xs) - min(xs), max(ys) - min(ys)
        if len(pts) >= 4 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 16.0 and min(bw, bh) >= 6.0:
            loops.append(classify_loop(pts, cues))
            continue

        split_done = False
        if len(pts) >= 5:
            for i in range(len(pts) - 3):
                for j in range(len(pts) - 1, i + 2, -1):
                    if math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]) <= 13.0:
                        sub = pts[i : j + 1]
                        sbw = max(p[0] for p in sub) - min(p[0] for p in sub)
                        sbh = max(p[1] for p in sub) - min(p[1] for p in sub)
                        if min(sbw, sbh) >= 6.5 and max(sbw, sbh) >= 18.0:
                            loops.append(classify_loop(sub, cues))
                            if i >= 1:
                                pipe_chains.append(pts[: i + 1])
                            if len(pts) - j >= 2:
                                pipe_chains.append(pts[j:])
                            split_done = True
                            break
                if split_done:
                    break
        if split_done:
            continue

        cleaned = [pts[0], pts[1]]
        for p in pts[2:]:
            while len(cleaned) >= 2:
                ax, ay = cleaned[-2]
                bx, by = cleaned[-1]
                ux, uy = bx - ax, by - ay
                vx, vy = p[0] - bx, p[1] - by
                lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
                if lu > 1e-3 and lv > 1e-3:
                    dot = (ux * vx + uy * vy) / (lu * lv)
                    if dot < -0.985:
                        if lv < lu - 1.5:
                            cleaned[-1] = p
                            p = None
                            break
                        else:
                            cleaned.pop()
                            continue
                break
            if p is not None and math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) >= 1.2:
                cleaned.append(p)

        if len(cleaned) >= 2:
            pipe_chains.append(cleaned)

    return pipe_chains, loops


def solve_subsystem_flow_on_page(sub_code, pipe_chains, loops, cues):
    """
    V2 Process Flow Solver:
      1. Builds pipe branch graph while remembering parent drawn chains (chain_id).
      2. Strictly prunes non-flowing auxiliary branches BEFORE flow solving:
         - Instrument impulse/sensing tubing (FIT, FE, PDIT, PIT, LIT, LG, PG, TG...)
         - Drain ('D'), Vent ('V'), Sample ('SC'/'SPSC') dead-end valve stubs
         - Short un-cued valve/trim stubs
         - Parallel Normally-Closed ('NC'/'CSC') manual bypass loops
      3. Groups straight-through collinear pipe runs into coherent LineRuns so a single line
         NEVER reverses direction mid-line!
      4. Enforces strict physical priority:
         Check Valves (VC-/VCH-) [100] > Off-Page & CAD Inline Arrows [65] > PFD Equipment Tiers & Sources/Sinks [35]
         + Kirchhoff junction conservation & inline equipment continuity.
    """
    if not pipe_chains:
        return []

    sys_num = sub_code.split("-")[1] if "-" in sub_code else ""
    is_drain_vent_sub = (sys_num in DEDICATED_DRAIN_VENT_SUBS)

    SNAP = 13.5
    nodes = []

    def get_or_add_node(px, py):
        for idx, (nx, ny) in enumerate(nodes):
            if math.hypot(px - nx, py - ny) <= SNAP:
                return idx
        nodes.append((px, py))
        return len(nodes) - 1

    for ch in pipe_chains:
        get_or_add_node(*ch[0])
        get_or_add_node(*ch[-1])

    branches = []
    for ch_id, ch in enumerate(pipe_chains):
        expanded = [ch[0]]
        split_indices = {0}
        for s_i in range(len(ch) - 1):
            x1, y1 = ch[s_i]
            x2, y2 = ch[s_i + 1]
            seg_len = math.hypot(x2 - x1, y2 - y1)
            if seg_len > SNAP * 1.2:
                in_splits = []
                for nx, ny in nodes:
                    if math.hypot(nx - x1, ny - y1) <= SNAP or math.hypot(nx - x2, ny - y2) <= SNAP:
                        continue
                    dist, t, qx, qy = pt_seg_proj(nx, ny, x1, y1, x2, y2)
                    if dist <= SNAP and 0.04 < t < 0.96:
                        in_splits.append((t, qx, qy))
                in_splits.sort(key=lambda z: z[0])
                for _, qx, qy in in_splits:
                    if math.hypot(qx - expanded[-1][0], qy - expanded[-1][1]) > 4.0:
                        expanded.append((qx, qy))
                        split_indices.add(len(expanded) - 1)
            if math.hypot(x2 - expanded[-1][0], y2 - expanded[-1][1]) > 1.5:
                expanded.append((x2, y2))
        split_indices.add(len(expanded) - 1)

        s_list = sorted(split_indices)
        for k in range(len(s_list) - 1):
            sub_pts = expanded[s_list[k] : s_list[k + 1] + 1]
            if len(sub_pts) < 2:
                continue
            length = sum(math.hypot(sub_pts[m + 1][0] - sub_pts[m][0], sub_pts[m + 1][1] - sub_pts[m][1]) for m in range(len(sub_pts) - 1))
            if length < 4.0:
                continue
            u = get_or_add_node(*sub_pts[0])
            v = get_or_add_node(*sub_pts[-1])
            if u == v and length < 36.0:
                continue
            branches.append({
                "u": u, "v": v, "pts": sub_pts, "len": length,
                "chain_id": ch_id,
                "vc_score": 0.0,
                "arrow_score": 0.0,
                "has_main_lineno": False,
                "has_nc": False,
            })

    if not branches:
        return []

    # Deduplicate overlapping identical branches
    uniq = []
    for br in branches:
        mid = br["pts"][len(br["pts"]) // 2]
        if any({br["u"], br["v"]} == {ub["u"], ub["v"]} and abs(br["len"] - ub["len"]) < 18.0 and math.hypot(mid[0] - ub["pts"][len(ub["pts"]) // 2][0], mid[1] - ub["pts"][len(ub["pts"]) // 2][1]) < 12.0 for ub in uniq):
            continue
        uniq.append(br)
    branches = uniq

    # Annotate each branch with Check Valves, Inline CAD Arrows, Main Line Numbers, and NC markers
    for br in branches:
        pts = br["pts"]
        for s_i in range(len(pts) - 1):
            x1, y1 = pts[s_i]
            x2, y2 = pts[s_i + 1]
            dx, dy = x2 - x1, y2 - y1
            slen = math.hypot(dx, dy)
            if slen < 4.5:
                continue
            tx, ty = dx / slen, dy / slen

            # 1) Check valve flapper arrows (~26 deg diagonal to pipe, within 9.5 px)
            for ca in cues["check_arrows"]:
                if min(x1, x2) - 11 <= ca["cx"] <= max(x1, x2) + 11 and min(y1, y2) - 11 <= ca["cy"] <= max(y1, y2) + 11:
                    dist, _, _, _ = pt_seg_proj(ca["cx"], ca["cy"], x1, y1, x2, y2)
                    dot = tx * ca["dx"] + ty * ca["dy"]
                    if dist <= 9.5 and abs(dot) >= 0.78:
                        br["vc_score"] += 100.0 * (1.0 if dot > 0 else -1.0)

            # 2) CAD inline pipe flow arrowheads (strictly collinear |dot|>=0.95 & directly on pipe centerline <= 4.2 px)
            for ia in cues["inline_arrows"]:
                if min(x1, x2) - 7 <= ia["cx"] <= max(x1, x2) + 7 and min(y1, y2) - 7 <= ia["cy"] <= max(y1, y2) + 7:
                    dist, _, _, _ = pt_seg_proj(ia["cx"], ia["cy"], x1, y1, x2, y2)
                    dot = tx * ia["dx"] + ty * ia["dy"]
                    if dist <= 4.2 and abs(dot) >= 0.95:
                        br["arrow_score"] += 65.0 * (1.0 if dot > 0 else -1.0)

        # Check proximity to Main Piping Line Numbers (>= 1.5") and NC tags
        for lx0, ly0, lx1, ly1, _, sz_in in cues["line_numbers"]:
            lcx, lcy = (lx0 + lx1) * 0.5, (ly0 + ly1) * 0.5
            if sz_in >= 1.5 and poly_min_dist_to_pt(pts, lcx, lcy) <= 22.0:
                br["has_main_lineno"] = True
                break

        for ncx, ncy, _ in cues["nc_markers"]:
            if poly_min_dist_to_pt(pts, ncx, ncy) <= 48.0:
                br["has_nc"] = True
                break

    # Classify nodes: Off-Page Connector, Equipment Nozzle, Instrument Bubble, Drain/Vent Stub, Source Text
    node_offpage = {}   # node_id -> 'source' | 'sink' | 'bidir'
    node_equip = {}     # node_id -> loop_idx
    node_inst = set()   # node_id near instrument sensing bubble
    node_dv = set()     # node_id near 'D' / 'V' / 'SC' marker
    node_bunkering_or_src = set()
    node_flare_or_drain_sink = set()

    for lp_idx, lp in enumerate(loops):
        bx0, by0, bx1, by1 = lp["bbox"]
        for n_i, (nx, ny) in enumerate(nodes):
            if bx0 - 22.0 <= nx <= bx1 + 22.0 and by0 - 20.0 <= ny <= by1 + 20.0:
                if lp["kind"] == "offpage" and lp["role"]:
                    node_offpage[n_i] = lp["role"]
                elif lp["kind"] == "drain":
                    node_flare_or_drain_sink.add(n_i)
                elif lp["kind"] == "equip":
                    node_equip[n_i] = lp_idx

    for n_i, (nx, ny) in enumerate(nodes):
        # Margin off-page chevron fallback (when subsystem trace stopped at off-page arrow tail without tracing box)
        if n_i not in node_offpage and (nx < 265.0 or nx > 2115.0):
            # Check nearby TO/FROM text first
            is_bd = False
            for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
                if tx0 - 35 <= nx <= tx1 + 35 and ty0 - 28 <= ny <= ty1 + 42:
                    if "TO/FROM" in tu or "FROM/TO" in tu or "TO AND FROM" in tu:
                        is_bd = True
                        break
            if is_bd:
                node_offpage[n_i] = "bidir"
            else:
                for ax, ay, vx, vy in cues["v_chevrons"]:
                    if abs(ay - ny) < 15.0 and abs(ax - nx) < 160.0:
                        is_left = (nx < SVG_W * 0.5)
                        node_offpage[n_i] = "source" if ((is_left and vx > 0) or (not is_left and vx < 0)) else "sink"
                        break

        # Instrument bubble proximity (within 32 px)
        if any(math.hypot(nx - icx, ny - icy) <= 32.0 for icx, icy, _ in cues["inst_bubbles"]):
            node_inst.add(n_i)

        # Local Drain ('D') / Vent ('V') / Sample ('SC') proximity (within 45 px)
        if any(math.hypot(nx - dcx, ny - dcy) <= 45.0 for dcx, dcy, _ in cues["dv_markers"]):
            node_dv.add(n_i)

        # Equipment tag proximity (when equipment wasn't outlined in subsystem color, e.g. pump/package tie-in)
        if n_i not in node_equip:
            for ex, ey, etag, etier in cues["equip_tags"]:
                if math.hypot(nx - ex, ny - ey) <= 65.0:
                    # Create virtual equipment anchor
                    virt_id = f"virt_{etag}"
                    node_equip[n_i] = virt_id
                    break

        # Special P&ID process source/sink labels (BUNKERING, LOADING, VENT TO SAFE LOCATION, HAZ OPEN DRAIN, TO FLARE)
        for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
            if tx0 - 55 <= nx <= tx1 + 55 and ty0 - 45 <= ny <= ty1 + 45:
                if "BUNKERING" in tu or "FROM SUPPLY" in tu:
                    node_bunkering_or_src.add(n_i)
                elif any(k in tu for k in ("VENT TO SAFE", "SAFE LOCATION", "HAZ OPEN DRAIN", "OPEN DRAIN", "CLOSED DRAIN", "TO HP FLARE", "TO LP FLARE", "DUMP OVER", "DHH-", "DTH-")):
                    node_flare_or_drain_sink.add(n_i)

    # ==========================================================================
    # STEP 2: STRICT PRUNING OF NON-FLOWING AUXILIARY BRANCHES
    #   (a) Instrument impulse tubing & orifice taps (FIT, FE, PDIT, PIT, LIT...)
    #   (b) Drain ('D'), Vent ('V'), Sample ('SC'), NC dead-end valve stubs
    #   (c) Parallel Normally-Closed ('NC') manual bypass loops (e.g. VB-54006 NC)
    # ==========================================================================
    alive = [True] * len(branches)

    # Iterative leaf-pruning so multi-segment impulse/drain trees (e.g. pipe -> valve -> PDIT or pipe -> VB NC -> SC) peel off cleanly!
    changed = True
    while changed:
        changed = False
        deg = defaultdict(int)
        for idx_b, br in enumerate(branches):
            if alive[idx_b]:
                deg[br["u"]] += 1
                deg[br["v"]] += 1

        alive_count = sum(alive)
        if alive_count <= 1:
            break

        for idx_b, br in enumerate(branches):
            if not alive[idx_b]:
                continue
            u, v = br["u"], br["v"]
            du, dv = deg[u], deg[v]

            # Never prune a branch that has a Check Valve!
            if abs(br["vc_score"]) > 1.0:
                continue

            # (a) Instrument impulse line: touches an instrument bubble and is not a main >=1.5" line
            if (u in node_inst or v in node_inst) and not br["has_main_lineno"]:
                alive[idx_b] = False
                changed = True
                continue

            # (b1) Isolated vessel drain/vent/sample trim stub (du == 1 and dv == 1, one end on equipment or free, other end is D/V/SC/NC or short stub)
            if du == 1 and dv == 1:
                u_prot = (u in node_offpage or u in node_equip or u in node_bunkering_or_src)
                v_prot = (v in node_offpage or v in node_equip or v in node_bunkering_or_src)
                if not (u_prot and v_prot):
                    free_end = v if u_prot else u
                    if free_end in node_dv or br["has_nc"] or (br["len"] < 90.0 and not br["has_main_lineno"]):
                        alive[idx_b] = False
                        changed = True
                        continue

            # (b2) Leaf branch teeing off pipe network (du == 1 and dv >= 2, or dv == 1 and du >= 2)
            if (du == 1 and dv >= 2) or (dv == 1 and du >= 2):
                leaf = u if du == 1 else v
                is_protected_anchor = (
                    leaf in node_offpage
                    or leaf in node_equip
                    or leaf in node_bunkering_or_src
                    or (is_drain_vent_sub and leaf in node_flare_or_drain_sink)
                )
                if is_protected_anchor:
                    continue

                # Drain ('D'), Vent ('V'), Sample ('SC'), or NC valve dead-end branch -> ALWAYS prune!
                if leaf in node_dv or br["has_nc"]:
                    alive[idx_b] = False
                    changed = True
                    continue

                # In normal process subsystems (non-drain/flare), also prune leaf branches ending at open drain funnels!
                if not is_drain_vent_sub and leaf in node_flare_or_drain_sink:
                    alive[idx_b] = False
                    changed = True
                    continue

                # Short un-arrowed dead-end trim/valve/cap stub (< 95 px)
                if br["len"] < 95.0 and abs(br["arrow_score"]) < 1.0 and not br["has_main_lineno"]:
                    alive[idx_b] = False
                    changed = True
                    continue

    # (c) Prune Parallel Normally-Closed ('NC') Bypass Loops (e.g. 4"-DF-54002-B1 VB-54006 NC around F-5402, or VGL NC around PCV/FCV/LCV)
    # A branch with has_nc=True, no Check Valve, and where BOTH endpoints STILL remain connected to open main branches (or across the same equipment) is a closed bypass!
    deg_now = defaultdict(int)
    for idx_b, br in enumerate(branches):
        if alive[idx_b]:
            deg_now[br["u"]] += 1
            deg_now[br["v"]] += 1

    for idx_b, br in enumerate(branches):
        if not alive[idx_b] or not br["has_nc"] or abs(br["vc_score"]) > 1.0:
            continue
        # Prune if it is a parallel bypass branch (both endpoints remain connected to other open branches or equipment!)
        u_alt = (deg_now[br["u"]] >= 2) or (br["u"] in node_equip)
        v_alt = (deg_now[br["v"]] >= 2) or (br["v"] in node_equip)
        if u_alt and v_alt and (deg_now[br["u"]] >= 3 or deg_now[br["v"]] >= 3) and sum(alive) > 1:
            alive[idx_b] = False
            deg_now[br["u"]] -= 1
            deg_now[br["v"]] -= 1

    kept_indices = [i for i, ok in enumerate(alive) if ok]
    if not kept_indices:
        kept_indices = list(range(len(branches)))
    active_branches = [branches[i] for i in kept_indices]

    # ==========================================================================
    # STEP 3: BUILD COHERENT STRAIGHT-THROUGH LINE RUNS (SINGLE DIRECTION PER LINE!)
    #   - Degree-2 nodes ALWAYS stitch their two branches in series.
    #   - At Tees (degree >= 3), two branches sharing the same drawn chain_id OR
    #     continuing straight through at 180 deg (cos < -0.95) are stitched into
    #     one coherent LineRun (unless opposing check valves explicitly split them).
    # ==========================================================================
    node_inc = defaultdict(list)  # node -> [(br_idx, 'start'|'end', dir_away_x, dir_away_y)]
    for b_i, br in enumerate(active_branches):
        p0, p1 = br["pts"][0], br["pts"][1]
        d0 = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) or 1.0
        node_inc[br["u"]].append((b_i, "u", (p1[0] - p0[0]) / d0, (p1[1] - p0[1]) / d0))

        pm2, pm1 = br["pts"][-2], br["pts"][-1]
        d1 = math.hypot(pm2[0] - pm1[0], pm2[1] - pm1[1]) or 1.0
        node_inc[br["v"]].append((b_i, "v", (pm2[0] - pm1[0]) / d1, (pm2[1] - pm1[1]) / d1))

    # Pair branches across nodes into LineRuns
    next_link = {}  # (b_i, 'u'|'v') -> (b_j, 'u'|'v')
    for n_i, incs in node_inc.items():
        if len(incs) == 2:
            (b1, e1, _, _), (b2, e2, _, _) = incs
            if b1 != b2:
                s1 = active_branches[b1]["vc_score"] * (+1.0 if e1 == "v" else -1.0)
                s2 = active_branches[b2]["vc_score"] * (+1.0 if e2 == "u" else -1.0)
                if s1 * s2 >= -10.0:
                    next_link[(b1, e1)] = (b2, e2)
                    next_link[(b2, e2)] = (b1, e1)
        elif len(incs) >= 3:
            # Find straight-through collinear pair (dot of away-vectors < -0.95), preferring same chain_id
            best_pair = None
            best_key = (0, 0.0)
            for i in range(len(incs)):
                for j in range(i + 1, len(incs)):
                    b1, e1, dx1, dy1 = incs[i]
                    b2, e2, dx2, dy2 = incs[j]
                    if b1 == b2:
                        continue
                    dot = dx1 * dx2 + dy1 * dy2
                    if dot < -0.94:
                        # Check that b1 and b2 don't have conflicting check valves fighting each other!
                        # Moving from b1 -> n_i -> b2:
                        s1 = active_branches[b1]["vc_score"] * (+1.0 if e1 == "v" else -1.0)
                        s2 = active_branches[b2]["vc_score"] * (+1.0 if e2 == "u" else -1.0)
                        if s1 * s2 < -10.0:
                            continue
                        same_ch = 1 if active_branches[b1]["chain_id"] == active_branches[b2]["chain_id"] else 0
                        cand_key = (same_ch, -dot)
                        if cand_key > best_key:
                            best_key = cand_key
                            best_pair = ((b1, e1), (b2, e2))
            if best_pair:
                a_end, b_end = best_pair
                next_link[a_end] = b_end
                next_link[b_end] = a_end

    # Trace maximally connected LineRuns!
    visited_br = [False] * len(active_branches)
    line_runs = []  # each: {"members": [(b_i, forward_bool)], "u": start_node, "v": end_node, "pts": [...], "len": float}

    for start_b in range(len(active_branches)):
        if visited_br[start_b]:
            continue
        # Walk backwards from (start_b, 'u') to find true start of LineRun
        curr_b, enter_end = start_b, "u"
        seen_walk = {start_b}
        while (curr_b, enter_end) in next_link:
            prev_b, prev_exit = next_link[(curr_b, enter_end)]
            if prev_b in seen_walk or visited_br[prev_b]:
                break
            seen_walk.add(prev_b)
            curr_b = prev_b
            enter_end = "u" if prev_exit == "v" else "v"

        # Now walk forward from (curr_b, enter_end), never merging two opposing check valves into one LineRun!
        members = []
        running_vc = 0.0
        while not visited_br[curr_b]:
            fwd = (enter_end == "u")
            cand_vc = (+1.0 if fwd else -1.0) * active_branches[curr_b]["vc_score"]
            if running_vc * cand_vc < -10.0:
                break
            visited_br[curr_b] = True
            running_vc += cand_vc
            members.append((curr_b, fwd))
            exit_end = "v" if fwd else "u"
            if (curr_b, exit_end) not in next_link:
                break
            nxt_b, nxt_enter = next_link[(curr_b, exit_end)]
            if visited_br[nxt_b]:
                break
            curr_b, enter_end = nxt_b, nxt_enter

        # Stitch geometry & aggregate directional evidence along the entire LineRun!
        run_pts = []
        run_len = 0.0
        vc_total = 0.0
        arrow_total = 0.0
        first_br, first_fwd = members[0]
        last_br, last_fwd = members[-1]
        run_u = active_branches[first_br]["u"] if first_fwd else active_branches[first_br]["v"]
        run_v = active_branches[last_br]["v"] if last_fwd else active_branches[last_br]["u"]

        for b_i, fwd in members:
            br = active_branches[b_i]
            sign = +1.0 if fwd else -1.0
            vc_total += sign * br["vc_score"]
            arrow_total += sign * br["arrow_score"]
            run_len += br["len"]
            b_pts = br["pts"] if fwd else list(reversed(br["pts"]))
            if not run_pts:
                run_pts.extend(b_pts)
            else:
                if math.hypot(run_pts[-1][0] - b_pts[0][0], run_pts[-1][1] - b_pts[0][1]) < 3.5:
                    run_pts.extend(b_pts[1:])
                else:
                    run_pts.extend(b_pts)

        line_runs.append({
            "u": run_u,
            "v": run_v,
            "pts": run_pts,
            "len": run_len,
            "vc_score": vc_total,
            "arrow_score": arrow_total,
            "bidir": False,
            "locked": False,
        })

    if not line_runs:
        return []

    # ==========================================================================
    # STEP 4: SOLVE LINE-RUN DIRECTIONS USING PFD TIERS + CHECK VALVES + ARROWS
    # ==========================================================================
    def get_equip_tier(node_id):
        if node_id not in node_equip:
            return None
        eq_ref = node_equip[node_id]
        if isinstance(eq_ref, int):
            return loops[eq_ref].get("tier")
        if isinstance(eq_ref, str) and eq_ref.startswith("virt_"):
            etag = eq_ref[5:]
            t = PFD_EQUIP_TIER.get(etag)
            if t is None and len(etag) > 6:
                t = PFD_EQUIP_TIER.get(etag[:-1])
            return t
        return None

    node_potential_bias = defaultdict(float)
    for n_i in range(len(nodes)):
        if node_offpage.get(n_i) == "source":
            node_potential_bias[n_i] += 70.0
        elif node_offpage.get(n_i) == "sink":
            node_potential_bias[n_i] -= 70.0
        if n_i in node_bunkering_or_src:
            node_potential_bias[n_i] += 55.0
        if n_i in node_flare_or_drain_sink:
            node_potential_bias[n_i] -= 55.0

    # Also build virtual continuity across 2-nozzle inline equipment (e.g. Filter F-5402: N1 in -> N2 out!)
    equip_to_runs = defaultdict(list)  # eq_ref -> [(run_idx, 'u'|'v')]
    for r_i, lr in enumerate(line_runs):
        if lr["u"] in node_equip:
            equip_to_runs[node_equip[lr["u"]]].append((r_i, "u"))
        if lr["v"] in node_equip:
            equip_to_runs[node_equip[lr["v"]]].append((r_i, "v"))

    # Compute direct total score on each LineRun (positive = u -> v, negative = v -> u)
    for lr in line_runs:
        u, v = lr["u"], lr["v"]
        # Bi-directional check: ONLY when endpoint has explicit TO/FROM off-page connector and ZERO check valves!
        if abs(lr["vc_score"]) < 1.0 and (node_offpage.get(u) == "bidir" or node_offpage.get(v) == "bidir"):
            if node_offpage.get(u) not in ("source", "sink") and node_offpage.get(v) not in ("source", "sink"):
                lr["bidir"] = True
                lr["locked"] = True
                continue

        # 1. Supreme authority: Check Valve(s) on this LineRun!
        if abs(lr["vc_score"]) >= 50.0:
            lr["dir_score"] = lr["vc_score"]
            lr["locked"] = True
            continue

        # 2. High authority: Off-Page Connector + CAD Inline Flow Arrows!
        boundary_diff = node_potential_bias[u] - node_potential_bias[v]
        pfd_diff = 0.0
        tu_tier, tv_tier = get_equip_tier(u), get_equip_tier(v)
        if tu_tier is not None and tv_tier is not None and tu_tier != tv_tier:
            pfd_diff = 35.0 if tu_tier > tv_tier else -35.0

        tot = lr["arrow_score"] + boundary_diff + pfd_diff
        lr["dir_score"] = tot
        if abs(tot) >= 30.0:
            lr["locked"] = True

    # Propagate locked LineRuns across shared Tee junctions AND across 2-nozzle inline equipment (e.g. F-5402)!
    for _ in range(12):
        # Equipment pass: if an equipment has 2 attached LineRuns and 1 is locked entering (or exiting), orient the other to conserve mass!
        for eq_ref, att in equip_to_runs.items():
            if len(att) == 2:
                (r1, e1), (r2, e2) = att
                lr1, lr2 = line_runs[r1], line_runs[r2]
                if lr1["bidir"] or lr2["bidir"]:
                    continue
                if lr1["locked"] and not lr2["locked"]:
                    # Does lr1 enter eq_ref?
                    lr1_enters = (lr1["dir_score"] > 0 and e1 == "v") or (lr1["dir_score"] < 0 and e1 == "u")
                    # Then lr2 should exit eq_ref if lr1 enters, else enter eq_ref!
                    want_lr2_exit = lr1_enters
                    lr2["dir_score"] = +40.0 if (want_lr2_exit and e2 == "u") or (not want_lr2_exit and e2 == "v") else -40.0
                    lr2["locked"] = True
                elif lr2["locked"] and not lr1["locked"]:
                    lr2_enters = (lr2["dir_score"] > 0 and e2 == "v") or (lr2["dir_score"] < 0 and e2 == "u")
                    want_lr1_exit = lr2_enters
                    lr1["dir_score"] = +40.0 if (want_lr1_exit and e1 == "u") or (not want_lr1_exit and e1 == "v") else -40.0
                    lr1["locked"] = True

        # Tee-junction propagation: if an unlocked side branch tees off an internal point or endpoint of a locked header:
        # Check node potentials from locked runs
        node_flow_in = defaultdict(int)
        node_flow_out = defaultdict(int)
        # Also map interior T-junctions! If lr["u"] or lr["v"] lies on the interior of another locked LineRun:
        for r_i, lr in enumerate(line_runs):
            if not lr["locked"] or lr["bidir"]:
                continue
            src_n = lr["u"] if lr["dir_score"] >= 0 else lr["v"]
            dst_n = lr["v"] if lr["dir_score"] >= 0 else lr["u"]
            node_flow_out[src_n] += 1
            node_flow_in[dst_n] += 1

        progressed = False
        for r_i, lr in enumerate(line_runs):
            if lr["locked"] or lr["bidir"]:
                continue
            u, v = lr["u"], lr["v"]
            # Check if u or v sits on the interior of a locked header (T-off!)
            u_on_header = any(
                r_j != r_i and line_runs[r_j]["locked"] and poly_min_dist_to_pt(line_runs[r_j]["pts"], *nodes[u]) <= SNAP
                for r_j in range(len(line_runs))
            )
            v_on_header = any(
                r_j != r_i and line_runs[r_j]["locked"] and poly_min_dist_to_pt(line_runs[r_j]["pts"], *nodes[v]) <= SNAP
                for r_j in range(len(line_runs))
            )

            # If u is on a header (or has incoming flow) and v is an equipment/sink (or vice versa):
            hint = lr.get("dir_score", 0.0)
            if (node_flow_in[u] > 0 and node_flow_out[u] == 0) or (u_on_header and v in node_equip):
                hint += 25.0
            if (node_flow_in[v] > 0 and node_flow_out[v] == 0) or (v_on_header and u in node_equip):
                hint -= 25.0
            if node_flow_out[v] > 0 and node_flow_in[v] == 0:
                hint += 25.0
            if node_flow_out[u] > 0 and node_flow_in[u] == 0:
                hint -= 25.0
            # Drain/Flare subsystems always collect branches INTO the main header -> sink!
            if is_drain_vent_sub:
                if v_on_header and not u_on_header:
                    hint += 28.0
                elif u_on_header and not v_on_header:
                    hint -= 28.0

            if abs(hint) >= 20.0:
                lr["dir_score"] = hint
                lr["locked"] = True
                progressed = True

        if not progressed:
            break

    # Finalize orientation of every LineRun cleanly (single uniform direction along entire LineRun!)
    def simplify_collinear(pt_list):
        if len(pt_list) <= 2:
            return pt_list
        out = [pt_list[0]]
        for k in range(1, len(pt_list) - 1):
            ax, ay = out[-1]
            bx, by = pt_list[k]
            cx, cy = pt_list[k + 1]
            ux, uy = bx - ax, by - ay
            vx, vy = cx - bx, cy - by
            lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
            if lu > 1e-3 and lv > 1e-3:
                dot = (ux * vx + uy * vy) / (lu * lv)
                if dot > 0.9985:
                    continue
            out.append((bx, by))
        out.append(pt_list[-1])
        return out

    streamlines = []
    for lr in line_runs:
        if lr["len"] < 20.0:
            continue
        pts = simplify_collinear(lr["pts"])
        if lr["bidir"]:
            streamlines.append({
                "pts": [[round(p[0] / SVG_W, 4), round(p[1] / SVG_H, 4)] for p in pts],
                "bidir": True,
                "len_px": round(lr["len"], 1),
            })
            continue

        sc = lr.get("dir_score", 0.0)
        if abs(sc) > 1e-4:
            forward = (sc > 0)
        else:
            # Standard P&ID left-to-right (or top-to-bottom if vertical) convention
            dx = pts[-1][0] - pts[0][0]
            dy = pts[-1][1] - pts[0][1]
            forward = (dx >= 0) if abs(dx) >= abs(dy) else (dy >= 0)

        final_pts = pts if forward else list(reversed(pts))
        streamlines.append({
            "pts": [[round(p[0] / SVG_W, 4), round(p[1] / SVG_H, 4)] for p in final_pts],
            "bidir": False,
            "len_px": round(lr["len"], 1),
        })

    return streamlines


def main():
    t0 = time.time()
    with open(INDEX_PATH, "r", encoding="utf-8") as f:
        index = json.load(f)
    doc = fitz.open(SUBSYS_PDF)

    flow_db = {}
    total_streams = 0
    total_bidir = 0
    total_sub_instances = 0

    for sp_str, sp_data in sorted(index["subsys_pages"].items(), key=lambda kv: int(kv[0])):
        pno = int(sp_str)
        page = doc[pno - 1]
        cues = extract_page_cad_cues(page)
        page_flows = {}
        for sc, sdata in sp_data.get("subsystems", {}).items():
            raw_polys = sdata.get("polys", [])
            pipe_chains, loops = clean_and_split_polylines(raw_polys, cues)
            streams = solve_subsystem_flow_on_page(sc, pipe_chains, loops, cues)
            if streams:
                page_flows[sc] = streams
                total_sub_instances += 1
                total_streams += len(streams)
                total_bidir += sum(1 for s in streams if s["bidir"])
        flow_db[sp_str] = page_flows
        if pno % 25 == 0 or pno == len(doc):
            print(f"  Processed {pno}/{len(doc)} P&ID pages... ({time.time() - t0:.1f}s)", flush=True)

    doc.close()

    os.makedirs(os.path.dirname(OUT_FLOW_PATH), exist_ok=True)
    with open(OUT_FLOW_PATH, "w", encoding="utf-8") as f:
        json.dump(flow_db, f, separators=(",", ":"))

    sz_kb = os.path.getsize(OUT_FLOW_PATH) / 1024.0
    print(f"Done in {time.time() - t0:.1f}s!")
    print(f"  Subsystem page-circuits solved: {total_sub_instances}")
    print(f"  Clean main process streamlines: {total_streams} (bi-directional: {total_bidir})")
    print(f"  Saved {OUT_FLOW_PATH} ({sz_kb:.1f} KB)")


if __name__ == "__main__":
    main()
