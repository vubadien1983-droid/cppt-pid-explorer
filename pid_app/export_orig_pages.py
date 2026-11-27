import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import fitz
from PIL import Image

BASE_DIR = r"c:\Users\DIEN\Desktop\PID"
HYDRO_PDF = os.path.join(BASE_DIR, "CPPT-PID MARKUP_UPDATE_Master05Oct26.pdf")
SUBSYS_PDF = os.path.join(BASE_DIR, "Process P&ID Native_2Jul26.pdf")
ORIG_H_DIR = os.path.join(BASE_DIR, "docs", "orig_hydro")
ORIG_S_DIR = os.path.join(BASE_DIR, "docs", "orig_subsys")


def is_stray_review_fill_box(page, annot, is_subsys_pdf):
    """
    Detect accidental filled Rectangle (Square) review boxes left in the native PDF
    (e.g., Do Cao Thang's neon-green / dark-blue filled boxes on Subsys pages 38, 68, 134, 135, 136
    covering up to 25% of the P&ID sheet). Legitimate Subsystem markup never uses filled Square boxes.
    """
    atype = annot.type[1]
    fill = annot.colors.get("fill")
    if not fill:
        return False
    if is_subsys_pdf and atype == "Square":
        return True
    area_ratio = (annot.rect.width * annot.rect.height) / max(1.0, page.rect.width * page.rect.height)
    if atype == "Square" and area_ratio > 0.02:
        return True
    return False


def render_orig_page(pdf_path, out_dir, prefix, pno, force=False):
    out_path = os.path.join(out_dir, f"{prefix}_{pno}.webp")
    if not force and os.path.exists(out_path) and os.path.getsize(out_path) > 20000:
        return pno, os.path.getsize(out_path)
    is_subsys_pdf = (prefix == "s")
    doc = fitz.open(pdf_path)
    try:
        page = doc[pno - 1]
        for a in list(page.annots() or []):
            if is_stray_review_fill_box(page, a, is_subsys_pdf):
                page.delete_annot(a)
        scale = 0.75 if page.rect.width > 3000 else 1.5
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), annots=True, alpha=False)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        im_q = im.quantize(colors=64).convert("RGB")
        im_q.save(out_path, format="WEBP", lossless=True, method=2)
        return pno, os.path.getsize(out_path)
    finally:
        doc.close()


def main():
    os.makedirs(ORIG_H_DIR, exist_ok=True)
    os.makedirs(ORIG_S_DIR, exist_ok=True)

    doc_h = fitz.open(HYDRO_PDF)
    n_h = len(doc_h)
    doc_h.close()

    doc_s = fitz.open(SUBSYS_PDF)
    n_s = len(doc_s)
    doc_s.close()

    t0 = time.time()
    tasks = []
    for pno in range(1, n_h + 1):
        tasks.append((HYDRO_PDF, ORIG_H_DIR, "h", pno))
    for pno in range(1, n_s + 1):
        tasks.append((SUBSYS_PDF, ORIG_S_DIR, "s", pno))

    print(f"Exporting {len(tasks)} original marked-up pages (189 Hydrotest + 158 Subsystem)...")
    total_bytes = 0
    done = 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(render_orig_page, *t) for t in tasks]
        for f in as_completed(futs):
            _, sz = f.result()
            total_bytes += sz
            done += 1
            if done % 50 == 0 or done == len(tasks):
                print(f"  [{done}/{len(tasks)}] ({total_bytes / (1024*1024):.1f} MB, {time.time() - t0:.1f}s)")
    print(f"Done! Total size: {total_bytes / (1024*1024):.2f} MB in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
