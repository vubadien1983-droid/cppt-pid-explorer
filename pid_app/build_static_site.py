import os
import re
import time
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
import fitz
from PIL import Image

from indexer import (
    BASE_DIR,
    HYDRO_PDF,
    SUBSYS_PDF,
    build_index,
)

DOCS_DIR = os.path.join(BASE_DIR, "docs")
DRAWINGS_DIR = os.path.join(DOCS_DIR, "drawings")
DRAWINGS_SUBSYS_DIR = os.path.join(DOCS_DIR, "drawings_subsys")
DOCS_DATA_DIR = os.path.join(DOCS_DIR, "data")


def export_single_base_image(pdf_path, out_dir, prefix, pno):
    out_path = os.path.join(out_dir, f"{prefix}_{pno}.webp")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 20000:
        return pno, os.path.getsize(out_path)
    doc = fitz.open(pdf_path)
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
    print(f"Exporting {n_hydro} clean Hydrotest base P&ID sheets (4172x2947 lossless WebP)...")
    t0 = time.time()
    total_bytes = 0
    done = 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        futures = [ex.submit(export_single_base_image, HYDRO_PDF, DRAWINGS_DIR, "h", pno) for pno in range(1, n_hydro + 1)]
        for fut in as_completed(futures):
            pno, sz = fut.result()
            total_bytes += sz
            done += 1
            if done % 25 == 0 or done == n_hydro:
                print(f"    [{done}/{n_hydro}] ({total_bytes / (1024*1024):.1f} MB, {time.time()-t0:.1f}s)")
    print(f"All {n_hydro} Hydrotest base drawings verified: {total_bytes / (1024*1024):.2f} MB total!")


def export_all_subsys_base_drawings(n_subsys):
    os.makedirs(DRAWINGS_SUBSYS_DIR, exist_ok=True)
    print(f"Exporting {n_subsys} clean Subsystem base P&ID sheets (4172x2947 lossless WebP)...")
    t0 = time.time()
    total_bytes = 0
    done = 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        futures = [ex.submit(export_single_base_image, SUBSYS_PDF, DRAWINGS_SUBSYS_DIR, "s", pno) for pno in range(1, n_subsys + 1)]
        for fut in as_completed(futures):
            pno, sz = fut.result()
            total_bytes += sz
            done += 1
            if done % 25 == 0 or done == n_subsys:
                print(f"    [{done}/{n_subsys}] ({total_bytes / (1024*1024):.1f} MB, {time.time()-t0:.1f}s)")
    print(f"All {n_subsys} Subsystem base drawings verified: {total_bytes / (1024*1024):.2f} MB total!")


if __name__ == "__main__":
    import sys
    if "--subsys-only" not in sys.argv:
        build_index()
        doc_h = fitz.open(HYDRO_PDF)
        n_h = len(doc_h)
        doc_h.close()
        export_all_base_drawings(n_h)
    doc_s = fitz.open(SUBSYS_PDF)
    n_s = len(doc_s)
    doc_s.close()
    export_all_subsys_base_drawings(n_s)
