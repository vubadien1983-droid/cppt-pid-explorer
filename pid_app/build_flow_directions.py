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

DWG_REF_RE = re.compile(r"\bPQ-[A-Z0-9-]+-\d{4,5}(?:-\d{2})?\b")
EQUIP_TAG_RE = re.compile(r"\b(?:V|E|P|C|F|T|R|L|PK|EXP|ED|HC|CR)-\d{4}(?:[A-Z0-9-]+)?\b")
LINE_NO_RE = re.compile(r'\b\d+(?:\s*\d/\d)?["”]?-[A-Z]{1,4}-\d{4,5}-[A-Z0-9-]+\b')
# Dead-end sensing / gauge bubbles (NOTE: 'FG' Sight Glass & 'FM'/'FS' inline meters are intentionally EXCLUDED because flow passes through them!)
INST_BUBBLE_RE = re.compile(
    r"^(?:FIT|FE|FQI|FI|FIC|PDIT|PDI|PDAH|PDAL|PIT|PI|PIC|PAHH|PALL|PAH|PAL|PT|PG|"
    r"LIT|LI|LIC|LAHH|LALL|LAH|LAL|LG|LT|TIT|TI|TIC|TG|TT|TW|AT|AI|VT|VI|SI|HS|XL|XA|UA)$"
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
    Extract native CAD vectors & P&ID symbols on one sheet.
    Symbol dimensions (w_pt, h_pt, base_pt, leg_pt) are measured in native PDF points
    so both A1 (2384x1684) and A0 (4768x3370) sheets detect symbols identically,
    while positions/vectors are returned in normalized 2384 x 1684 SVG space.
    """
    rot = page.rotation_matrix
    pw, ph = float(page.rect.width), float(page.rect.height)
    sx, sy = SVG_W / pw, SVG_H / ph

    drawings = page.get_drawings()
    raw_tris = []
    v_chevrons = []
    pkg_border_ticks = []  # [(cx, cy, ux, uy)] thick dash-dot-dot vendor package battery-limit strokes
    all_ortho_pipes = []   # [(x1, y1, x2, y2, is_horiz)] CAD pipe segments for jumper crossing checks

    for d in drawings:
        r_pt = fitz.Rect(d["rect"]) * rot
        r_pt.normalize()
        w_pt, h_pt = r_pt.width, r_pt.height
        lines = [it for it in d.get("items", []) if it[0] == "l"]
        dtype = d.get("type")
        lw_pt = d.get("width") or 0.0

        # Collect thick dash-dot-dot vendor package battery-limit strokes (typically width ~ 2.0..2.5 pt, short 3..25 pt dashes/dots)
        if 1.75 <= lw_pt <= 3.5 and len(lines) == 1 and 2.5 <= max(w_pt, h_pt) <= 28.0 and min(w_pt, h_pt) <= 1.2:
            p1 = fitz.Point(lines[0][1]) * rot
            p2 = fitz.Point(lines[0][2]) * rot
            cx_s, cy_s = (p1.x + p2.x) * 0.5 * sx, (p1.y + p2.y) * 0.5 * sy
            if 68.0 <= cx_s <= 2316.0 and 68.0 <= cy_s <= 1595.0:
                dx_s, dy_s = (p2.x - p1.x) * sx, (p2.y - p1.y) * sy
                nm = math.hypot(dx_s, dy_s)
                if nm > 1.0:
                    pkg_border_ticks.append((cx_s, cy_s, abs(dx_s) / nm, abs(dy_s) / nm))

        # Collect orthogonal solid CAD pipe segments for jumper crossing verification
        if len(lines) == 1 and max(w_pt, h_pt) >= 18.0 and min(w_pt, h_pt) <= 1.2 and lw_pt < 1.75:
            p1 = fitz.Point(lines[0][1]) * rot
            p2 = fitz.Point(lines[0][2]) * rot
            x1s, y1s, x2s, y2s = p1.x * sx, p1.y * sy, p2.x * sx, p2.y * sy
            if 65.0 <= min(x1s, x2s) and max(x1s, x2s) <= 2320.0:
                is_h = abs(x2s - x1s) > abs(y2s - y1s)
                all_ortho_pipes.append((min(x1s, x2s), min(y1s, y2s), max(x1s, x2s), max(y1s, y2s), is_h))

        # 1. Off-page connector / Tundish funnel V-chevron (~ 8.5 x 17 pt in native PDF points)
        if len(lines) == 2 and ((6.0 <= w_pt <= 13.5 and 12.0 <= h_pt <= 24.0) or (12.0 <= w_pt <= 24.0 and 6.0 <= h_pt <= 13.5)):
            p1 = fitz.Point(lines[0][1]) * rot
            p2 = fitz.Point(lines[0][2]) * rot
            p3 = fitz.Point(lines[1][1]) * rot
            p4 = fitz.Point(lines[1][2]) * rot
            if math.hypot(p2.x - p3.x, p2.y - p3.y) < 1.2:
                mx_pt, my_pt = (p1.x + p4.x) * 0.5, (p1.y + p4.y) * 0.5
                vx_s = (p2.x - mx_pt) * sx
                vy_s = (p2.y - my_pt) * sy
                norm = math.hypot(vx_s, vy_s)
                if norm > 0.5:
                    v_chevrons.append((p2.x * sx, p2.y * sy, vx_s / norm, vy_s / norm))
            continue

        # 2. Small triangles (check-valve flapper arrows, inline pipe flow arrows, or valve cones)
        if 3 <= len(lines) <= 4 and 2.0 <= max(w_pt, h_pt) <= 17.5 and 1.4 <= min(w_pt, h_pt) <= 10.0:
            pts_pt = []
            for it in lines:
                for p_raw in (it[1], it[2]):
                    p = fitz.Point(p_raw) * rot
                    if not any(math.hypot(p.x - q[0], p.y - q[1]) < 0.45 for q in pts_pt):
                        pts_pt.append((p.x, p.y))
            if len(pts_pt) == 3:
                d01 = math.hypot(pts_pt[0][0] - pts_pt[1][0], pts_pt[0][1] - pts_pt[1][1])
                d12 = math.hypot(pts_pt[1][0] - pts_pt[2][0], pts_pt[1][1] - pts_pt[2][1])
                d20 = math.hypot(pts_pt[2][0] - pts_pt[0][0], pts_pt[2][1] - pts_pt[0][1])
                sides = sorted([(d01, 2, 0, 1), (d12, 0, 1, 2), (d20, 1, 2, 0)], key=lambda x: x[0])
                base_pt, apex_i, b1_i, b2_i = sides[0]
                leg1_pt, leg2_pt = sides[1][0], sides[2][0]
                leg_pt = (leg1_pt + leg2_pt) * 0.5
                if leg1_pt > 1.20 * base_pt and abs(leg1_pt - leg2_pt) < 2.6:
                    ax_pt, ay_pt = pts_pt[apex_i]
                    bx_pt = (pts_pt[b1_i][0] + pts_pt[b2_i][0]) * 0.5
                    by_pt = (pts_pt[b1_i][1] + pts_pt[b2_i][1]) * 0.5
                    vx_s = (ax_pt - bx_pt) * sx
                    vy_s = (ay_pt - by_pt) * sy
                    norm = math.hypot(vx_s, vy_s)
                    if norm > 0.4:
                        is_check_flapper = (2.0 <= base_pt <= 3.7 and 3.5 <= leg_pt <= 5.6 and dtype == "s")
                        raw_tris.append({
                            "x": ax_pt * sx, "y": ay_pt * sy,
                            "x_pt": ax_pt, "y_pt": ay_pt,
                            "cx": (ax_pt + bx_pt) * 0.5 * sx,
                            "cy": (ay_pt + by_pt) * 0.5 * sy,
                            "dx": vx_s / norm, "dy": vy_s / norm,
                            "base_pt": base_pt, "leg_pt": leg_pt,
                            "dtype": dtype,
                            "is_check": is_check_flapper,
                        })

    check_arrows = []
    inline_arrows = []
    valve_bowties = []

    for i, t1 in enumerate(raw_tris):
        if t1["is_check"]:
            check_arrows.append(t1)
            continue
        discard = False
        for j, t2 in enumerate(raw_tris):
            if i == j or t2["is_check"]:
                continue
            dist_apex_pt = math.hypot(t1["x_pt"] - t2["x_pt"], t1["y_pt"] - t2["y_pt"])
            dot = t1["dx"] * t2["dx"] + t1["dy"] * t2["dy"]
            # Valve bow-tie (2 opposing or 3-way perpendicular cones meeting at apex)
            if dist_apex_pt < 5.2 and (dot < -0.45 or (abs(dot) < 0.35 and abs(t1["leg_pt"] - t2["leg_pt"]) < 2.4)):
                discard = True
                if i < j and dot < -0.75:
                    valve_bowties.append((
                        (t1["x"] + t2["x"]) * 0.5,
                        (t1["y"] + t2["y"]) * 0.5,
                        t1["dx"],
                        t1["dy"],
                    ))
                break
            # Spec-break / flange rating arrows (150# ->|<- 300#): ONLY head-to-head meeting at a spec line (dist_apex_pt <= 6.0)
            # NEVER discard separated 5.6x11.6 pt process pipe flow arrows on opposing Tees!
            if t1["leg_pt"] < 9.5 and dist_apex_pt <= 36.0 and dot < -0.96 and abs(t1["leg_pt"] - t2["leg_pt"]) < 0.8:
                dist_svg = math.hypot(t2["cx"] - t1["cx"], t2["cy"] - t1["cy"])
                if dist_svg > 0.5:
                    vx_pair = (t2["cx"] - t1["cx"]) / dist_svg
                    vy_pair = (t2["cy"] - t1["cy"]) / dist_svg
                    if vx_pair * t1["dx"] + vy_pair * t1["dy"] > 0.985:
                        discard = True
                        break

        if not discard and t1["dtype"] in ("f", "fs") and t1["leg_pt"] >= 7.6 and t1["base_pt"] >= 2.5:
            inline_arrows.append(t1)

    td = page.get_text("dict")
    text_spans = []
    inst_bubbles = []
    dv_markers = []
    nc_markers = []
    tp_markers = []     # [(cx, cy)] Tie-in Point ('TP') hexagons
    line_numbers = []
    equip_tags = []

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

            in_drawing_canvas = (55.0 <= cx <= 2328.0 and 55.0 <= cy <= 1475.0)
            text_spans.append((tu, x0, y0, x1, y1))

            if not in_drawing_canvas:
                continue

            if INST_BUBBLE_RE.match(tu):
                inst_bubbles.append((cx, cy, tu))
            elif tu == "TP":
                tp_markers.append((cx, cy))
            elif tu in ("D", "V", "SC", "SPSC"):
                if 88.0 <= cx <= 2295.0:
                    dv_markers.append((cx, cy, tu))
            elif tu in ("NC", "CSC", "NNF"):
                nc_markers.append((cx, cy, tu))

            m_ln = LINE_NO_RE.search(tu)
            if m_ln:
                ln_str = m_ln.group(0)
                sz_m = re.match(r"^(\d+)(?:\s*(\d)/(\d))?", ln_str)
                sz_val = 2.0
                if sz_m:
                    sz_val = float(sz_m.group(1))
                    if sz_m.group(2) and sz_m.group(3):
                        sz_val += float(sz_m.group(2)) / float(sz_m.group(3))
                elif ln_str.startswith(("1/2", "3/4", "3/8")):
                    sz_val = 0.75
                line_numbers.append((x0, y0, x1, y1, ln_str, sz_val))

            if 265.0 <= cx <= 2120.0 and not any(k in tu for k in ("TO ", "FROM ", "TO/", "/TO", "SEE ", "NOTE", "REF ")):
                for m_eq in EQUIP_TAG_RE.finditer(tu):
                    etag = m_eq.group(0)
                    if cy < 155.0:
                        continue
                    tier = PFD_EQUIP_TIER.get(etag)
                    if tier is None and len(etag) > 6:
                        tier = PFD_EQUIP_TIER.get(etag[:-1])
                    equip_tags.append((cx, cy, etag, tier))

    nc_valves = []
    for ncx, ncy, _ in nc_markers:
        best_v = None
        best_d = 48.0
        for vx, vy, vdx, vdy in valve_bowties:
            d = math.hypot(ncx - vx, ncy - vy)
            if d < best_d:
                best_d = d
                best_v = (vx, vy, vdx, vdy)
        if best_v is not None:
            nc_valves.append(best_v)

    return {
        "inline_arrows": inline_arrows,
        "check_arrows": check_arrows,
        "v_chevrons": v_chevrons,
        "valve_bowties": valve_bowties,
        "nc_valves": nc_valves,
        "pkg_border_ticks": pkg_border_ticks,
        "all_ortho_pipes": all_ortho_pipes,
        "inst_bubbles": inst_bubbles,
        "dv_markers": dv_markers,
        "nc_markers": nc_markers,
        "tp_markers": tp_markers,
        "line_numbers": line_numbers,
        "equip_tags": equip_tags,
        "text_spans": text_spans,
    }


def classify_loop(loop_pts, cues):
    """
    Classify closed polygon/oval/rect loop in 2384x1684 space:
      kind: 'offpage' | 'drain' | 'inst_loop' | 'inline_sym' | 'equip'
    """
    xs = [p[0] for p in loop_pts]
    ys = [p[1] for p in loop_pts]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    bw, bh = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5

    # 0. Instrument bubble circle/box (PG, PI, PDIT, FIT, LIT, LG, TI — NOT FG Sight Glass!)
    if max(bw, bh) <= 62.0:
        for icx, icy, _ in cues["inst_bubbles"]:
            if x0 - 6.0 <= icx <= x1 + 6.0 and y0 - 6.0 <= icy <= y1 + 6.0:
                return {"kind": "inst_loop", "bbox": (x0, y0, x1, y1), "role": None, "arrow_vec": None, "tier": None}

    # 1. Off-Page / Utility Connector Pentagon Box ANYWHERE on the sheet
    if 45.0 <= bw <= 275.0 and 6.5 <= bh <= 44.0:
        has_dwg_ref = False
        is_bidir = False
        has_from = False
        has_to = False
        for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
            if tx1 >= x0 - 25 and tx0 <= x1 + 35 and ty1 >= y0 - 16 and ty0 <= y1 + 44:
                if DWG_REF_RE.search(tu) and ty1 >= y0 - 6 and ty0 <= y1 + 8:
                    has_dwg_ref = True
                if "TO/FROM" in tu or "FROM/TO" in tu or "TO / FROM" in tu or "TO AND FROM" in tu:
                    is_bidir = True
                elif re.search(r"\bFROM\b", tu):
                    has_from = True
                elif re.search(r"\bTO\b", tu):
                    has_to = True

        vx_sum, vy_sum, n_chev = 0.0, 0.0, 0
        for ax, ay, vx, vy in cues["v_chevrons"]:
            if x0 - 14 <= ax <= x1 + 14 and y0 - 10 <= ay <= y1 + 10:
                vx_sum += vx
                vy_sum += vy
                n_chev += 1

        near_margin = (x0 < 300.0 or x1 > 2080.0)
        if near_margin or has_dwg_ref or n_chev > 0:
            if is_bidir:
                return {"kind": "offpage", "bbox": (x0, y0, x1, y1), "role": "bidir", "arrow_vec": None, "tier": None}

            arrow_vec = None
            vnorm = math.hypot(vx_sum, vy_sum)
            if vnorm > 0.35:
                arrow_vec = (vx_sum / vnorm, vy_sum / vnorm)
            else:
                mid_y = (y0 + y1) * 0.5
                tip_right = any(abs(p[0] - x1) < 2.8 and abs(p[1] - mid_y) < bh * 0.30 for p in loop_pts)
                tip_left = any(abs(p[0] - x0) < 2.8 and abs(p[1] - mid_y) < bh * 0.30 for p in loop_pts)
                if tip_right and not tip_left:
                    arrow_vec = (1.0, 0.0)
                elif tip_left and not tip_right:
                    arrow_vec = (-1.0, 0.0)

            role = None
            if arrow_vec is not None and near_margin:
                is_left_margin = (cx < SVG_W * 0.5)
                if is_left_margin:
                    role = "source" if arrow_vec[0] > 0 else "sink"
                else:
                    role = "sink" if arrow_vec[0] > 0 else "source"
            elif has_from and not has_to:
                role = "source"
            elif has_to and not has_from:
                role = "sink"

            return {"kind": "offpage", "bbox": (x0, y0, x1, y1), "role": role, "arrow_vec": arrow_vec, "tier": None}

    # 2. Small Drain Hub / Funnel
    if bw <= 46.0 and bh <= 46.0:
        for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
            if ("DRAIN" in tu or "DHH" in tu or "DTH" in tu) and abs((tx0 + tx1) * 0.5 - cx) < 90 and abs((ty0 + ty1) * 0.5 - cy) < 75:
                return {"kind": "drain", "bbox": (x0, y0, x1, y1), "role": "sink", "arrow_vec": None, "tier": 40}

    # 3. Equipment Vessel / Exchanger / Filter / Pump / Tank envelope
    best_tier = None
    best_tag = None
    for ex, ey, etag, etier in cues["equip_tags"]:
        if x0 - 45 <= ex <= x1 + 45 and y0 - 45 <= ey <= y1 + 45:
            best_tag = etag
            if etier is not None:
                best_tier = etier
                break

    # 4. Inline process component (e.g. FG Sight Glass, SPFN Flame Arrestor, Strainer, Silencer, Specialty Item)
    if best_tag is None and max(bw, bh) < 62.0:
        return {"kind": "inline_sym", "bbox": (x0, y0, x1, y1), "role": None, "arrow_vec": None, "tier": None, "tag": None}

    return {"kind": "equip", "bbox": (x0, y0, x1, y1), "role": None, "arrow_vec": None, "tier": best_tier, "tag": best_tag}


def split_foldbacks_non_destructive(pts):
    if len(pts) < 2:
        return []
    out_chains = []
    cur = [pts[0], pts[1]]
    n_pts = len(pts)
    for idx_p in range(2, n_pts):
        p = pts[idx_p]
        if math.hypot(p[0] - cur[-1][0], p[1] - cur[-1][1]) < 1.2:
            continue
        ax, ay = cur[-2]
        bx, by = cur[-1]
        ux, uy = bx - ax, by - ay
        vx, vy = p[0] - bx, p[1] - by
        lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
        if lu > 1e-3 and lv > 1e-3:
            dot = (ux * vx + uy * vy) / (lu * lv)
            if dot < -0.94:
                # 1) Tiny terminal pen-lift hook or corner overshoot <= 22 px along lv
                if lv <= 22.0 and lu > lv * 1.25:
                    if idx_p == n_pts - 1:
                        continue
                    cur[-1] = p
                    continue
                # 2) Short corner overshoot <= 22 px along lu before reversing into main run lv
                if lu <= 22.0 and lv > lu * 1.25:
                    cur[-1] = p
                    continue
                out_chains.append(cur)
                cur = [cur[-1], p]
                continue
        cur.append(p)
    if len(cur) >= 2:
        out_chains.append(cur)
    return out_chains


def is_vendor_pkg_border_segment(x1, y1, x2, y2, cues):
    """
    Detect if a drawn segment is actually a Vendor Package Battery-Limit Border ('— · · — · · —')
    or outer drawing frame margin rather than a process pipe!
    """
    dx, dy = x2 - x1, y2 - y1
    slen = math.hypot(dx, dy)
    if slen < 52.0:
        return False
    # Outer vertical sheet grid margin (x < 83 or x > 2301) never carries vertical process pipes
    if abs(dx) < 3.0 and (max(x1, x2) < 83.0 or min(x1, x2) > 2301.0):
        return True
    tx, ty = abs(dx) / slen, abs(dy) / slen
    ux, uy = dx / slen, dy / slen
    hits = 0
    for cx, cy, btx, bty in cues["pkg_border_ticks"]:
        if tx * btx + ty * bty < 0.97:
            continue
        s_proj = (cx - x1) * ux + (cy - y1) * uy
        if 0.0 <= s_proj <= slen:
            d_perp = abs((cx - x1) * (-uy) + (cy - y1) * ux)
            if d_perp <= 3.8:
                hits += 1
                if hits >= 4:
                    return True
    return False


def strip_pkg_borders_from_chains(raw_chains, cues):
    """
    Remove Vendor Package Battery-Limit segments from pipe_chains while recording
    the exact points where process pipes meet the vendor package border as pkg_tiein_pts!
    """
    clean_chains = []
    pkg_tiein_pts = []

    for ch in raw_chains:
        cur = [ch[0]]
        stripped_any = False
        for k in range(len(ch) - 1):
            p1, p2 = ch[k], ch[k + 1]
            if is_vendor_pkg_border_segment(p1[0], p1[1], p2[0], p2[1], cues):
                stripped_any = True
                if len(cur) >= 2:
                    clean_chains.append(cur)
                    pkg_tiein_pts.append(cur[-1])
                pkg_tiein_pts.append(p1)
                pkg_tiein_pts.append(p2)
                cur = [p2]
            else:
                cur.append(p2)
        if len(cur) >= 2:
            clean_chains.append(cur)
            if stripped_any:
                pkg_tiein_pts.append(cur[0])

    return clean_chains, pkg_tiein_pts


def bridge_pipe_crossing_jumpers(chains, cues):
    """
    Bridge standard CAD pipe-crossing jumper gaps (5..32 px) BEFORE node splitting so:
      1) Jumping pipes (e.g. 2"-DF-54029-B1, 3"-DG-48065-B1, PDIT-5404 impulse line) stay 100% continuous!
      2) Neither jumper endpoint becomes a graph node that falsely splits or welds onto the perpendicular pipe!
    """
    chains = [list(c) for c in chains if len(c) >= 2]
    merged = True
    while merged:
        merged = False
        n = len(chains)
        for i in range(n):
            if merged:
                break
            for j in range(i + 1, n):
                ci, cj = chains[i], chains[j]
                # Test all 4 endpoint combinations: (end_i, end_j)
                combos = [
                    ("end", "start", ci[-2], ci[-1], cj[0], cj[1]),
                    ("end", "end", ci[-2], ci[-1], cj[-1], cj[-2]),
                    ("start", "start", ci[1], ci[0], cj[0], cj[1]),
                    ("start", "end", ci[1], ci[0], cj[-1], cj[-2]),
                ]
                best_match = None
                for mode_i, mode_j, prev_i, tip_i, tip_j, next_j in combos:
                    gap = math.hypot(tip_j[0] - tip_i[0], tip_j[1] - tip_i[1])
                    if not (5.0 <= gap <= 32.0):
                        continue
                    # Direction entering gap from ci (prev_i -> tip_i)
                    li = math.hypot(tip_i[0] - prev_i[0], tip_i[1] - prev_i[1])
                    lj = math.hypot(next_j[0] - tip_j[0], next_j[1] - tip_j[1])
                    if li < 6.0 or lj < 6.0:
                        continue
                    uxi, uyi = (tip_i[0] - prev_i[0]) / li, (tip_i[1] - prev_i[1]) / li
                    uxj, uyj = (next_j[0] - tip_j[0]) / lj, (next_j[1] - tip_j[1]) / lj
                    gx, gy = (tip_j[0] - tip_i[0]) / gap, (tip_j[1] - tip_i[1]) / gap
                    # Must be strictly collinear along the same axis!
                    if uxi * gx + uyi * gy < 0.985 or uxj * gx + uyj * gy < 0.985:
                        continue
                    d_perp = abs((tip_j[0] - tip_i[0]) * (-uyi) + (tip_j[1] - tip_i[1]) * uxi)
                    if d_perp > 2.8:
                        continue
                    # Verify a perpendicular CAD pipe actually crosses between tip_i and tip_j!
                    mx, my = (tip_i[0] + tip_j[0]) * 0.5, (tip_i[1] + tip_j[1]) * 0.5
                    jump_is_h = abs(uxi) > abs(uyi)
                    has_perp_pipe = any(
                        (op[4] != jump_is_h)
                        and (op[0] - 8.0 <= mx <= op[2] + 8.0)
                        and (op[1] - 8.0 <= my <= op[3] + 8.0)
                        for op in cues["all_ortho_pipes"]
                    )
                    if not has_perp_pipe:
                        continue
                    best_match = (mode_i, mode_j)
                    break

                if best_match is not None:
                    mi, mj = best_match
                    seq_i = ci if mi == "end" else list(reversed(ci))
                    seq_j = cj if mj == "start" else list(reversed(cj))
                    # Omit the two collinear jumper gap tips so Step 1B never welds them onto the perpendicular pipe!
                    chains[i] = seq_i[:-1] + seq_j[1:]
                    chains.pop(j)
                    merged = True
                    break

    return chains


def clean_and_split_polylines(raw_polys, cues):
    pipe_chains = []
    loops = []

    def process_open_pts(pts):
        if len(pts) < 2:
            return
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
                                process_open_pts(pts[: i + 1])
                            if len(pts) - j >= 2:
                                process_open_pts(pts[j:])
                            return
        for ch in split_foldbacks_non_destructive(pts):
            if len(ch) >= 2:
                pipe_chains.append(ch)

    for item in raw_polys:
        t = item.get("t")
        if t in ("oval", "rect") and "box" in item:
            bx = item["box"]
            x0, y0, x1, y1 = bx[0] * SVG_W, bx[1] * SVG_H, bx[2] * SVG_W, bx[3] * SVG_H
            if min(x1 - x0, y1 - y0) >= 5.0:
                loops.append(classify_loop([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], cues))
            continue

        if t not in ("poly", "gon"):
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

        process_open_pts(pts)

    # Strip CAD Vendor Package Battery-Limit segments ('— · · —') and bridge 90-deg pipe-crossing jumpers!
    pipe_chains, pkg_tiein_pts = strip_pkg_borders_from_chains(pipe_chains, cues)
    pipe_chains = bridge_pipe_crossing_jumpers(pipe_chains, cues)

    return pipe_chains, loops, pkg_tiein_pts


def solve_full_sheet_flow(sub_inputs, cues):
    """
    V6 Full-Sheet Unified Process Flow Solver -> Per-Subsystem Projection:
      1) Combines ALL subsystems on a P&ID sheet into ONE unified full-sheet hydraulic graph
         so pipes crossing red battery-limit boundary flags (e.g. V-1302 -> 2"-L-13010-J4N -> VB-13011
         -> 2"-DP-47017-JS2 -> TO CLOSED DRAIN HEADER on 00022-01) are solved end-to-end from inlet
         to outlet BEFORE projecting directions back onto each individual subsystem!
      2) Preserves all V5 guarantees: true geometric midpoint deduplication, zero 180-deg foldbacks,
         tight centerline offpage attachment, 8..330 px inline valve/symbol/wave-break coupling,
         100% check-valve & CAD arrow compliance, and Kirchhoff conservation at interior joints.
    sub_inputs: dict { sub_code: (pipe_chains, loops, pkg_tiein_pts) }
    Returns: dict { sub_code: [streamline_dict, ...] }
    """
    pipe_chains = []
    chain_owners = []
    loops = []
    pkg_tiein_pts = []

    for sc, (sc_chains, sc_loops, sc_tieins) in sub_inputs.items():
        for ch in (sc_chains or []):
            pipe_chains.append(ch)
            chain_owners.append(sc)
        for lp in (sc_loops or []):
            bx0, by0, bx1, by1 = lp["bbox"]
            # Deduplicate identical vessel / off-page loops traced by multiple subsystems on the same sheet
            if not any(
                ex["kind"] == lp["kind"]
                and abs(ex["bbox"][0] - bx0) < 12.0
                and abs(ex["bbox"][1] - by0) < 12.0
                and abs(ex["bbox"][2] - bx1) < 12.0
                and abs(ex["bbox"][3] - by1) < 12.0
                for ex in loops
            ):
                loops.append(lp)
        if sc_tieins:
            pkg_tiein_pts.extend(sc_tieins)

    if not pipe_chains:
        return {}

    def is_dv_sub_code(sc_name):
        s_num = sc_name.split("-")[1] if "-" in sc_name else ""
        return s_num in DEDICATED_DRAIN_VENT_SUBS

    SNAP = 13.5
    nodes = []

    def get_or_add_node(px, py):
        for idx, (nx, ny) in enumerate(nodes):
            if math.hypot(px - nx, py - ny) <= SNAP:
                return idx
        nodes.append((px, py))
        return len(nodes) - 1

    # Build quick spatial list of bridged jumper midpoints so perpendicular pipes DON'T split at jumpers!
    # Any segment of ch_a crossing perpendicularly over ch_b without having an endpoint there is NOT a Tee!
    for ch in pipe_chains:
        get_or_add_node(*ch[0])
        get_or_add_node(*ch[-1])

    # Register any interior elbow vertex of chain A that touches a vertex or collinear/T-point of chain B
    for i_a, ch_a in enumerate(pipe_chains):
        for pt in ch_a[1:-1]:
            px, py = pt
            for i_b, ch_b in enumerate(pipe_chains):
                if i_a == i_b:
                    continue
                hit = False
                for s_i in range(len(ch_b) - 1):
                    d, _, _, _ = pt_seg_proj(px, py, ch_b[s_i][0], ch_b[s_i + 1][1] if False else ch_b[s_i][1], ch_b[s_i + 1][0], ch_b[s_i + 1][1])
                    if d <= SNAP:
                        get_or_add_node(px, py)
                        hit = True
                        break
                if hit:
                    break

    def seg_local_dir_sign(x1, y1, x2, y2):
        dx, dy = x2 - x1, y2 - y1
        slen = math.hypot(dx, dy)
        if slen < 4.5:
            return 0.0
        tx, ty = dx / slen, dy / slen
        sc = 0.0
        for ca in cues["check_arrows"]:
            dist, _, _, _ = pt_seg_proj(ca["cx"], ca["cy"], x1, y1, x2, y2)
            dot = tx * ca["dx"] + ty * ca["dy"]
            if dist <= 9.5 and abs(dot) >= 0.78:
                sc += 100.0 * (1.0 if dot > 0 else -1.0)
        for ia in cues["inline_arrows"]:
            dist, _, _, _ = pt_seg_proj(ia["cx"], ia["cy"], x1, y1, x2, y2)
            dot = tx * ia["dx"] + ty * ia["dy"]
            if dist <= 4.5 and abs(dot) >= 0.988:
                sc += 70.0 * (1.0 if dot > 0 else -1.0)
        return sc

    for ch in pipe_chains:
        if len(ch) < 3:
            continue
        seg_signs = [seg_local_dir_sign(ch[k][0], ch[k][1], ch[k + 1][0], ch[k + 1][1]) for k in range(len(ch) - 1)]
        running_s = 0.0
        for k, s_val in enumerate(seg_signs):
            if abs(s_val) > 1.0:
                if running_s * s_val < -10.0:
                    get_or_add_node(*ch[k])
                    running_s = s_val
                else:
                    running_s += s_val

    branches = []
    for ch_id, ch in enumerate(pipe_chains):
        expanded = [ch[0]]
        split_indices = {0}
        for s_i in range(len(ch) - 1):
            x1, y1 = ch[s_i]
            x2, y2 = ch[s_i + 1]
            seg_len = math.hypot(x2 - x1, y2 - y1)
            if seg_len > SNAP * 1.15:
                in_splits = []
                for nx, ny in nodes:
                    if math.hypot(nx - x1, ny - y1) <= SNAP or math.hypot(nx - x2, ny - y2) <= SNAP:
                        continue
                    dist, t, qx, qy = pt_seg_proj(nx, ny, x1, y1, x2, y2)
                    if dist <= SNAP and 0.03 < t < 0.97:
                        in_splits.append((t, qx, qy))
                in_splits.sort(key=lambda z: z[0])
                for _, qx, qy in in_splits:
                    if math.hypot(qx - expanded[-1][0], qy - expanded[-1][1]) > 3.5:
                        expanded.append((qx, qy))
                        split_indices.add(len(expanded) - 1)
            if math.hypot(x2 - expanded[-1][0], y2 - expanded[-1][1]) > 1.2:
                expanded.append((x2, y2))
                last_sp = expanded[max(split_indices)]
                if (
                    s_i < len(ch) - 2
                    and math.hypot(x2 - last_sp[0], y2 - last_sp[1]) > SNAP * 1.15
                    and math.hypot(x2 - ch[-1][0], y2 - ch[-1][1]) > SNAP * 1.15
                    and any(math.hypot(nx - x2, ny - y2) <= SNAP for nx, ny in nodes)
                ):
                    split_indices.add(len(expanded) - 1)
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
            sc_owner = chain_owners[ch_id]
            branches.append({
                "u": u, "v": v, "pts": sub_pts, "len": length,
                "chain_id": ch_id,
                "owners": {sc_owner},
                "is_dv_sub": is_dv_sub_code(sc_owner),
                "vc_score": 0.0,
                "arrow_score": 0.0,
                "end_arrow_score": 0.0,
                "has_main_lineno": False,
                "has_any_lineno": False,
                "has_nc": False,
                "is_funnel_ear": False,
            })

    if not branches:
        return {}

    def branch_geom_midpoint(pt_seq):
        if len(pt_seq) == 2:
            return ((pt_seq[0][0] + pt_seq[1][0]) * 0.5, (pt_seq[0][1] + pt_seq[1][1]) * 0.5)
        tot = sum(math.hypot(pt_seq[m + 1][0] - pt_seq[m][0], pt_seq[m + 1][1] - pt_seq[m][1]) for m in range(len(pt_seq) - 1))
        half = tot * 0.5
        acc = 0.0
        for m in range(len(pt_seq) - 1):
            sl = math.hypot(pt_seq[m + 1][0] - pt_seq[m][0], pt_seq[m + 1][1] - pt_seq[m][1])
            if acc + sl >= half and sl > 1e-6:
                f = (half - acc) / sl
                return (pt_seq[m][0] + f * (pt_seq[m + 1][0] - pt_seq[m][0]), pt_seq[m][1] + f * (pt_seq[m + 1][1] - pt_seq[m][1]))
            acc += sl
        return pt_seq[len(pt_seq) // 2]

    # Deduplicate double-drawn / overlapping branches using TRUE geometric midpoint (preserving ALL subsystem owners!)
    uniq = []
    uniq_mids = []
    for br in branches:
        mid = branch_geom_midpoint(br["pts"])
        dup_idx = None
        for u_idx, ub in enumerate(uniq):
            if (
                {br["u"], br["v"]} == {ub["u"], ub["v"]}
                and abs(br["len"] - ub["len"]) < 20.0
                and math.hypot(mid[0] - uniq_mids[u_idx][0], mid[1] - uniq_mids[u_idx][1]) < 14.0
            ):
                dup_idx = u_idx
                break
        if dup_idx is not None:
            uniq[dup_idx]["owners"].update(br["owners"])
            uniq[dup_idx]["is_dv_sub"] = uniq[dup_idx]["is_dv_sub"] or br["is_dv_sub"]
            continue
        uniq.append(br)
        uniq_mids.append(mid)

    # Also drop any short redundant collinear sub-segment lying directly on top of a longer branch of the SAME subsystem
    filtered_uniq = []
    for i_b, br in enumerate(uniq):
        if len(br["pts"]) == 2 and br["len"] < 140.0:
            p0, p1 = br["pts"][0], br["pts"][1]
            pm = uniq_mids[i_b]
            dx_b, dy_b = p1[0] - p0[0], p1[1] - p0[1]
            lb = math.hypot(dx_b, dy_b) or 1.0
            tx_b, ty_b = dx_b / lb, dy_b / lb
            covered = False
            for j_b, other in enumerate(uniq):
                if i_b == j_b or other["len"] <= br["len"] + 6.0 or not br["owners"].issubset(other["owners"]):
                    continue
                # Check if p0, pm, p1 all lie within 4.2 px of a parallel segment of `other`
                if (
                    poly_min_dist_to_pt(other["pts"], p0[0], p0[1]) <= 4.2
                    and poly_min_dist_to_pt(other["pts"], pm[0], pm[1]) <= 4.2
                    and poly_min_dist_to_pt(other["pts"], p1[0], p1[1]) <= 4.2
                ):
                    for s_k in range(len(other["pts"]) - 1):
                        ox1, oy1 = other["pts"][s_k]
                        ox2, oy2 = other["pts"][s_k + 1]
                        ol = math.hypot(ox2 - ox1, oy2 - oy1)
                        if ol >= 8.0 and abs((ox2 - ox1) / ol * tx_b + (oy2 - oy1) / ol * ty_b) >= 0.96:
                            d_m, _, _, _ = pt_seg_proj(pm[0], pm[1], ox1, oy1, ox2, oy2)
                            if d_m <= 4.2:
                                covered = True
                                break
                if covered:
                    break
            if covered:
                continue
        filtered_uniq.append(br)
    branches = filtered_uniq

    node_deg_raw = defaultdict(int)
    node_horiz_inc = defaultdict(bool)
    for br in branches:
        if not br["is_funnel_ear"]:
            node_deg_raw[br["u"]] += 1
            node_deg_raw[br["v"]] += 1
            if abs(br["pts"][1][0] - br["pts"][0][0]) >= abs(br["pts"][1][1] - br["pts"][0][1]):
                node_horiz_inc[br["u"]] = True
            if abs(br["pts"][-1][0] - br["pts"][-2][0]) >= abs(br["pts"][-1][1] - br["pts"][-2][1]):
                node_horiz_inc[br["v"]] = True

    # Classify nodes: Off-Page, Equipment, Inline Symbol (FG, SPFN...), Instrument Bubble, Drain/Vent, Tie-In Point
    node_offpage = {}
    node_equip = {}         # node_id -> loop_idx or 'virt_<TAG>'
    node_inline_sym = {}    # node_id -> loop_idx (for FG Sight Glass, SPFN Flame Arrestor, etc.)
    node_inst = set()
    node_dv = set()
    node_tiein = set()
    node_bunkering_or_src = set()
    node_flare_or_drain_sink = set()

    for lp_idx, lp in enumerate(loops):
        bx0, by0, bx1, by1 = lp["bbox"]
        bcx, bcy = (bx0 + bx1) * 0.5, (by0 + by1) * 0.5
        if lp["kind"] == "offpage":
            # Strictly attach ONLY horizontal pipe endpoints aligned with the pentagon centerline (never passing vertical headers!)
            half_h = max(8.5, (by1 - by0) * 0.50)
            for n_i, (nx, ny) in enumerate(nodes):
                if not node_horiz_inc[n_i]:
                    continue
                if abs(ny - bcy) <= half_h and ((bx0 - 15.0 <= nx <= bx0 + 18.0) or (bx1 - 18.0 <= nx <= bx1 + 15.0)):
                    role = lp.get("role")
                    if role is None and lp.get("arrow_vec") is not None:
                        avx, avy = lp["arrow_vec"]
                        to_box_x, to_box_y = bcx - nx, bcy - ny
                        role = "sink" if (to_box_x * avx + to_box_y * avy >= 0) else "source"
                    if role:
                        node_offpage[n_i] = role
            continue

        pad_x = 14.0 if lp["kind"] in ("inst_loop", "inline_sym") else 22.0
        pad_y = 14.0 if lp["kind"] in ("inst_loop", "inline_sym") else 20.0
        for n_i, (nx, ny) in enumerate(nodes):
            if bx0 - pad_x <= nx <= bx1 + pad_x and by0 - pad_y <= ny <= by1 + pad_y:
                if lp["kind"] == "inst_loop":
                    node_inst.add(n_i)
                elif lp["kind"] == "inline_sym":
                    node_inline_sym[n_i] = f"sym_{lp_idx}"
                elif lp["kind"] == "drain":
                    node_flare_or_drain_sink.add(n_i)
                elif lp["kind"] == "equip":
                    node_equip[n_i] = lp_idx

    offpage_boxes = [lp["bbox"] for lp in loops if lp["kind"] == "offpage"]

    for n_i, (nx, ny) in enumerate(nodes):
        # Un-boxed Off-Page Connector fallback ONLY for degree-1 terminal pipe ends!
        if n_i not in node_offpage and node_deg_raw[n_i] == 1:
            near_dwg = any(
                DWG_REF_RE.search(tu) and tx0 - 25 <= nx <= tx1 + 25 and ty0 - 18 <= ny <= ty1 + 18
                for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]
            )
            if nx < 265.0 or nx > 2115.0 or near_dwg:
                is_bd = False
                has_fr, has_to = False, False
                for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
                    if tx0 - 35 <= nx <= tx1 + 35 and ty0 - 24 <= ny <= ty1 + 40:
                        if "TO/FROM" in tu or "FROM/TO" in tu or "TO AND FROM" in tu:
                            is_bd = True
                            break
                        elif re.search(r"\bFROM\b", tu):
                            has_fr = True
                        elif re.search(r"\bTO\b", tu):
                            has_to = True
                if is_bd:
                    node_offpage[n_i] = "bidir"
                elif nx < 265.0 or nx > 2115.0:
                    matched_chev = False
                    for ax, ay, vx, vy in cues["v_chevrons"]:
                        # Skip v_chevrons already belonging to a traced offpage loop box!
                        if any(bx0 - 16 <= ax <= bx1 + 16 and by0 - 12 <= ay <= by1 + 12 for bx0, by0, bx1, by1 in offpage_boxes):
                            continue
                        if abs(ay - ny) < 12.0 and abs(ax - nx) < 155.0 and abs(vx) > 0.8:
                            is_left = (nx < SVG_W * 0.5)
                            node_offpage[n_i] = "source" if ((is_left and vx > 0) or (not is_left and vx < 0)) else "sink"
                            matched_chev = True
                            break
                    if not matched_chev and near_dwg:
                        if has_fr and not has_to:
                            node_offpage[n_i] = "source"
                        elif has_to and not has_fr:
                            node_offpage[n_i] = "sink"
                elif near_dwg:
                    if has_fr and not has_to:
                        node_offpage[n_i] = "source"
                    elif has_to and not has_fr:
                        node_offpage[n_i] = "sink"

        if any(math.hypot(nx - icx, ny - icy) <= 32.0 for icx, icy, _ in cues["inst_bubbles"]):
            node_inst.add(n_i)

        if any(math.hypot(nx - dcx, ny - dcy) <= 22.0 for dcx, dcy, _ in cues["dv_markers"]):
            node_dv.add(n_i)

        if n_i not in node_equip and n_i not in node_inline_sym:
            for ex, ey, etag, etier in cues["equip_tags"]:
                if math.hypot(nx - ex, ny - ey) <= 60.0:
                    node_equip[n_i] = f"virt_{etag}"
                    break

        for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
            if tx0 - 55 <= nx <= tx1 + 55 and ty0 - 45 <= ny <= ty1 + 45:
                if "BUNKERING" in tu or "FROM SUPPLY" in tu:
                    node_bunkering_or_src.add(n_i)
                elif any(k in tu for k in ("VENT TO SAFE", "SAFE LOCATION", "HAZ OPEN DRAIN", "OPEN DRAIN", "CLOSED DRAIN", "TO HP FLARE", "TO LP FLARE", "DUMP OVER", "DHH-", "DTH-")):
                    node_flare_or_drain_sink.add(n_i)

    # Pre-check interior arrows
    interior_claimed_arrows = set()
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
            for ia_idx, ia in enumerate(cues["inline_arrows"]):
                s_proj = (ia["cx"] - x1) * tx + (ia["cy"] - y1) * ty
                d_perp = abs((ia["cx"] - x1) * (-ty) + (ia["cy"] - y1) * tx)
                dot = tx * ia["dx"] + ty * ia["dy"]
                if -3.5 <= s_proj <= slen + 3.5 and d_perp <= 4.5 and abs(dot) >= 0.988:
                    interior_claimed_arrows.add(ia_idx)

    for br in branches:
        pts = br["pts"]
        n_segs = len(pts) - 1

        if br["len"] < 24.0 and n_segs <= 2:
            dx0, dy0 = pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]
            if abs(dx0) > 5.0 and abs(dy0) > 5.0:
                if any(math.hypot(pts[0][0] - ax, pts[0][1] - ay) < 19.0 or math.hypot(pts[-1][0] - ax, pts[-1][1] - ay) < 19.0 for ax, ay, _, _ in cues["v_chevrons"]):
                    br["is_funnel_ear"] = True

        for s_i in range(n_segs):
            x1, y1 = pts[s_i]
            x2, y2 = pts[s_i + 1]
            dx, dy = x2 - x1, y2 - y1
            slen = math.hypot(dx, dy)
            if slen < 4.0:
                continue
            tx, ty = dx / slen, dy / slen

            for ca in cues["check_arrows"]:
                if min(x1, x2) - 11 <= ca["cx"] <= max(x1, x2) + 11 and min(y1, y2) - 11 <= ca["cy"] <= max(y1, y2) + 11:
                    dist, _, _, _ = pt_seg_proj(ca["cx"], ca["cy"], x1, y1, x2, y2)
                    dot = tx * ca["dx"] + ty * ca["dy"]
                    if dist <= 9.5 and abs(dot) >= 0.78:
                        br["vc_score"] += 100.0 * (1.0 if dot > 0 else -1.0)

            for ia_idx, ia in enumerate(cues["inline_arrows"]):
                s_proj = (ia["cx"] - x1) * tx + (ia["cy"] - y1) * ty
                d_perp = abs((ia["cx"] - x1) * (-ty) + (ia["cy"] - y1) * tx)
                if d_perp > 4.5:
                    continue
                dot = tx * ia["dx"] + ty * ia["dy"]
                if abs(dot) < 0.988:
                    continue
                if -3.5 <= s_proj <= slen + 3.5:
                    br["arrow_score"] += 70.0 * (1.0 if dot > 0 else -1.0)
                elif ia_idx not in interior_claimed_arrows:
                    if (s_i == 0 and -16.5 <= s_proj < -3.5) or (s_i == n_segs - 1 and slen + 3.5 < s_proj <= slen + 16.5):
                        br["arrow_score"] += 70.0 * (1.0 if dot > 0 else -1.0)

            if s_i == 0 and node_offpage.get(br["u"]) != "bidir" and br["u"] not in node_inline_sym and br["u"] not in node_inst:
                for ax, ay, vx, vy in cues["v_chevrons"]:
                    s_proj = (ax - x1) * tx + (ay - y1) * ty
                    d_perp = abs((ax - x1) * (-ty) + (ay - y1) * tx)
                    dot = tx * vx + ty * vy
                    if d_perp <= 5.5 and -20.0 <= s_proj <= 16.0 and abs(dot) >= 0.92:
                        br["end_arrow_score"] += 65.0 * (1.0 if dot > 0 else -1.0)
            if s_i == n_segs - 1 and node_offpage.get(br["v"]) != "bidir" and br["v"] not in node_inline_sym and br["v"] not in node_inst:
                for ax, ay, vx, vy in cues["v_chevrons"]:
                    s_proj = (ax - x1) * tx + (ay - y1) * ty
                    d_perp = abs((ax - x1) * (-ty) + (ay - y1) * tx)
                    dot = tx * vx + ty * vy
                    if d_perp <= 5.5 and slen - 16.0 <= s_proj <= slen + 20.0 and abs(dot) >= 0.92:
                        br["end_arrow_score"] += 65.0 * (1.0 if dot > 0 else -1.0)

            if not br["has_nc"]:
                for vx, vy, vdx, vdy in cues["nc_valves"]:
                    dist, _, _, _ = pt_seg_proj(vx, vy, x1, y1, x2, y2)
                    if dist <= 4.8 and abs(tx * vdx + ty * vdy) >= 0.88:
                        br["has_nc"] = True
                        break

        for lx0, ly0, lx1, ly1, _, sz_in in cues["line_numbers"]:
            lcx, lcy = (lx0 + lx1) * 0.5, (ly0 + ly1) * 0.5
            if poly_min_dist_to_pt(pts, lcx, lcy) <= 22.0:
                br["has_any_lineno"] = True
                if sz_in >= 1.5:
                    br["has_main_lineno"] = True
                    break

    # ==========================================================================
    # DETECT HIDDEN WAVE-BREAK CONTINUATION PAIRS (~ ... ~, 28..320 px collinear gap)
    # e.g. 1 1/2"-DF-54014-B1 hidden behind PG-5403A on sheet 00249-02!
    # ==========================================================================
    init_deg = defaultdict(int)
    node_to_br_end = defaultdict(list)
    for b_i, br in enumerate(branches):
        if br["is_funnel_ear"]:
            continue
        init_deg[br["u"]] += 1
        init_deg[br["v"]] += 1
        p0, p1 = br["pts"][0], br["pts"][1]
        l0 = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) or 1.0
        o_ux, o_uy = (p0[0] - p1[0]) / l0, (p0[1] - p1[1]) / l0
        node_to_br_end[br["u"]].append((b_i, "u", o_ux, o_uy))
        # Directional D/V/SC cap detection straight ahead of endpoint (up to 38 px along stub axis, <= 12 px perp)!
        if any(0.0 <= (dcx - p0[0]) * o_ux + (dcy - p0[1]) * o_uy <= 36.0 and abs((dcx - p0[0]) * (-o_uy) + (dcy - p0[1]) * o_ux) <= 5.5 for dcx, dcy, _ in cues["dv_markers"]):
            node_dv.add(br["u"])

        pm2, pm1 = br["pts"][-2], br["pts"][-1]
        l1 = math.hypot(pm1[0] - pm2[0], pm1[1] - pm2[1]) or 1.0
        o_vx, o_vy = (pm1[0] - pm2[0]) / l1, (pm1[1] - pm2[1]) / l1
        node_to_br_end[br["v"]].append((b_i, "v", o_vx, o_vy))
        if any(0.0 <= (dcx - pm1[0]) * o_vx + (dcy - pm1[1]) * o_vy <= 36.0 and abs((dcx - pm1[0]) * (-o_vy) + (dcy - pm1[1]) * o_vx) <= 5.5 for dcx, dcy, _ in cues["dv_markers"]):
            node_dv.add(br["v"])

    # Register Tie-in Points ONLY on non-drain/non-vent nodes!
    for n_i, (nx, ny) in enumerate(nodes):
        if n_i in node_dv or n_i in node_inst:
            continue
        if any(math.hypot(nx - bpx, ny - bpy) <= 18.0 for bpx, bpy in pkg_tiein_pts) or (
            init_deg[n_i] == 1 and any(math.hypot(nx - tpx, ny - tpy) <= 75.0 for tpx, tpy in cues["tp_markers"])
        ):
            node_tiein.add(n_i)

    hidden_pairs = []  # [(n_a, n_b)]
    used_hidden_nodes = set()
    cand_open_nodes = [
        n_i for n_i, d_cnt in init_deg.items()
        if d_cnt == 1
        and n_i not in node_offpage
        and n_i not in node_equip
        and n_i not in node_inline_sym
        and n_i not in node_inst
        and n_i not in node_dv
    ]
    for i_idx in range(len(cand_open_nodes)):
        na = cand_open_nodes[i_idx]
        if na in used_hidden_nodes:
            continue
        _, _, oax, oay = node_to_br_end[na][0]
        xa, ya = nodes[na]
        best_nb = None
        best_gap = 330.0
        for j_idx in range(i_idx + 1, len(cand_open_nodes)):
            nb = cand_open_nodes[j_idx]
            if nb in used_hidden_nodes:
                continue
            _, _, obx, oby = node_to_br_end[nb][0]
            xb, yb = nodes[nb]
            gap = math.hypot(xb - xa, yb - ya)
            if not (8.0 <= gap < best_gap):
                continue
            gx, gy = (xb - xa) / gap, (yb - ya) / gap
            # Outward vector from na must point at nb (+gx,+gy), outward vector from nb must point at na (-gx,-gy)!
            if oax * gx + oay * gy < 0.985 or obx * (-gx) + oby * (-gy) < 0.985:
                continue
            d_perp = abs((xb - xa) * (-oay) + (yb - ya) * oax)
            if d_perp > 3.2:
                continue
            # Ensure no perpendicular branch of THIS subsystem passes right between na and nb (e.g. 4-way cross Tee)!
            mx_g, my_g = (xa + xb) * 0.5, (ya + yb) * 0.5
            crosses_own_perp = False
            for br_chk in branches:
                if br_chk["u"] in (na, nb) or br_chk["v"] in (na, nb):
                    continue
                for s_k in range(len(br_chk["pts"]) - 1):
                    px1, py1 = br_chk["pts"][s_k]
                    px2, py2 = br_chk["pts"][s_k + 1]
                    pl = math.hypot(px2 - px1, py2 - py1)
                    if pl < 8.0:
                        continue
                    if abs((px2 - px1) / pl * gx + (py2 - py1) / pl * gy) < 0.35:
                        d_c, t_c, _, _ = pt_seg_proj(mx_g, my_g, px1, py1, px2, py2)
                        if d_c <= gap * 0.55 + 4.0 and 0.0 <= t_c <= 1.0:
                            crosses_own_perp = True
                            break
                if crosses_own_perp:
                    break
            if crosses_own_perp:
                continue
            # Ensure gap doesn't cross straight through an equipment vessel body of this subsystem
            crosses_vessel = False
            for lp in loops:
                if lp["kind"] == "equip":
                    ex0, ey0, ex1, ey1 = lp["bbox"]
                    if max(ex1 - ex0, ey1 - ey0) < 650.0:
                        if min(xa, xb) < ex0 and max(xa, xb) > ex1 and ey0 <= (ya + yb) * 0.5 <= ey1:
                            crosses_vessel = True
                            break
                        if min(ya, yb) < ey0 and max(ya, yb) > ey1 and ex0 <= (xa + xb) * 0.5 <= ex1:
                            crosses_vessel = True
                            break
            if crosses_vessel:
                continue
            best_gap = gap
            best_nb = nb
        if best_nb is not None:
            hidden_pairs.append((na, best_nb))
            used_hidden_nodes.add(na)
            used_hidden_nodes.add(best_nb)

    hidden_partner = {}
    for na, nb in hidden_pairs:
        hidden_partner[na] = nb
        hidden_partner[nb] = na

    # ==========================================================================
    # STEP 2: PRECISION PRUNING OF NON-FLOWING AUXILIARY STUBS & TAINTED BRIDLES
    # ==========================================================================
    def has_explicit_cad_flow(br):
        return (
            abs(br["vc_score"]) > 1.0
            or abs(br["arrow_score"]) > 1.0
            or abs(br["end_arrow_score"]) > 1.0
        )

    alive = [True] * len(branches)
    tainted_dead_nodes = set()  # Nodes whose ONLY downstream child was a pruned LG/PDIT/PIT/D/V/NC stub!

    for idx_b, br in enumerate(branches):
        if br["is_funnel_ear"] and not has_explicit_cad_flow(br):
            alive[idx_b] = False

    changed = True
    while changed:
        changed = False
        deg = defaultdict(int)
        for idx_b, br in enumerate(branches):
            if alive[idx_b]:
                deg[br["u"]] += 1
                deg[br["v"]] += 1
        # Hidden wave-break partners provide virtual degree continuity if the partner side is still alive!
        for na, nb in hidden_pairs:
            if deg[na] > 0 and deg[nb] > 0:
                deg[na] += 1
                deg[nb] += 1

        if sum(alive) <= 1:
            break

        for idx_b, br in enumerate(branches):
            if not alive[idx_b]:
                continue
            if has_explicit_cad_flow(br):
                continue

            u, v = br["u"], br["v"]
            du, dv = deg[u], deg[v]

            if u in node_offpage or v in node_offpage:
                if not (u in node_inst or v in node_inst):
                    continue

            # (a) Instrument impulse/sensing tubing & LG standpipes
            if (u in node_inst or v in node_inst) and not br["has_main_lineno"]:
                alive[idx_b] = False
                tainted_dead_nodes.add(v if u in node_inst else u)
                changed = True
                continue

            # (b0) Tainted root nozzle/bridle stub (e.g. K1A/K1B into LG-5408 or VB-54119 into PDIT-5404):
            #      if one end now has deg==1 AND was tainted by a pruned instrument/drain/vent child, prune it regardless of length!
            if du == 1 and u in tainted_dead_nodes and u not in node_inline_sym and not br["has_main_lineno"]:
                alive[idx_b] = False
                tainted_dead_nodes.add(v)
                changed = True
                continue
            if dv == 1 and v in tainted_dead_nodes and v not in node_inline_sym and not br["has_main_lineno"]:
                alive[idx_b] = False
                tainted_dead_nodes.add(u)
                changed = True
                continue

            # (b1) Isolated dead-end vessel trim stub (du == 1 and dv == 1)
            if du == 1 and dv == 1:
                if (u in node_inline_sym and v in node_flare_or_drain_sink) or (v in node_inline_sym and u in node_flare_or_drain_sink):
                    continue
                u_prot = (u in node_offpage or u in node_equip or u in node_inline_sym or u in node_tiein or u in node_bunkering_or_src)
                v_prot = (v in node_offpage or v in node_equip or v in node_inline_sym or v in node_tiein or v in node_bunkering_or_src)
                if not (u_prot and v_prot):
                    free_end = v if u_prot else u
                    other_end = u if u_prot else v
                    if free_end in node_dv or br["has_nc"] or (br["len"] < 95.0 and not br["has_any_lineno"]):
                        alive[idx_b] = False
                        if free_end in node_dv or br["has_nc"]:
                            tainted_dead_nodes.add(other_end)
                        changed = True
                        continue

            # (b2) Un-arrowed leaf branch teeing off pipe network
            if (du == 1 and dv >= 2) or (dv == 1 and du >= 2):
                leaf = u if du == 1 else v
                trunk = v if du == 1 else u
                is_dv_br = br["is_dv_sub"]
                is_protected_anchor = (
                    leaf in node_offpage
                    or leaf in node_equip
                    or leaf in node_inline_sym
                    or leaf in node_tiein
                    or leaf in node_bunkering_or_src
                    or (is_dv_br and leaf in node_flare_or_drain_sink)
                )
                # Exception: atmospheric gooseneck vent exiting TOP of SPFN inline_sym to VENT TO SAFE LOCATION!
                if leaf in node_flare_or_drain_sink and trunk in node_inline_sym:
                    continue
                if is_protected_anchor:
                    continue

                if leaf in node_dv or br["has_nc"]:
                    alive[idx_b] = False
                    tainted_dead_nodes.add(trunk)
                    changed = True
                    continue

                if not is_dv_br and leaf in node_flare_or_drain_sink:
                    alive[idx_b] = False
                    tainted_dead_nodes.add(trunk)
                    changed = True
                    continue

                if br["len"] < 95.0 and not br["has_any_lineno"]:
                    alive[idx_b] = False
                    changed = True
                    continue

    # (c) Prune un-arrowed, un-numbered small 'NC' globe bypasses around control valves
    deg_now = defaultdict(int)
    for idx_b, br in enumerate(branches):
        if alive[idx_b]:
            deg_now[br["u"]] += 1
            deg_now[br["v"]] += 1

    for idx_b, br in enumerate(branches):
        if not alive[idx_b] or not br["has_nc"] or has_explicit_cad_flow(br) or br["has_any_lineno"] or len(br["pts"]) < 3:
            continue
        u_alt = (deg_now[br["u"]] >= 2) or (br["u"] in node_equip)
        v_alt = (deg_now[br["v"]] >= 2) or (br["v"] in node_equip)
        if u_alt and v_alt and (deg_now[br["u"]] >= 3 or deg_now[br["v"]] >= 3) and sum(alive) > 1:
            alive[idx_b] = False
            deg_now[br["u"]] -= 1
            deg_now[br["v"]] -= 1

    # (d) Prune standalone floating non-piping bars (e.g. M1 vessel blind cover flange on F-5403 & F-5402,
    #     davit bars, drip rims) that are completely disconnected from the pipe network and have ZERO flow cues!
    deg_final = defaultdict(int)
    for idx_b, br in enumerate(branches):
        if alive[idx_b]:
            deg_final[br["u"]] += 1
            deg_final[br["v"]] += 1
    for na, nb in hidden_pairs:
        if deg_final[na] > 0 and deg_final[nb] > 0:
            deg_final[na] += 1
            deg_final[nb] += 1

    for idx_b, br in enumerate(branches):
        if not alive[idx_b] or has_explicit_cad_flow(br) or br["has_any_lineno"]:
            continue
        u, v = br["u"], br["v"]
        if deg_final[u] == 1 and deg_final[v] == 1:
            if u in node_offpage or v in node_offpage:
                continue
            if (u in node_inline_sym and v in node_flare_or_drain_sink) or (v in node_inline_sym and u in node_flare_or_drain_sink):
                continue
            # Keep if it genuinely connects two DIFFERENT equipment / inline_sym / tie-in anchors!
            anc_u = node_equip.get(u) if u in node_equip else (node_inline_sym.get(u) if u in node_inline_sym else ("tiein" if u in node_tiein else None))
            anc_v = node_equip.get(v) if v in node_equip else (node_inline_sym.get(v) if v in node_inline_sym else ("tiein" if v in node_tiein else None))
            if anc_u is not None and anc_v is not None and anc_u != anc_v:
                continue
            # Otherwise it is a standalone floating bar (like M1 cover plate on F-5403) -> NOT piping!
            alive[idx_b] = False

    kept_indices = [i for i, ok in enumerate(alive) if ok]
    if not kept_indices:
        return []
    active_branches = [branches[i] for i in kept_indices]

    # ==========================================================================
    # STEP 3: BUILD CONFLICT-FREE COHERENT LINE RUNS
    # ==========================================================================
    def branch_hard_lock(br):
        if abs(br["vc_score"]) >= 50.0:
            return br["vc_score"]
        arr = br["arrow_score"] + br["end_arrow_score"]
        if abs(arr) >= 50.0:
            return arr
        op_sc = 0.0
        u_op = node_offpage.get(br["u"])
        v_op = node_offpage.get(br["v"])
        if u_op == "source":
            op_sc += 60.0
        elif u_op == "sink":
            op_sc -= 60.0
        if v_op == "sink":
            op_sc += 60.0
        elif v_op == "source":
            op_sc -= 60.0
        return arr + op_sc

    node_inc = defaultdict(list)
    for b_i, br in enumerate(active_branches):
        p0, p1 = br["pts"][0], br["pts"][1]
        d0 = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) or 1.0
        node_inc[br["u"]].append((b_i, "u", (p1[0] - p0[0]) / d0, (p1[1] - p0[1]) / d0))

        pm2, pm1 = br["pts"][-2], br["pts"][-1]
        d1 = math.hypot(pm2[0] - pm1[0], pm2[1] - pm1[1]) or 1.0
        node_inc[br["v"]].append((b_i, "v", (pm2[0] - pm1[0]) / d1, (pm2[1] - pm1[1]) / d1))

    next_link = {}
    for n_i, incs in node_inc.items():
        if len(incs) == 2:
            (b1, e1, dx1, dy1), (b2, e2, dx2, dy2) = incs
            # Never link a 180-deg hairpin foldback (two branches leaving n_i along the same ray, dot > 0.70)!
            if b1 != b2 and (dx1 * dx2 + dy1 * dy2) <= 0.70:
                s1 = branch_hard_lock(active_branches[b1]) * (+1.0 if e1 == "v" else -1.0)
                s2 = branch_hard_lock(active_branches[b2]) * (+1.0 if e2 == "u" else -1.0)
                if s1 * s2 >= -10.0:
                    next_link[(b1, e1)] = (b2, e2)
                    next_link[(b2, e2)] = (b1, e1)
        elif len(incs) >= 3:
            best_pair = None
            best_key = (0, 0.0)
            for i in range(len(incs)):
                for j in range(i + 1, len(incs)):
                    b1, e1, dx1, dy1 = incs[i]
                    b2, e2, dx2, dy2 = incs[j]
                    if b1 == b2:
                        continue
                    dot = dx1 * dx2 + dy1 * dy2
                    if dot < -0.92:
                        s1 = branch_hard_lock(active_branches[b1]) * (+1.0 if e1 == "v" else -1.0)
                        s2 = branch_hard_lock(active_branches[b2]) * (+1.0 if e2 == "u" else -1.0)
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

    visited_br = [False] * len(active_branches)
    line_runs = []

    for start_b in range(len(active_branches)):
        if visited_br[start_b]:
            continue
        curr_b, enter_end = start_b, "u"
        seen_walk = {start_b}
        back_hard = (+1.0 if enter_end == "u" else -1.0) * branch_hard_lock(active_branches[curr_b])
        while (curr_b, enter_end) in next_link:
            prev_b, prev_exit = next_link[(curr_b, enter_end)]
            if prev_b in seen_walk or visited_br[prev_b]:
                break
            prev_enter = "u" if prev_exit == "v" else "v"
            cand_hard = (+1.0 if prev_enter == "u" else -1.0) * branch_hard_lock(active_branches[prev_b])
            if back_hard * cand_hard < -10.0:
                break
            seen_walk.add(prev_b)
            back_hard += cand_hard
            curr_b = prev_b
            enter_end = prev_enter

        members = []
        running_vc = 0.0
        running_hard = 0.0
        while not visited_br[curr_b]:
            fwd = (enter_end == "u")
            sign = +1.0 if fwd else -1.0
            cand_vc = sign * active_branches[curr_b]["vc_score"]
            cand_hard = sign * branch_hard_lock(active_branches[curr_b])
            if running_vc * cand_vc < -10.0 or running_hard * cand_hard < -10.0:
                break
            visited_br[curr_b] = True
            running_vc += cand_vc
            running_hard += cand_hard
            members.append((curr_b, fwd))
            exit_end = "v" if fwd else "u"
            if (curr_b, exit_end) not in next_link:
                break
            nxt_b, nxt_enter = next_link[(curr_b, exit_end)]
            if visited_br[nxt_b]:
                break
            curr_b, enter_end = nxt_b, nxt_enter

        run_pts = []
        run_len = 0.0
        vc_total = 0.0
        arrow_total = 0.0
        end_arrow_total = 0.0
        first_br, first_fwd = members[0]
        last_br, last_fwd = members[-1]
        run_u = active_branches[first_br]["u"] if first_fwd else active_branches[first_br]["v"]
        run_v = active_branches[last_br]["v"] if last_fwd else active_branches[last_br]["u"]

        for b_i, fwd in members:
            br = active_branches[b_i]
            sign = +1.0 if fwd else -1.0
            vc_total += sign * br["vc_score"]
            arrow_total += sign * br["arrow_score"]
            end_arrow_total += sign * br["end_arrow_score"]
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
            "members": members,
            "is_dv_sub": any(active_branches[b_i]["is_dv_sub"] for b_i, _ in members),
            "vc_score": vc_total,
            "arrow_score": arrow_total,
            "end_arrow_score": end_arrow_total,
            "bidir": False,
            "locked": False,
        })

    if not line_runs:
        return {}

    # ==========================================================================
    # STEP 4: SOLVE LINE-RUN DIRECTIONS + INLINE SYMBOLS + HIDDEN BREAKS + KIRCHHOFF TEES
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
            node_potential_bias[n_i] += 80.0
        elif node_offpage.get(n_i) == "sink":
            node_potential_bias[n_i] -= 80.0
        if n_i in node_bunkering_or_src:
            node_potential_bias[n_i] += 60.0
        if n_i in node_flare_or_drain_sink:
            node_potential_bias[n_i] -= 60.0

    # Register BOTH 2-nozzle Equipment AND 2-port Inline Process Symbols (FG Sight Glass, SPFN Flame Arrestor!)
    passthrough_to_runs = defaultdict(list)
    for r_i, lr in enumerate(line_runs):
        for end_k, n_id in (("u", lr["u"]), ("v", lr["v"])):
            if n_id in node_inline_sym:
                passthrough_to_runs[("sym", node_inline_sym[n_id])].append((r_i, end_k))
            elif n_id in node_equip:
                passthrough_to_runs[("eq", node_equip[n_id])].append((r_i, end_k))

    # Map hidden wave-break partner runs: na <-> nb
    hidden_run_links = []  # [(r1, end1, r2, end2)]
    for na, nb in hidden_pairs:
        r_a = [(r_i, ek) for r_i, lr in enumerate(line_runs) for ek in ("u", "v") if lr[ek] == na]
        r_b = [(r_i, ek) for r_i, lr in enumerate(line_runs) for ek in ("u", "v") if lr[ek] == nb]
        if len(r_a) == 1 and len(r_b) == 1 and r_a[0][0] != r_b[0][0]:
            hidden_run_links.append((r_a[0][0], r_a[0][1], r_b[0][0], r_b[0][1]))

    for lr in line_runs:
        u, v = lr["u"], lr["v"]
        if abs(lr["vc_score"]) >= 50.0:
            lr["dir_score"] = lr["vc_score"]
            lr["locked"] = True
            continue

        if abs(lr["arrow_score"]) < 1.0 and (node_offpage.get(u) == "bidir" or node_offpage.get(v) == "bidir"):
            if node_offpage.get(u) not in ("source", "sink") and node_offpage.get(v) not in ("source", "sink"):
                lr["bidir"] = True
                lr["locked"] = True
                continue

        cad_arr = lr["arrow_score"] + lr["end_arrow_score"]
        if abs(cad_arr) >= 50.0:
            lr["dir_score"] = cad_arr
            lr["locked"] = True
            continue

        boundary_diff = node_potential_bias[u] - node_potential_bias[v]
        pfd_diff = 0.0
        tu_tier, tv_tier = get_equip_tier(u), get_equip_tier(v)
        if tu_tier is not None and tv_tier is not None and tu_tier != tv_tier:
            pfd_diff = 35.0 if tu_tier > tv_tier else -35.0

        tot = cad_arr + boundary_diff + pfd_diff
        lr["dir_score"] = tot
        if abs(tot) >= 30.0:
            lr["locked"] = True

    # Iterative Hydraulic Propagation:
    #   (1) Hidden wave-break continuations (~ ... ~)
    #   (2) 2-port inline components (FG Sight Glass, SPFN Flame Arrestor, 2-nozzle Filters/Vessels)
    #   (3) Kirchhoff Tee & Tie-in Point ('TP') mass balance!
    for _ in range(18):
        progressed = False

        # (1) Hidden wave-break continuity: flow exiting (r1, e1) MUST equal flow entering (r2, e2)!
        for r1, e1, r2, e2 in hidden_run_links:
            lr1, lr2 = line_runs[r1], line_runs[r2]
            if lr1["bidir"] or lr2["bidir"]:
                continue
            if lr1["locked"] and not lr2["locked"]:
                lr1_exits_gap = (lr1["dir_score"] > 0 and e1 == "v") or (lr1["dir_score"] < 0 and e1 == "u")
                want_lr2_enter_from_gap = lr1_exits_gap
                lr2["dir_score"] = +55.0 if (want_lr2_enter_from_gap and e2 == "u") or (not want_lr2_enter_from_gap and e2 == "v") else -55.0
                lr2["locked"] = True
                progressed = True
            elif lr2["locked"] and not lr1["locked"]:
                lr2_exits_gap = (lr2["dir_score"] > 0 and e2 == "v") or (lr2["dir_score"] < 0 and e2 == "u")
                want_lr1_enter_from_gap = lr2_exits_gap
                lr1["dir_score"] = +55.0 if (want_lr1_enter_from_gap and e1 == "u") or (not want_lr1_enter_from_gap and e1 == "v") else -55.0
                lr1["locked"] = True
                progressed = True

        # (2) 2-port inline component / vessel mass conservation (in -> out!)
        for _, att in passthrough_to_runs.items():
            if len(att) == 2:
                (r1, e1), (r2, e2) = att
                if r1 == r2:
                    continue
                lr1, lr2 = line_runs[r1], line_runs[r2]
                if lr1["bidir"] or lr2["bidir"]:
                    continue
                if lr1["locked"] and not lr2["locked"]:
                    lr1_enters = (lr1["dir_score"] > 0 and e1 == "v") or (lr1["dir_score"] < 0 and e1 == "u")
                    want_lr2_exit = lr1_enters
                    lr2["dir_score"] = +45.0 if (want_lr2_exit and e2 == "u") or (not want_lr2_exit and e2 == "v") else -45.0
                    lr2["locked"] = True
                    progressed = True
                elif lr2["locked"] and not lr1["locked"]:
                    lr2_enters = (lr2["dir_score"] > 0 and e2 == "v") or (lr2["dir_score"] < 0 and e2 == "u")
                    want_lr1_exit = lr2_enters
                    lr1["dir_score"] = +45.0 if (want_lr1_exit and e1 == "u") or (not want_lr1_exit and e1 == "v") else -45.0
                    lr1["locked"] = True
                    progressed = True

        # (3) Kirchhoff Tee & Tie-in Point propagation
        node_flow_in = defaultdict(int)
        node_flow_out = defaultdict(int)
        for r_i, lr in enumerate(line_runs):
            if not lr["locked"] or lr["bidir"]:
                continue
            src_n = lr["u"] if lr["dir_score"] >= 0 else lr["v"]
            dst_n = lr["v"] if lr["dir_score"] >= 0 else lr["u"]
            node_flow_out[src_n] += 1
            node_flow_in[dst_n] += 1

        for r_i, lr in enumerate(line_runs):
            if lr["locked"] or lr["bidir"]:
                continue
            u, v = lr["u"], lr["v"]
            u_on_header = any(
                r_j != r_i and line_runs[r_j]["locked"] and poly_min_dist_to_pt(line_runs[r_j]["pts"], *nodes[u]) <= SNAP
                for r_j in range(len(line_runs))
            )
            v_on_header = any(
                r_j != r_i and line_runs[r_j]["locked"] and poly_min_dist_to_pt(line_runs[r_j]["pts"], *nodes[v]) <= SNAP
                for r_j in range(len(line_runs))
            )

            hint = lr.get("dir_score", 0.0)
            # Kirchhoff law at endpoint u or v:
            # If all locked branches at v EXIT v (node_flow_out[v] > 0 and node_flow_in[v] == 0), this branch MUST ENTER v (u -> v, +hint)!
            if (node_flow_in[u] > 0 and node_flow_out[u] == 0) or (u_on_header and (v in node_equip or v in node_inline_sym or v in node_tiein)):
                hint += 28.0
            if (node_flow_in[v] > 0 and node_flow_out[v] == 0) or (v_on_header and (u in node_equip or u in node_inline_sym or u in node_tiein)):
                hint -= 28.0
            if node_flow_out[v] > 0 and node_flow_in[v] == 0:
                hint += 28.0
            if node_flow_out[u] > 0 and node_flow_in[u] == 0:
                hint -= 28.0
            if lr.get("is_dv_sub"):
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

    # Final Kirchhoff Continuity Guarantee on Interior Pipe Joints:
    # A plain interior pipe joint (not offpage, not equip, not inline_sym, not tiein, not source/sink)
    # CANNOT spontaneously create flow (<-- o -->, flow_in==0) or destroy flow (--> o <--, flow_out==0)!
    def lr_is_forward(lr_obj):
        sc_v = lr_obj.get("dir_score", 0.0)
        if abs(sc_v) > 1e-4:
            return sc_v > 0
        dx_v = lr_obj["pts"][-1][0] - lr_obj["pts"][0][0]
        dy_v = lr_obj["pts"][-1][1] - lr_obj["pts"][0][1]
        return (dx_v >= 0) if abs(dx_v) >= abs(dy_v) else (dy_v >= 0)

    def lr_evidence_strength(lr_obj):
        return (
            abs(lr_obj["vc_score"]) * 3.0
            + abs(lr_obj["arrow_score"] + lr_obj["end_arrow_score"]) * 2.0
            + abs(lr_obj.get("dir_score", 0.0))
            + lr_obj["len"] * 0.005
        )

    boundary_nodes = (
        set(node_offpage.keys())
        | set(node_equip.keys())
        | set(node_inline_sym.keys())
        | node_tiein
        | node_bunkering_or_src
        | node_flare_or_drain_sink
        | set(hidden_partner.keys())
    )

    for _ in range(8):
        fixed_any = False
        node_runs = defaultdict(list)
        for r_i, lr in enumerate(line_runs):
            if lr["bidir"]:
                continue
            node_runs[lr["u"]].append((r_i, "u"))
            node_runs[lr["v"]].append((r_i, "v"))

        for n_i, inc_runs in node_runs.items():
            if len(inc_runs) < 2 or n_i in boundary_nodes:
                continue
            # Also check if n_i tees onto the middle of another passing line_run!
            on_passing_run = any(
                r_j not in {ri for ri, _ in inc_runs}
                and poly_min_dist_to_pt(line_runs[r_j]["pts"], *nodes[n_i]) <= SNAP
                for r_j in range(len(line_runs))
            )
            if on_passing_run:
                continue

            in_cnt = 0
            out_cnt = 0
            for r_i, ek in inc_runs:
                fwd = lr_is_forward(line_runs[r_i])
                enters = (fwd and ek == "v") or (not fwd and ek == "u")
                if enters:
                    in_cnt += 1
                else:
                    out_cnt += 1

            if (in_cnt == 0 and out_cnt >= 2) or (out_cnt == 0 and in_cnt >= 2):
                # Pick the weakest incident run that does NOT carry a check valve or explicit CAD arrow
                flippable = [
                    (lr_evidence_strength(line_runs[r_i]), r_i, ek)
                    for r_i, ek in inc_runs
                    if abs(line_runs[r_i]["vc_score"]) < 10.0 and abs(line_runs[r_i]["arrow_score"]) < 10.0
                ]
                if flippable:
                    flippable.sort(key=lambda z: z[0])
                    _, flip_ri, flip_ek = flippable[0]
                    # If in_cnt == 0 (all exiting), make flip_ri ENTER n_i; if out_cnt == 0 (all entering), make flip_ri EXIT n_i!
                    want_enter = (in_cnt == 0)
                    want_fwd = (want_enter and flip_ek == "v") or (not want_enter and flip_ek == "u")
                    line_runs[flip_ri]["dir_score"] = +25.0 if want_fwd else -25.0
                    line_runs[flip_ri]["locked"] = True
                    fixed_any = True
        if not fixed_any:
            break

    def simplify_collinear(pt_list):
        if len(pt_list) <= 2:
            return pt_list
        # First pass: eliminate any residual 180-deg hairpin spikes
        cleaned = [pt_list[0]]
        for p in pt_list[1:]:
            if math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) < 1.0:
                continue
            if len(cleaned) >= 2:
                ax, ay = cleaned[-2]
                bx, by = cleaned[-1]
                ux, uy = bx - ax, by - ay
                vx, vy = p[0] - bx, p[1] - by
                lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
                if lu > 1e-3 and lv > 1e-3 and (ux * vx + uy * vy) / (lu * lv) < -0.94:
                    if lv <= lu:
                        continue
                    cleaned[-1] = p
                    continue
            cleaned.append(p)
        if len(cleaned) <= 2:
            return cleaned
        out = [cleaned[0]]
        for k in range(1, len(cleaned) - 1):
            ax, ay = out[-1]
            bx, by = cleaned[k]
            cx, cy = cleaned[k + 1]
            ux, uy = bx - ax, by - ay
            vx, vy = cx - bx, cy - by
            lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
            if lu > 1e-3 and lv > 1e-3:
                dot = (ux * vx + uy * vy) / (lu * lv)
                if dot > 0.9985:
                    continue
            out.append((bx, by))
        out.append(cleaned[-1])
        return out

    page_flows = defaultdict(list)
    for lr in line_runs:
        has_cad_ev = (abs(lr["vc_score"]) > 1.0 or abs(lr["arrow_score"]) > 1.0 or abs(lr["end_arrow_score"]) > 1.0)
        if lr["len"] < (8.0 if has_cad_ev else 20.0):
            continue
        pts = simplify_collinear(lr["pts"])
        if len(pts) < 2:
            continue
        # Skip multi-piece closed vessel/column/equipment shell outlines (e.g. V-1202, V-1302, V-2202, V-5201)
        if lr["u"] == lr["v"] and not has_cad_ev and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 22.0:
            bw_c = max(p[0] for p in pts) - min(p[0] for p in pts)
            bh_c = max(p[1] for p in pts) - min(p[1] for p in pts)
            if max(bw_c, bh_c) < 1100.0:
                continue

        if lr["bidir"]:
            forward = True
        else:
            sc_val = lr.get("dir_score", 0.0)
            if abs(sc_val) > 1e-4:
                forward = (sc_val > 0)
            else:
                dx = pts[-1][0] - pts[0][0]
                dy = pts[-1][1] - pts[0][1]
                forward = (dx >= 0) if abs(dx) >= abs(dy) else (dy >= 0)

        ordered_members = lr["members"] if forward else [(b_i, not fwd) for b_i, fwd in reversed(lr["members"])]
        run_owners = sorted({ow for b_i, _ in ordered_members for ow in active_branches[b_i]["owners"]})

        for ow in run_owners:
            cur_pts = []
            cur_len = 0.0

            def flush_sub_run():
                nonlocal cur_pts, cur_len
                if len(cur_pts) >= 2 and cur_len >= (8.0 if has_cad_ev else 12.0):
                    simp = simplify_collinear(cur_pts)
                    if len(simp) >= 2:
                        page_flows[ow].append({
                            "pts": [[round(p[0] / SVG_W, 4), round(p[1] / SVG_H, 4)] for p in simp],
                            "bidir": bool(lr["bidir"]),
                            "len_px": round(cur_len, 1),
                        })
                cur_pts = []
                cur_len = 0.0

            for b_i, fwd in ordered_members:
                br = active_branches[b_i]
                if ow not in br["owners"]:
                    flush_sub_run()
                    continue
                b_pts = br["pts"] if fwd else list(reversed(br["pts"]))
                if not cur_pts:
                    cur_pts.extend(b_pts)
                elif math.hypot(cur_pts[-1][0] - b_pts[0][0], cur_pts[-1][1] - b_pts[0][1]) <= SNAP + 2.5:
                    if math.hypot(cur_pts[-1][0] - b_pts[0][0], cur_pts[-1][1] - b_pts[0][1]) < 3.5:
                        cur_pts.extend(b_pts[1:])
                    else:
                        cur_pts.extend(b_pts)
                else:
                    flush_sub_run()
                    cur_pts.extend(b_pts)
                cur_len += br["len"]
            flush_sub_run()

    return dict(page_flows)


def solve_subsystem_flow_on_page(sub_code, pipe_chains, loops, cues, pkg_tiein_pts=None):
    return solve_full_sheet_flow({sub_code: (pipe_chains, loops, pkg_tiein_pts or [])}, cues).get(sub_code, [])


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
        sub_inputs = {}
        for sc, sdata in sp_data.get("subsystems", {}).items():
            raw_polys = sdata.get("polys", [])
            pipe_chains, loops, pkg_tiein_pts = clean_and_split_polylines(raw_polys, cues)
            sub_inputs[sc] = (pipe_chains, loops, pkg_tiein_pts)
        page_flows = solve_full_sheet_flow(sub_inputs, cues)
        for sc, streams in page_flows.items():
            if streams:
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
