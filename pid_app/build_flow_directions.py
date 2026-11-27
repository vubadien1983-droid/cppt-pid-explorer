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


def pt_seg_proj(px, py, x1, y1, x2, y2):
    """Return (dist, t_clamped, proj_x, proj_y) from point (px,py) to segment (x1,y1)-(x2,y2)."""
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-6:
        return math.hypot(px - x1, py - y1), 0.0, x1, y1
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    qx, qy = x1 + t * dx, y1 + t * dy
    return math.hypot(px - qx, py - qy), t, qx, qy


def extract_page_cad_cues(page):
    """
    Extract native CAD flow-direction vectors and text cues on a single upright P&ID sheet,
    normalized to logical 2384 x 1684 P&ID coordinates.
    """
    rot = page.rotation_matrix
    pw, ph = float(page.rect.width), float(page.rect.height)
    sx, sy = SVG_W / pw, SVG_H / ph

    drawings = page.get_drawings()
    raw_tris = []
    v_chevrons = []  # (x, y, dx, dy) in 2384x1684 space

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

        # 2. Small triangles (inline pipe flow arrows, check valve flapper arrows, or valve bow-ties)
        if 3 <= len(lines) <= 4 and 2.5 <= max(w, h) <= 16.5 and 1.5 <= min(w, h) <= 9.5:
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
                if leg1 > 1.25 * base_len and abs(leg1 - leg2) < 2.6:
                    ax, ay = pts[apex_i]
                    bx = (pts[b1_i][0] + pts[b2_i][0]) * 0.5
                    by = (pts[b1_i][1] + pts[b2_i][1]) * 0.5
                    vx, vy = ax - bx, ay - by
                    norm = math.hypot(vx, vy)
                    if norm > 1.0:
                        is_check_flapper = (dtype == "s" and 2.1 <= base_len <= 3.6 and 3.6 <= (leg1 + leg2) * 0.5 <= 5.6)
                        raw_tris.append({
                            "x": ax, "y": ay,
                            "cx": (ax + bx) * 0.5, "cy": (ay + by) * 0.5,
                            "dx": vx / norm, "dy": vy / norm,
                            "base": base_len, "leg": (leg1 + leg2) * 0.5,
                            "is_check": is_check_flapper,
                        })

    # Filter out valve bow-ties & collinear dimension-line arrow pairs
    inline_arrows = []
    check_arrows = []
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
            if dist_apex < 4.8 and (dot < -0.5 or (abs(dot) < 0.3 and abs(t1["leg"] - t2["leg"]) < 2.0)):
                discard = True
                break
            # Dimension line pair: two identical-sized collinear arrows within 220 px pointing strictly opposite
            if 10.0 <= dist_apex <= 220.0 and dot < -0.96 and abs(t1["leg"] - t2["leg"]) < 0.8 and abs(t1["base"] - t2["base"]) < 0.6:
                vx_pair = (t2["cx"] - t1["cx"]) / dist_apex
                vy_pair = (t2["cy"] - t1["cy"]) / dist_apex
                align = abs(vx_pair * t1["dx"] + vy_pair * t1["dy"])
                if align > 0.985:
                    discard = True
                    break
        if not discard:
            inline_arrows.append(t1)

    # Extract text blocks for FROM / TO / TO-FROM / BI-DIRECTIONAL / DRAIN / VENT / FLARE
    td = page.get_text("dict")
    text_spans = []
    global_bidir = False
    for b in td.get("blocks", []):
        if b.get("type") != 0:
            continue
        for ln in b.get("lines", []):
            txt = "".join(s["text"] for s in ln["spans"]).strip()
            if not txt:
                continue
            tu = txt.upper()
            if "LINE TO BE BI-DIRECTIONAL" in tu or "LINES TO BE BI-DIRECTIONAL" in tu:
                global_bidir = True
            r = fitz.Rect(ln["bbox"]) * rot
            r.normalize()
            text_spans.append((tu, r.x0 * sx, r.y0 * sy, r.x1 * sx, r.y1 * sy))

    return {
        "inline_arrows": inline_arrows,
        "check_arrows": check_arrows,
        "v_chevrons": v_chevrons,
        "text_spans": text_spans,
        "global_bidir": global_bidir,
    }


def classify_loop(loop_pts, cues):
    """
    Classify a closed loop (pts in 2384x1684 space):
    Returns dict with kind: 'offpage' | 'drain' | 'equip', bbox, role ('source'|'sink'|'bidir'|None).
    """
    xs = [p[0] for p in loop_pts]
    ys = [p[1] for p in loop_pts]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    bw, bh = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5

    # Check if Off-Page Connector Pentagon near left/right sheet margins
    if (x0 < 290.0 or x1 > 2090.0) and 70.0 <= bw <= 230.0 and 7.0 <= bh <= 42.0:
        # Check nearby text for TO/FROM, FROM, TO
        is_bidir = cues["global_bidir"]
        has_from = False
        has_to = False
        for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
            if tx1 >= x0 - 30 and tx0 <= x1 + 30 and ty1 >= y0 - 22 and ty0 <= y1 + 58:
                if "TO/FROM" in tu or "FROM/TO" in tu or "TO / FROM" in tu or "BI-DIRECTIONAL" in tu:
                    is_bidir = True
                elif re.search(r"\bFROM\b", tu):
                    has_from = True
                elif re.search(r"\bTO\b", tu):
                    has_to = True

        if is_bidir:
            return {"kind": "offpage", "bbox": (x0, y0, x1, y1), "role": "bidir"}

        # Match CAD v_chevrons inside/near bbox
        vx_sum = 0.0
        for ax, ay, vx, vy in cues["v_chevrons"]:
            if x0 - 15 <= ax <= x1 + 15 and y0 - 12 <= ay <= y1 + 12:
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
            # Fallback from pentagon apex geometry: compare vertex count near x0 vs x1
            mid_y = (y0 + y1) * 0.5
            tip_right = any(abs(p[0] - x1) < 2.5 and abs(p[1] - mid_y) < bh * 0.28 for p in loop_pts)
            tip_left = any(abs(p[0] - x0) < 2.5 and abs(p[1] - mid_y) < bh * 0.28 for p in loop_pts)
            if tip_right and not tip_left:
                role = "source" if is_left_margin else "sink"
            elif tip_left and not tip_right:
                role = "sink" if is_left_margin else "source"

        return {"kind": "offpage", "bbox": (x0, y0, x1, y1), "role": role}

    # Small diamond/hub near DRAIN text
    if bw <= 45.0 and bh <= 45.0:
        for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
            if ("DRAIN" in tu or "DHH" in tu or "DTH" in tu) and abs((tx0 + tx1) * 0.5 - cx) < 90 and abs((ty0 + ty1) * 0.5 - cy) < 75:
                return {"kind": "drain", "bbox": (x0, y0, x1, y1), "role": "sink"}

    return {"kind": "equip", "bbox": (x0, y0, x1, y1), "role": None}


def clean_and_split_polylines(raw_polys, cues):
    """
    Separate Subsystem polylines into:
      - pipe_chains: list of open 2D point lists [(x,y), ...] in 2384x1684 space
      - loops: list of classified closed loops (offpage connectors, drains, equipment boxes)
    """
    pipe_chains = []
    loops = []

    for item in raw_polys:
        if item.get("t") not in ("poly", "gon"):
            continue
        raw_pts = item.get("pts", [])
        if len(raw_pts) < 2:
            continue

        # Deduplicate near-identical consecutive points
        pts = [(raw_pts[0][0] * SVG_W, raw_pts[0][1] * SVG_H)]
        for nx, ny in raw_pts[1:]:
            px, py = nx * SVG_W, ny * SVG_H
            if math.hypot(px - pts[-1][0], py - pts[-1][1]) >= 1.2:
                pts.append((px, py))
        if len(pts) < 2:
            continue

        # Whole-polyline closed loop check
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bw, bh = max(xs) - min(xs), max(ys) - min(ys)
        if len(pts) >= 4 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 16.0 and min(bw, bh) >= 6.0:
            loops.append(classify_loop(pts, cues))
            continue

        # Compound polyline check: detect embedded closed sub-loop (e.g. pipe ending by tracing around Off-Page Connector pentagon)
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

        # Remove 180-degree hairline retraces inside a pipe chain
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
                        # 180-degree foldback: if lv <= lu, move B back to p; else drop B!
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


def solve_subsystem_flow_on_page(pipe_chains, loops, cues):
    """
    Build pipe network graph for one Subsystem on one sheet, score CAD & topology cues,
    propagate hydraulic potentials, and merge continuous directed streamlines.
    Returns list of streamline dicts:
      { "pts": [[nx, ny], ...], "bidir": bool, "len_px": float }
    """
    if not pipe_chains:
        return []

    # 1. Snap endpoints & T-junctions to build clean graph branches
    SNAP = 14.0
    nodes = []  # [(x, y)]

    def get_or_add_node(px, py):
        for idx, (nx, ny) in enumerate(nodes):
            if math.hypot(px - nx, py - ny) <= SNAP:
                return idx
        nodes.append((px, py))
        return len(nodes) - 1

    # First register all chain endpoints
    for ch in pipe_chains:
        get_or_add_node(*ch[0])
        get_or_add_node(*ch[-1])

    # Split chains where any registered node falls on the interior of a chain segment (T-junctions!)
    branches = []  # each: {"u": int, "v": int, "pts": [(x,y),...], "len": float}
    for ch in pipe_chains:
        # Collect ordered split points along ch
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
                    if dist <= SNAP and 0.05 < t < 0.95:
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
            if u == v and length < 32.0:
                continue
            branches.append({"u": u, "v": v, "pts": sub_pts, "len": length, "score": 0.0, "bidir": False})

    if not branches:
        return []

    # Deduplicate overlapping identical branches (same u, v and midpoint within 10 px)
    uniq_branches = []
    for br in branches:
        mid = br["pts"][len(br["pts"]) // 2]
        dup = False
        for ub in uniq_branches:
            umid = ub["pts"][len(ub["pts"]) // 2]
            if {br["u"], br["v"]} == {ub["u"], ub["v"]} and abs(br["len"] - ub["len"]) < 18.0 and math.hypot(mid[0] - umid[0], mid[1] - umid[1]) < 12.0:
                dup = True
                break
        if not dup:
            uniq_branches.append(br)
    branches = uniq_branches

    # 2. Score each node (boundary source/sink/bidir) and each branch (CAD inline arrows & check valves)
    node_bias = defaultdict(float)  # >0 = source (high potential), <0 = sink (low potential)
    node_bidir = set()

    if cues["global_bidir"]:
        for idx_n in range(len(nodes)):
            node_bidir.add(idx_n)

    # From extracted loops (Off-Page Connectors & Drains)
    for lp in loops:
        bx0, by0, bx1, by1 = lp["bbox"]
        role = lp["role"]
        if not role:
            continue
        for n_i, (nx, ny) in enumerate(nodes):
            if bx0 - 22.0 <= nx <= bx1 + 22.0 and by0 - 20.0 <= ny <= by1 + 20.0:
                if role == "source":
                    node_bias[n_i] += 12.0
                elif role == "sink":
                    node_bias[n_i] -= 12.0
                elif role == "bidir":
                    node_bidir.add(n_i)

    # Also check un-looped pipe endpoints near margin CAD v_chevrons or terminal text (VENT, FLARE, DRAIN, FROM, TO)
    deg = defaultdict(int)
    for br in branches:
        deg[br["u"]] += 1
        deg[br["v"]] += 1

    for n_i, (nx, ny) in enumerate(nodes):
        if deg[n_i] != 1:
            continue
        # Margin off-page CAD chevron check (if subsystem polyline stopped at connector tail without tracing the pentagon)
        if nx < 275.0 or nx > 2110.0:
            for ax, ay, vx, vy in cues["v_chevrons"]:
                if abs(ay - ny) < 16.0 and abs(ax - nx) < 165.0:
                    is_left = (nx < SVG_W * 0.5)
                    if (is_left and vx > 0) or (not is_left and vx < 0):
                        node_bias[n_i] += 10.0
                    else:
                        node_bias[n_i] -= 10.0
                    break
        # Terminal text check near leaf node (VENT TO SAFE LOCATION, ATM, OPEN DRAIN, DHH, DTH, TO FLARE)
        for tu, tx0, ty0, tx1, ty1 in cues["text_spans"]:
            if tx0 - 45 <= nx <= tx1 + 45 and ty0 - 45 <= ny <= ty1 + 45:
                if "TO/FROM" in tu or "FROM/TO" in tu:
                    node_bidir.add(n_i)
                elif any(k in tu for k in ("VENT TO SAFE", "SAFE LOCATION", "HAZ OPEN DRAIN", "OPEN DRAIN", "CLOSED DRAIN", "TO HP FLARE", "TO LP FLARE", "DUMP OVER", "DHH-", "DTH-")):
                    node_bias[n_i] -= 9.0
                elif tu.startswith("FROM ") and nx < 320.0:
                    node_bias[n_i] += 9.0
                elif tu.startswith("TO ") and nx > 2050.0:
                    node_bias[n_i] -= 9.0

    # Score branches using CAD Check Valves (weight 9.0) and CAD Inline Flow Arrows (weight 6.0)
    for br in branches:
        pts = br["pts"]
        for s_i in range(len(pts) - 1):
            x1, y1 = pts[s_i]
            x2, y2 = pts[s_i + 1]
            dx, dy = x2 - x1, y2 - y1
            slen = math.hypot(dx, dy)
            if slen < 5.0:
                continue
            tx, ty = dx / slen, dy / slen

            # CAD Check valve flapper arrows (~26 deg to pipe, within 9 px)
            for ca in cues["check_arrows"]:
                if min(x1, x2) - 10 <= ca["cx"] <= max(x1, x2) + 10 and min(y1, y2) - 10 <= ca["cy"] <= max(y1, y2) + 10:
                    dist, _, _, _ = pt_seg_proj(ca["cx"], ca["cy"], x1, y1, x2, y2)
                    dot = tx * ca["dx"] + ty * ca["dy"]
                    if dist <= 9.0 and abs(dot) >= 0.80:
                        br["score"] += 9.0 * (1.0 if dot > 0 else -1.0)

            # CAD Inline pipe flow arrowheads (collinear with pipe, within 5.5 px)
            for ia in cues["inline_arrows"]:
                if min(x1, x2) - 8 <= ia["cx"] <= max(x1, x2) + 8 and min(y1, y2) - 8 <= ia["cy"] <= max(y1, y2) + 8:
                    dist, _, _, _ = pt_seg_proj(ia["cx"], ia["cy"], x1, y1, x2, y2)
                    dot = tx * ia["dx"] + ty * ia["dy"]
                    if dist <= 5.5 and abs(dot) >= 0.92:
                        br["score"] += 6.0 * (1.0 if dot > 0 else -1.0)

    # 3. Connected-component Potential Solver (propagates flow smoothly across T-junctions & un-arrowed elbows!)
    adj = defaultdict(list)
    for b_idx, br in enumerate(branches):
        adj[br["u"]].append((br["v"], b_idx, +1.0))
        adj[br["v"]].append((br["u"], b_idx, -1.0))

    visited_nodes = set()
    for start_n in range(len(nodes)):
        if start_n in visited_nodes or start_n not in adj:
            continue
        # BFS component
        comp_nodes = []
        comp_branches = set()
        q = [start_n]
        visited_nodes.add(start_n)
        while q:
            curr = q.pop()
            comp_nodes.append(curr)
            for nxt, b_idx, _ in adj[curr]:
                comp_branches.add(b_idx)
                if nxt not in visited_nodes:
                    visited_nodes.add(nxt)
                    q.append(nxt)

        # Check if component is bi-directional (has bidir node and no strong check-valve one-way override)
        has_bidir_anchor = any(n in node_bidir for n in comp_nodes)
        max_oneway = max((abs(branches[b]["score"]) for b in comp_branches), default=0.0)
        if cues["global_bidir"] or (has_bidir_anchor and max_oneway < 8.5 and all(abs(node_bias[n]) < 8.0 for n in comp_nodes)):
            for b in comp_branches:
                branches[b]["bidir"] = True
            continue

        # Iterative potential relaxation:
        # Potential phi[u] - phi[v] wants to match sign/strength of branch["score"], anchored by node_bias!
        phi = {n: node_bias[n] * 2.0 for n in comp_nodes}
        has_any_cue = any(abs(node_bias[n]) > 0.1 for n in comp_nodes) or any(abs(branches[b]["score"]) > 0.1 for b in comp_branches)

        if not has_any_cue:
            # Pure P&ID left-to-right / top-to-bottom process convention fallback when zero CAD arrows exist on a tiny isolated header
            for n in comp_nodes:
                nx, ny = nodes[n]
                phi[n] = -nx * 0.01 - ny * 0.002
        else:
            for _ in range(80):
                next_phi = {}
                for n in comp_nodes:
                    num = node_bias[n] * 1.8
                    den = abs(node_bias[n]) * 0.15 + 0.01
                    for nxt, b_idx, sign in adj[n]:
                        br = branches[b_idx]
                        # Conductivity inversely proportional to sqrt(len) + strong boost if branch has direct CAD arrow
                        cond = 1.0 / max(10.0, math.sqrt(br["len"]))
                        # Desired drop from n to nxt is sign * drift
                        drift = math.tanh(br["score"] / 5.0) * 3.5
                        w = cond * (1.0 + min(4.0, abs(br["score"]) * 0.5))
                        num += w * (phi[nxt] + sign * drift)
                        den += w
                    next_phi[n] = num / den
                phi = next_phi

        # Orient each branch from higher potential to lower potential, respecting strong direct CAD arrow scores!
        for b_idx in comp_branches:
            br = branches[b_idx]
            u, v = br["u"], br["v"]
            if abs(br["score"]) >= 5.5:
                forward = (br["score"] > 0)
            else:
                dphi = phi[u] - phi[v]
                if abs(dphi) > 1e-5:
                    forward = (dphi >= 0)
                else:
                    # Left-to-right tie-breaker
                    forward = (nodes[u][0] <= nodes[v][0])
            if not forward:
                br["u"], br["v"] = v, u
                br["pts"] = list(reversed(br["pts"]))

    # 4. Prune short un-cued dead-end instrument/valve stubs (< 34 px) so tiny gauge taps stay clean
    in_deg = defaultdict(int)
    out_deg = defaultdict(int)
    for br in branches:
        out_deg[br["u"]] += 1
        in_deg[br["v"]] += 1

    active_branches = []
    for br in branches:
        tot_u = in_deg[br["u"]] + out_deg[br["u"]]
        tot_v = in_deg[br["v"]] + out_deg[br["v"]]
        is_leaf_stub = (tot_u == 1 or tot_v == 1) and (tot_u + tot_v > 2)
        if is_leaf_stub and br["len"] < 34.0 and abs(br["score"]) < 1.0 and abs(node_bias[br["u"]]) < 1.0 and abs(node_bias[br["v"]]) < 1.0:
            continue
        if br["len"] < 16.0 and len(branches) > 1:
            continue
        active_branches.append(br)

    # 5. Merge consecutive degree-2 directed branches (u -> m -> w) into smooth continuous streamlines!
    used = [False] * len(active_branches)
    out_from = defaultdict(list)
    in_to = defaultdict(list)
    for idx_b, br in enumerate(active_branches):
        if not br["bidir"]:
            out_from[br["u"]].append(idx_b)
            in_to[br["v"]].append(idx_b)

    streamlines = []

    # First add bi-directional branches
    for idx_b, br in enumerate(active_branches):
        if br["bidir"]:
            used[idx_b] = True
            streamlines.append({
                "pts": [[round(p[0] / SVG_W, 4), round(p[1] / SVG_H, 4)] for p in br["pts"]],
                "bidir": True,
                "len_px": round(br["len"], 1),
            })

    # Merge one-way streamlines starting from non-(1-in, 1-out) nodes first, then any remaining cycles
    for pass_num in (0, 1):
        for idx_b, br in enumerate(active_branches):
            if used[idx_b]:
                continue
            u = br["u"]
            if pass_num == 0 and len(in_to[u]) == 1 and len(out_from[u]) == 1:
                continue
            used[idx_b] = True
            chain_pts = list(br["pts"])
            total_len = br["len"]
            curr_v = br["v"]
            while len(in_to[curr_v]) == 1 and len(out_from[curr_v]) == 1:
                nxt_idx = out_from[curr_v][0]
                if used[nxt_idx]:
                    break
                nxt_br = active_branches[nxt_idx]
                used[nxt_idx] = True
                # Stitch smoothly
                if math.hypot(chain_pts[-1][0] - nxt_br["pts"][0][0], chain_pts[-1][1] - nxt_br["pts"][0][1]) < 3.0:
                    chain_pts.extend(nxt_br["pts"][1:])
                else:
                    chain_pts.extend(nxt_br["pts"])
                total_len += nxt_br["len"]
                curr_v = nxt_br["v"]

            if total_len >= 20.0:
                streamlines.append({
                    "pts": [[round(p[0] / SVG_W, 4), round(p[1] / SVG_H, 4)] for p in chain_pts],
                    "bidir": False,
                    "len_px": round(total_len, 1),
                })

    return streamlines


def main():
    t0 = time.time()
    with open(INDEX_PATH, "r", encoding="utf-8") as f:
        index = json.load(f)
    doc = fitz.open(SUBSYS_PDF)

    flow_db = {}  # { sp_str: { subsys_code: [ {pts, bidir, len_px}, ... ] } }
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
            streams = solve_subsystem_flow_on_page(pipe_chains, loops, cues)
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
    print(f"  Continuous directed streamlines: {total_streams} (bi-directional: {total_bidir})")
    print(f"  Saved {OUT_FLOW_PATH} ({sz_kb:.1f} KB)")


if __name__ == "__main__":
    main()
