import os
import re
import json
import math
import time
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


def poly_dist(p1, p2, cutoff=30.0):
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
    """Compute P&ID grid zone (e.g. C4, E3) using normalized coordinates on standard 12-col x 8-row border."""
    nx = cx / max(1.0, w)
    ny = cy / max(1.0, h)
    # Standard A1 sheet (2384 x 1684): cols 1..12 from x=63..2300 (~186.5pt each), rows A..H from y=60..1620 (~195pt each)
    col = int((nx - 0.026) / 0.0782) + 1
    col = max(1, min(12, col))
    row_idx = int((ny - 0.030) / 0.118)
    row_idx = max(0, min(7, row_idx))
    row_char = "ABCDEFGH"[row_idx]
    return f"{row_char}{col}"


def extract_page_header(page):
    """Extract PQPOC DRAWING NUMBER and Drawing Title in display coordinates."""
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

    # Try extracting concise drawing title right below "PIPING AND INSTRUMENTATION DIAGRAM"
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


def parse_page_annotations(page):
    """Parse all annotations on a page in upright display coordinates (page.rect)."""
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

        r = (float(a.rect.x0), float(a.rect.y0), float(a.rect.x1), float(a.rect.y1))
        raw_verts = a.vertices or []
        pts = []
        if raw_verts:
            first = raw_verts[0]
            if isinstance(first, (tuple, list)) and first and isinstance(first[0], (tuple, list)):
                # Ink annotation: list of strokes, each stroke is a list of (x, y)
                for stroke in raw_verts:
                    for v in stroke:
                        pts.append((float(v[0]), float(v[1])))
            elif isinstance(first, (tuple, list)):
                pts = [(float(v[0]), float(v[1])) for v in raw_verts]
            elif isinstance(first, (int, float)):
                pts = [(float(raw_verts[k]), float(raw_verts[k + 1])) for k in range(0, len(raw_verts) - 1, 2)]

        segs = []
        if atype in ("PolyLine", "Line") and len(pts) >= 2:
            for k in range(len(pts) - 1):
                segs.append((pts[k][0], pts[k][1], pts[k + 1][0], pts[k + 1][1]))
        elif atype == "Polygon" and len(pts) >= 3:
            for k in range(len(pts)):
                p1, p2 = pts[k], pts[(k + 1) % len(pts)]
                segs.append((p1[0], p1[1], p2[0], p2[1]))
        if not segs:
            segs = [
                (r[0], r[1], r[2], r[1]),
                (r[2], r[1], r[2], r[3]),
                (r[2], r[3], r[0], r[3]),
                (r[0], r[3], r[0], r[1]),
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
            "pts": pts,
            "segs": segs,
        })
    return items


def extract_subsystem_stamp_dictionary(doc_s):
    """Extract authoritative RGB + Description for each Subsystem from Stamp tables."""
    sub_dict = {}
    for i in range(len(doc_s)):
        p = doc_s[i]
        inv_mat = p.derotation_matrix
        for a in (p.annots() or []):
            if a.type[1] == "Stamp":
                clip_r = a.rect * inv_mat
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
    """Score distance from FreeText label lb to pipe annotation p, respecting Callout tip & box orientation."""
    if lb["subj"] == "Callout" and lb["pts"]:
        ax, ay = lb["pts"][0]
        return min(pt_seg_dist(ax, ay, *s) for s in p["segs"]), (ax, ay)

    r = lb["rect"]
    cx, cy = (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0
    bw, bh = max(1.0, r[2] - r[0]), max(1.0, r[3] - r[1])
    is_vert_box = bh > bw * 1.6
    is_horiz_box = bw > bh * 1.6

    best_score = 9999.0
    best_pt = (cx, cy)
    for x1, y1, x2, y2 in p["segs"]:
        dc = pt_seg_dist(cx, cy, x1, y1, x2, y2)
        de = rect_seg_dist(r, x1, y1, x2, y2)
        # Orientation alignment check
        sdx, sdy = abs(x2 - x1), abs(y2 - y1)
        orient_pen = 0.0
        if is_vert_box and sdx > sdy * 2.0:
            orient_pen = 18.0
        elif is_horiz_box and sdy > sdx * 2.0:
            orient_pen = 18.0
        score = 0.55 * de + 0.45 * dc + orient_pen
        if score < best_score:
            best_score = score
            # Project center onto segment for graph anchor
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


def match_subsystem_page(items, w, h, stamp_dict):
    """Match all annotations on a Subsystem PDF page to Subsystem codes."""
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
            if it["stroke"] == (255, 0, 0) and (it["type"] in ("Polygon", "Line") or len(it["pts"]) >= 6):
                red_limits.append(it)
            elif it["stroke"]:
                pipes.append(it)

    if not labels:
        return {}

    # Distinct colors present among pipes on this page
    # Determine each Subsystem code's RGB color on this page:
    # 1) Check Stamp dictionary RGB if pipes with that color exist on this page
    # 2) Otherwise vote using closest pipe to each label of that code
    code_to_rgb = {}
    codes_on_page = sorted(set(lb["code"] for lb in labels))

    for code in codes_on_page:
        s_info = stamp_dict.get(code)
        if s_info and s_info["rgb"]:
            s_rgb = s_info["rgb"]
            matching_pipes = [p for p in pipes if color_dist(p["stroke"], s_rgb) <= 12]
            if matching_pipes:
                # Use the exact stroke tuple found on page
                code_to_rgb[code] = Counter(p["stroke"] for p in matching_pipes).most_common(1)[0][0]
                continue

        # Vote from labels of this code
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

    # Group pipes by assigned subsystem code
    # Check if two codes on the same page share the same RGB color
    rgb_owners = defaultdict(list)
    for code, rgb in code_to_rgb.items():
        if rgb:
            rgb_owners[rgb].append(code)

    result = {}
    for code in codes_on_page:
        code_labels = [lb for lb in labels if lb["code"] == code]
        rgb = code_to_rgb.get(code)
        annot_idxs = set(lb["idx"] for lb in code_labels)
        matched_pipes = []

        if rgb:
            cand_pipes = [p for p in pipes if color_dist(p["stroke"], rgb) <= 10]
            # Check if another subsystem on this page also claims a color within 10
            competing_codes = [
                other for other, orgb in code_to_rgb.items()
                if other != code and orgb and color_dist(orgb, rgb) <= 10
            ]
            if not competing_codes:
                matched_pipes = cand_pipes
            else:
                # Partition cand_pipes via connected components + closest label
                relevant_labels = [lb for lb in labels if lb["code"] in ([code] + competing_codes)]
                # Build adjacency among cand_pipes
                n = len(cand_pipes)
                adj = defaultdict(list)
                for a_i in range(n):
                    for b_i in range(a_i + 1, n):
                        d = poly_dist(cand_pipes[a_i], cand_pipes[b_i], cutoff=24.0 * scale)
                        if d <= 20.0 * scale:
                            adj[a_i].append((b_i, max(1.0, d)))
                            adj[b_i].append((a_i, max(1.0, d)))
                # Multi-source Dijkstra from all relevant_labels
                dist_map = [999999.0] * n
                owner_map = [None] * n
                import heapq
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

        # Attach small red battery-limit markers touching matched_pipes
        for rl in red_limits:
            rl_w = rl["rect"][2] - rl["rect"][0]
            rl_h = rl["rect"][3] - rl["rect"][1]
            if max(rl_w, rl_h) < 80.0 * scale:
                if any(poly_dist(rl, mp, cutoff=15.0 * scale) <= 12.0 * scale for mp in matched_pipes):
                    annot_idxs.add(rl["idx"])

        all_boxes = [lb["rect"] for lb in code_labels] + [p["rect"] for p in matched_pipes]
        label_infos = []
        for lb in code_labels:
            lr = lb["rect"]
            lcx, lcy = (lr[0] + lr[2]) / 2.0, (lr[1] + lr[3]) / 2.0
            label_infos.append({
                "box": norm_box(lr, w, h),
                "zone": compute_grid_zone(lcx, lcy, w, h),
            })

        # Store normalized polylines for "Both" overlay rendering!
        norm_polys = []
        for p in matched_pipes:
            if p["pts"] and len(p["pts"]) >= 2:
                norm_polys.append({
                    "t": "poly" if p["type"] != "Polygon" else "gon",
                    "pts": [[round(pt[0] / w, 5), round(pt[1] / h, 5)] for pt in p["pts"]],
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
        }
    return result


def normalize_tp_code(raw):
    """Extract canonical TP code and parent Subsystem code."""
    s = raw.strip().upper()
    m = SUBSYS_FROM_TP_RE.match(s)
    subsys = f"{m.group(1)}-{m.group(2)}" if m else None
    return s, subsys


def match_hydrotest_page(items, w, h):
    """Match all annotations on a Hydrotest PDF page to individual TP codes."""
    import heapq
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
            # Identify red boundary markers vs real hydrotest pipes
            is_spade = (it["type"] == "Polygon" and it["subj"] == "Area" and color_dist(it["stroke"], (211, 47, 47)) <= 45)
            is_red_arrow = (it["stroke"] == (255, 0, 0) and (
                it["type"] in ("Line", "Polygon")
                or (0 < it["width"] <= 2.5 and not it["dashes"])
                or len(it["pts"]) >= 8
            ))
            if is_spade or is_red_arrow:
                limits.append(it)
            elif it["stroke"]:
                pipes.append(it)

    if not labels:
        return {}

    n_pipes = len(pipes)
    # 1) Anchor each label to its closest pipe
    label_anchors = [] # (label_dict, pipe_idx, score, anchor_pt)
    for lb in labels:
        best_i, best_sc, best_pt = None, 9999.0, None
        for i_p, p in enumerate(pipes):
            sc, apt = score_textbox_to_pipe(lb, p)
            if sc < best_sc:
                best_sc, best_i, best_pt = sc, i_p, apt
        label_anchors.append((lb, best_i, best_sc, best_pt))

    # 2) Build same-style adjacency graph among pipes
    # Check if two pipes meet right across a red spade/limit marker -> increase edge cost or block if different TPs
    spade_boxes = [lm["rect"] for lm in limits if lm["type"] == "Polygon"]

    def crosses_spade(p1, p2):
        # Find closest point pair between p1 and p2
        best_d = 9999.0
        mx, my = 0.0, 0.0
        for x1, y1, x2, y2 in p1["segs"]:
            for bx1, by1, bx2, by2 in p2["segs"]:
                for px, py in ((x1, y1), (x2, y2)):
                    d = pt_seg_dist(px, py, bx1, by1, bx2, by2)
                    if d < best_d:
                        best_d = d
                        mx, my = px, py
                for px, py in ((bx1, by1), (bx2, by2)):
                    d = pt_seg_dist(px, py, x1, y1, x2, y2)
                    if d < best_d:
                        best_d = d
                        mx, my = px, py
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
            # Also require compatible dash style (solid vs dashed)
            if bool(pi["dashes"]) != bool(pj["dashes"]):
                continue
            d = poly_dist(pi, pj, cutoff=24.0 * scale)
            if d <= 22.0 * scale:
                spade_pen = 500.0 if crosses_spade(pi, pj) else 0.0
                w_edge = max(1.0, d) + spade_pen
                adj[i].append((j, w_edge))
                adj[j].append((i, w_edge))

    # 3) Multi-source Dijkstra along same-style pipe graph from anchored TP labels
    dist_map = [999999.0] * n_pipes
    owner_map = [None] * n_pipes
    pq = []

    for lb, best_i, best_sc, _ in label_anchors:
        if best_i is not None and best_sc <= 85.0 * scale:
            if best_sc < dist_map[best_i]:
                dist_map[best_i] = best_sc
                owner_map[best_i] = lb["code"]
                heapq.heappush(pq, (best_sc, best_i, lb["code"]))

    while pq:
        cd, u, c_own = heapq.heappop(pq)
        if cd > dist_map[u]:
            continue
        seg_len_cost = sum(math.hypot(s[2] - s[0], s[3] - s[1]) for s in pipes[u]["segs"]) * 0.08
        for v, w_edge in adj[u]:
            # Do not cross a spade (w_edge >= 500) if v can be reached by another TP without crossing
            nd = cd + w_edge + seg_len_cost
            if nd < dist_map[v]:
                dist_map[v] = nd
                owner_map[v] = c_own
                heapq.heappush(pq, (nd, v, c_own))

    # 4) Fallback for any unowned pipe segment whose (stroke, bool(dashes)) belongs to a SINGLE TP on this page
    style_to_tps = defaultdict(set)
    for i_p, own in enumerate(owner_map):
        if own:
            style_key = (pipes[i_p]["stroke"], bool(pipes[i_p]["dashes"]))
            style_to_tps[style_key].add(own)
    for i_p in range(n_pipes):
        if owner_map[i_p] is None:
            style_key = (pipes[i_p]["stroke"], bool(pipes[i_p]["dashes"]))
            # Try exact match or close color match
            owners = style_to_tps.get(style_key)
            if not owners:
                close_owners = set()
                for (st_rgb, st_dash), tpset in style_to_tps.items():
                    if st_dash == style_key[1] and color_dist(st_rgb, style_key[0]) <= 10:
                        close_owners |= tpset
                owners = close_owners
            if owners and len(owners) == 1:
                owner_map[i_p] = next(iter(owners))

    # 5) Assemble per-TP result on this page
    codes_on_page = sorted(set(lb["code"] for lb in labels))
    result = {}
    for code in codes_on_page:
        code_labels = [lb for lb in labels if lb["code"] == code]
        subsys = code_labels[0]["subsys"]
        matched_pipes = [pipes[i_p] for i_p in range(n_pipes) if owner_map[i_p] == code]
        # Ensure at least the anchor pipe is included if label had a valid close pipe
        if not matched_pipes:
            for lb, best_i, best_sc, _ in label_anchors:
                if lb["code"] == code and best_i is not None and best_sc <= 90.0 * scale:
                    matched_pipes.append(pipes[best_i])

        annot_idxs = set(lb["idx"] for lb in code_labels)
        for p in matched_pipes:
            annot_idxs.add(p["idx"])

        # Attach nearby red spades / boundary markers touching matched_pipes
        for lm in limits:
            lm_size = max(lm["rect"][2] - lm["rect"][0], lm["rect"][3] - lm["rect"][1])
            # Include spade polygons and moderately sized limit arrows touching this TP's pipe
            if lm_size <= 260.0 * scale:
                if any(poly_dist(lm, mp, cutoff=14.0 * scale) <= 12.0 * scale for mp in matched_pipes):
                    annot_idxs.add(lm["idx"])
            else:
                # Very long battery-limit line (like CPB2/CPPT divider on Page 3): include if pipe endpoint touches it!
                if any(poly_dist(lm, mp, cutoff=8.0 * scale) <= 6.0 * scale for mp in matched_pipes):
                    annot_idxs.add(lm["idx"])

        # Determine dominant RGB stroke color of this TP
        if matched_pipes:
            rgb = Counter(p["stroke"] for p in matched_pipes).most_common(1)[0][0]
        else:
            rgb = (225, 29, 72)

        all_boxes = [lb["rect"] for lb in code_labels] + [p["rect"] for p in matched_pipes]
        label_infos = []
        for lb in code_labels:
            lr = lb["rect"]
            lcx, lcy = (lr[0] + lr[2]) / 2.0, (lr[1] + lr[3]) / 2.0
            label_infos.append({
                "box": norm_box(lr, w, h),
                "zone": compute_grid_zone(lcx, lcy, w, h),
            })

        result[code] = {
            "subsys": subsys,
            "annot_indices": sorted(annot_idxs),
            "rgb": list(rgb),
            "hex": rgb_to_hex(rgb),
            "labels": label_infos,
            "full_bbox": norm_box(union_bbox(all_boxes), w, h),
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

    print(f"2/3 Indexing Subsystem PDF ({len(doc_s)} pages)...")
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

    print(f"3/3 Indexing Hydrotest PDF ({len(doc_h)} pages)...")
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

    # Backfill drawing titles across common drawings
    dwg_titles = {}
    for pinfo in list(subsys_pages.values()) + list(hydro_pages.values()):
        if pinfo["dwg"] and pinfo["title"] and pinfo["dwg"] not in dwg_titles:
            dwg_titles[pinfo["dwg"]] = pinfo["title"]
    for pinfo in list(subsys_pages.values()) + list(hydro_pages.values()):
        if pinfo["dwg"] and not pinfo["title"]:
            pinfo["title"] = dwg_titles.get(pinfo["dwg"], "")

    # Convert sets to sorted lists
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

    # Build unified drawing master map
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
        json.dump(out, f, ensure_ascii=False)

    doc_s.close()
    doc_h.close()
    dt = time.time() - t0
    size_mb = os.path.getsize(INDEX_PATH) / (1024 * 1024)
    print(f"Done in {dt:.1f}s! Saved {INDEX_PATH} ({size_mb:.2f} MB)")
    print("Summary:", out["meta"])


if __name__ == "__main__":
    build_index()
