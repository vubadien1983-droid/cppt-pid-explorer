import os
import sys
import json
import time
import threading
import urllib.parse
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from collections import OrderedDict
import fitz

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(APP_DIR)
STATIC_DIR = os.path.join(BASE_DIR, "docs")
DATA_DIR = os.path.join(STATIC_DIR, "data")
INDEX_PATH = os.path.join(DATA_DIR, "pid_index.json")

HYDRO_PDF = os.path.join(BASE_DIR, "CPPT-PID MARKUP_UPDATE_Master05Oct26.pdf")
SUBSYS_PDF = os.path.join(BASE_DIR, "Process P&ID Native_2Jul26.pdf")


class LRUCache:
    def __init__(self, capacity=48):
        self.capacity = capacity
        self.cache = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key):
        with self.lock:
            if key not in self.cache:
                return None
            self.cache.move_to_end(key)
            return self.cache[key]

    def put(self, key, value):
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
            self.cache[key] = value
            while len(self.cache) > self.capacity:
                self.cache.popitem(last=False)

    def clear(self):
        with self.lock:
            self.cache.clear()


class PIDEngine:
    def __init__(self):
        self.lock = threading.Lock()
        self.doc_h = None
        self.doc_s = None
        self.index = None
        self.img_cache = LRUCache(capacity=40)
        self.reload()

    def reload(self):
        with self.lock:
            if not os.path.exists(INDEX_PATH):
                from indexer import build_index
                build_index()
            with open(INDEX_PATH, "r", encoding="utf-8") as f:
                self.index = json.load(f)
            if self.doc_h:
                self.doc_h.close()
            if self.doc_s:
                self.doc_s.close()
            self.doc_h = fitz.open(HYDRO_PDF)
            self.doc_s = fitz.open(SUBSYS_PDF)
            self.img_cache.clear()

    def _draw_subsystem_corridor_on_page(self, out_page, sub_page_info, sub_codes, existing_boxes=None):
        """Overlay Subsystem polylines (translucent wide corridor) + clean label pill onto a Hydrotest PDF page."""
        w, h = float(out_page.rect.width), float(out_page.rect.height)
        scale = w / 2384.0
        inv_mat = out_page.derotation_matrix
        existing_boxes = list(existing_boxes or [])

        for code in sub_codes:
            sdata = sub_page_info["subsystems"].get(code)
            if not sdata:
                continue
            rgb = tuple(c / 255.0 for c in sdata["rgb"])
            shape = out_page.new_shape()
            drawn_any = False

            for item in sdata.get("polys", []):
                t = item.get("t")
                if t in ("poly", "gon") and len(item.get("pts", [])) >= 2:
                    pts_disp = [fitz.Point(pt[0] * w, pt[1] * h) * inv_mat for pt in item["pts"]]
                    shape.draw_polyline(pts_disp)
                    drawn_any = True
                elif "box" in item:
                    bx = item["box"]
                    r_disp = fitz.Rect(bx[0] * w, bx[1] * h, bx[2] * w, bx[3] * h) * inv_mat
                    r_disp.normalize()
                    if t == "oval":
                        shape.draw_oval(r_disp)
                    else:
                        shape.draw_rect(r_disp)
                    drawn_any = True

            if drawn_any:
                shape.finish(
                    color=rgb,
                    fill=None,
                    width=11.0 * scale,
                    lineCap=1,
                    lineJoin=1,
                    stroke_opacity=0.34,
                )
                shape.commit(overlay=True)

            # Also draw clean Subsystem label tags in display space (using insert_textbox or FreeText annot)
            for lb in sdata.get("labels", []):
                bx = lb["box"]
                lx0, ly0, lx1, ly1 = bx[0] * w, bx[1] * h, bx[2] * w, bx[3] * h
                tag_w = max(lx1 - lx0, 86.0 * scale)
                tag_h = max(ly1 - ly0, 20.0 * scale)
                cand = fitz.Rect(lx0, ly0, lx0 + tag_w, ly0 + tag_h)
                # Shift slightly upwards if colliding with a Hydrotest TP label box
                for _ in range(3):
                    if any(cand.intersects(eb) for eb in existing_boxes):
                        cand = fitz.Rect(cand.x0, cand.y0 - 22.0 * scale, cand.x1, cand.y1 - 22.0 * scale)
                    else:
                        break
                existing_boxes.append(cand)

                # Draw crisp pill box + text via FreeText annotation or shape in upright orientation
                # FreeText annotation in PyMuPDF handles page rotation cleanly when added via add_freetext_annot!
                try:
                    sh2 = out_page.new_shape()
                    r_draw = cand * inv_mat
                    r_draw.normalize()
                    sh2.draw_rect(r_draw)
                    sh2.finish(
                        color=rgb,
                        fill=(0.86 + 0.14 * rgb[0], 0.86 + 0.14 * rgb[1], 0.86 + 0.14 * rgb[2]),
                        width=1.6 * scale,
                    )
                    sh2.insert_textbox(
                        r_draw,
                        code,
                        fontsize=9.5 * scale,
                        fontname="helv",
                        color=(0.08, 0.08, 0.08),
                        align=1,
                        rotate=out_page.rotation,
                    )
                    sh2.commit(overlay=True)
                except Exception:
                    pass

    def build_filtered_single_page(self, out_doc, mode, hydro_page, subsys_page, tps, subsystems, show_all_annots=False):
        """Append 1 selectively filtered real P&ID page into out_doc."""
        hp_str = str(hydro_page) if hydro_page else None
        sp_str = str(subsys_page) if subsys_page else None

        hp_info = self.index["hydro_pages"].get(hp_str) if hp_str else None
        sp_info = self.index["subsys_pages"].get(sp_str) if sp_str else None

        # Decide base PDF page to copy
        use_hydro_base = False
        if mode == "hydro":
            use_hydro_base = bool(hp_info)
        elif mode == "subsys":
            use_hydro_base = False if sp_info else bool(hp_info)
        else:  # mode == "both"
            # Prefer hydrotest base if hydro_page exists AND has matched TPs (or if subsys_page doesn't exist)
            has_matched_tps = bool(hp_info and any(tp in hp_info["tps"] for tp in tps))
            if hp_info and (has_matched_tps or not sp_info):
                use_hydro_base = True
            else:
                use_hydro_base = False

        if use_hydro_base and hp_info:
            p_idx = int(hydro_page) - 1
            out_doc.insert_pdf(self.doc_h, from_page=p_idx, to_page=p_idx)
            out_page = out_doc[-1]

            if not show_all_annots:
                keep_indices = set()
                tp_boxes = []
                if mode in ("hydro", "both"):
                    w, h = float(out_page.rect.width), float(out_page.rect.height)
                    for tp in tps:
                        tdata = hp_info["tps"].get(tp)
                        if tdata:
                            keep_indices.update(tdata["annot_indices"])
                            for lb in tdata.get("labels", []):
                                b = lb["box"]
                                tp_boxes.append(fitz.Rect(b[0] * w, b[1] * h, b[2] * w, b[3] * h))

                for idx, a in enumerate(list(out_page.annots() or [])):
                    if idx not in keep_indices:
                        out_page.delete_annot(a)

                # In "both" mode (or if subsys fallback on hydro-only drawing), overlay matched subsystems
                if mode == "both" and sp_info and subsystems:
                    matched_subs = [s for s in subsystems if s in sp_info["subsystems"]]
                    if matched_subs:
                        self._draw_subsystem_corridor_on_page(out_page, sp_info, matched_subs, tp_boxes)

        elif sp_info:
            p_idx = int(subsys_page) - 1
            out_doc.insert_pdf(self.doc_s, from_page=p_idx, to_page=p_idx)
            out_page = out_doc[-1]

            if show_all_annots:
                for a in list(out_page.annots() or []):
                    if a.type[1] == "Square" and a.colors.get("fill"):
                        out_page.delete_annot(a)
            else:
                keep_indices = set()
                if mode in ("subsys", "both"):
                    for s in subsystems:
                        sdata = sp_info["subsystems"].get(s)
                        if sdata:
                            keep_indices.update(sdata["annot_indices"])

                for idx, a in enumerate(list(out_page.annots() or [])):
                    if idx not in keep_indices:
                        out_page.delete_annot(a)

    def render_page_png(self, mode, hydro_page, subsys_page, tps, subsystems, scale=1.8, show_all=False):
        key = (mode, hydro_page, subsys_page, tuple(sorted(tps)), tuple(sorted(subsystems)), round(scale, 2), bool(show_all))
        cached = self.img_cache.get(key)
        if cached is not None:
            return cached

        with self.lock:
            tmp = fitz.open()
            try:
                self.build_filtered_single_page(tmp, mode, hydro_page, subsys_page, tps, subsystems, show_all_annots=show_all)
                if len(tmp) == 0:
                    return None
                page = tmp[0]
                # Cap scale on double-size A0 pages so memory stays snappy while still ~4800px wide
                eff_scale = scale
                if page.rect.width > 3000 and eff_scale > 1.5:
                    eff_scale = max(1.25, eff_scale * 0.6)
                pix = page.get_pixmap(matrix=fitz.Matrix(eff_scale, eff_scale), alpha=False)
                png_bytes = pix.tobytes("png")
            finally:
                tmp.close()

        self.img_cache.put(key, png_bytes)
        return png_bytes

    def export_filtered_pdf(self, pages_spec, mode, show_all=False):
        """Build a multi-page vector PDF containing ONLY the matched pages & searched highlights."""
        with self.lock:
            out_doc = fitz.open()
            try:
                toc = []
                for i, spec in enumerate(pages_spec):
                    self.build_filtered_single_page(
                        out_doc,
                        mode=mode,
                        hydro_page=spec.get("hydro_page"),
                        subsys_page=spec.get("subsys_page"),
                        tps=spec.get("tps", []),
                        subsystems=spec.get("subsystems", []),
                        show_all_annots=show_all,
                    )
                    dwg = spec.get("dwg") or f"Page {i + 1}"
                    toc.append([1, dwg, len(out_doc)])
                if toc:
                    out_doc.set_toc(toc)
                return out_doc.tobytes(garbage=3, deflate=True)
            finally:
                out_doc.close()

    def search_text_on_page(self, source, page_num, query):
        """Search equipment tags, line numbers, valves, instruments on the real P&ID page."""
        q = (query or "").strip()
        if not q:
            return []
        with self.lock:
            doc = self.doc_h if source == "hydro" else self.doc_s
            pno = int(page_num)
            if pno < 1 or pno > len(doc):
                return []
            page = doc[pno - 1]
            w, h = float(page.rect.width), float(page.rect.height)
            rot_mat = page.rotation_matrix
            rects = page.search_for(q)
            hits = []
            seen = set()
            for r in rects[:60]:
                rd = r * rot_mat
                rd.normalize()
                key = (round(rd.x0, 1), round(rd.y0, 1))
                if key in seen:
                    continue
                seen.add(key)
                cx, cy = (rd.x0 + rd.x1) / 2.0, (rd.y0 + rd.y1) / 2.0
                from indexer import compute_grid_zone
                hits.append({
                    "box": [round(rd.x0 / w, 5), round(rd.y0 / h, 5), round(rd.x1 / w, 5), round(rd.y1 / h, 5)],
                    "zone": compute_grid_zone(cx, cy, w, h),
                })
            return hits


ENGINE = None


class PIDRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=STATIC_DIR, **kwargs)

    def log_message(self, fmt, *args):
        # Quiet concise logging
        pass

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/api/index":
            return self._send_json(ENGINE.index)

        if path == "/api/render":
            mode = qs.get("mode", ["both"])[0]
            hp = qs.get("hp", [None])[0]
            sp = qs.get("sp", [None])[0]
            tps = [x for x in qs.get("tps", [""])[0].split(",") if x]
            subs = [x for x in qs.get("subs", [""])[0].split(",") if x]
            scale = float(qs.get("scale", ["1.8"])[0])
            scale = max(0.8, min(3.5, scale))
            show_all = qs.get("all", ["0"])[0] == "1"

            png = ENGINE.render_page_png(
                mode=mode,
                hydro_page=int(hp) if hp and hp.isdigit() else None,
                subsys_page=int(sp) if sp and sp.isdigit() else None,
                tps=tps,
                subsystems=subs,
                scale=scale,
                show_all=show_all,
            )
            if png is None:
                self.send_error(404, "Page not found")
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", "private, max-age=300")
            self.end_headers()
            self.wfile.write(png)
            return

        if path == "/api/page_search":
            source = qs.get("source", ["hydro"])[0]
            page = qs.get("page", ["1"])[0]
            q = qs.get("q", [""])[0]
            hits = ENGINE.search_text_on_page(source, page, q)
            return self._send_json({"hits": hits})

        return super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = {}

        if parsed.path == "/api/export_pdf":
            mode = payload.get("mode", "both")
            pages_spec = payload.get("pages", [])
            show_all = bool(payload.get("show_all", False))
            label = re.sub(r'[^A-Za-z0-9_-]+', '_', payload.get("title", "PID_Filtered"))[:60]
            pdf_bytes = ENGINE.export_filtered_pdf(pages_spec, mode=mode, show_all=show_all)
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Disposition", f'inline; filename="{label}.pdf"')
            self.send_header("Content-Length", str(len(pdf_bytes)))
            self.end_headers()
            self.wfile.write(pdf_bytes)
            return

        if parsed.path == "/api/reindex":
            from indexer import build_index
            build_index()
            ENGINE.reload()
            return self._send_json({"ok": True, "meta": ENGINE.index["meta"]})

        self.send_error(404, "Unknown endpoint")


import re


def main():
    global ENGINE
    os.makedirs(STATIC_DIR, exist_ok=True)
    port = int(os.environ.get("PID_PORT", "8765"))
    host = os.environ.get("PID_HOST", "0.0.0.0")
    print("Loading P&ID Index & PDF Engine...")
    ENGINE = PIDEngine()
    meta = ENGINE.index["meta"]
    print(f"Loaded: {meta['unique_drawings']} drawings | {meta['unique_subsystems']} subsystems | {meta['unique_tps']} hydrotest packages")
    server = ThreadingHTTPServer((host, port), PIDRequestHandler)
    url = f"http://127.0.0.1:{port}"
    print(f"\n>>> P&ID Markup Viewer running at: {url} <<<\n")
    if "--no-browser" not in sys.argv:
        import webbrowser
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.server_close()


if __name__ == "__main__":
    main()
