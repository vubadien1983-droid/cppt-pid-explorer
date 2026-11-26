import os
import re
import io
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict, Counter
import fitz
from PIL import Image

from indexer import (
    BASE_DIR,
    HYDRO_PDF,
    SUBSYS_PDF,
    SUBSYS_CODE_RE,
    TP_CODE_RE,
    extract_page_header,
    parse_page_annotations,
    extract_subsystem_stamp_dictionary,
    score_textbox_to_pipe,
    poly_dist,
    color_dist,
    rgb_to_hex,
    compute_grid_zone,
    union_bbox,
    norm_box,
    normalize_tp_code,
    pt_seg_dist,
)

DOCS_DIR = os.path.join(BASE_DIR, "docs")
DRAWINGS_DIR = os.path.join(DOCS_DIR, "drawings")
DOCS_DATA_DIR = os.path.join(DOCS_DIR, "data")
APP_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def serialize_annot_geom(p, w, h):
    """Serialize a pipe or limit annotation into compact normalized vector geometry for SVG."""
    entry = {
        "c": rgb_to_hex(p["stroke"]) if p["stroke"] else "#e11d48",
    }
    if p["fill"]:
        entry["f"] = rgb_to_hex(p["fill"])
    if p["width"] > 0:
        entry["w"] = round(p["width"], 1)
    if p["dashes"]:
        entry["d"] = [round(x, 1) for x in p["dashes"]]

    if p["pts"] and len(p["pts"]) >= 2:
        entry["t"] = "gon" if p["type"] == "Polygon" else "poly"
        entry["pts"] = [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in p["pts"]]
    else:
        entry["t"] = "oval" if p["type"] == "Circle" else "rect"
        entry["box"] = [round(x, 4) for x in norm_box(p["rect"], w, h)]
    return entry


def extract_full_vector_index():
    t0 = time.time()
    os.makedirs(DOCS_DATA_DIR, exist_ok=True)
    os.makedirs(APP_DATA_DIR, exist_ok=True)

    doc_s = fitz.open(SUBSYS_PDF)
    doc_h = fitz.open(HYDRO_PDF)

    print("1/4 Extracting Subsystem Stamp dictionary...")
    stamp_dict = extract_subsystem_stamp_dictionary(doc_s)

    print(f"2/4 Extracting Subsystem vector markups ({len(doc_s)} pages)...")
    subsys_pages = {}
    dwg_to_subsys_pages = defaultdict(list)
    subsys_catalog = defaultdict(lambda: {"desc": "", "hex": "#e26c40", "rgb": [226, 108, 64], "pages": [], "tps": set()})

    for code, meta in stamp_dict.items():
        if meta.get("desc"):
            subsys_catalog[code]["desc"] = meta["desc"]
        if meta.get("rgb"):
            subsys_catalog[code]["rgb"] = list(meta["rgb"])
            subsys_catalog[code]["hex"] = rgb_to_hex(meta["rgb"])

    import heapq
    for idx in range(len(doc_s)):
        p = doc_s[idx]
        pno = idx + 1
        w, h = float(p.rect.width), float(p.rect.height)
        scale = w / 2384.0
        dwg, title = extract_page_header(p)
        items = parse_page_annotations(p)

        # Match subsystem page and capture full vector geometry (pipes + limits + labels)
        labels, pipes, red_limits = [], [], []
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

        codes_on_page = sorted(set(lb["code"] for lb in labels))
        code_to_rgb = {}
        for code in codes_on_page:
            s_info = stamp_dict.get(code)
            if s_info and s_info["rgb"]:
                s_rgb = s_info["rgb"]
                mp = [pp for pp in pipes if color_dist(pp["stroke"], s_rgb) <= 12]
                if mp:
                    code_to_rgb[code] = Counter(pp["stroke"] for pp in mp).most_common(1)[0][0]
                    continue
            votes = Counter()
            for lb in labels:
                if lb["code"] != code:
                    continue
                scored = sorted(((score_textbox_to_pipe(lb, pp)[0], pp) for pp in pipes), key=lambda x: x[0])
                if scored:
                    votes[scored[0][1]["stroke"]] += 1.0 / max(2.0, scored[0][0])
            if votes:
                code_to_rgb[code] = votes.most_common(1)[0][0]

        matched_sub = {}
        for code in codes_on_page:
            code_labels = [lb for lb in labels if lb["code"] == code]
            rgb = code_to_rgb.get(code)
            annot_idxs = set(lb["idx"] for lb in code_labels)
            matched_pipes = []
            if rgb:
                cand_pipes = [pp for pp in pipes if color_dist(pp["stroke"], rgb) <= 10]
                competing = [o for o, orgb in code_to_rgb.items() if o != code and orgb and color_dist(orgb, rgb) <= 10]
                if not competing:
                    matched_pipes = cand_pipes
                else:
                    rel_labels = [lb for lb in labels if lb["code"] in ([code] + competing)]
                    n_c = len(cand_pipes)
                    adj = defaultdict(list)
                    for a_i in range(n_c):
                        for b_i in range(a_i + 1, n_c):
                            d = poly_dist(cand_pipes[a_i], cand_pipes[b_i], cutoff=24.0 * scale)
                            if d <= 20.0 * scale:
                                adj[a_i].append((b_i, max(1.0, d)))
                                adj[b_i].append((a_i, max(1.0, d)))
                    dist_map = [999999.0] * n_c
                    owner_map = [None] * n_c
                    pq = []
                    for lb in rel_labels:
                        bi, bsc = None, 9999.0
                        for ip, pp in enumerate(cand_pipes):
                            sc, _ = score_textbox_to_pipe(lb, pp)
                            if sc < bsc:
                                bsc, bi = sc, ip
                        if bi is not None and bsc < dist_map[bi]:
                            dist_map[bi] = bsc
                            owner_map[bi] = lb["code"]
                            heapq.heappush(pq, (bsc, bi, lb["code"]))
                    while pq:
                        cd, u, c_own = heapq.heappop(pq)
                        if cd > dist_map[u]:
                            continue
                        plen = sum(math.hypot(s[2] - s[0], s[3] - s[1]) for s in cand_pipes[u]["segs"]) * 0.05
                        for v, we in adj[u]:
                            nd = cd + we + plen
                            if nd < dist_map[v]:
                                dist_map[v] = nd
                                owner_map[v] = c_own
                                heapq.heappush(pq, (nd, v, c_own))
                    matched_pipes = [cand_pipes[ip] for ip in range(n_c) if owner_map[ip] == code]

            for pp in matched_pipes:
                annot_idxs.add(pp["idx"])

            matched_limits = []
            for rl in red_limits:
                if max(rl["rect"][2] - rl["rect"][0], rl["rect"][3] - rl["rect"][1]) < 80.0 * scale:
                    if any(poly_dist(rl, mp, cutoff=15.0 * scale) <= 12.0 * scale for mp in matched_pipes):
                        annot_idxs.add(rl["idx"])
                        matched_limits.append(rl)

            all_boxes = [lb["rect"] for lb in code_labels] + [pp["rect"] for pp in matched_pipes]
            label_infos = []
            for lb in code_labels:
                lr = lb["rect"]
                lcx, lcy = (lr[0] + lr[2]) / 2.0, (lr[1] + lr[3]) / 2.0
                label_infos.append({
                    "box": [round(x, 4) for x in norm_box(lr, w, h)],
                    "zone": compute_grid_zone(lcx, lcy, w, h),
                    "vert": (lr[3] - lr[1]) > (lr[2] - lr[0]) * 1.5,
                })

            s_meta = stamp_dict.get(code, {})
            final_rgb = rgb or s_meta.get("rgb") or (226, 108, 64)
            matched_sub[code] = {
                "annot_indices": sorted(annot_idxs),
                "rgb": list(final_rgb),
                "hex": rgb_to_hex(final_rgb),
                "labels": label_infos,
                "full_bbox": [round(x, 4) for x in norm_box(union_bbox(all_boxes), w, h)],
                "polys": [serialize_annot_geom(pp, w, h) for pp in matched_pipes],
                "limits": [serialize_annot_geom(rl, w, h) for rl in matched_limits],
            }

            entry = subsys_catalog[code]
            if not entry["desc"] and code in stamp_dict:
                entry["desc"] = stamp_dict[code].get("desc", "")
            if entry["hex"] == "#e26c40" and code not in stamp_dict:
                entry["rgb"] = list(final_rgb)
                entry["hex"] = rgb_to_hex(final_rgb)
            entry["pages"].append({
                "page": pno,
                "dwg": dwg,
                "zones": sorted(set(l["zone"] for l in label_infos)),
            })

        subsys_pages[str(pno)] = {
            "page": pno,
            "dwg": dwg,
            "title": title,
            "w": round(w, 1),
            "h": round(h, 1),
            "rot": p.rotation,
            "subsystems": matched_sub,
        }
        if dwg:
            dwg_to_subsys_pages[dwg].append(pno)

    print(f"3/4 Extracting Hydrotest vector markups & equipment tags ({len(doc_h)} pages)...")
    hydro_pages = {}
    dwg_to_hydro_pages = defaultdict(list)
    tp_catalog = defaultdict(lambda: {"subsys": None, "hex": "#e11d48", "rgb": [225, 29, 72], "pages": []})
    page_tags = {}
    TAG_WORD_RE = re.compile(r'^[A-Z0-9"-]{3,28}$')

    for idx in range(len(doc_h)):
        p = doc_h[idx]
        pno = idx + 1
        w, h = float(p.rect.width), float(p.rect.height)
        scale = w / 2384.0
        dwg, title = extract_page_header(p)
        items = parse_page_annotations(p)

        # Extract compact equipment/valve/line words on this page for client-side search
        rot_mat = p.rotation_matrix
        words = p.get_text("words")
        tag_list = []
        seen_tw = set()
        for wd in words:
            txt = wd[4].strip()
            if len(txt) < 3 or len(txt) > 30:
                continue
            tu = txt.upper()
            if not any(ch.isdigit() for ch in tu):
                continue
            if not TAG_WORD_RE.match(tu):
                continue
            rw = fitz.Rect(wd[0], wd[1], wd[2], wd[3]) * rot_mat
            rw.normalize()
            key = (tu, round(rw.x0 / w, 3), round(rw.y0 / h, 3))
            if key in seen_tw:
                continue
            seen_tw.add(key)
            tag_list.append([
                tu,
                round(rw.x0 / w, 4),
                round(rw.y0 / h, 4),
                round(rw.x1 / w, 4),
                round(rw.y1 / h, 4),
            ])
        page_tags[str(pno)] = tag_list

        # Match hydrotest page with full vector geometry
        labels, pipes, limits = [], [], []
        for it in items:
            c = it["content"].strip()
            if it["type"] == "FreeText":
                for line in c.splitlines():
                    lc = line.strip()
                    if TP_CODE_RE.match(lc):
                        tp_code, subsys = normalize_tp_code(lc)
                        labels.append({**it, "code": tp_code, "subsys": subsys})
                        break
            elif it["type"] in ("PolyLine", "Line", "Polygon", "Circle"):
                if c.startswith("Reviewer:"):
                    continue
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

        matched_tps = {}
        if labels:
            n_pipes = len(pipes)
            label_anchors = []
            for lb in labels:
                bi, bsc, bpt = None, 9999.0, None
                for ip, pp in enumerate(pipes):
                    sc, apt = score_textbox_to_pipe(lb, pp)
                    if sc < bsc:
                        bsc, bi, bpt = sc, ip, apt
                label_anchors.append((lb, bi, bsc, bpt))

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
                    d = poly_dist(pi, pj, cutoff=24.0 * scale)
                    if d <= 22.0 * scale:
                        spade_pen = 500.0 if crosses_spade(pi, pj) else 0.0
                        we = max(1.0, d) + spade_pen
                        adj[i].append((j, we))
                        adj[j].append((i, we))

            dist_map = [999999.0] * n_pipes
            owner_map = [None] * n_pipes
            pq = []
            for lb, bi, bsc, _ in label_anchors:
                if bi is not None and bsc <= 85.0 * scale:
                    if bsc < dist_map[bi]:
                        dist_map[bi] = bsc
                        owner_map[bi] = lb["code"]
                        heapq.heappush(pq, (bsc, bi, lb["code"]))

            while pq:
                cd, u, c_own = heapq.heappop(pq)
                if cd > dist_map[u]:
                    continue
                slen = sum(math.hypot(s[2] - s[0], s[3] - s[1]) for s in pipes[u]["segs"]) * 0.08
                for v, we in adj[u]:
                    nd = cd + we + slen
                    if nd < dist_map[v]:
                        dist_map[v] = nd
                        owner_map[v] = c_own
                        heapq.heappush(pq, (nd, v, c_own))

            style_to_tps = defaultdict(set)
            for ip, own in enumerate(owner_map):
                if own:
                    style_to_tps[(pipes[ip]["stroke"], bool(pipes[ip]["dashes"]))].add(own)
            for ip in range(n_pipes):
                if owner_map[ip] is None:
                    sk = (pipes[ip]["stroke"], bool(pipes[ip]["dashes"]))
                    owners = style_to_tps.get(sk)
                    if not owners:
                        co = set()
                        for (s_rgb, s_dash), tset in style_to_tps.items():
                            if s_dash == sk[1] and color_dist(s_rgb, sk[0]) <= 10:
                                co |= tset
                        owners = co
                    if owners and len(owners) == 1:
                        owner_map[ip] = next(iter(owners))

            codes_on_page = sorted(set(lb["code"] for lb in labels))
            for code in codes_on_page:
                code_labels = [lb for lb in labels if lb["code"] == code]
                subsys = code_labels[0]["subsys"]
                mpipes = [pipes[ip] for ip in range(n_pipes) if owner_map[ip] == code]
                if not mpipes:
                    for lb, bi, bsc, _ in label_anchors:
                        if lb["code"] == code and bi is not None and bsc <= 90.0 * scale:
                            mpipes.append(pipes[bi])

                annot_idxs = set(lb["idx"] for lb in code_labels)
                for pp in mpipes:
                    annot_idxs.add(pp["idx"])

                mlimits = []
                for lm in limits:
                    lm_size = max(lm["rect"][2] - lm["rect"][0], lm["rect"][3] - lm["rect"][1])
                    if lm_size <= 260.0 * scale:
                        if any(poly_dist(lm, mp, cutoff=14.0 * scale) <= 12.0 * scale for mp in mpipes):
                            annot_idxs.add(lm["idx"])
                            mlimits.append(lm)
                    else:
                        if any(poly_dist(lm, mp, cutoff=8.0 * scale) <= 6.0 * scale for mp in mpipes):
                            annot_idxs.add(lm["idx"])
                            mlimits.append(lm)

                rgb = Counter(pp["stroke"] for pp in mpipes).most_common(1)[0][0] if mpipes else (225, 29, 72)
                all_boxes = [lb["rect"] for lb in code_labels] + [pp["rect"] for pp in mpipes]
                label_infos = []
                for lb in code_labels:
                    lr = lb["rect"]
                    lcx, lcy = (lr[0] + lr[2]) / 2.0, (lr[1] + lr[3]) / 2.0
                    l_entry = {
                        "box": [round(x, 4) for x in norm_box(lr, w, h)],
                        "zone": compute_grid_zone(lcx, lcy, w, h),
                        "vert": (lr[3] - lr[1]) > (lr[2] - lr[0]) * 1.5,
                    }
                    if lb["subj"] == "Callout" and lb["pts"] and len(lb["pts"]) >= 2:
                        l_entry["leader"] = [[round(pt[0] / w, 4), round(pt[1] / h, 4)] for pt in lb["pts"]]
                    label_infos.append(l_entry)

                matched_tps[code] = {
                    "subsys": subsys,
                    "annot_indices": sorted(annot_idxs),
                    "rgb": list(rgb),
                    "hex": rgb_to_hex(rgb),
                    "labels": label_infos,
                    "full_bbox": [round(x, 4) for x in norm_box(union_bbox(all_boxes), w, h)],
                    "polys": [serialize_annot_geom(pp, w, h) for pp in mpipes],
                    "limits": [serialize_annot_geom(lm, w, h) for lm in mlimits],
                }

                t_cat = tp_catalog[code]
                t_cat["subsys"] = subsys
                t_cat["rgb"] = list(rgb)
                t_cat["hex"] = rgb_to_hex(rgb)
                t_cat["pages"].append({
                    "page": pno,
                    "dwg": dwg,
                    "zones": sorted(set(l["zone"] for l in label_infos)),
                })
                if subsys:
                    subsys_catalog[subsys]["tps"].add(code)

        hydro_pages[str(pno)] = {
            "page": pno,
            "dwg": dwg,
            "title": title,
            "w": round(w, 1),
            "h": round(h, 1),
            "rot": p.rotation,
            "tps": matched_tps,
        }
        if dwg:
            dwg_to_hydro_pages[dwg].append(pno)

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

    for target_dir in (DOCS_DATA_DIR, APP_DATA_DIR):
        with open(os.path.join(target_dir, "pid_index.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))

    with open(os.path.join(DOCS_DATA_DIR, "page_tags.json"), "w", encoding="utf-8") as f:
        json.dump(page_tags, f, ensure_ascii=False, separators=(",", ":"))

    n_hydro = len(doc_h)
    doc_s.close()
    doc_h.close()
    print(f"    Vector index & page_tags saved in {time.time() - t0:.1f}s!")
    return n_hydro


def export_single_base_image(pno):
    out_path = os.path.join(DRAWINGS_DIR, f"h_{pno}.webp")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 20000:
        return pno, os.path.getsize(out_path)
    doc = fitz.open(HYDRO_PDF)
    try:
        page = doc[pno - 1]
        scale = 0.88 if page.rect.width > 3000 else 1.75
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), annots=False, alpha=False)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        im_q = im.quantize(colors=12).convert("RGB")
        im_q.save(out_path, format="WEBP", lossless=True, method=2)
        return pno, os.path.getsize(out_path)
    finally:
        doc.close()


def export_all_base_drawings(n_hydro):
    os.makedirs(DRAWINGS_DIR, exist_ok=True)
    print(f"4/4 Exporting {n_hydro} clean base P&ID sheets (4172x2947 lossless WebP)...")
    t0 = time.time()
    total_bytes = 0
    done = 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        futures = [ex.submit(export_single_base_image, pno) for pno in range(1, n_hydro + 1)]
        for fut in as_completed(futures):
            pno, sz = fut.result()
            total_bytes += sz
            done += 1
            if done % 25 == 0 or done == n_hydro:
                print(f"    [{done}/{n_hydro}] exported ({total_bytes / (1024*1024):.1f} MB so far, {time.time()-t0:.1f}s)")
    print(f"All {n_hydro} drawings exported: {total_bytes / (1024*1024):.2f} MB total!")


if __name__ == "__main__":
    n = extract_full_vector_index()
    export_all_base_drawings(n)
