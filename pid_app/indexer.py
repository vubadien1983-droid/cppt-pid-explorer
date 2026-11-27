import os
import re
import json
import math
import time
import heapq
from collections import defaultdict, Counter
import fitz

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HYDRO_PDF = os.path.join(BASE_DIR, "CPPT-PID MARKUP_UPDATE_Master05Oct26.pdf")
SUBSYS_PDF = os.path.join(BASE_DIR, "Process P&ID Native_2Jul26.pdf")
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
INDEX_PATH = os.path.join(DATA_DIR, "pid_index.json")

DWG_RE = re.compile(r'\bPQ-[A-Z0-9]+-[A-Z0-9]+-[A-Z0-9]+-[A-Z0-9]+-\d{4,5}(?:-\d{2})?\b')
SUBSYS_CODE_RE = re.compile(r'^(CPPT|CPB1|CPB2|CPFT|CPP)-\d{2}-\d{2}$', re.I)
TP_CODE_RE = re.compile(r'^TP-(?:CPPT|CPB1|CPB2|CPFT|CPP)-?\d{2}-\d{2}-[A-Z0-9-]+$', re.I)
SUBSYS_FROM_TP_RE = re.compile(r'^TP-(CPPT|CPB1|CPB2|CPFT|CPP)-?(\d{2}-\d{2})\b', re.I)
RGB_STAMP_RE = re.compile(r'\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)')
NUM_FLOAT_RE = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)')
TOKEN_RE = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)|[A-Za-z*]+')


def pt_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if dx == 0.0 and dy == 0.0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def seg_seg_dist(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2):
    return min(
        pt_seg_dist(ax1, ay1, bx1, by1, bx2, by2),
        pt_seg_dist(ax2, ay2, bx1, by1, bx2, by2),
        pt_seg_dist(bx1, by1, ax1, ay1, ax2, ay2),
        pt_seg_dist(bx2, by2, ax1, ay1, ax2, ay2),
    )


def rect_seg_dist(r, x1, y1, x2, y2):
    if r[0] <= x1 <= r[2] and r[1] <= y1 <= r[3]:
        return 0.0
    if r[0] <= x2 <= r[2] and r[1] <= y2 <= r[3]:
        return 0.0
    edges = (
        (r[0], r[1], r[2], r[1]),
        (r[2], r[1], r[2], r[3]),
        (r[2], r[3], r[0], r[3]),
        (r[0], r[3], r[0], r[1]),
    )
    return min(seg_seg_dist(x1, y1, x2, y2, *e) for e in edges)


def bbox_dist(r1, r2):
    dx = max(0.0, max(r1[0] - r2[2], r2[0] - r1[2]))
    dy = max(0.0, max(r1[1] - r2[3], r2[1] - r1[3]))
    return math.hypot(dx, dy)


def poly_dist(p1, p2, cutoff=35.0):
    if bbox_dist(p1["rect"], p2["rect"]) > cutoff:
        return 9999.0
    best = 9999.0
    for s1 in p1["segs"]:
        for s2 in p2["segs"]:
            d = seg_seg_dist(*s1, *s2)
            if d < best:
                best = d
                if best < 0.5:
                    return best
    return best


def color_dist(c1, c2):
    if not c1 or not c2 or len(c1) != 3 or len(c2) != 3:
        return 999
    return max(abs(c1[0] - c2[0]), abs(c1[1] - c2[1]), abs(c1[2] - c2[2]))


def rgb_to_hex(rgb):
    if not rgb or len(rgb) != 3:
        return "#e11d48"
    return "#{:02x}{:02x}{:02x}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def compute_grid_zone(cx, cy, w, h):
    nx = cx / max(1.0, w)
    ny = cy / max(1.0, h)
    col = int((nx - 0.026) / 0.0782) + 1
    col = max(1, min(12, col))
    row_idx = int((ny - 0.030) / 0.118)
    row_idx = max(0, min(7, row_idx))
    row_char = "ABCDEFGH"[row_idx]
    return f"{row_char}{col}"


def extract_page_header(page):
    rot_mat = page.rotation_matrix
    d = page.get_text("dict")
    pqpoc_box = None
    title_box = None
    all_dwg_spans = []
    text_lines = []

    for b in d["blocks"]:
        if b["type"] != 0:
            continue
        for ln in b["lines"]:
            t = "".join(s["text"] for s in ln["spans"]).strip()
            if not t:
                continue
            r = fitz.Rect(ln["bbox"]) * rot_mat
            r.normalize()
            tu = t.upper()
            if "PQPOC DRAWING" in tu:
                pqpoc_box = r
            if "PIPING AND INSTRUMENTATION DIAGRAM" in tu or "UTILITY FLOW DIAGRAM" in tu:
                title_box = r
            for m in DWG_RE.finditer(t):
                all_dwg_spans.append((m.group(0), r))
            text_lines.append((t, r))

    dwg = None
    if pqpoc_box and all_dwg_spans:
        pcx, pcy = (pqpoc_box.x0 + pqpoc_box.x1) / 2, (pqpoc_box.y0 + pqpoc_box.y1) / 2
        dwg = min(
            all_dwg_spans,
            key=lambda x: math.hypot(pcx - (x[1].x0 + x[1].x1) / 2, pcy - (x[1].y0 + x[1].y1) / 2),
        )[0]
    elif all_dwg_spans:
        dwg = all_dwg_spans[-1][0]

    title = ""
    if title_box:
        candidates = []
        for t, r in text_lines:
            tu = t.upper()
            if tu in ("PIPING AND INSTRUMENTATION DIAGRAM", "CENTRAL PRODUCTION PLATFORM", "NTS"):
                continue
            if DWG_RE.search(t) or "PQPOC" in tu or "REVISION" in tu or "SCALE" in tu:
                continue
            if abs((r.x0 + r.x1) / 2 - (title_box.x0 + title_box.x1) / 2) < 180 * (page.rect.width / 2384.0):
                if 0 < r.y0 - title_box.y0 < 65 * (page.rect.height / 1684.0) and len(t) > 4:
                    candidates.append((r.y0, t))
        if candidates:
            candidates.sort()
            title = " - ".join(c[1] for c in candidates[:2])

    return dwg, title


def extract_true_ap_geometry(doc, page, a):
    """
    Decode PDF Appearance Stream (/AP /N and nested /Fm0) per ISO 32000-1 Section 12.5.5.
    Returns (subpaths, rect_subpaths, stream_dashes, stream_width) in upright page.rect display coordinates!
    """
    try:
        xo = doc.xref_object(a.xref)
    except Exception:
        return None, None, None, None

    m_rect = re.search(r'/Rect\s*\[\s*([^\]]+)\]', xo)
    m_ap = re.search(r'/AP\s*<<[^>]*?/N\s+(\d+)\s+0\s+R', xo, re.S)
    if not m_ap:
        m_ap = re.search(r'/N\s+(\d+)\s+0\s+R', xo)
    if not m_rect or not m_ap:
        return None, None, None, None

    r_vals = [float(x) for x in NUM_FLOAT_RE.findall(m_rect.group(1))]
    if len(r_vals) < 4:
        return None, None, None, None
    rx0, ry0, rx1, ry1 = min(r_vals[0], r_vals[2]), min(r_vals[1], r_vals[3]), max(r_vals[0], r_vals[2]), max(r_vals[1], r_vals[3])

    ap_xref = int(m_ap.group(1))
    ap_obj = doc.xref_object(ap_xref)

    m_bbox = re.search(r'/BBox\s*\[\s*([^\]]+)\]', ap_obj)
    if not m_bbox:
        return None, None, None, None
    b_vals = [float(x) for x in NUM_FLOAT_RE.findall(m_bbox.group(1))]
    if len(b_vals) < 4:
        return None, None, None, None
    bx0, by0, bx1, by1 = b_vals[0], b_vals[1], b_vals[2], b_vals[3]

    m_mat = re.search(r'/Matrix\s*\[\s*([^\]]+)\]', ap_obj)
    if m_mat:
        mat = [float(x) for x in NUM_FLOAT_RE.findall(m_mat.group(1))]
    else:
        mat = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    ma, mb, mc, md, me, mf = mat[0], mat[1], mat[2], mat[3], mat[4], mat[5]

    def apply_mat(px, py):
        return (ma * px + mc * py + me, mb * px + md * py + mf)

    c_pts = [apply_mat(bx0, by0), apply_mat(bx1, by0), apply_mat(bx1, by1), apply_mat(bx0, by1)]
    tx0 = min(p[0] for p in c_pts)
    ty0 = min(p[1] for p in c_pts)
    tx1 = max(p[0] for p in c_pts)
    ty1 = max(p[1] for p in c_pts)
    tw = tx1 - tx0
    th = ty1 - ty0
    rw = rx1 - rx0
    rh = ry1 - ry0

    stream_txt = doc.xref_stream(ap_xref).decode('latin1', errors='replace')
    m_fm = re.search(r'/Fm0\s+(\d+)\s+0\s+R', ap_obj)
    if m_fm and ('/Fm0 Do' in stream_txt or (' m' not in stream_txt and ' re' not in stream_txt)):
        fm_xref = int(m_fm.group(1))
        stream_txt = doc.xref_stream(fm_xref).decode('latin1', errors='replace')

    # Check if dash array or stroke width is specified inside stream_txt (e.g. "[4 3 2 3 ]0 d" or "6 w")
    stream_dashes = None
    m_dash = re.search(r'\[\s*([\d.\s]+)\]\s*[\d.]+\s+d\b', stream_txt)
    if m_dash:
        d_nums = [round(float(x), 1) for x in NUM_FLOAT_RE.findall(m_dash.group(1))]
        if d_nums:
            stream_dashes = tuple(d_nums)

    stream_width = None
    m_w = re.search(r'(?:^|\s)([\d.]+)\s+w\b', stream_txt)
    if m_w:
        stream_width = float(m_w.group(1))

    mb_rect = page.mediabox
    rot_mat = page.rotation_matrix

    def to_disp(px, py):
        mx, my = apply_mat(px, py)
        pdf_x = rx0 + ((mx - tx0) / tw * rw if tw > 1e-6 else 0.0)
        pdf_y = ry0 + ((my - ty0) / th * rh if th > 1e-6 else 0.0)
        unrot_x = pdf_x - mb_rect.x0
        unrot_y = mb_rect.y1 - pdf_y
        pt = fitz.Point(unrot_x, unrot_y) * rot_mat
        return (round(pt.x, 2), round(pt.y, 2))

    tokens = TOKEN_RE.findall(stream_txt)
    line_subpaths = []
    rect_subpaths = []
    cur_sub = []
    num_stack = []

    for tok in tokens:
        if tok[0].isdigit() or (tok[0] in '+-.' and len(tok) > 1):
            try:
                num_stack.append(float(tok))
                continue
            except ValueError:
                pass
        if tok == 'm' and len(num_stack) >= 2:
            py = num_stack.pop()
            px = num_stack.pop()
            if cur_sub:
                line_subpaths.append(cur_sub)
            cur_sub = [to_disp(px, py)]
            num_stack.clear()
        elif tok == 'l' and len(num_stack) >= 2:
            py = num_stack.pop()
            px = num_stack.pop()
            cur_sub.append(to_disp(px, py))
            num_stack.clear()
        elif tok == 'c' and len(num_stack) >= 6:
            py = num_stack[-1]
            px = num_stack[-2]
            cur_sub.append(to_disp(px, py))
            num_stack.clear()
        elif tok in ('v', 'y') and len(num_stack) >= 4:
            py = num_stack[-1]
            px = num_stack[-2]
            cur_sub.append(to_disp(px, py))
            num_stack.clear()
        elif tok == 'h':
            if len(cur_sub) >= 3 and cur_sub[0] != cur_sub[-1]:
                cur_sub.append(cur_sub[0])
            num_stack.clear()
        elif tok == 're' and len(num_stack) >= 4:
            rh_v = num_stack.pop()
            rw_v = num_stack.pop()
            ry_v = num_stack.pop()
            rx_v = num_stack.pop()
            if cur_sub:
                line_subpaths.append(cur_sub)
                cur_sub = []
            p0 = to_disp(rx_v, ry_v)
            p1 = to_disp(rx_v + rw_v, ry_v)
            p2 = to_disp(rx_v + rw_v, ry_v + rh_v)
            p3 = to_disp(rx_v, ry_v + rh_v)
            rect_subpaths.append([p0, p1, p2, p3, p0])
            num_stack.clear()
        elif tok in ('S', 's', 'f', 'F', 'f*', 'B', 'B*', 'b', 'b*', 'n', 'W', 'W*'):
            if cur_sub:
                line_subpaths.append(cur_sub)
                cur_sub = []
            num_stack.clear()
        else:
            num_stack.clear()

    if cur_sub:
        line_subpaths.append(cur_sub)

    valid_lines = [sp for sp in line_subpaths if len(sp) >= 2]
    return valid_lines, rect_subpaths, stream_dashes, stream_width


def parse_page_annotations(page):
    """Parse all annotations on a page in 100% true upright display coordinates (page.rect) via ISO 32000-1 /AP streams."""
    doc = page.parent
    rot_mat = page.rotation_matrix
    items = []

    for idx, a in enumerate(page.annots() or []):
        atype = a.type[1]
        info = a.info or {}
        subj = (info.get("subject") or "").strip()
        content = (info.get("content") or "").replace("\r", "\n").strip()
        sc = tuple(round(x * 255) for x in (a.colors.get("stroke") or []))
        fc = tuple(round(x * 255) for x in (a.colors.get("fill") or []))
        border = a.border or {}
        bwidth = float(border.get("width", -1))
        dashes = tuple(round(float(x), 1) for x in (border.get("dashes") or ()))

        # Upright display rectangle
        r_disp = a.rect * rot_mat
        r_disp.normalize()
        r = (float(r_disp.x0), float(r_disp.y0), float(r_disp.x1), float(r_disp.y1))

        # Source PDF errata fix: on PQ-CPPT-PRO-PID-MPC-00248-01 (Hydrotest p.148), FreeText 'TP-CPPT-54-02-DF-001-V'
        # was accidentally rotated vertically across both DF-54007-B1 and DF-54008-B1. Place horizontally snug along 3"-DF-54008-B1.
        if atype == "FreeText" and content == "TP-CPPT-54-02-DF-001-V" and (r[3] - r[1]) > 2.0 * max(1.0, r[2] - r[0]):
            r = (1881.89, 1202.0, 2031.09, 1219.5)

        line_subs, rect_subs, st_dashes, st_width = extract_true_ap_geometry(doc, page, a)
        if st_dashes and not dashes:
            dashes = st_dashes
        if st_width is not None and bwidth <= 0:
            bwidth = st_width

        pts = []
        subpaths = []
        callout_box = None
        callout_leader = None

        if atype == "FreeText" and subj == "Callout":
            if line_subs:
                callout_leader = line_subs[0]
                pts = list(callout_leader)
            if rect_subs:
                rp = rect_subs[0]
                callout_box = (
                    min(p[0] for p in rp),
                    min(p[1] for p in rp),
                    max(p[0] for p in rp),
                    max(p[1] for p in rp),
                )
        elif atype != "FreeText":
            all_subs = (line_subs or []) + (rect_subs or [])
            if all_subs:
                subpaths = all_subs
                pts = [pt for sp in all_subs for pt in sp]
                # Refine r from true /AP points for vector shapes
                r = (
                    min(p[0] for p in pts),
                    min(p[1] for p in pts),
                    max(p[0] for p in pts),
                    max(p[1] for p in pts),
                )

        if not pts:
            raw_verts = a.vertices or []
            if raw_verts:
                first = raw_verts[0]
                if isinstance(first, (tuple, list)) and first and isinstance(first[0], (tuple, list)):
                    for stroke in raw_verts:
                        sp = []
                        for v in stroke:
                            pt = fitz.Point(float(v[0]), float(v[1])) * rot_mat
                            sp.append((round(pt.x, 2), round(pt.y, 2)))
                        if len(sp) >= 2:
                            subpaths.append(sp)
                            pts.extend(sp)
                elif isinstance(first, (tuple, list)):
                    pts = []
                    for v in raw_verts:
                        pt = fitz.Point(float(v[0]), float(v[1])) * rot_mat
                        pts.append((round(pt.x, 2), round(pt.y, 2)))
                    if len(pts) >= 2:
                        subpaths = [pts]
                elif isinstance(first, (int, float)):
                    pts = []
                    for k in range(0, len(raw_verts) - 1, 2):
                        pt = fitz.Point(float(raw_verts[k]), float(raw_verts[k + 1])) * rot_mat
                        pts.append((round(pt.x, 2), round(pt.y, 2)))
                    if len(pts) >= 2:
                        subpaths = [pts]

        segs = []
        if subpaths:
            for sp in subpaths:
                for k in range(len(sp) - 1):
                    segs.append((sp[k][0], sp[k][1], sp[k + 1][0], sp[k + 1][1]))
                if atype == "Polygon" and len(sp) >= 3 and sp[0] != sp[-1]:
                    segs.append((sp[-1][0], sp[-1][1], sp[0][0], sp[0][1]))
        if not segs:
            bx = callout_box or r
            segs = [
                (bx[0], bx[1], bx[2], bx[1]),
                (bx[2], bx[1], bx[2], bx[3]),
                (bx[2], bx[3], bx[0], bx[3]),
                (bx[0], bx[3], bx[0], bx[1]),
            ]

        items.append({
            "idx": idx,
            "type": atype,
            "subj": subj,
            "content": content,
            "stroke": sc,
            "fill": fc,
            "width": bwidth,
            "dashes": dashes,
            "rect": r,
            "callout_box": callout_box,
            "callout_leader": callout_leader,
            "subpaths": subpaths,
            "pts": pts,
            "segs": segs,
        })
    return items


def extract_subsystem_stamp_dictionary(doc_s):
    sub_dict = {}
    for i in range(len(doc_s)):
        p = doc_s[i]
        inv_mat = p.derotation_matrix
        for a in (p.annots() or []):
            if a.type[1] == "Stamp":
                clip_r = a.rect if p.rotation == 0 else (a.rect * inv_mat)
                clip_r.normalize()
                txt = p.get_text("text", clip=clip_r)
                lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
                for j, ln in enumerate(lines):
                    if SUBSYS_CODE_RE.match(ln):
                        code = ln.upper()
                        rgb = None
                        if j > 0:
                            m = RGB_STAMP_RE.match(lines[j - 1])
                            if m:
                                rgb = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
                        desc = ""
                        if j + 1 < len(lines):
                            nxt = lines[j + 1]
                            if not RGB_STAMP_RE.match(nxt) and not SUBSYS_CODE_RE.match(nxt) and len(nxt) > 2:
                                desc = nxt
                        prev = sub_dict.get(code)
                        if not prev or (rgb and not prev["rgb"]) or (desc and not prev["desc"]):
                            sub_dict[code] = {
                                "rgb": rgb or (prev["rgb"] if prev else None),
                                "desc": desc or (prev["desc"] if prev else ""),
                            }
    return sub_dict


def score_textbox_to_pipe(lb, p):
    if lb["subj"] == "Callout" and lb.get("callout_leader"):
        ax, ay = lb["callout_leader"][0]
        return min(pt_seg_dist(ax, ay, *s) for s in p["segs"]), (ax, ay)

    r = lb.get("callout_box") or lb["rect"]
    cx, cy = (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0
    bw, bh = max(1.0, r[2] - r[0]), max(1.0, r[3] - r[1])
    is_vert_box = bh > bw * 1.6
    is_horiz_box = bw > bh * 1.6

    best_score = 9999.0
    best_pt = (cx, cy)
    for x1, y1, x2, y2 in p["segs"]:
        dc = pt_seg_dist(cx, cy, x1, y1, x2, y2)
        de = rect_seg_dist(r, x1, y1, x2, y2)
        sdx, sdy = abs(x2 - x1), abs(y2 - y1)
        orient_pen = 0.0
        # Only penalize orientation mismatch for vertical text boxes against horizontal crossing pipes
        if is_vert_box and sdx > sdy * 2.0:
            orient_pen = 14.0
        score = de + 0.08 * dc + orient_pen
        if score < best_score:
            best_score = score
            dx, dy = x2 - x1, y2 - y1
            if dx == 0 and dy == 0:
                best_pt = (x1, y1)
            else:
                t = max(0.0, min(1.0, ((cx - x1) * dx + (cy - y1) * dy) / (dx * dx + dy * dy)))
                best_pt = (x1 + t * dx, y1 + t * dy)
    return best_score, best_pt


def union_bbox(boxes):
    return [
        round(min(b[0] for b in boxes), 1),
        round(min(b[1] for b in boxes), 1),
        round(max(b[2] for b in boxes), 1),
        round(max(b[3] for b in boxes), 1),
    ]


def norm_box(b, w, h):
    return [
        round(b[0] / w, 5),
        round(b[1] / h, 5),
        round(b[2] / w, 5),
        round(b[3] / h, 5),
    ]


def is_red_boundary_flag_or_limit(it):
    """Distinguish red boundary flags (Polygon Area / red arrows / 7+-vertex flag polylines) from red pipes."""
    if it["type"] == "Polygon" and (
        it["subj"] == "Area"
        or color_dist(it["stroke"], (211, 47, 47)) <= 50
        or color_dist(it["stroke"], (255, 0, 0)) <= 50
    ):
        return True
    if it["type"] == "Line" and color_dist(it["stroke"], (255, 0, 0)) <= 40:
        return True
    if it["type"] == "PolyLine" and it["stroke"] == (255, 0, 0):
        # Dashed red polylines (e.g. (4,4) or (4,3,2,3)) are ALWAYS Hydrotest pipes!
        if it["dashes"]:
            return False
        # Multi-vertex red polylines (7+ vertices, like the 11-vertex flag triangle + pole) or thin width <= 2.5 are flags/limits
        if len(it["pts"]) >= 7 or (0 < it["width"] <= 2.5):
            return True
    return False


def synthesize_missing_boundary_flags(matched_pipes, matched_limits, w, h):
    """
    Ensure 100% of terminal boundary endpoints of a Hydrotest Package's pipe network have a red boundary flag.
    Preserves all existing PDF boundary flags and adds a crisp red flag polygon only at unflagged terminal ends!
    """
    scale = w / 2384.0
    # Collect all subpaths of matched_pipes
    subpaths = []
    for p in matched_pipes:
        if p.get("subpaths"):
            for sp in p["subpaths"]:
                if len(sp) >= 2:
                    subpaths.append(sp)
        elif p.get("pts") and len(p["pts"]) >= 2:
            subpaths.append(p["pts"])

    if not subpaths:
        return []

    all_segs = [s for p in matched_pipes for s in p["segs"]]
    existing_limit_segs = [s for lm in matched_limits for s in lm["segs"]]

    # Collect candidate endpoints (start and end of each subpath)
    candidates = []
    for sp_idx, sp in enumerate(subpaths):
        # Check total path length
        plen = sum(math.hypot(sp[k+1][0] - sp[k][0], sp[k+1][1] - sp[k][1]) for k in range(len(sp) - 1))
        if plen < 14.0 * scale:
            continue
        # Start endpoint sp[0] with inward vector toward sp[1]
        p0, p1 = sp[0], sp[1]
        d0 = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if d0 > 1e-3:
            candidates.append((sp_idx, 0, p0[0], p0[1], (p1[0] - p0[0]) / d0, (p1[1] - p0[1]) / d0))
        # End endpoint sp[-1] with inward vector toward sp[-2]
        pn, pm = sp[-1], sp[-2]
        dn = math.hypot(pm[0] - pn[0], pm[1] - pn[1])
        if dn > 1e-3:
            candidates.append((sp_idx, len(sp) - 1, pn[0], pn[1], (pm[0] - pn[0]) / dn, (pm[1] - pn[1]) / dn))

    synth_flags = []
    placed_pts = []

    for sp_idx, v_idx, ex, ey, ux, uy in candidates:
        # 1) Check if (ex, ey) is an interior junction touching ANOTHER subpath or non-adjacent segment of the same TP
        is_interior = False
        for o_idx, osp in enumerate(subpaths):
            for k in range(len(osp) - 1):
                if o_idx == sp_idx and (k == v_idx or k + 1 == v_idx):
                    continue
                d_seg = pt_seg_dist(ex, ey, osp[k][0], osp[k][1], osp[k+1][0], osp[k+1][1])
                if d_seg <= 18.0 * scale:
                    is_interior = True
                    break
            if is_interior:
                break
        if is_interior:
            continue

        # 2) Check if an existing PDF boundary flag is already within 30pt of (ex, ey)
        has_pdf_flag = any(pt_seg_dist(ex, ey, *ls) <= 30.0 * scale for ls in existing_limit_segs)
        if has_pdf_flag:
            continue

        # 3) Avoid placing two synthetic flags right on top of each other (< 14pt)
        if any(math.hypot(ex - px, ey - py) < 14.0 * scale for px, py in placed_pts):
            continue
        placed_pts.append((ex, ey))

        # 4) Build standard P&ID red boundary flag polygon perpendicular to the pipe at (ex, ey), pointing inward (ux, uy)
        nx, ny = -uy, ux
        # Orient flagpole consistently upward (ny < 0) or rightward (nx > 0)
        if ny > 0.1 or (abs(ny) <= 0.1 and nx < 0):
            nx, ny = -nx, -ny

        pole_base = (ex - nx * 4.5 * scale, ey - ny * 4.5 * scale)
        pole_tip = (ex + nx * 26.0 * scale, ey + ny * 26.0 * scale)
        flag_tip = (ex + nx * 20.5 * scale + ux * 13.0 * scale, ey + ny * 20.5 * scale + uy * 13.0 * scale)
        flag_base = (ex + nx * 15.0 * scale, ey + ny * 15.0 * scale)

        flag_pts = [pole_base, pole_tip, flag_tip, flag_base, pole_base]
        synth_flags.append({
            "t": "gon",
            "c": "#d32f2f",
            "f": "#ef5350",
            "w": 1.5,
            "pts": [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in flag_pts],
        })

    return synth_flags


def match_subsystem_page(items, w, h, stamp_dict):
    scale = w / 2384.0
    labels = []
    pipes = []
    red_limits = []

    for it in items:
        c = it["content"].strip()
        if it["type"] == "FreeText":
            for line in c.splitlines():
                line = line.strip().upper()
                if SUBSYS_CODE_RE.match(line):
                    labels.append({**it, "code": line})
                    break
        elif it["type"] in ("PolyLine", "Circle", "Line", "Polygon"):
            if c.startswith("Reviewer:"):
                continue
            if is_red_boundary_flag_or_limit(it):
                red_limits.append(it)
            elif it["stroke"]:
                pipes.append(it)

    if not labels:
        return {}

    code_to_rgb = {}
    codes_on_page = sorted(set(lb["code"] for lb in labels))

    for code in codes_on_page:
        s_info = stamp_dict.get(code)
        if s_info and s_info["rgb"]:
            s_rgb = s_info["rgb"]
            matching_pipes = [p for p in pipes if color_dist(p["stroke"], s_rgb) <= 12]
            if matching_pipes:
                code_to_rgb[code] = Counter(p["stroke"] for p in matching_pipes).most_common(1)[0][0]
                continue

        votes = Counter()
        best_fallback = None
        best_fb_score = 9999.0
        for lb in labels:
            if lb["code"] != code:
                continue
            scored = sorted(((score_textbox_to_pipe(lb, p)[0], p) for p in pipes), key=lambda x: x[0])
            if scored:
                sc0, p0 = scored[0]
                votes[p0["stroke"]] += 1.0 / max(2.0, sc0)
                if sc0 < best_fb_score:
                    best_fb_score = sc0
                    best_fallback = p0["stroke"]
        if votes:
            code_to_rgb[code] = votes.most_common(1)[0][0]
        elif best_fallback:
            code_to_rgb[code] = best_fallback

    result = {}
    for code in codes_on_page:
        code_labels = [lb for lb in labels if lb["code"] == code]
        rgb = code_to_rgb.get(code)
        annot_idxs = set(lb["idx"] for lb in code_labels)
        matched_pipes = []

        if rgb:
            cand_pipes = [p for p in pipes if color_dist(p["stroke"], rgb) <= 10]
            competing_codes = [
                other for other, orgb in code_to_rgb.items()
                if other != code and orgb and color_dist(orgb, rgb) <= 10
            ]
            if not competing_codes:
                matched_pipes = cand_pipes
            else:
                relevant_labels = [lb for lb in labels if lb["code"] in ([code] + competing_codes)]
                n = len(cand_pipes)
                adj = defaultdict(list)
                for a_i in range(n):
                    for b_i in range(a_i + 1, n):
                        d = poly_dist(cand_pipes[a_i], cand_pipes[b_i], cutoff=24.0 * scale)
                        if d <= 20.0 * scale:
                            adj[a_i].append((b_i, max(1.0, d)))
                            adj[b_i].append((a_i, max(1.0, d)))
                dist_map = [999999.0] * n
                owner_map = [None] * n
                pq = []
                for lb in relevant_labels:
                    best_i, best_sc = None, 9999.0
                    for i_p, p in enumerate(cand_pipes):
                        sc, _ = score_textbox_to_pipe(lb, p)
                        if sc < best_sc:
                            best_sc, best_i = sc, i_p
                    if best_i is not None and best_sc < dist_map[best_i]:
                        dist_map[best_i] = best_sc
                        owner_map[best_i] = lb["code"]
                        heapq.heappush(pq, (best_sc, best_i, lb["code"]))
                while pq:
                    cd, u, c_own = heapq.heappop(pq)
                    if cd > dist_map[u]:
                        continue
                    p_len = sum(math.hypot(s[2]-s[0], s[3]-s[1]) for s in cand_pipes[u]["segs"]) * 0.05
                    for v, w_edge in adj[u]:
                        nd = cd + w_edge + p_len
                        if nd < dist_map[v]:
                            dist_map[v] = nd
                            owner_map[v] = c_own
                            heapq.heappush(pq, (nd, v, c_own))
                matched_pipes = [cand_pipes[i_p] for i_p in range(n) if owner_map[i_p] == code]

        for p in matched_pipes:
            annot_idxs.add(p["idx"])

        matched_limits = []
        for rl in red_limits:
            rl_w = rl["rect"][2] - rl["rect"][0]
            rl_h = rl["rect"][3] - rl["rect"][1]
            if max(rl_w, rl_h) < 120.0 * scale:
                if any(poly_dist(rl, mp, cutoff=22.0 * scale) <= 18.0 * scale for mp in matched_pipes):
                    annot_idxs.add(rl["idx"])
                    matched_limits.append(rl)

        all_boxes = [lb["rect"] for lb in code_labels] + [p["rect"] for p in matched_pipes]
        label_infos = []
        for lb in code_labels:
            lr = lb.get("callout_box") or lb["rect"]
            lcx, lcy = (lr[0] + lr[2]) / 2.0, (lr[1] + lr[3]) / 2.0
            label_infos.append({
                "box": norm_box(lr, w, h),
                "zone": compute_grid_zone(lcx, lcy, w, h),
                "vert": (lr[3] - lr[1]) > (lr[2] - lr[0]) * 1.5,
            })

        norm_polys = []
        for p in matched_pipes:
            if p.get("subpaths"):
                for sp in p["subpaths"]:
                    if len(sp) >= 2:
                        norm_polys.append({
                            "t": "gon" if p["type"] == "Polygon" else "poly",
                            "pts": [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in sp],
                        })
            elif p["pts"] and len(p["pts"]) >= 2:
                norm_polys.append({
                    "t": "gon" if p["type"] == "Polygon" else "poly",
                    "pts": [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in p["pts"]],
                })
            else:
                norm_polys.append({
                    "t": "oval" if p["type"] == "Circle" else "rect",
                    "box": norm_box(p["rect"], w, h),
                })

        s_meta = stamp_dict.get(code, {})
        final_rgb = rgb or s_meta.get("rgb") or (226, 108, 64)
        result[code] = {
            "annot_indices": sorted(annot_idxs),
            "rgb": list(final_rgb),
            "hex": rgb_to_hex(final_rgb),
            "labels": label_infos,
            "full_bbox": norm_box(union_bbox(all_boxes), w, h),
            "polys": norm_polys,
            "limits": [
                {
                    "t": "gon" if rl["type"] == "Polygon" else "poly",
                    "c": "#ef4444",
                    "f": "#ef4444",
                    "pts": [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in rl["pts"]],
                }
                for rl in matched_limits if rl.get("pts")
            ],
        }
    return result


def normalize_tp_code(raw):
    s = raw.strip().upper()
    m = SUBSYS_FROM_TP_RE.match(s)
    subsys = f"{m.group(1)}-{m.group(2)}" if m else None
    return s, subsys


def match_hydrotest_page(items, w, h):
    """Match all annotations on a Hydrotest PDF page to individual TP codes using true /AP geometry & complete boundary flags."""
    scale = w / 2384.0
    labels = []
    pipes = []
    limits = []

    for it in items:
        c = it["content"].strip()
        if it["type"] == "FreeText":
            for line in c.splitlines():
                line_clean = line.strip()
                if TP_CODE_RE.match(line_clean):
                    tp_code, subsys = normalize_tp_code(line_clean)
                    labels.append({**it, "code": tp_code, "subsys": subsys})
                    break
        elif it["type"] in ("PolyLine", "Line", "Polygon", "Circle"):
            if c.startswith("Reviewer:"):
                continue
            if is_red_boundary_flag_or_limit(it):
                limits.append(it)
            elif it["stroke"]:
                pipes.append(it)

    if not labels:
        return {}

    n_pipes = len(pipes)
    # 1) Anchor each label to its closest pipe AND any parallel same-style pipe within 44pt of the label
    label_anchors = []
    for lb in labels:
        scored = []
        for i_p, p in enumerate(pipes):
            sc, apt = score_textbox_to_pipe(lb, p)
            scored.append((sc, i_p, apt))
        scored.sort(key=lambda x: x[0])
        if scored:
            best_sc, best_i, best_pt = scored[0]
            label_anchors.append((lb, best_i, best_sc, best_pt))
            # Check for parallel sibling pipes of the EXACT same style (stroke, fill, dashes) right next to the same label box!
            if best_sc <= 55.0 * scale and lb["subj"] != "Callout":
                p0 = pipes[best_i]
                r_box = lb.get("callout_box") or lb["rect"]
                for sc_other, i_other, apt_other in scored[1:6]:
                    if sc_other > 46.0 * scale:
                        break
                    po = pipes[i_other]
                    if color_dist(po["stroke"], p0["stroke"]) <= 8 and bool(po["dashes"]) == bool(p0["dashes"]):
                        d_edge = min(rect_seg_dist(r_box, *s) for s in po["segs"])
                        if d_edge <= 28.0 * scale:
                            label_anchors.append((lb, i_other, sc_other, apt_other))

    # 2) Build same-style adjacency graph among pipes
    spade_boxes = [lm["rect"] for lm in limits if lm["type"] == "Polygon"]

    def crosses_spade(p1, p2):
        best_d, mx, my = 9999.0, 0.0, 0.0
        for x1, y1, x2, y2 in p1["segs"]:
            for bx1, by1, bx2, by2 in p2["segs"]:
                for px, py in ((x1, y1), (x2, y2)):
                    d = pt_seg_dist(px, py, bx1, by1, bx2, by2)
                    if d < best_d:
                        best_d, mx, my = d, px, py
                for px, py in ((bx1, by1), (bx2, by2)):
                    d = pt_seg_dist(px, py, x1, y1, x2, y2)
                    if d < best_d:
                        best_d, mx, my = d, px, py
        for sb in spade_boxes:
            pad = 6.0 * scale
            if (sb[0] - pad) <= mx <= (sb[2] + pad) and (sb[1] - pad) <= my <= (sb[3] + pad):
                return True
        return False

    adj = defaultdict(list)
    for i in range(n_pipes):
        pi = pipes[i]
        for j in range(i + 1, n_pipes):
            pj = pipes[j]
            if color_dist(pi["stroke"], pj["stroke"]) > 10:
                continue
            if bool(pi["dashes"]) != bool(pj["dashes"]):
                continue
            d = poly_dist(pi, pj, cutoff=26.0 * scale)
            if d <= 23.0 * scale:
                spade_pen = 500.0 if crosses_spade(pi, pj) else 0.0
                w_edge = max(1.0, d) + spade_pen
                adj[i].append((j, w_edge))
                adj[j].append((i, w_edge))

    # 3) Multi-source Dijkstra along same-style pipe graph from anchored TP labels
    dist_map = [999999.0] * n_pipes
    owner_map = [None] * n_pipes
    pq = []

    for lb, best_i, best_sc, _ in label_anchors:
        if best_i is not None and best_sc <= 90.0 * scale:
            if best_sc < dist_map[best_i]:
                dist_map[best_i] = best_sc
                owner_map[best_i] = lb["code"]
                heapq.heappush(pq, (best_sc, best_i, lb["code"]))

    while pq:
        cd, u, c_own = heapq.heappop(pq)
        if cd > dist_map[u]:
            continue
        seg_len_cost = sum(math.hypot(s[2] - s[0], s[3] - s[1]) for s in pipes[u]["segs"]) * 0.06
        for v, w_edge in adj[u]:
            nd = cd + w_edge + seg_len_cost
            if nd < dist_map[v]:
                dist_map[v] = nd
                owner_map[v] = c_own
                heapq.heappush(pq, (nd, v, c_own))

    # 4) Assign any remaining unowned pipe segment to the spatially nearest TP on this page with matching style!
    for _pass in range(2):
        for i_p in range(n_pipes):
            if owner_map[i_p] is not None:
                continue
            pi = pipes[i_p]
            best_owner = None
            best_dist = 999999.0
            for j_p in range(n_pipes):
                if owner_map[j_p] is None:
                    continue
                pj = pipes[j_p]
                if bool(pi["dashes"]) != bool(pj["dashes"]):
                    continue
                if color_dist(pi["stroke"], pj["stroke"]) > 10:
                    continue
                # Bonus if fill color also matches
                fill_pen = 0.0 if pi["fill"] == pj["fill"] else 45.0 * scale
                d_bb = bbox_dist(pi["rect"], pj["rect"]) + fill_pen
                if d_bb < best_dist:
                    best_dist = d_bb
                    best_owner = owner_map[j_p]
            if best_owner is not None and best_dist <= 450.0 * scale:
                owner_map[i_p] = best_owner

    # 5) Assemble per-TP result on this page
    codes_on_page = sorted(set(lb["code"] for lb in labels))
    result = {}
    for code in codes_on_page:
        code_labels = [lb for lb in labels if lb["code"] == code]
        subsys = code_labels[0]["subsys"]
        matched_pipes = [pipes[i_p] for i_p in range(n_pipes) if owner_map[i_p] == code]
        if not matched_pipes:
            for lb, best_i, best_sc, _ in label_anchors:
                if lb["code"] == code and best_i is not None and best_sc <= 95.0 * scale:
                    matched_pipes.append(pipes[best_i])

        annot_idxs = set(lb["idx"] for lb in code_labels)
        for p in matched_pipes:
            annot_idxs.add(p["idx"])

        # Attach all existing PDF boundary flags / limit arrows touching matched_pipes (within 24pt)
        matched_limits = []
        for lm in limits:
            lm_size = max(lm["rect"][2] - lm["rect"][0], lm["rect"][3] - lm["rect"][1])
            if lm["type"] == "Polygon" or lm_size <= 280.0 * scale:
                if any(poly_dist(lm, mp, cutoff=28.0 * scale) <= 24.0 * scale for mp in matched_pipes):
                    annot_idxs.add(lm["idx"])
                    matched_limits.append(lm)
            else:
                if any(poly_dist(lm, mp, cutoff=12.0 * scale) <= 10.0 * scale for mp in matched_pipes):
                    annot_idxs.add(lm["idx"])
                    matched_limits.append(lm)

        if matched_pipes:
            rgb = Counter(p["stroke"] for p in matched_pipes).most_common(1)[0][0]
        else:
            rgb = (225, 29, 72)

        all_boxes = [lb["rect"] for lb in code_labels] + [p["rect"] for p in matched_pipes]
        label_infos = []
        for lb in code_labels:
            lr = lb.get("callout_box") or lb["rect"]
            lcx, lcy = (lr[0] + lr[2]) / 2.0, (lr[1] + lr[3]) / 2.0
            l_entry = {
                "box": [round(x, 4) for x in norm_box(lr, w, h)],
                "zone": compute_grid_zone(lcx, lcy, w, h),
                "vert": (lr[3] - lr[1]) > (lr[2] - lr[0]) * 1.5,
            }
            if lb.get("callout_leader") and len(lb["callout_leader"]) >= 2:
                l_entry["leader"] = [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in lb["callout_leader"]]
            label_infos.append(l_entry)

        # Serialize pipe polylines
        norm_polys = []
        for pp in matched_pipes:
            c_hex = rgb_to_hex(pp["stroke"]) if pp["stroke"] else "#e11d48"
            w_val = round(pp["width"], 1) if pp["width"] > 0 else 4.5
            d_val = [round(x, 1) for x in pp["dashes"]] if pp["dashes"] else None
            if pp.get("subpaths"):
                for sp in pp["subpaths"]:
                    if len(sp) >= 2:
                        item_g = {
                            "t": "gon" if pp["type"] == "Polygon" else "poly",
                            "c": c_hex,
                            "w": w_val,
                            "pts": [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in sp],
                        }
                        if d_val:
                            item_g["d"] = d_val
                        norm_polys.append(item_g)
            elif pp.get("pts") and len(pp["pts"]) >= 2:
                item_g = {
                    "t": "gon" if pp["type"] == "Polygon" else "poly",
                    "c": c_hex,
                    "w": w_val,
                    "pts": [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in pp["pts"]],
                }
                if d_val:
                    item_g["d"] = d_val
                norm_polys.append(item_g)

        # Serialize existing PDF boundary flags + synthesize missing terminal boundary flags!
        norm_limits = []
        for lm in matched_limits:
            c_hex = rgb_to_hex(lm["stroke"]) if lm["stroke"] else "#d32f2f"
            f_hex = rgb_to_hex(lm["fill"]) if lm["fill"] else "#ef5350"
            if lm.get("subpaths"):
                for sp in lm["subpaths"]:
                    if len(sp) >= 2:
                        norm_limits.append({
                            "t": "gon" if (lm["type"] == "Polygon" or len(sp) >= 4) else "poly",
                            "c": c_hex,
                            "f": f_hex,
                            "w": 1.6,
                            "pts": [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in sp],
                        })
            elif lm.get("pts") and len(lm["pts"]) >= 2:
                norm_limits.append({
                    "t": "gon" if lm["type"] == "Polygon" else "poly",
                    "c": c_hex,
                    "f": f_hex,
                    "w": 1.6,
                    "pts": [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in lm["pts"]],
                })

        synth_limits = synthesize_missing_boundary_flags(matched_pipes, matched_limits, w, h)
        norm_limits.extend(synth_limits)

        result[code] = {
            "subsys": subsys,
            "annot_indices": sorted(annot_idxs),
            "rgb": list(rgb),
            "hex": rgb_to_hex(rgb),
            "labels": label_infos,
            "full_bbox": [round(x, 4) for x in norm_box(union_bbox(all_boxes), w, h)],
            "polys": norm_polys,
            "limits": norm_limits,
        }
    return result


def build_index():
    t0 = time.time()
    os.makedirs(DATA_DIR, exist_ok=True)
    print("Opening PDFs...")
    doc_s = fitz.open(SUBSYS_PDF)
    doc_h = fitz.open(HYDRO_PDF)

    print("1/3 Extracting Subsystem Stamp dictionary...")
    stamp_dict = extract_subsystem_stamp_dictionary(doc_s)
    print(f"    Found {len(stamp_dict)} subsystem entries in Stamp legends.")

    print(f"2/3 Indexing Subsystem PDF ({len(doc_s)} pages) with ISO 32000-1 /AP streams...")
    subsys_pages = {}
    dwg_to_subsys_pages = defaultdict(list)
    subsys_catalog = defaultdict(lambda: {"desc": "", "hex": "#e26c40", "rgb": [226, 108, 64], "pages": [], "tps": set()})

    for code, meta in stamp_dict.items():
        if meta.get("desc"):
            subsys_catalog[code]["desc"] = meta["desc"]
        if meta.get("rgb"):
            subsys_catalog[code]["rgb"] = list(meta["rgb"])
            subsys_catalog[code]["hex"] = rgb_to_hex(meta["rgb"])

    for idx in range(len(doc_s)):
        p = doc_s[idx]
        pno = idx + 1
        w, h = float(p.rect.width), float(p.rect.height)
        dwg, title = extract_page_header(p)
        items = parse_page_annotations(p)
        matched = match_subsystem_page(items, w, h, stamp_dict)

        # Source PDF errata backfill: on PQ-CPPT-PRO-PID-MPC-00249-01, the two gooseneck atmospheric vents
        # above SPFN-5403 (4"-AV-44002-B1) and SPFN-5404 (2"-AV-44003-B1) were colored in Hydrotest TP-CPPT-54-05-AV-001-V
        # but omitted above the SPFN boxes in the 2Jul26 Subsystem PDF.
        if dwg == "PQ-CPPT-PRO-PID-MPC-00249-01" and "CPPT-54-05" in matched:
            goosenecks = [
                [(1927.4, 893.9), (1927.4, 843.8), (1934.0, 835.8), (1944.8, 834.0), (1954.8, 837.5), (1959.3, 845.5), (1959.3, 854.0)],
                [(2015.3, 893.9), (2015.3, 843.8), (2022.0, 835.8), (2032.3, 834.0), (2042.5, 837.5), (2047.5, 845.5), (2047.5, 854.0)],
            ]
            for gn in goosenecks:
                matched["CPPT-54-05"]["polys"].append({
                    "t": "poly",
                    "pts": [[round(px / 2384.0, 4), round(py / 1684.0, 4)] for px, py in gn],
                })

        subsys_pages[str(pno)] = {
            "page": pno,
            "dwg": dwg,
            "title": title,
            "w": round(w, 1),
            "h": round(h, 1),
            "rot": p.rotation,
            "subsystems": matched,
        }
        if dwg:
            dwg_to_subsys_pages[dwg].append(pno)
        for code, mdata in matched.items():
            entry = subsys_catalog[code]
            if not entry["desc"] and code in stamp_dict:
                entry["desc"] = stamp_dict[code].get("desc", "")
            if entry["hex"] == "#e26c40" and code not in stamp_dict:
                entry["rgb"] = mdata["rgb"]
                entry["hex"] = mdata["hex"]
            entry["pages"].append({
                "page": pno,
                "dwg": dwg,
                "zones": sorted(set(l["zone"] for l in mdata["labels"])),
            })

    print(f"3/3 Indexing Hydrotest PDF ({len(doc_h)} pages) with ISO 32000-1 /AP streams & boundary flags...")
    hydro_pages = {}
    dwg_to_hydro_pages = defaultdict(list)
    tp_catalog = defaultdict(lambda: {"subsys": None, "hex": "#e11d48", "rgb": [225, 29, 72], "pages": []})

    for idx in range(len(doc_h)):
        p = doc_h[idx]
        pno = idx + 1
        w, h = float(p.rect.width), float(p.rect.height)
        dwg, title = extract_page_header(p)
        items = parse_page_annotations(p)
        matched = match_hydrotest_page(items, w, h)

        hydro_pages[str(pno)] = {
            "page": pno,
            "dwg": dwg,
            "title": title,
            "w": round(w, 1),
            "h": round(h, 1),
            "rot": p.rotation,
            "tps": matched,
        }
        if dwg:
            dwg_to_hydro_pages[dwg].append(pno)
        for tp_code, mdata in matched.items():
            entry = tp_catalog[tp_code]
            entry["subsys"] = mdata["subsys"]
            entry["rgb"] = mdata["rgb"]
            entry["hex"] = mdata["hex"]
            entry["pages"].append({
                "page": pno,
                "dwg": dwg,
                "zones": sorted(set(l["zone"] for l in mdata["labels"])),
            })
            if mdata["subsys"]:
                subsys_catalog[mdata["subsys"]]["tps"].add(tp_code)

    dwg_titles = {}
    for pinfo in list(subsys_pages.values()) + list(hydro_pages.values()):
        if pinfo["dwg"] and pinfo["title"] and pinfo["dwg"] not in dwg_titles:
            dwg_titles[pinfo["dwg"]] = pinfo["title"]
    for pinfo in list(subsys_pages.values()) + list(hydro_pages.values()):
        if pinfo["dwg"] and not pinfo["title"]:
            pinfo["title"] = dwg_titles.get(pinfo["dwg"], "")

    clean_subsys_catalog = {}
    for code in sorted(subsys_catalog.keys()):
        v = subsys_catalog[code]
        if v["pages"] or v["tps"]:
            clean_subsys_catalog[code] = {
                "code": code,
                "desc": v["desc"],
                "rgb": v["rgb"],
                "hex": v["hex"],
                "pages": v["pages"],
                "tps": sorted(v["tps"]),
            }

    clean_tp_catalog = {}
    for code in sorted(tp_catalog.keys()):
        v = tp_catalog[code]
        clean_tp_catalog[code] = {
            "code": code,
            "subsys": v["subsys"],
            "rgb": v["rgb"],
            "hex": v["hex"],
            "pages": v["pages"],
        }

    all_dwgs = sorted(set(dwg_to_hydro_pages.keys()) | set(dwg_to_subsys_pages.keys()))
    drawings = {}
    for dwg in all_dwgs:
        drawings[dwg] = {
            "dwg": dwg,
            "title": dwg_titles.get(dwg, ""),
            "hydro_pages": dwg_to_hydro_pages.get(dwg, []),
            "subsys_pages": dwg_to_subsys_pages.get(dwg, []),
        }

    out = {
        "meta": {
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "hydro_pdf": os.path.basename(HYDRO_PDF),
            "subsys_pdf": os.path.basename(SUBSYS_PDF),
            "hydro_total_pages": len(doc_h),
            "subsys_total_pages": len(doc_s),
            "unique_drawings": len(drawings),
            "unique_subsystems": len(clean_subsys_catalog),
            "unique_tps": len(clean_tp_catalog),
        },
        "drawings": drawings,
        "subsystems": clean_subsys_catalog,
        "tps": clean_tp_catalog,
        "subsys_pages": subsys_pages,
        "hydro_pages": hydro_pages,
    }

    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))

    docs_index_path = os.path.join(BASE_DIR, "docs", "data", "pid_index.json")
    if os.path.exists(os.path.dirname(docs_index_path)):
        with open(docs_index_path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))

    doc_s.close()
    doc_h.close()
    dt = time.time() - t0
    size_mb = os.path.getsize(INDEX_PATH) / (1024 * 1024)
    print(f"Done in {dt:.1f}s! Saved {INDEX_PATH} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    build_index()
