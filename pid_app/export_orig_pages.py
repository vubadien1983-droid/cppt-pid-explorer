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


def render_orig_page(pdf_path, out_dir, prefix, pno):
    out_path = os.path.join(out_dir, f"{prefix}_{pno}.webp")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 20000:
        return pno, os.path.getsize(out_path)
    doc = fitz.open(pdf_path)
    try:
        page = doc[pno - 1]
        scale = 0.75 if page.rect.width > 3000 else 1.5
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), annots=True, alpha=False)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        im_q = im.quantize(colors=32).convert("RGB")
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
