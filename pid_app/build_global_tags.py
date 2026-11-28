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
OUT_TAGS_PATH = os.path.join(BASE_DIR, "docs", "data", "global_tags.json")

SVG_W = 2384.0
SVG_H = 1684.0

# Category IDs:
#   0 = Equipment (Tank, Vessel, Filter, Exchanger, Pump, Compressor, Package, Launcher, Crane...)
#   1 = Piping Line (4"-DF-54001-B1, 1 1/2"-DF-54014-B1, 3/4"-DW-58179-B2...)
#   2 = Valve (VB-54007, VC-54001, VGL-54001, FCV-5403, PCV-..., PSV-..., SDV-..., BDV-..., XV-...)
#   3 = Instrument (LG-5406, FIT-5402, PDIT-5404, LIT-5404, PG-5403A, FE-5403, FG-5401...)
#   4 = Specialty & Tie-In (SPFN-5403, SPSG-5401, RO-5401A, TP-54011, DHH-48015, SC-10...)
CAT_EQUIP = 0
CAT_LINE = 1
CAT_VALVE = 2
CAT_INST = 3
CAT_SPEC = 4

# 1. Full Piping Line Numbers (including 1 1/2", 3/4", 1/2", 20", etc.)
LINE_FULL_RE = re.compile(
    r'\b(?:(?:\d+\s+)?\d+/\d+|\d+)\s*["”]?\s*-[A-Z]{1,5}-\d{4,6}-[A-Z0-9-]+(?:\([A-Z0-9]+\))?\b'
)

# 2. Main Equipment Tags (4-digit tag number + optional train/item suffix)
EQUIP_FULL_RE = re.compile(
    r'\b(?:PK|EXP|ED|HC|CR|PM|CM|EM|BM|V|E|P|C|F|T|R|L|H|B|A|S|D|M|U|W)-\d{4}(?:-[0-9]{2}|[A-Z](?:/[A-Z])?(?:-\d{2})?)?\b'
)

# 3. Single-line Hand / Check / Actuated Valve Tags (MUST have 4-5 digits so generic spec codes like VB-60, VB-306 are excluded!)
VALVE_SINGLE_RE = re.compile(
    r'\b(?:VB|VC|VCH|VGL|VG|VBF|VN|VP|VDB|VM|VR|VD|VSB|FCV|PCV|LCV|TCV|PSV|PRV|PVSV|SDV|BDV|ESDV|XV|MOV|SOV|GOV|HV|HIC|FV|PV|LV|TV)-\d{4,5}(?:-[0-9]{2}|[A-Z])?\b'
)

# 4. Single-line Specialty / Drain / Sample / Tie-in / Orifice Tags
SPEC_SINGLE_RE = re.compile(
    r'\b(?:SP[A-Z]{1,3}|DHH|DTH|RO|FO|SC|TP)-\d{2,5}(?:-[0-9]{2}|[A-Z])?\b'
)

# 5. Single-line Instrument Tags (when occasionally written with hyphen on one line)
INST_SINGLE_RE = re.compile(
    r'\b(?:FIT|FE|FQI|FI|FIC|FALL|FAL|FAH|FAHH|FY|FSD|FG|FM|FS|PDIT|PDI|PDAH|PDAL|PDAHH|PDALL|PDG|PDSH|'
    r'PIT|PI|PIC|PAHH|PALL|PAH|PAL|PT|PG|PSD|PSHH|PSLL|PSH|PSL|PY|'
    r'LIT|LI|LIC|LAHH|LALL|LAH|LAL|LG|LT|LSD|LSHH|LSLL|LSH|LSL|LY|'
    r'TIT|TI|TIC|TAHH|TALL|TAH|TAL|TG|TT|TW|TSD|TSHH|TSLL|TY|'
    r'AIT|AI|AE|AT|ASHH|ASH|VT|VI|VSHH|SI|ST|SSH|HS|XL|XA|UA|YH|ZI|ZSO|ZSC|ZS)-\d{4,5}(?:-[0-9]{2}|[A-Z])?\b'
)

# Multi-line bubble / circle / box prefixes (Row 1 inside circle/box/hexagon)
VALVE_CIRCLE_PREFIXES = {
    "FCV", "PCV", "LCV", "TCV", "PSV", "PRV", "PVSV", "TSV",
    "SDV", "BDV", "ESDV", "XV", "MOV", "SOV", "GOV", "HV", "HIC",
    "FV", "PV", "LV", "TV", "PDV", "FDV", "LDV", "TDV",
}

SPEC_CIRCLE_PREFIXES = {
    "TP", "RO", "FO", "FG",
    "SPFN", "SPSG", "SPHO", "SPSC", "SPKY", "SP", "SPST", "SPMX", "SPFL", "SPSI", "SPej",
}

INST_CIRCLE_PREFIXES = {
    # Flow
    "FE", "FI", "FIT", "FIC", "FIC", "FQI", "FQIC", "FY", "FAL", "FALL", "FAH", "FAHH", "FSH", "FSL", "FSHH", "FSLL", "FSD", "FM", "FS",
    # Level
    "LG", "LT", "LI", "LIT", "LIC", "LY", "LAL", "LALL", "LAH", "LAHH", "LSL", "LSH", "LSLL", "LSHH", "LSD", "LS",
    # Pressure & Diff Pressure
    "PG", "PT", "PI", "PIT", "PIC", "PY", "PAL", "PALL", "PAH", "PAHH", "PSL", "PSH", "PSLL", "PSHH", "PSD", "PC",
    "PDG", "PDT", "PDI", "PDIT", "PDIC", "PDY", "PDAL", "PDALL", "PDAH", "PDAHH", "PDSL", "PDSH", "PDSHH",
    # Temperature
    "TG", "TT", "TI", "TIT", "TIC", "TW", "TE", "TY", "TAL", "TALL", "TAH", "TAHH", "TSL", "TSH", "TSLL", "TSHH", "TSD",
    # Analytical, Vibration, Speed, Hand, Fire & Gas, Misc ISA
    "AE", "AI", "AIT", "AIC", "AT", "AY", "ASH", "ASHH",
    "VE", "VI", "VIT", "VT", "VY", "VSH", "VSHH",
    "SE", "SI", "SIT", "ST", "SY", "SSH", "SSHH",
    "HS", "HC", "XL", "XA", "XAH", "XAL", "UA", "UY", "UC", "YH", "YL",
    "ZI", "ZT", "ZSC", "ZSO", "ZS", "ZIC",
    "II", "IIT", "IT", "EI", "WI", "WT", "WIT",
}

ALL_BUBBLE_PREFIXES = VALVE_CIRCLE_PREFIXES | SPEC_CIRCLE_PREFIXES | INST_CIRCLE_PREFIXES

# Valid Row 2 (loop number, e.g. 5406, 5409A, 5401) and Row 3 (package sub-index or suffix, e.g. 01, 12, A, B)
ROW2_NUM_RE = re.compile(r'^\d{3,5}[A-Z]{0,2}$')
ROW3_SUF_RE = re.compile(r'^(?:\d{2}[A-Z]?|[A-Z])$')

# Modifiers sitting OUTSIDE circles (e.g. MAG, DP, FO, FC, LO, LC, CSO, CSC) that must NEVER become prefixes!
OUTSIDE_MODIFIERS = {"MAG", "DP", "FO", "FC", "FL", "LO", "LC", "NC", "NO", "CSO", "CSC", "NNF", "MIN", "MAX"}


def compute_grid_zone(cx_norm, cy_norm):
    col = int((cx_norm - 0.026) / 0.0782) + 1
    col = max(1, min(12, col))
    row_idx = int((cy_norm - 0.030) / 0.118)
    row_idx = max(0, min(7, row_idx))
    return f"{'ABCDEFGH'[row_idx]}{col}"


def pt_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-6:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def extract_equip_schedule_descriptions(text_lines):
    """
    Parse top equipment schedule header (cy_svg < 165) on P&ID sheets:
    Typically Row 1 = Equipment Tag (e.g. 'T-5402' or 'P-5401A/B'), Row 2 = Service Title ('DIESEL BULK STORAGE TANK').
    """
    header_eqs = []
    header_txts = []
    for txt, x0, y0, x1, y1 in text_lines:
        cy = (y0 + y1) * 0.5
        if cy > 180.0:
            continue
        cx = (x0 + x1) * 0.5
        tu = txt.strip()
        m = EQUIP_FULL_RE.search(tu.upper())
        if m and len(tu) <= 26:
            header_eqs.append((m.group(0).upper(), cx, y1))
        elif 4 <= len(tu) <= 55 and not any(
            tu.upper().startswith(k) for k in ("CAPACITY", "DESIGN", "OPERATING", "SIZE", "MOC", "RATING", "DUTY", "CONFIG", "EQUIP", "TRIM", "ID ", "LENGTH")
        ):
            header_txts.append((tu, cx, y0))

    desc_map = {}
    for etag, ecx, ey1 in header_eqs:
        cands = [
            ( y0 - ey1, t )
            for t, tcx, y0 in header_txts
            if abs(tcx - ecx) <= 95.0 and -2.0 <= (y0 - ey1) <= 32.0
        ]
        if cands:
            cands.sort(key=lambda z: z[0])
            title_parts = [cands[0][1]]
            if len(cands) > 1 and cands[1][0] - cands[0][0] <= 14.0:
                title_parts.append(cands[1][1])
            clean_desc = " ".join(title_parts).title()
            desc_map[etag] = clean_desc
            # If tag is P-5401A/B, also map P-5401A and P-5401B!
            m_ab = re.match(r'^([A-Z]+-\d{4})([A-Z])/([A-Z])$', etag)
            if m_ab:
                desc_map[f"{m_ab.group(1)}{m_ab.group(2)}"] = clean_desc
                desc_map[f"{m_ab.group(1)}{m_ab.group(3)}"] = clean_desc
    return desc_map


def extract_cad_enclosures(page, sx, sy):
    """
    Layer 1: Extract all CAD vector circles, DCS circle-in-squares, hexagons (TP), and specialty boxes (SP..)
    in normalized SVG 2384 x 1684 coordinates.
    Distinguishes true circles (checked via radial distance <= 0.96*R to exclude corner 'MAG'/'DP'/'FO')
    from rectangular/hexagonal boxes!
    """
    rot = page.rotation_matrix
    enclosures = []

    for d in page.get_drawings():
        r_pt = fitz.Rect(d["rect"]) * rot
        r_pt.normalize()
        w_pt, h_pt = r_pt.width, r_pt.height
        if not (15.0 <= w_pt <= 66.0 and 15.0 <= h_pt <= 66.0 and abs(w_pt - h_pt) <= 18.0):
            continue
        items = d.get("items", [])
        if len(items) < 2:
            continue

        x0, y0, x1, y1 = r_pt.x0 * sx, r_pt.y0 * sy, r_pt.x1 * sx, r_pt.y1 * sy
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        if not (55.0 <= cx <= 2328.0 and 55.0 <= cy <= 1475.0):
            continue

        has_curves = any(it[0] == "c" for it in items)
        is_many_gon = len(items) >= 8 and abs(w_pt - h_pt) <= 3.5
        is_circle = has_curves or is_many_gon
        rad = max(x1 - x0, y1 - y0) * 0.5
        enclosures.append({
            "cx": cx, "cy": cy,
            "x0": x0, "y0": y0, "x1": x1, "y1": y1,
            "r": rad,
            "is_circle": is_circle,
        })

    # Deduplicate concentric enclosures (prefer circle if concentric DCS square+circle)
    enclosures.sort(key=lambda e: (0 if e["is_circle"] else 1, e["r"]))
    uniq = []
    for e in enclosures:
        if any(math.hypot(e["cx"] - u["cx"], e["cy"] - u["cy"]) <= 7.5 for u in uniq):
            continue
        uniq.append(e)
    return uniq


def build_subsystem_spatial_lookup(sp_data):
    """Pre-extract polyline segments & closed vessel loop boxes per Subsystem on this page."""
    sub_geoms = []
    for sc, sdata in sp_data.get("subsystems", {}).items():
        segs = []
        boxes = []
        for g in sdata.get("polys", []):
            if g.get("pts") and len(g["pts"]) >= 2:
                pts = [(p[0] * SVG_W, p[1] * SVG_H) for p in g["pts"]]
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
                # If closed equipment loop (not whole-sheet vendor border), also add as interior box!
                if len(pts) >= 4 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 18.0 and max(x1 - x0, y1 - y0) < 900.0:
                    boxes.append((x0, y0, x1, y1))
                bb = (x0 - 80.0, y0 - 80.0, x1 + 80.0, y1 + 80.0)
                s_list = [(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1)]
                segs.append((bb, s_list))
            elif g.get("box"):
                b = g["box"]
                boxes.append((b[0] * SVG_W, b[1] * SVG_H, b[2] * SVG_W, b[3] * SVG_H))
        sub_geoms.append((sc, segs, boxes))
    return sub_geoms


def find_nearest_subsystem(cx, cy, sub_geoms, max_dist=34.0):
    best_sc = ""
    best_d = max_dist
    for sc, segs, boxes in sub_geoms:
        for bx0, by0, bx1, by1 in boxes:
            if bx0 - 12.0 <= cx <= bx1 + 12.0 and by0 - 12.0 <= cy <= by1 + 12.0:
                dx = max(0.0, bx0 - cx, cx - bx1)
                dy = max(0.0, by0 - cy, cy - by1)
                d = math.hypot(dx, dy)
                if d < best_d:
                    best_d = d
                    best_sc = sc
        for bb, s_list in segs:
            if not (bb[0] <= cx <= bb[2] and bb[1] <= cy <= bb[3]):
                continue
            for x1, y1, x2, y2 in s_list:
                d = pt_seg_dist(cx, cy, x1, y1, x2, y2)
                if d < best_d:
                    best_d = d
                    best_sc = sc
    return best_sc


def classify_prefix_category(prefix):
    if prefix in VALVE_CIRCLE_PREFIXES:
        return CAT_VALVE
    if prefix in SPEC_CIRCLE_PREFIXES:
        return CAT_SPEC if prefix != "FG" else CAT_INST
    return CAT_INST


def extract_all_tags_on_page(page, sp_data):
    rot = page.rotation_matrix
    pw, ph = float(page.rect.width), float(page.rect.height)
    sx, sy = SVG_W / pw, SVG_H / ph

    td = page.get_text("dict")
    raw_lines = []  # [(text, x0, y0, x1, y1)] in SVG space
    tokens = []     # individual clean tokens for Layer 1 & Layer 2 bubble assembly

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
            raw_lines.append((txt, x0, y0, x1, y1))

            cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
            # Exclude title block & bottom notes/legend area (y > 1465) and Stamp table text
            if not (55.0 <= cx <= 2328.0 and 55.0 <= cy <= 1465.0):
                continue
            tu = txt.upper().strip()
            if len(tu) <= 10:
                tokens.append({
                    "t": tu,
                    "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                    "cx": cx, "cy": cy,
                    "used": False,
                })

    equip_desc_map = extract_equip_schedule_descriptions(raw_lines)
    sub_geoms = build_subsystem_spatial_lookup(sp_data)
    enclosures = extract_cad_enclosures(page, sx, sy)

    extracted = []  # [(tag, cat, x0_n, y0_n, x1_n, y1_n, zone, subsys, desc)]
    seen_key = set()

    def add_item(tag, cat, x0, y0, x1, y1, desc=""):
        tag_clean = re.sub(r'\s+', ' ', tag.strip().upper()).replace("”", '"')
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        # Quantize position to 18 px grid so exact duplicate text overlays don't double-list,
        # while two occurrences of a line number at opposite ends of a sheet DO both list with their zones!
        dedup_k = (tag_clean, cat, round(cx / 28.0), round(cy / 28.0))
        if dedup_k in seen_key:
            return
        seen_key.add(dedup_k)

        x0_n, y0_n = round(max(0.0, x0) / SVG_W, 4), round(max(0.0, y0) / SVG_H, 4)
        x1_n, y1_n = round(min(SVG_W, x1) / SVG_W, 4), round(min(SVG_H, y1) / SVG_H, 4)
        zone = compute_grid_zone((x0_n + x1_n) * 0.5, (y0_n + y1_n) * 0.5)
        sub_code = find_nearest_subsystem(cx, cy, sub_geoms, max_dist=76.0)
        extracted.append((tag_clean, cat, x0_n, y0_n, x1_n, y1_n, zone, sub_code, desc))

    # ==========================================================================
    # LAYER 1: VECTOR CIRCLE / HEXAGON / BOX ENCLOSURE MULTI-LINE TAG ASSEMBLY
    # Uses radial distance <= 0.96*R on circles so outside corner 'MAG'/'DP'/'FO' never contaminate!
    # ==========================================================================
    for enc in enclosures:
        ecx, ecy, er = enc["cx"], enc["cy"], enc["r"]
        inside_toks = []
        for tk_i, tk in enumerate(tokens):
            if tk["used"] or tk["t"] in OUTSIDE_MODIFIERS:
                continue
            if enc["is_circle"]:
                # Radial center distance check inside the circle!
                if math.hypot(tk["cx"] - ecx, tk["cy"] - ecy) <= er * 0.96:
                    inside_toks.append(tk_i)
            else:
                if enc["x0"] - 1.5 <= tk["cx"] <= enc["x1"] + 1.5 and enc["y0"] - 1.5 <= tk["cy"] <= enc["y1"] + 1.5:
                    inside_toks.append(tk_i)

        if len(inside_toks) < 2:
            continue

        # Sort top-to-bottom by y, then left-to-right
        inside_toks.sort(key=lambda idx_t: (round(tokens[idx_t]["cy"] / 3.0), tokens[idx_t]["cx"]))
        t_list = [tokens[idx_t]["t"] for idx_t in inside_toks]

        # Find valid Row 1 ISA/Valve/Specialty prefix + Row 2 loop number (+ optional Row 3 suffix)
        p_pos = None
        for k_p, val in enumerate(t_list):
            if val in ALL_BUBBLE_PREFIXES:
                p_pos = k_p
                break
        if p_pos is None or p_pos + 1 >= len(t_list):
            continue

        prefix = t_list[p_pos]
        row2 = t_list[p_pos + 1]
        if not ROW2_NUM_RE.match(row2):
            continue

        parts = [prefix, row2]
        used_local = [inside_toks[p_pos], inside_toks[p_pos + 1]]
        if p_pos + 2 < len(t_list) and ROW3_SUF_RE.match(t_list[p_pos + 2]):
            parts.append(t_list[p_pos + 2])
            used_local.append(inside_toks[p_pos + 2])

        for u_i in used_local:
            tokens[u_i]["used"] = True

        full_tag = "-".join(parts)
        cat = classify_prefix_category(prefix)
        add_item(full_tag, cat, enc["x0"], enc["y0"], enc["x1"], enc["y1"])

    # ==========================================================================
    # LAYER 2: VERTICAL ALIGNMENT FALLBACK (Catches exploded/arc circles & un-boxed tags!)
    # ==========================================================================
    for i_p, tk_p in enumerate(tokens):
        if tk_p["used"] or tk_p["t"] not in ALL_BUBBLE_PREFIXES:
            continue
        prefix = tk_p["t"]
        # Look for Row 2 loop number centered directly underneath (|dx| <= 10.5 px, 4 <= dy <= 24 px)
        best_r2 = None
        best_dy = 999.0
        for i_n, tk_n in enumerate(tokens):
            if i_n == i_p or tk_n["used"]:
                continue
            dy = tk_n["cy"] - tk_p["cy"]
            dx = abs(tk_n["cx"] - tk_p["cx"])
            if 4.0 <= dy <= 24.0 and dx <= 10.5 and ROW2_NUM_RE.match(tk_n["t"]):
                if dy < best_dy:
                    best_dy = dy
                    best_r2 = i_n

        if best_r2 is None:
            continue

        tk_r2 = tokens[best_r2]
        parts = [prefix, tk_r2["t"]]
        tk_p["used"] = True
        tk_r2["used"] = True

        bx0 = min(tk_p["x0"], tk_r2["x0"]) - 4.0
        by0 = tk_p["y0"] - 4.0
        bx1 = max(tk_p["x1"], tk_r2["x1"]) + 4.0
        by1 = tk_r2["y1"] + 4.0

        # Optional Row 3 suffix directly below Row 2 (e.g. XV / 5401 / 01)
        for i_s, tk_s in enumerate(tokens):
            if tk_s["used"]:
                continue
            dy3 = tk_s["cy"] - tk_r2["cy"]
            dx3 = abs(tk_s["cx"] - tk_r2["cx"])
            if 4.0 <= dy3 <= 18.0 and dx3 <= 10.0 and ROW3_SUF_RE.match(tk_s["t"]):
                parts.append(tk_s["t"])
                tk_s["used"] = True
                bx0 = min(bx0, tk_s["x0"] - 4.0)
                bx1 = max(bx1, tk_s["x1"] + 4.0)
                by1 = max(by1, tk_s["y1"] + 4.0)
                break

        full_tag = "-".join(parts)
        cat = classify_prefix_category(prefix)
        add_item(full_tag, cat, bx0, by0, bx1, by1)

    # ==========================================================================
    # LAYER 3: PIPING LINE NUMBERS, EQUIPMENT, SINGLE-LINE VALVES, SPECIALTY & INSTRUMENTS
    # ==========================================================================
    for txt, x0, y0, x1, y1 in raw_lines:
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        # Exclude title block & bottom notes/legend area (cy > 1465)
        if not (55.0 <= cx <= 2328.0 and 55.0 <= cy <= 1465.0):
            continue
        tu = txt.upper().strip().replace("”", '"')

        # 3A. Piping Line Numbers (e.g. 4"-DF-54001-B1, 1 1/2"-DF-54014-B1, 3/4"-DW-58179-B2)
        found_line = False
        for m_ln in LINE_FULL_RE.finditer(tu):
            add_item(m_ln.group(0), CAT_LINE, x0, y0, x1, y1)
            found_line = True
        if found_line:
            continue

        # Skip long prose engineering NOTES sentences (e.g. "12. RATED CV OF FCV-5403 TO BE LIMITED...")
        # so searching FCV-5403 or V-1001 points to the actual physical symbol on the P&ID, never a footnote!
        if len(tu) > 34 or re.match(r'^\d+\.\s', tu) or any(
            w_prose in tu for w_prose in (" SHALL ", " TO BE ", " WHEN ", " DURING ", " PROVIDED ", " REFER ", " SEE ")
        ):
            continue

        # 3B. Single-line Valves (VB-54007, VC-54001, VGL-54001, PSV-5401...)
        for m_v in VALVE_SINGLE_RE.finditer(tu):
            add_item(m_v.group(0), CAT_VALVE, x0, y0, x1, y1)

        # 3C. Single-line Instruments
        for m_in in INST_SINGLE_RE.finditer(tu):
            v_str = m_in.group(0)
            # Avoid double-counting if prefix is actually a Valve
            pref = v_str.split("-")[0]
            if pref not in VALVE_CIRCLE_PREFIXES:
                add_item(v_str, CAT_INST, x0, y0, x1, y1)

        # 3D. Single-line Specialty / Tie-in / Drain Hubs (DHH-48015, DTH-48006, SPHO-5402, SC-02...)
        for m_sp in SPEC_SINGLE_RE.finditer(tu):
            add_item(m_sp.group(0), CAT_SPEC, x0, y0, x1, y1)

        # 3E. Main Process Equipment (T-5401, F-5402, V-1001, E-1102, P-5401A, C-1101, PK-5401...)
        #     Skip off-page connector margin descriptions (cx < 255 or cx > 2125 or 'TO '/'FROM ' phrases)
        #     so searching T-5402 opens the actual sheet where T-5402 physically sits!
        is_offpage_phrase = (cx < 255.0 or cx > 2125.0) or any(
            k in tu for k in ("TO ", "FROM ", "TO/", "/TO", "SEE ", "NOTE ", "REF ")
        )
        if not is_offpage_phrase and cy >= 150.0:
            for m_eq in EQUIP_FULL_RE.finditer(tu):
                etag = m_eq.group(0)
                # Exclude accidental collision with piping fluid codes inside broken line numbers
                if etag.startswith(("P-", "F-", "D-", "G-", "W-")) and f"-{etag}-" in tu:
                    continue
                desc = equip_desc_map.get(etag, "")
                add_item(etag, CAT_EQUIP, x0, y0, x1, y1, desc=desc)
                # If header/body says P-5401A/B, also register P-5401A and P-5401B at the same spot if not separate
                m_ab = re.match(r'^([A-Z]+-\d{4})([A-Z])/([A-Z])$', etag)
                if m_ab:
                    add_item(f"{m_ab.group(1)}{m_ab.group(2)}", CAT_EQUIP, x0, y0, x1, y1, desc=desc)
                    add_item(f"{m_ab.group(1)}{m_ab.group(3)}", CAT_EQUIP, x0, y0, x1, y1, desc=desc)

    return extracted


def main():
    t0 = time.time()
    with open(INDEX_PATH, "r", encoding="utf-8") as f:
        index = json.load(f)
    doc = fitz.open(SUBSYS_PDF)

    pages_table = []      # [[subsys_page, dwg, title], ...]
    subs_list = [""]      # index 0 = ""
    sub_to_idx = {"": 0}
    items = []            # [[tag, cat, pIdx, subIdx, x0, y0, x1, y1, zone, desc], ...]

    cat_counts = defaultdict(int)

    for sp_str, sp_data in sorted(index["subsys_pages"].items(), key=lambda kv: int(kv[0])):
        pno = int(sp_str)
        dwg = sp_data.get("dwg") or f"Page-{pno}"
        title = sp_data.get("title") or index["drawings"].get(dwg, {}).get("title", "")
        p_idx = len(pages_table)
        pages_table.append([pno, dwg, title])

        page = doc[pno - 1]
        page_items = extract_all_tags_on_page(page, sp_data)
        for tag, cat, x0, y0, x1, y1, zone, sub_code, desc in page_items:
            if sub_code not in sub_to_idx:
                sub_to_idx[sub_code] = len(subs_list)
                subs_list.append(sub_code)
            s_idx = sub_to_idx[sub_code]
            row = [tag, cat, p_idx, s_idx, x0, y0, x1, y1, zone]
            if desc:
                row.append(desc)
            items.append(row)
            cat_counts[cat] += 1

        if pno % 30 == 0 or pno == len(doc):
            print(f"  Indexed {pno}/{len(doc)} P&ID pages... ({len(items)} tags so far, {time.time() - t0:.1f}s)", flush=True)

    doc.close()

    # Sort items cleanly: Equipment -> Piping Line -> Valve -> Instrument -> Specialty, then natural tag order
    items.sort(key=lambda r: (r[1], r[0], r[2]))

    out_payload = {
        "meta": {
            "total_pages": len(pages_table),
            "total_items": len(items),
            "counts": {
                "equipment": cat_counts[CAT_EQUIP],
                "piping_lines": cat_counts[CAT_LINE],
                "valves": cat_counts[CAT_VALVE],
                "instruments": cat_counts[CAT_INST],
                "specialty_tieins": cat_counts[CAT_SPEC],
            },
        },
        "pages": pages_table,
        "subs": subs_list,
        "items": items,
    }

    os.makedirs(os.path.dirname(OUT_TAGS_PATH), exist_ok=True)
    with open(OUT_TAGS_PATH, "w", encoding="utf-8") as f:
        json.dump(out_payload, f, ensure_ascii=False, separators=(",", ":"))

    sz_kb = os.path.getsize(OUT_TAGS_PATH) / 1024.0
    print(f"\nDone in {time.time() - t0:.1f}s!")
    print(f"  Total indexed engineering tags & lines across 158 pages: {len(items):,}")
    print(f"    - Equipment       : {cat_counts[CAT_EQUIP]:,}")
    print(f"    - Piping Lines    : {cat_counts[CAT_LINE]:,}")
    print(f"    - Valves          : {cat_counts[CAT_VALVE]:,}")
    print(f"    - Instruments     : {cat_counts[CAT_INST]:,}")
    print(f"    - Specialty / TPs : {cat_counts[CAT_SPEC]:,}")
    print(f"  Saved {OUT_TAGS_PATH} ({sz_kb:.1f} KB)")


if __name__ == "__main__":
    main()
