import os
import re
import json
import math
from collections import defaultdict, Counter
import fitz

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HYDRO_PDF = os.path.join(BASE_DIR, "CPPT-PID MARKUP_UPDATE_Master05Oct26.pdf")
SUBSYS_PDF = os.path.join(BASE_DIR, "Process P&ID Native_2Jul26.pdf")
DOCS_DATA_DIR = os.path.join(BASE_DIR, "docs", "data")
INDEX_PATH = os.path.join(DOCS_DATA_DIR, "pid_index.json")
DOSSIERS_PATH = os.path.join(DOCS_DATA_DIR, "subsys_dossiers.json")
TAGS_PATH = os.path.join(DOCS_DATA_DIR, "page_tags.json")

# Official fallback descriptions for the 29 subsystems that had no Stamp legend text
FALLBACK_SUBSYS_DESC = {
    "CPB1-80-04": "Firewater Supply Connection Line (Bridge CPP to LQ)",
    "CPPT-13-05": "Turbo Expander Compressor No.1 Auxiliaries & Lube Oil / Seal Gas System (Train 1)",
    "CPPT-23-05": "Turbo Expander Compressor No.2 Auxiliaries & Lube Oil / Seal Gas System (Train 2)",
    "CPPT-36-05": "Produced Water Injection Pump Discharge & Overboard / AQWA Disposal Piping",
    "CPPT-42-03": "Flare Ignition & Flame Front Generator Package",
    "CPPT-47-05": "Closed Drain Caisson & Submersible Recovery System",
    "CPPT-49-01": "CPP Office Building Sanitary & Cold Potable Water Supply",
    "CPPT-49-02": "CPP Office Building Hot Water & HVAC Utility Piping",
    "CPPT-50-01": "Instrument Air Filter & Dual-Tower Desiccant Dryer Package",
    "CPPT-50-02": "Instrument Air Main Distribution Header (Platform-Wide)",
    "CPPT-50-05": "Instrument Air Receiver (V-5001) & Pressure Regulation System",
    "CPPT-52-01": "Membrane Nitrogen Generator Package (LP Nitrogen Production)",
    "CPPT-52-02": "Nitrogen Buffer Receiver (V-5201) & LP Nitrogen Distribution Header",
    "CPPT-52-03": "HP Nitrogen Booster Compressor & High-Pressure Receiver Package",
    "CPPT-52-05": "Nitrogen Purging & Compressor Dry Gas Seal Back-up Distribution",
    "CPPT-55-02": "Sewage Treatment Unit (STU) Aeration & Vent System",
    "CPPT-55-03": "Sewage Treatment Unit (STU) Treated Effluent Disposal",
    "CPPT-60-01": "Main Gas Turbine Generator A (PK-6001) Fuel, Air & Utility System",
    "CPPT-60-02": "Main Gas Turbine Generator B (PK-6002) Fuel, Air & Utility System",
    "CPPT-60-03": "Main Gas Turbine Generator C (PK-6003) Fuel, Air & Utility System",
    "CPPT-80-02": "Diesel Firewater Pump Package & Jump-Over Supply",
    "CPPT-80-03": "Firewater Ring Main Header — Cellar Deck & Sub-Cellar Deck",
    "CPPT-80-04": "Firewater Ring Main Header — Main Deck, Weather Deck & Bridge Tie-ins",
    "CPPT-82-01": "Firewater Deluge System — Cellar Deck Fire Zone 1",
    "CPPT-82-02": "Firewater Deluge System — Cellar Deck Fire Zone 2",
    "CPPT-82-03": "Firewater Deluge System — Cellar Deck Fire Zone 3A",
    "CPPT-82-04": "Firewater Deluge System — Cellar Deck Fire Zone 3B",
    "CPPT-82-05": "Firewater Deluge System — Cellar Deck Fire Zone 4A",
    "CPPT-82-06": "Firewater Deluge System — Cellar Deck Fire Zone 4B",
    "CPPT-82-07": "Firewater Deluge System — Mezzanine Deck Fire Zone 5",
    "CPPT-82-08": "Firewater Deluge System — Main Deck Fire Zone 6A",
    "CPPT-82-09": "Firewater Deluge System — Main Deck Fire Zone 6B",
    "CPPT-82-10": "Firewater Deluge System — Main Deck Fire Zone 6C",
    "CPPT-82-11": "Firewater Deluge System — Weather Deck Fire Zone 7",
    "CPPT-82-12": "Firewater Deluge System — Sub-Cellar Deck Fire Zone 8",
}

FLUID_CODE_MAP = {
    "G": "Khí công nghệ / Khí thương phẩm (Process / Sales Gas)",
    "PG": "Khí công nghệ (Process Gas)",
    "FG": "Khí nhiên liệu (Fuel Gas)",
    "UG": "Khí tiện ích (Utility Gas)",
    "IG": "Khí đánh lửa Flare (Ignition Gas)",
    "SG": "Khí chèn khô máy nén (Seal Gas)",
    "C": "Condensate (Hydrocarbon lỏng)",
    "PC": "Process Condensate",
    "PW": "Nước vỉa khai thác (Produced Water)",
    "WI": "Nước bơm ép vỉa (Water Injection)",
    "JW": "Nước xối rửa cát (Jetting Water)",
    "OW": "Nước nhiễm dầu (Oily Water)",
    "AI": "Khí điều khiển (Instrument Air)",
    "AU": "Khí tiện ích (Utility Air)",
    "N": "Khí Nitơ (Nitrogen)",
    "AV": "Xả khí ra khí quyển (Atmospheric Vent)",
    "VF": "Xả khí ra Flare (Flare Vent)",
    "VH": "Góp xả áp cao HP Flare (HP Flare Header)",
    "VL": "Góp xả áp thấp LP Flare (LP Flare Header)",
    "DF": "Nhiên liệu dầu Diesel (Diesel Fuel)",
    "LO": "Dầu bôi trơn (Lube Oil)",
    "SO": "Dầu chèn (Seal Oil)",
    "HO": "Dầu tải nhiệt Therminol (Hot Oil / Heating Medium)",
    "HF": "Dầu thủy lực (Hydraulic Fluid)",
    "RO": "Dầu thu hồi (Recovered Oil)",
    "EG": "Triethylene Glycol (TEG hấp thụ ẩm)",
    "TEG": "Triethylene Glycol (TEG)",
    "CI": "Hóa phẩm bơm ép (Chemical Injection)",
    "SH": "Hóa phẩm Sodium Hypochlorite",
    "SW": "Nước biển (Seawater)",
    "FW": "Nước cứu hỏa (Firewater)",
    "UW": "Nước kỹ thuật / dịch vụ (Service / Utility Water)",
    "DW": "Nước sinh hoạt (Potable / Drinking Water)",
    "WW": "Nước rửa sàn / thiết bị (Washdown Water)",
    "HW": "Nước nóng (Hot Water)",
    "BW": "Nước thải sinh hoạt (Black & Grey Water)",
    "DC": "Thu gom xả kín (Closed Drain)",
    "DP": "Xả kín có áp (Pressurized Closed Drain)",
    "DG": "Xả hở tự chảy (Open Gravity Drain)",
    "TR": "Ống nối thiết bị đo / Trim (Equipment Trim)",
}

PIPING_CLASS_MAP = {
    "B2": "ASME Class 150# — Carbon Steel (CS + CA 3.0mm), tiện ích & áp suất thấp",
    "B1": "ASME Class 150# — Carbon Steel (Không ăn mòn / Tiện ích)",
    "BS1": "ASME Class 150# — Stainless Steel SS316L (Chống ăn mòn)",
    "BS2": "ASME Class 150# — Stainless Steel SS316L (Môi trường chua / hóa chất)",
    "C4": "ASME Class 300# — Carbon Steel (CS + CA 3.0mm), khí/lỏng áp suất trung bình",
    "C4N": "ASME Class 300# — Carbon Steel NACE MR0175 (Kháng H2S/CO2)",
    "C6L": "ASME Class 300# — Low-Temp Carbon Steel (LTCS -46°C) + NACE",
    "CS2": "ASME Class 300# — Stainless Steel SS316L",
    "D4": "ASME Class 600# — Carbon Steel (CS + CA 3.0mm), công nghệ áp suất cao",
    "D4N": "ASME Class 600# — Carbon Steel NACE MR0175",
    "D6L": "ASME Class 600# — Low-Temp Carbon Steel (LTCS -46°C)",
    "DS2": "ASME Class 600# — Stainless Steel SS316L",
    "E4": "ASME Class 900# — Carbon Steel áp suất cao (Pipeline / Compression)",
    "F4": "ASME Class 1500# — Carbon Steel áp suất rất cao",
    "JS2": "ASME Class 2500#/1500# — Stainless Steel SS316L (Hóa phẩm / Thủy lực)",
    "A10": "ASME Class 150# — CuNi 90/10 hoặc GRE/FRP (Chuyên dụng Nước biển & Cứu hỏa)",
}

BUBBLE_PREFIXES = {
    # Safety & Relief
    "PSV", "TSV", "PSE", "PCV", "LCV", "FCV", "TCV", "PDV",
    # Shutdown & Blowdown
    "SDV", "BDV", "ESDV", "XV", "SSV", "MOV", "AOV", "UV", "HV",
    # Transmitters & Indicators & Controllers
    "PIT", "LIT", "FIT", "TIT", "PDT", "AIT",
    "PIC", "LIC", "FIC", "TIC", "PDIC", "HIC",
    "PI", "LI", "FI", "TI", "PDI",
    "PG", "LG", "TG", "FG",
    # Alarms & Trips
    "PAH", "PAL", "PAHH", "PALL",
    "LAH", "LAL", "LAHH", "LALL",
    "TAH", "TAL", "TAHH", "TALL",
    "FAH", "FAL", "FAHH", "FALL",
    "PDIAH", "PDAHH",
    # Relays / Solenoids / Elements
    "PY", "LY", "FY", "TY", "SDY", "BDY", "XY",
    "FE", "TE", "AE", "AT", "RO", "FO", "SPKY",
}

LINE_NO_RE = re.compile(r'\b((?:\d+(?:\s*\d+/\d+)?|\d+/\d+)"-([A-Z]{1,4})-\d{4,6}-([A-Z0-9-]+))\b')
MANUAL_VALVE_RE = re.compile(r'\b(VB|VC|VGL|VCH|VBF|VDB|VPL|VN|VND|VPR)-\d{4,6}[A-Z]?\b')
INLINE_TAG_RE = re.compile(
    r'\b(PSV|TSV|PSE|SDV|BDV|ESDV|XV|SSV|PCV|LCV|FCV|TCV|PDV|MOV|'
    r'PIT|LIT|FIT|TIT|PDT|PIC|LIC|FIC|TIC|PI|LI|FI|TI|PDI|PG|LG|TG|FG|'
    r'PALL|PAHH|PAH|PAL|LALL|LAHH|LAH|LAL|TALL|TAHH|FALL|FAHH|'
    r'PY|LY|FY|TY|SDY|FE|TE|RO|SPKY)-\d{3,5}[A-Z0-9/]*\b'
)
EQ_TAG_RE = re.compile(r'^([VPECTKRFH]|PK|TK|CR|FIL|WHRU|AD|ST)-\d{3,4}[A-Z0-9/]*$')
DWG_RE = re.compile(r'\bPQ-[A-Z0-9]+-[A-Z0-9]+-[A-Z0-9]+-[A-Z0-9]+-\d{4,5}(?:-\d{2})?\b')
NUM_BUBBLE_RE = re.compile(r'^\d{4,5}[A-Z0-9]{0,3}$')


def pt_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if dx == 0.0 and dy == 0.0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def min_dist_to_segments(cx, cy, segs):
    if not segs:
        return 9999.0
    best = 9999.0
    for x1, y1, x2, y2 in segs:
        d = pt_seg_dist(cx, cy, x1, y1, x2, y2)
        if d < best:
            best = d
            if best < 5.0:
                return best
    return best


def geom_list_to_display_segs(geom_list, w, h):
    segs = []
    for g in geom_list:
        if "pts" in g and len(g["pts"]) >= 2:
            pts = g["pts"]
            for k in range(len(pts) - 1):
                segs.append((pts[k][0] * w, pts[k][1] * h, pts[k + 1][0] * w, pts[k + 1][1] * h))
        elif "box" in g:
            b = g["box"]
            x0, y0, x1, y1 = b[0] * w, b[1] * h, b[2] * w, b[3] * h
            segs.append((x0, y0, x1, y0))
            segs.append((x1, y0, x1, y1))
            segs.append((x1, y1, x0, y1))
            segs.append((x0, y1, x0, y0))
    return segs


def analyze_single_page(page):
    """Extract all equipment header blocks, canvas equipment tags, line numbers, bubbles, manual valves, and off-page connectors on a page."""
    w, h = float(page.rect.width), float(page.rect.height)
    scale = w / 2384.0
    rot_mat = page.rotation_matrix

    # 1. Words in upright display coordinates
    raw_words = page.get_text("words")
    words = []
    for wd in raw_words:
        txt = wd[4].strip()
        if not txt:
            continue
        r = fitz.Rect(wd[0], wd[1], wd[2], wd[3]) * rot_mat
        r.normalize()
        words.append((r.x0, r.y0, r.x1, r.y1, txt, (r.x0 + r.x1) / 2.0, (r.y0 + r.y1) / 2.0))

    # 2. Dict lines in upright display coordinates
    d = page.get_text("dict")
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
            text_lines.append((r.x0, r.y0, r.x1, r.y1, t, (r.x0 + r.x1) / 2.0, (r.y0 + r.y1) / 2.0))

    # A) Extract Equipment Header Blocks (top/bottom bands)
    eq_headers = {}
    for x0, y0, x1, y1, t, cx, cy in text_lines:
        if y0 < h * 0.24 or y0 > h * 0.74:
            tok = t.split()[0].strip(".,:()") if t.split() else ""
            if EQ_TAG_RE.match(tok) and len(t) < 38:
                # Gather lines in this header column
                col = []
                for ox0, oy0, ox1, oy1, ot, ocx, ocy in text_lines:
                    if abs(ox0 - x0) < 155 * scale and -4 * scale <= (oy0 - y0) <= 130 * scale:
                        if "PQPOC" in ot.upper() or "SIGNATURE" in ot.upper() or "APPROVAL" in ot.upper():
                            continue
                        col.append((round(oy0, 1), round(ox0, 1), ot))
                col.sort()
                merged = []
                for cy_i, cx_i, ct in col:
                    if merged and abs(cy_i - merged[-1][0]) < 4.5 * scale:
                        merged[-1] = (merged[-1][0], merged[-1][1], merged[-1][2] + " " + ct)
                    else:
                        merged.append((cy_i, cx_i, ct))
                clean_lines = [m[2].strip() for m in merged if len(m[2].strip()) > 1]
                if len(clean_lines) >= 2:
                    name = clean_lines[1] if len(clean_lines) > 1 else ""
                    specs = [ln for ln in clean_lines[2:] if any(k in ln.upper() for k in ("SIZE", "DESIGN", "OPER", "MOC", "CAP", "DUTY", "TRIM", "TYPE", "POWER", "HEAD", "FLOW", "CONFIG", "BARG", "MM", "KW"))]
                    if not specs:
                        specs = clean_lines[2:6]
                    if tok not in eq_headers or len(specs) > len(eq_headers[tok]["specs"]):
                        eq_headers[tok] = {
                            "tag": tok,
                            "name": name,
                            "specs": specs[:6],
                            "box": [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)],
                            "cx": cx,
                            "cy": cy,
                        }

    # B) Canvas Equipment Tags (inside drawing area 0.14*h < cy < 0.86*h)
    canvas_eq_positions = defaultdict(list)
    for x0, y0, x1, y1, t, cx, cy in words:
        tu = t.upper().strip("(),.")
        if EQ_TAG_RE.match(tu):
            canvas_eq_positions[tu].append((cx, cy, [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)]))

    # C) Pipe Line Numbers
    pipe_lines = []
    for x0, y0, x1, y1, t, cx, cy in text_lines:
        for m in LINE_NO_RE.finditer(t):
            full_ln, fcode, pclass = m.group(1), m.group(2), m.group(3)
            sz = full_ln.split('"-')[0] + '"'
            pipe_lines.append({
                "line_no": full_ln,
                "size": sz,
                "fluid_code": fcode,
                "fluid_name": FLUID_CODE_MAP.get(fcode, fcode),
                "spec_class": pclass,
                "cx": cx,
                "cy": cy,
                "box": [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)],
            })

    # D) Paired Instrument & Valve Bubbles + Inline Tags + Manual Valves
    bubbles = []
    for x0, y0, x1, y1, t, cx, cy in words:
        tu = t.upper().strip("(),.")
        if tu in BUBBLE_PREFIXES:
            best_n, best_d = None, 999.0
            for wx0, wy0, wx1, wy1, wt, wcx, wcy in words:
                wtu = wt.upper().strip("(),.")
                if NUM_BUBBLE_RE.match(wtu):
                    if abs(wcx - cx) < 20 * scale and 3 * scale <= (wcy - cy) <= 26 * scale:
                        dist = math.hypot(wcx - cx, wcy - cy)
                        if dist < best_d:
                            best_d = dist
                            best_n = (wtu, min(x0, wx0), min(y0, wy0), max(x1, wx1), max(y1, wy1))
            if best_n:
                tag_full = f"{tu}-{best_n[0]}"
                bx0, by0, bx1, by1 = best_n[1], best_n[2], best_n[3], best_n[4]
                bcx, bcy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
                # Look for nearby setpoint / note (e.g. "SET AT 14 BARG", "CLOSE", "FO", "FC", "LO", "LC")
                notes = []
                for lx0, ly0, lx1, ly1, lt, lcx, lcy in text_lines:
                    if math.hypot(lcx - bcx, lcy - bcy) < 62 * scale:
                        ltu = lt.upper()
                        if any(k in ltu for k in ("SET AT", "BARG", "CLOSE", "OPEN", "FIRE", "FAIL", "MIN.", "NORM")):
                            if len(lt) < 42 and not DWG_RE.search(lt):
                                notes.append(lt)
                bubbles.append({
                    "tag": tag_full,
                    "prefix": tu,
                    "note": " | ".join(dict.fromkeys(notes))[:70],
                    "cx": bcx,
                    "cy": bcy,
                    "box": [round(bx0 / w, 4), round(by0 / h, 4), round(bx1 / w, 4), round(by1 / h, 4)],
                })

    # Also check hyphenated inline tags & manual valves
    manual_valves = []
    for x0, y0, x1, y1, t, cx, cy in text_lines:
        for m in MANUAL_VALVE_RE.finditer(t):
            vtag = m.group(0)
            manual_valves.append({
                "tag": vtag,
                "prefix": vtag.split("-")[0],
                "cx": cx,
                "cy": cy,
                "box": [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)],
            })
        for m in INLINE_TAG_RE.finditer(t):
            itag = m.group(0)
            pref = itag.split("-")[0]
            bubbles.append({
                "tag": itag,
                "prefix": pref,
                "note": "",
                "cx": cx,
                "cy": cy,
                "box": [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)],
            })

    # E) Off-page Connectors (drawing references outside title block)
    offpage = []
    for x0, y0, x1, y1, t, cx, cy in text_lines:
        # Exclude bottom-right title block and top-left drawing header
        if (x0 > w * 0.70 and y0 > h * 0.82) or (x0 < w * 0.16 and y0 < h * 0.07):
            continue
        for m in DWG_RE.finditer(t):
            ref_dwg = m.group(0)
            # Find adjacent FROM / TO description lines within dx < 130, dy < 48
            desc_parts = []
            direction = "TIE-IN"
            for ox0, oy0, ox1, oy1, ot, ocx, ocy in text_lines:
                if abs(ocx - cx) < 125 * scale and abs(ocy - cy) < 46 * scale:
                    if DWG_RE.search(ot) or LINE_NO_RE.search(ot):
                        continue
                    otu = ot.upper()
                    if len(ot) > 3 and not NUM_BUBBLE_RE.match(otu):
                        desc_parts.append((round(oy0, 1), ot))
                        if "FROM " in otu or otu.startswith("FROM"):
                            direction = "FROM"
                        elif "TO " in otu or otu.startswith("TO"):
                            direction = "TO"
            desc_parts.sort()
            desc_str = " ".join(dict.fromkeys(x[1] for x in desc_parts))[:90]
            offpage.append({
                "target_dwg": ref_dwg,
                "dir": direction,
                "desc": desc_str or "Đấu nối liên bản vẽ (Off-page Connector)",
                "cx": cx,
                "cy": cy,
                "box": [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)],
            })

    return {
        "w": w,
        "h": h,
        "scale": scale,
        "eq_headers": eq_headers,
        "canvas_eq_positions": canvas_eq_positions,
        "pipe_lines": pipe_lines,
        "bubbles": bubbles,
        "manual_valves": manual_valves,
        "offpage": offpage,
    }


SYSTEM_GROUP_INFO = {
    "04": ("Hệ thống 04 — Trạm Nguồn Thủy lực (Hydraulic Power Unit - HPU)", "Hệ thống cung cấp năng lượng dầu thủy lực áp suất cao để điều khiển đóng/mở các van an toàn bề mặt, van ESDV/SSV đầu giếng và cụm van tuyến ống (TUTU)."),
    "10": ("Hệ thống 10 — Bình Tách Đầu Vào Nhánh 1 (Inlet Separation Train 1)", "Tiếp nhận dòng hỗn hợp đa pha (Khí - Condensate - Nước vỉa) từ cụm Manifold đầu vào, thực hiện tách sơ cấp 3 pha ở áp suất cao (~34.5 barg) để dẫn khí sang máy nén, condensate sang tháp ổn định và nước vỉa sang hệ xử lý nước."),
    "11": ("Hệ thống 11 — Máy Nén Khí Khai Thác & Tuyến Ống Nhánh 1 (Production & Pipeline Compressor Train 1)", "Tăng áp dòng khí khai thác sau bình tách đầu vào và nén khí thương phẩm lên áp suất xuất khí đường ống biển (Export Pipeline), dẫn động bằng Tua-bin khí kèm hệ thống dầu bôi trơn (Lube Oil), chèn khí khô (Dry Gas Seal) và làm mát."),
    "12": ("Hệ thống 12 — Tháp Hấp Thụ Khử Ẩm Khí Bằng TEG & Tái Sinh Glycol Nhánh 1 (Glycol Dehydration & Regeneration Train 1)", "Khử hơi nước trong dòng khí ẩm bằng dung dịch Triethylene Glycol (TEG) đậm đặc trong tháp tiếp xúc (Contactor) để hạ điểm sương nước của khí, ngăn ngừa tạo hydrat và ăn mòn đường ống, đồng thời chưng cất tái sinh TEG nghèo."),
    "13": ("Hệ thống 13 — Cụm Giãn Nở Khí Lạnh & Máy Nén Tăng Áp Nhánh 1 (Turbo Expander / Recompressor Train 1)", "Hạ sâu nhiệt độ dòng khí khô qua quá trình giãn nở đẳng entropi trong Turbo-Expander (hiệu ứng Joule-Thomson & sinh công) để tách thu hồi tối đa phần hydrocarbon nặng (Condensate/LPG) và kiểm soát điểm sương hydrocarbon trước khi nén trả lại bằng Booster Compressor."),
    "14": ("Hệ thống 14 — Cụm Khử Thủy Ngân Nhánh 1 (Mercury Removal Unit - MRU Train 1)", "Loại bỏ hàm lượng vết thủy ngân nguyên tố trong dòng khí khai thác qua lớp vật liệu hấp phụ hóa học (Sulfur-impregnated / Metal Sulfide bed) nhằm bảo vệ thiết bị trao đổi nhiệt hợp kim nhôm và đáp ứng tiêu chuẩn khí thương phẩm."),
    "15": ("Hệ thống 15 — Đường Hút & Đường Đẩy Máy Nén Xuất Khí Nhánh 1 (Pipeline Compressor Suction & Discharge Train 1)", "Làm mát, tách lỏng bảo vệ đầu hút, nén cao áp và kiểm soát chống sặc (Anti-surge) dòng khí thương phẩm nhánh 1 trước khi đưa vào cụm đo đếm xuất khí (Sales Gas Metering)."),
    "20": ("Hệ thống 20 — Bình Tách Đầu Vào Nhánh 2 (Inlet Separation Train 2)", "Nhánh công nghệ song song (Train 2 - 50% công suất) tiếp nhận hỗn hợp sản phẩm giếng khai thác để giảm tốc, giảm chấn dòng nút lỏng (Slugging service) và phân tách 3 pha Khí / Condensate / Nước vỉa."),
    "21": ("Hệ thống 21 — Máy Nén Khí Khai Thác & Tuyến Ống Nhánh 2 (Production & Pipeline Compressor Train 2)", "Cụm máy nén khí chính nhánh 2 dẫn động bằng Tua-bin khí cùng hệ thống phụ trợ dầu bôi trơn, làm mát và bảng điều khiển UCP, đảm bảo 2×50% công suất nén khí toàn giàn CPP."),
    "22": ("Hệ thống 22 — Khử Ẩm Khí Bằng TEG & Tái Sinh Glycol Nhánh 2 (Glycol Dehydration & Regeneration Train 2)", "Hệ thống tháp hấp thụ ẩm bằng Triethylene Glycol (TEG) và lò đun tái sinh TEG bằng dầu nóng (Hot Oil) cho nhánh công nghệ khí số 2."),
    "23": ("Hệ thống 23 — Cụm Giãn Nở Khí Lạnh Turbo-Expander Nhánh 2 (Turbo Expander Package Train 2)", "Hệ thống làm lạnh tách lỏng điểm sương hydrocarbon và nén hồi áp bằng Turbo-Expander / Booster Compressor đồng trục cho nhánh khí số 2."),
    "24": ("Hệ thống 24 — Cụm Khử Thủy Ngân Nhánh 2 (Mercury Removal Unit - MRU Train 2)", "Tháp hấp phụ cố định loại bỏ thủy ngân trong dòng khí nhánh 2 để đạt quy chuẩn xuất khí đường ống và ngăn giòn kim loại."),
    "25": ("Hệ thống 25 — Đường Hút & Đường Đẩy Máy Nén Xuất Khí Nhánh 2 (Pipeline Compressor Suction & Discharge Train 2)", "Hệ thống bình tách đầu hút (Suction Scrubber), làm mát sau nén (Aftercooler) và vòng điều khiển chống sặc (Anti-Surge Loop) của máy nén xuất khí nhánh 2."),
    "30": ("Hệ thống 30 — Cụm Máy Nén Thu Hồi Khí Bay Hơi (Vapour Recovery Compressor - VRU Package)", "Thu gom và nén hồi lưu các dòng khí flash áp suất thấp từ tháp ổn định Condensate, bình tách 3 pha áp thấp và hệ thống xử lý nước để đưa quay lại quy trình chính, giảm thiểu đốt bỏ ra Flare."),
    "31": ("Hệ thống 31 — Trạm Đo Đếm & Phân Tích Khí Thương Phẩm (Sales Gas Custody Transfer Metering & Analyzer)", "Đo đếm lưu lượng thương mại độ chính xác cao bằng lưu lượng kế siêu âm (Ultrasonic Flow Meters) kết hợp nhà phân tích sắc ký khí trực tuyến (Gas Chromatograph, H2O/H2S/HC Dewpoint, Mercury Analyzer) trước khi xuất khí vào đường ống biển."),
    "32": ("Hệ thống 32 — Cụm Tiếp Nhận Đường Ống Nội Mỏ, Buồng Nhận Thoi & Manifold Đầu Vào (Inlet Risers, Pig Receivers & Inlet Manifold)", "Điểm tiếp nhận sản phẩm khai thác từ các giàn đầu giếng vệ tinh (KLWA, CVWA, AQWA & Future WHPs) qua Riser, buồng nhận thoi làm sạch đường ống (Pig Receiver) và gom phân phối vào 2 nhánh bình tách đầu vào."),
    "33": ("Hệ thống 33 — Buồng Phóng Thoi & Tuyến Ống Xuất Khí / Xuất Condensate (Sales Gas & Condensate Pig Launchers & Export Risers)", "Điểm xuất sản phẩm cuối cùng của giàn CPP: nhận khí thương phẩm từ trạm đo đếm và Condensate đã ổn định để đưa qua buồng phóng thoi (Pig Launcher), van cách ly khẩn cấp dưới biển (SSIV/ESDV) vào tuyến ống xuất sản phẩm."),
    "34": ("Hệ thống 34 — Phân Tách 3 Pha & Tháp Ổn Định Condensate (Three-Phase Separation & Condensate Stabilization)", "Gia nhiệt, giảm áp phân tách nước vỉa và chưng cất tách bỏ các cấu tử khí nhẹ dễ bay hơi (C1–C4) trong tháp ổn định (Condensate Stabilizer Column) có đun đáy bằng dầu nóng (Hot Oil Reboiler) nhằm kiểm soát áp suất hơi bão hòa RVP/TVP của Condensate xuất tàu/đường ống."),
    "35": ("Hệ thống 35 — Bơm Vận Chuyển & Xuất Condensate (Condensate Transfer & Export Pumps)", "Bơm tăng áp dòng Condensate đã ổn định và làm mát để xuất sang đường ống hoặc pha trộn xuất cùng dòng sản phẩm theo chế độ vận hành của giàn."),
    "36": ("Hệ thống 36 — Xử Lý Nước Vỉa Khai Thác, Tách Cát/Dầu & Bơm Ép Vỉa (Produced Water Treatment, Desanding, Deoiling & Water Injection)", "Xử lý toàn diện nước vỉa tách ra từ các bình tách: rửa và tách cát (Desander / Jetting Water), tách dầu bằng Hydrocyclone (Deoiler), khử khí hòa tan (Produced Water Degasser Drum) và tăng áp bằng bơm Booster / Water Injection Pump để bơm ép trả lại vỉa hoặc xả đạt chuẩn môi trường (<30–40 ppm dầu)."),
    "37": ("Hệ thống 37 — Tuyến Ống Cấp Nước Bơm Ép Vỉa Sang Giàn Đầu Giếng (Water Injection Supply to AQWA)", "Vận chuyển nước vỉa đã qua xử lý và tăng áp từ giàn CPP qua cầu nối (Bridge CPB2) sang giàn đầu giếng AQWA để bơm ép vào giếng xử lý."),
    "38": ("Hệ thống 38 — Xử Lý & Phân Phối Khí Nhiên Liệu (Fuel Gas Conditioning Package & Distribution)", "Lấy khí sạch đã khử ẩm, điều chỉnh áp suất, lọc tách bụi/lỏng siêu tinh và gia nhiệt quá nhiệt (Superheating trên điểm sương >20–25°C) để cấp nhiên liệu an toàn, ổn định cho các Tua-bin máy nén khí chính, Tua-bin máy phát điện (GTG) và hệ đánh lửa Flare."),
    "40": ("Hệ thống 40 — Cấp & Phân Phối Khí Tiện Ích / Khí Đánh Lửa (Utility Gas, Blanket Gas & Flare Pilot/Ignition Gas)", "Cung cấp khí khô áp suất thấp làm khí phủ bảo vệ bồn bể (Blanketing/Purging gas), khí dẫn động và khí duy trì ngọn lửa mồi (Pilot/Ignition gas) liên tục cho tháp đuốc HP/LP Flare."),
    "42": ("Hệ thống 42 — Hệ Thống Đuốc Xả Khí Áp Suất Cao (HP Flare Collection Header, KO Drum & Flare Tip)", "Hệ thống an toàn sống còn thu gom toàn bộ dòng xả từ van an toàn (PSV), van xả áp khẩn cấp (BDV) và van điều áp xả của các hệ thống cao áp trên giàn dẫn về Bình tách lỏng đuốc cao áp (HP Flare KO Drum) và đốt an toàn tại đầu đuốc HP Flare Tip, kèm bơm thu hồi lỏng."),
    "43": ("Hệ thống 43 — Hệ Thống Đuốc Xả Khí Áp Suất Thấp (LP Flare Collection Header, KO Drum & Flare Tip)", "Thu gom các dòng khí xả áp suất thấp từ bình tách 3 pha, hệ thống xử lý nước, bồn chứa và xả kín dẫn về Bình tách lỏng đuốc áp thấp (LP Flare KO Drum) rồi đốt an toàn tại đầu đuốc LP Flare Tip, tránh hiện tượng chèn ngược áp từ tuyến HP."),
    "45": ("Hệ thống 45 — Thu Gom Xả Hở Không Nguy Hiểm (Non-Hazardous Open Drains Collection)", "Thu gom nước mưa, nước rửa sàn và xả đáy từ các khu vực tiện ích không chứa hydrocarbon (Non-hazardous areas) qua các phễu thu có bẫy nước chống cháy lan (Water Seal) dẫn về ống Caisson xử lý."),
    "47": ("Hệ thống 47 — Hệ Thống Thu Gom Xả Kín LP / MP / HP & Bình Thu Hồi (Closed Drain Collection Headers, Drum & Caisson)", "Thu gom kín hoàn toàn (không tiếp xúc khí quyển) các dòng xả đáy thiết bị chứa hydrocarbon từ 3 cấp áp suất (LP, MP, HP Closed Drain Headers) về Bình chứa xả kín (Closed Drain Drum) để tách khí đưa về LP Flare và dùng bơm bơm dầu thu hồi quay lại quy trình."),
    "48": ("Hệ thống 48 — Thu Gom Xả Hở Khu Vực Nguy Hiểm & Bơm Caisson (Hazardous Open Drains Collection & Caisson Pump)", "Thu gom nước rửa sàn, khay hứng rò rỉ (Drip pans) tại các khu vực công nghệ có nguy cơ nhiễm dầu/hydrocarbon qua hệ thống phễu có Seal Pot tách biệt từng vùng cháy dẫn về ống Open Drain Caisson (tách váng dầu tự nhiên và bơm thu hồi dầu về quy trình)."),
    "49": ("Hệ thống 49 — Cấp Nước & Tiện Ích Tòa Nhà Văn Phòng Giàn CPP (CPP Office Building Water & HVAC Utilities)", "Cung cấp nước sinh hoạt lạnh, nước nóng và kết nối tiện ích phục vụ khu vực phòng điều khiển / văn phòng vận hành trên giàn CPP."),
    "50": ("Hệ thống 50 — Sấy Khô, Tích Trữ & Phân Phối Khí Điều Khiển (Instrument Air Dryer, Receiver V-5001 & Distribution)", "Sấy khô khí nén bằng tháp hấp phụ hạt hút ẩm (đạt điểm sương áp suất ≤ -40°C), tích trữ trong Bình tích khí điều khiển (V-5001) và phân phối qua các trạm điều áp PCV tới toàn bộ van điều khiển, van đóng ngắt an toàn (ESDV/SDV/BDV) và tủ điều khiển trên giàn."),
    "51": ("Hệ thống 51 — Cụm Máy Nén Khí, Bình Tích & Phân Phối Khí Tiện Ích (Air Compressors, Utility Air Receiver V-5101 & Distribution)", "Gồm 3 cụm máy nén khí trục vít (Air Compressor No.1/2/3 điều khiển phối hợp qua Master Control Panel), cung cấp nguồn khí nén tổng cho cả hệ thống Khí tiện ích (V-5101: cấp khí chạy bơm màng, dụng cụ khí nén, trạm lấy mẫu, tạo Nitơ) và hệ thống Khí điều khiển (V-5001, luôn được ưu tiên bảo vệ bằng van SDV khi áp suất tụt)."),
    "52": ("Hệ thống 52 — Sản Xuất, Tích Trữ & Phân Phối Khí Nitơ (Nitrogen Generator, Booster, Receiver & Purging Distribution)", "Tách khí Nitơ độ tinh khiết cao (95–99%) từ khí nén bằng công nghệ màng lọc (Membrane N2 Generator), tích trữ ở bình LP/HP N2 Receiver để cấp khí làm trơ/đuổi khí (Purging) thiết bị, khí phủ bồn dầu nóng/hóa chất và nguồn dự phòng cho chèn khí khô (Dry Gas Seal) máy nén."),
    "53": ("Hệ thống 53 — Tồn Trữ, Pha Chế & Bơm Ép Hóa Phẩm (Chemical Storage, Injection Packages & Hypochlorite System)", "Hệ thống bồn chứa và cụm bơm định lượng áp suất cao bơm các hóa phẩm chuyên dụng vào dòng công nghệ: TEG bổ sung, Chất ức chế ăn mòn pha khí/lỏng (Corrosion Inhibitor), Chất phá nhũ thuận/nghịch (Demulsifier), Chất chống tạo bọt (Antifoam), Chất trợ lắng (Flocculant) và hệ điện phân nước biển tạo Sodium Hypochlorite chống hà sinh học."),
    "54": ("Hệ thống 54 — Tiếp Nhận, Lọc Ly Tâm, Bồn Chứa & Phân Phối Dầu Diesel (Diesel Fuel Storage, Centrifuge & Distribution)", "Tiếp nhận dầu Diesel từ tàu dịch vụ qua trạm lọc/đo đếm, chứa trong 2 bồn lớn (West/East Bulk Storage Tanks), lọc tách nước/cặn bằng máy ly tâm (Diesel Centrifuge) và dùng bơm phân phối tới các hộ tiêu thụ thiết yếu: Bơm cứu hỏa Diesel, Máy phát điện khẩn cấp, Cần cẩu giàn và nhiên liệu dự phòng."),
    "55": ("Hệ thống 55 — Thu Gom & Xử Lý Nước Thải Sinh Hoạt (Black & Grey Water Collection & Sewage Treatment Unit)", "Thu gom nước thải sinh hoạt (Black & Grey water), sục khí phân hủy sinh học và khử trùng trong cụm Sewage Treatment Unit (STU) trước khi xả xuống biển đạt chuẩn MARPOL."),
    "56": ("Hệ thống 56 — Thu Hồi Nhiệt Khói Thải & Tuần Hoàn Dầu Tải Nhiệt (WHRU & Hot Oil / Therminol Heating Medium System)", "Tận dụng nhiệt lượng khói thải từ Tua-bin khí qua Thiết bị thu hồi nhiệt thải (WHRU No.1 & No.2) để gia nhiệt dầu tải nhiệt Therminol trong vòng tuần hoàn kín (gồm Bồn chứa, Bình giãn nở phủ N2, Bơm tuần hoàn, Trim Cooler, Header cấp & hồi), cung cấp nhiệt cho Tháp ổn định Condensate, Lò tái sinh TEG và Gia nhiệt khí nhiên liệu."),
    "57": ("Hệ thống 57 — Phân Phối Nước Kỹ Thuật / Nước Dịch Vụ (Service / Utility Water Distribution)", "Phân phối nguồn nước kỹ thuật (nhận từ giàn nhà ở LQ qua cầu nối CPB1) tới các điểm pha hóa chất, làm mát, súc rửa thiết bị và bổ sung nước công nghiệp trên giàn CPP."),
    "58": ("Hệ thống 58 — Bồn Chứa, Bơm Tăng Áp & Phân Phối Nước Sinh Hoạt / Nước Rửa Sàn / Rửa Tua-bin (Potable Water, Washdown Water & Turbine Wash Water)", "Tích trữ và duy trì áp suất mạng lưới Nước sinh hoạt (Potable Water cấp cho vòi tắm/rửa mắt khẩn cấp Safety Showers & Eyewash, nhà văn phòng), Nước rửa sàn (Washdown Water) và Nước khử khoáng siêu sạch (Demineralized Turbine Wash Water) để rửa cánh máy nén Tua-bin khí."),
    "60": ("Hệ thống 60 — Cụm Máy Phát Điện Tua-bin Khí Chính A / B / C (Main Gas Turbine Generators PK-6001 / PK-6002 / PK-6003)", "Trái tim nguồn điện toàn tổ hợp giàn CPP (3 tổ máy GTG): tiếp nhận khí nhiên liệu áp suất cao (và dầu Diesel dự phòng), khí nén khởi động, khí điều khiển, nước rửa tua-bin và hệ thống xả/thông gió để phát điện liên tục cho toàn bộ phụ tải công nghệ trên giàn."),
    "80": ("Hệ thống 80 — Bơm Cứu Hỏa Diesel & Mạng Đường Ống Vòng Nước Cứu Hỏa (Diesel Firewater Pumps & Firewater Ring Main)", "Hệ thống an toàn PCCC cốt lõi: bơm nước biển bằng cụm Bơm cứu hỏa dẫn động động cơ Diesel độc lập, duy trì áp suất liên tục trên mạng đường ống vòng (Firewater Ring Main) tại Cellar Deck, Main Deck, Weather Deck và đấu nối liên thông sang cầu dẫn LQ (CPB1) và giàn đầu giếng AQWA (CPB2)."),
    "82": ("Hệ thống 82 — Hệ Thống Van Tràn Ngập & Màn Nước Chữa Cháy Theo Vùng (Firewater Deluge System — Fire Zones 1 to 8)", "Các cụm van Deluge điều khiển tự động từ hệ thống F&G (Fire & Gas) phân bố cho 8 phân vùng chống cháy (Cellar Deck FZ 1–4B, Mezzanine FZ 5, Main Deck FZ 6A–6C, Weather Deck FZ 7, Sub-Cellar FZ 8), phun sương làm mát thiết bị/bình chịu áp và dập cháy khi có tín hiệu báo cháy."),
    "91": ("Hệ thống 91 — Cần Cẩu Giàn Phía Tây & Phía Đông (West & East Offshore Pedestal Cranes)", "Hai cần cẩu trục chính (West & East Pedestal Cranes) phục vụ bốc dỡ vật tư, thiết bị từ tàu dịch vụ, nhận nhiên liệu dầu Diesel, khí tiện ích và nước rửa."),
}


def build_narrative_for_subsystem(code, desc, sys_num, extracted):
    """Synthesize a deeply detailed, accurate Vietnamese Process Engineering Dossier tailored to this exact subsystem and its P&ID components."""
    sys_title, sys_overview = SYSTEM_GROUP_INFO.get(
        sys_num,
        (f"Hệ thống {sys_num} — Hệ thống Công nghệ & Tiện ích Giàn CPP", "Hệ thống công nghệ và phụ trợ thuộc tổ hợp Giàn xử lý trung tâm (Central Production Platform - CPP).")
    )

    eq_list = extracted["equipment"]
    lines_list = extracted["lines"]
    valves = extracted["valves"]
    insts = extracted["instruments"]
    tie_ins = extracted["tie_ins"]
    dwgs = extracted["drawings"]
    tps = extracted["tps"]

    # Decode location prefix
    if code.startswith("CPB1-"):
        area_name = "Cầu nối giữa Giàn Xử lý Trung tâm CPP và Giàn Nhà ở LQ (CPP–LQ Bridge CPB1)"
    elif code.startswith("CPB2-"):
        area_name = "Cầu nối giữa Giàn Xử lý Trung tâm CPP và Giàn Đầu giếng AQWA (CPP–AQWA Bridge CPB2)"
    elif code.startswith("CPFT-"):
        area_name = "Tháp Đuốc Xả Khí (Flare Tower Platform — CPFT)"
    else:
        area_name = "Giàn Xử lý Trung tâm Khai thác Khí (Central Production Platform Topside — CPPT)"

    # Summarize fluid services and piping classes actually found on this subsystem's lines
    fluid_counts = Counter(ln["fluid_code"] for ln in lines_list)
    class_counts = Counter(ln["spec_class"] for ln in lines_list)
    size_counts = Counter(ln["size"] for ln in lines_list)

    if fluid_counts:
        top_fluids = [f"{fc} ({FLUID_CODE_MAP.get(fc, fc)})" for fc, _ in fluid_counts.most_common(4)]
        fluid_summary = ", ".join(top_fluids)
    else:
        # Infer from TPs if lines_list empty
        tp_fcs = Counter()
        for tp in tps:
            parts = tp.split("-")
            if len(parts) >= 5:
                tp_fcs[parts[4]] += 1
        top_fluids = [f"{fc} ({FLUID_CODE_MAP.get(fc, fc)})" for fc, _ in tp_fcs.most_common(3)]
        fluid_summary = ", ".join(top_fluids) if top_fluids else "Môi chất công nghệ / tiện ích theo thiết kế hệ thống"

    class_summary = ", ".join(
        f"{pc} [{PIPING_CLASS_MAP.get(pc, 'Piping Spec ' + pc)}]"
        for pc, _ in class_counts.most_common(3)
    ) if class_counts else "Theo tiêu chuẩn Piping Class của hệ thống trên bản vẽ P&ID"

    size_summary = ", ".join(f"{sz} ({cnt} tuyến)" for sz, cnt in size_counts.most_common(6)) if size_counts else "Đa kích cỡ theo nhánh công nghệ"

    # Extract key tags for inline citation in the engineering narrative
    eq_citations = [f"{e['tag']} ({e['name']})" if e.get("name") else e["tag"] for e in eq_list[:6]]
    psv_citations = [f"{v['tag']}" + (f" [{v['note']}]" if v.get("note") else "") for v in valves["safety_relief"][:6]]
    sdv_citations = [f"{v['tag']}" + (f" [{v['note']}]" if v.get("note") else "") for v in valves["shutdown_blowdown"][:6]]
    pcv_citations = [f"{v['tag']}" + (f" [{v['note']}]" if v.get("note") else "") for v in valves["control_regulating"][:8]]
    trip_citations = [i["tag"] for i in insts["alarms_trips"][:10]]
    tx_citations = [i["tag"] for i in insts["transmitters_controllers"][:10]]
    gauge_citations = [i["tag"] for i in insts["local_gauges"][:8]]

    from_ties = [t for t in tie_ins if t["dir"] == "FROM"]
    to_ties = [t for t in tie_ins if t["dir"] == "TO"]
    other_ties = [t for t in tie_ins if t["dir"] not in ("FROM", "TO")]

    # Build Section 1: Purpose & Role
    purpose_paragraphs = [
        f"Subsystem **{code} ({desc})** trực thuộc **{sys_title}**, được bố trí tại khu vực **{area_name}**, trải dài trên **{len(dwgs)} bản vẽ P&ID** và được phân chia thành **{len(tps)} gói thử áp (Hydrotest Packages)**.",
        f"**Vai trò trong dây chuyền công nghệ giàn CPP:** {sys_overview}",
        f"**Phạm vi môi chất & cấp đường ống thực tế trên P&ID:** Subsystem này vận chuyển và xử lý môi chất **{fluid_summary}**, với dải kích cỡ ống gồm **{size_summary}** và cấp vật liệu đường ống (Piping Class) **{class_summary}**."
    ]
    if eq_list:
        eq_specs_preview = []
        for e in eq_list[:4]:
            sp_txt = "; ".join(e.get("specs", [])[:3])
            eq_specs_preview.append(f"**{e['tag']}** (*{e.get('name', 'Thiết bị chính')}*{(f' — {sp_txt}' if sp_txt else '')})")
        purpose_paragraphs.append(
            "Các thiết bị công nghệ trọng yếu trực tiếp nằm trong hoặc kết nối sát với phạm vi của Subsystem gồm: " + "; ".join(eq_specs_preview) + "."
        )

    # Build Section 2: Detailed Operating Principle & Process Flow
    flow_steps = []
    # Step 1: Upstream Source
    if from_ties:
        src_strs = [f"**{t['desc']}** (bản vẽ `{t['target_dwg']}`)" for t in from_ties[:5]]
        flow_steps.append(
            f"**1. Nguồn cấp đầu vào (Upstream Feed & Tie-ins):** Dòng môi chất đi vào phạm vi Subsystem `{code}` thông qua các điểm đấu nối liên bản vẽ từ: " + ", ".join(src_strs) + "."
        )
    elif other_ties:
        src_strs = [f"**{t['desc']}** (`{t['target_dwg']}`)" for t in other_ties[:4]]
        flow_steps.append(
            f"**1. Điểm đấu nối giao diện (Boundary Interfaces):** Subsystem `{code}` kết nối liên thông với các bản vẽ kế cận qua: " + ", ".join(src_strs) + "."
        )
    else:
        flow_steps.append(
            f"**1. Nguồn cấp & Giao diện đầu vào:** Môi chất được cấp vào Subsystem `{code}` từ cụm thiết bị thượng nguồn trên bản vẽ `{dwgs[0]['dwg'] if dwgs else 'P&ID'}` qua hệ thống van chặn cô lập đầu vào."
        )

    # Step 2: Main Piping & Equipment Processing
    sample_lines = [f"`{ln['line_no']}`" for ln in lines_list[:8]]
    if eq_list:
        eq_detail_lines = []
        for e in eq_list[:4]:
            sp_str = " | ".join(e.get("specs", []))
            eq_detail_lines.append(f"**{e['tag']} — {e.get('name', '')}** ({sp_str if sp_str else 'trên bản vẽ ' + e['dwg']})")
        flow_steps.append(
            f"**2. Đi qua Thiết bị chính & Biến đổi công nghệ:** Dòng môi chất đi theo các tuyến ống chính ({', '.join(sample_lines) if sample_lines else 'trên bản vẽ'}) vào thiết bị công nghệ trung tâm: "
            + "; ".join(eq_detail_lines)
            + ". Tại đây thực hiện quá trình tồn trữ đệm / phân tách pha / trao đổi nhiệt / tăng áp theo thông số vận hành thiết kế của thiết bị."
        )
    else:
        flow_steps.append(
            f"**2. Mạng lưới Tuyến ống & Phân phối công nghệ:** Subsystem `{code}` đóng vai trò là tuyến ống gom / phân phối công nghệ gồm **{len(lines_list)} tuyến ống định danh** (tiêu biểu: {', '.join(sample_lines) if sample_lines else 'các nhánh ống được đánh dấu màu trên P&ID'}), kết nối xuyên suốt qua **{len(dwgs)} bản vẽ** để dẫn môi chất giữa các cụm thiết bị."
        )

    # Step 3: Regulation & Flow Control
    if pcv_citations or tx_citations:
        ctrl_parts = []
        if pcv_citations:
            ctrl_parts.append("cụm van điều chỉnh / tiết lưu **" + ", ".join(pcv_citations) + "**")
        if tx_citations:
            ctrl_parts.append("các bộ truyền tín hiệu & điều khiển **" + ", ".join(tx_citations) + "**")
        flow_steps.append(
            f"**3. Điều hòa Áp suất, Lưu lượng & Mức (Process Regulation):** Trên tuyến công nghệ của `{code}`, chế độ làm việc ổn định được duy trì tự động bởi "
            + " kết hợp với ".join(ctrl_parts)
            + ". Các van điều khiển này giữ áp suất/lưu lượng/mức chất lỏng trong dải cài đặt, đồng thời có tuyến bypass hoặc cụm van song song để bảo dưỡng trực tuyến mà không làm gián đoạn hệ thống."
        )

    # Step 4: Downstream Delivery & Drainage/Venting
    drain_lines = [f"`{ln['line_no']}`" for ln in lines_list if ln["fluid_code"] in ("DG", "DC", "DP", "AV", "VH", "VL", "VF")][:6]
    if to_ties:
        dst_strs = [f"**{t['desc']}** (bản vẽ `{t['target_dwg']}`)" for t in to_ties[:6]]
        flow_steps.append(
            f"**4. Cấp đi các hộ tiêu thụ hạ nguồn & Xả đáy / Xả khí (Downstream Delivery & Drains/Vents):** Sau khi qua cụm xử lý/điều áp của `{code}`, dòng chính được dẫn tiếp tới: "
            + ", ".join(dst_strs)
            + (f". Các nhánh xả đáy / xả khí phụ trợ ({', '.join(drain_lines)}) dẫn chất lỏng ngưng tụ hoặc khí xả về hệ thống Drain / Flare tương ứng." if drain_lines else ".")
        )
    elif drain_lines:
        flow_steps.append(
            f"**4. Tuyến phân phối đầu ra & Xả đáy / Xả khí:** Dòng chính cấp tới các hộ tiêu thụ trên giàn, trong khi phần chất lỏng đọng hoặc khí xả bảo vệ được gom qua các nhánh {', '.join(drain_lines)} về hệ thống thu gom an toàn."
        )

    # Build Section 3: Control, ESD/PSD Interlocks & Safety Protection
    safety_points = []
    if psv_citations:
        safety_points.append(
            f"**Bảo vệ chống quá áp (Overpressure Protection — PSV/TSV):** Hệ thống được trang bị van an toàn **{', '.join(psv_citations)}** để xả áp bảo vệ bình chịu áp / tuyến ống khi xảy ra kịch bản tắc nghẽn đầu ra (Blocked Outlet), hỏng van điều áp hoặc đám cháy bên ngoài (Fire Case) theo tiêu chuẩn API 520/521. Các van chặn trước/sau PSV thường có khóa liên động cơ khí (`SPKY` / `CSO` / `LO`) đảm bảo luôn có tối thiểu 100% công suất xả mở trực tuyến."
        )
    if sdv_citations or trip_citations:
        safety_points.append(
            f"**Đóng ngắt khẩn cấp & Liên động bảo vệ (ESD / PSD Interlocks):** Khi các cảm biến giám sát phát hiện thông số vượt ngưỡng nguy hiểm ({'như **' + ', '.join(trip_citations) + '**' if trip_citations else 'PAHH/PALL/LAHH/LALL'}), hệ thống bảo vệ ICSS/SIS sẽ kích hoạt đóng/mở các van tự động (**{', '.join(sdv_citations) if sdv_citations else 'SDV/BDV/XV liên quan'}**) về vị trí an toàn (`Fail-Close` hoặc `Fail-Open`) nhằm cô lập nguồn cấp, bảo vệ phần hệ thống ưu tiên hoặc xả áp khẩn cấp."
        )
    if gauge_citations:
        safety_points.append(
            f"**Giám sát tại chỗ (Local Instrumentation):** Kỹ sư vận hành hiện trường (Field Operator) theo dõi trực tiếp trạng thái thiết bị qua các đồng hồ áp suất, nhiệt độ và kính ngắm mức tại chỗ: **{', '.join(gauge_citations)}**."
        )
    if not safety_points:
        safety_points.append(
            "**Cách ly & Bảo vệ cơ học:** Tuyến ống được bảo vệ theo phân cấp áp suất thiết kế (Piping Class), trang bị đầy đủ các van chặn cô lập (`VB`), van một chiều chống chảy ngược (`VC`) và van xả khí điểm cao / xả cặn điểm thấp phục vụ vận hành và cô lập LOTO (Lock-Out Tag-Out) an toàn."
        )

    # Build Section 4: Process Flow Block Diagram Nodes (for interactive visual flowchart in UI!)
    flow_diagram = {
        "upstream": [
            {"title": t["desc"][:42] or "Nguồn cấp Upstream", "sub": t["target_dwg"]}
            for t in (from_ties[:3] or other_ties[:2])
        ] or [{"title": f"Nguồn cấp hệ thống {sys_num}", "sub": dwgs[0]["dwg"] if dwgs else "Upstream"}],
        "core": (
            [{"title": f"{e['tag']} — {e.get('name','')[:30]}", "sub": e["dwg"]} for e in eq_list[:3]]
            + [{"title": f"Tuyến ống {ln['line_no']}", "sub": f"{ln['size']} • Class {ln['spec_class']}"} for ln in lines_list[:3]]
        )[:4] or [{"title": f"Mạng ống {code}", "sub": f"{len(dwgs)} bản vẽ P&ID"}],
        "control_safety": (
            [{"title": v["tag"], "sub": v.get("note") or "Van an toàn / Xả áp"} for v in valves["safety_relief"][:2]]
            + [{"title": v["tag"], "sub": v.get("note") or "Van đóng ngắt SDV/BDV"} for v in valves["shutdown_blowdown"][:2]]
            + [{"title": v["tag"], "sub": v.get("note") or "Van điều khiển PCV/LCV"} for v in valves["control_regulating"][:2]]
        )[:4] or [{"title": f"{len(valves['manual_check'])} Van chặn / Một chiều", "sub": "Cô lập & Bảo vệ nhánh"}],
        "downstream": [
            {"title": t["desc"][:42] or "Hộ tiêu thụ Downstream", "sub": t["target_dwg"]}
            for t in (to_ties[:3] or other_ties[2:4])
        ] or [{"title": "Hộ tiêu thụ / Phân phối hạ nguồn", "sub": dwgs[-1]["dwg"] if dwgs else "Downstream"}],
    }

    # Build Section 5: Commissioning & Operations Checklist tailored to system category
    if sys_num in ("50", "51", "52"):
        comm_checklist = [
            "Kiểm tra thổi sạch đường ống (Air Blowing / Drying), kiểm tra độ sạch bên trong bình tích (`V-5001` / `V-5101` / `V-5201`) và lớp phủ chống ăn mòn nội bộ trước khi đóng nắp manhole.",
            "Kiểm tra điểm sương khí điều khiển (Pressure Dew Point ≤ -40°C) và độ tinh khiết Nitơ trước khi cấp vào mạng phân phối tới các van điều khiển/SDV.",
            "Thử kín (Pneumatic / Service Leak Test) toàn bộ các gói `TP-...` theo đúng ranh giới mặt bích mù (Spade/Blind) màu đỏ trên bản vẽ Hydrotest.",
            "Test liên động đóng van ưu tiên (ví dụ `PALL-5005` đóng `SDV-5004` ở `8.62 barg`) và căn chỉnh tuần tự các ngưỡng áp suất `PCV` để đảm bảo phân cấp ưu tiên khí điều khiển.",
            "Kiểm tra khóa liên động cơ khí (`SPKY`) trên cụm van chặn trước/sau các van an toàn `PSV`."
        ]
    elif sys_num in ("80", "82"):
        comm_checklist = [
            "Thực hiện thử áp lực thủy tĩnh (Hydrotest) và súc rửa tốc độ cao (Flushing) toàn bộ mạng ống vòng `Ring Main` và nhánh `Deluge` để loại bỏ hoàn toàn cặn bẩn làm tắc đầu phun (Spray Nozzles).",
            "Kiểm tra kích hoạt van tràn ngập (Deluge Valve) ở cả 3 chế độ: Tín hiệu Solenoid tự động từ F&G, Nút nhấn khẩn cấp tại chỗ (Local Manual Release) và Mở tay bypass.",
            "Đo kiểm lưu lượng, áp suất tại đầu phun xa nhất của từng Fire Zone (`FZ 1` đến `FZ 8`) và kiểm tra thoát nước tự chảy (`DG`) sau khi kết thúc phun thử."
        ]
    elif sys_num in ("42", "43", "45", "47", "48"):
        comm_checklist = [
            "Kiểm tra độ dốc tự chảy (Slope verification) của toàn bộ tuyến ống Flare Header và Drain Header về phía KO Drum / Closed Drain Drum / Caisson, tuyệt đối không để túi đọng lỏng (Liquid pockets).",
            "Đối với hệ thống Closed Drain & Flare: thực hiện đuổi khí oxy bằng Nitơ (N2 Purging < 1% vol O2) trước khi đưa hydrocarbon vào hệ thống.",
            "Đối với hệ thống Open Drain: châm đầy nước vào toàn bộ các bẫy nước (Seal Pots / Water Seals) để ngăn khí cháy lan giữa các phân vùng nguy hiểm."
        ]
    else:
        comm_checklist = [
            f"Hoàn tất thử áp lực (Hydrotest / Pneumatic Test) cho toàn bộ **{len(tps)} gói TP** thuộc Subsystem `{code}`, tháo bỏ các mặt bích mù thử áp (Test Spades/Blinds) và lắp trả đúng chủng loại gioăng quy định.",
            "Thực hiện làm sạch hóa chất / thổi khô (Cleaning, Drying & Dew-pointing) và đuổi khí trơ bằng Nitơ (N2 Purging đạt O2 < 1%) đối với toàn bộ không gian chứa hydrocarbon.",
            "Kiểm tra hành trình (Stroke Test & Loop Check) các van `SDV`, `BDV`, `PCV`, `LCV` và hiệu chuẩn các thiết bị đo `PIT`, `LIT`, `FIT`, `TIT` kết nối về hệ thống điều khiển trung tâm ICSS.",
            "Xác nhận trạng thái các van khóa mở/đóng theo thiết kế (`LO` / `LC` / `CSO` / `CSC`) và biên bản hiệu chuẩn van an toàn (`PSV`) trước khi nạp môi chất công nghệ (Hydrocarbon-In)."
        ]

    return {
        "sys_group_title": sys_title,
        "area_name": area_name,
        "fluid_summary": fluid_summary,
        "class_summary": class_summary,
        "size_summary": size_summary,
        "purpose_paragraphs": purpose_paragraphs,
        "flow_steps": flow_steps,
        "safety_points": safety_points,
        "flow_diagram": flow_diagram,
        "comm_checklist": comm_checklist,
    }


def main():
    print("Loading index & opening PDFs...")
    with open(INDEX_PATH, "r", encoding="utf-8") as f:
        idx = json.load(f)
    with open(TAGS_PATH, "r", encoding="utf-8") as f:
        page_tags = json.load(f)

    doc_s = fitz.open(SUBSYS_PDF)
    doc_h = fitz.open(HYDRO_PDF)

    print("1/3 Analyzing all 158 Subsystem pages & 189 Hydrotest pages for P&ID components...")
    sub_page_cache = {}
    for pno in range(1, len(doc_s) + 1):
        sub_page_cache[pno] = analyze_single_page(doc_s[pno - 1])

    hydro_page_cache = {}
    for pno in range(1, len(doc_h) + 1):
        hp_analysis = analyze_single_page(doc_h[pno - 1])
        hydro_page_cache[pno] = hp_analysis
        # Also enrich page_tags with paired bubbles & line numbers so equipment search finds PSV-5001A, PCV-5012, PIT-5004!
        pt_list = page_tags.get(str(pno), [])
        existing_keys = set((x[0], round(x[1], 2), round(x[2], 2)) for x in pt_list)
        for b in hp_analysis["bubbles"]:
            tu = b["tag"].upper()
            bx = b["box"]
            k = (tu, round(bx[0], 2), round(bx[1], 2))
            if k not in existing_keys:
                existing_keys.add(k)
                pt_list.append([tu, bx[0], bx[1], bx[2], bx[3]])
        for ln in hp_analysis["pipe_lines"]:
            tu = ln["line_no"].upper()
            bx = ln["box"]
            k = (tu, round(bx[0], 2), round(bx[1], 2))
            if k not in existing_keys:
                existing_keys.add(k)
                pt_list.append([tu, bx[0], bx[1], bx[2], bx[3]])
        page_tags[str(pno)] = pt_list

    print("2/3 Building detailed P&ID dossiers for all 167 Subsystems...")
    dossiers = {}

    for code, s_cat in sorted(idx["subsystems"].items()):
        desc = s_cat["desc"] or FALLBACK_SUBSYS_DESC.get(code, f"Subsystem {code}")
        s_cat["desc"] = desc  # Backfill into pid_index.json too!
        parts = code.split("-")
        sys_num = parts[1] if len(parts) >= 2 else "00"

        # Gather all pages where this subsystem appears:
        # Prefer subsys_pages; if a subsystem only appears in hydro_pages (like CPPT-80-02, 82-01..12), use hydro_pages!
        page_tasks = []  # (source, pno, dwg, polys_list, full_bbox)
        seen_dwgs = set()
        for pref in s_cat["pages"]:
            sp = pref["page"]
            dwg = pref["dwg"]
            seen_dwgs.add(dwg)
            sp_info = idx["subsys_pages"][str(sp)]
            s_geom = sp_info["subsystems"].get(code, {})
            page_tasks.append(("subsys", sp, dwg, s_geom.get("polys", []), s_geom.get("full_bbox"), pref.get("zones", [])))

        # Also check hydro_pages for any TP belonging to this subsystem on drawings not in subsys_pages
        for tp_code in s_cat["tps"]:
            tp_obj = idx["tps"].get(tp_code, {})
            for pref in tp_obj.get("pages", []):
                hp = pref["page"]
                dwg = pref["dwg"]
                hp_info = idx["hydro_pages"][str(hp)]
                t_geom = hp_info["tps"].get(tp_code, {})
                if dwg not in seen_dwgs:
                    seen_dwgs.add(dwg)
                    page_tasks.append(("hydro", hp, dwg, t_geom.get("polys", []), t_geom.get("full_bbox"), pref.get("zones", [])))

        eq_map = {}
        line_map = {}
        valve_safety = {}
        valve_sdv = {}
        valve_ctrl = {}
        valve_manual = {}
        inst_tx = {}
        inst_trip = {}
        inst_gauge = {}
        tie_in_list = []
        seen_ties = set()
        dwg_entries = []

        for source, pno, dwg, polys_list, full_bbox, zones in page_tasks:
            p_ana = sub_page_cache[pno] if source == "subsys" else hydro_page_cache[pno]
            w, h, scale = p_ana["w"], p_ana["h"], p_ana["scale"]
            segs = geom_list_to_display_segs(polys_list, w, h)

            d_info = idx["drawings"].get(dwg, {})
            hp_num = d_info.get("hydro_pages", [pno if source == "hydro" else None])[0] if d_info.get("hydro_pages") else (pno if source == "hydro" else None)
            sp_num = d_info.get("subsys_pages", [pno if source == "subsys" else None])[0] if d_info.get("subsys_pages") else (pno if source == "subsys" else None)

            dwg_entries.append({
                "dwg": dwg,
                "title": d_info.get("title", ""),
                "hydro_page": hp_num,
                "subsys_page": sp_num,
                "zones": zones,
            })

            # 1) Match Equipment on this page
            for eq_tag, eh in p_ana["eq_headers"].items():
                # Check if canvas instances of eq_tag are near segs, OR if eq_tag digits start with sys_num
                c_pts = p_ana["canvas_eq_positions"].get(eq_tag, [])
                min_d = min((min_dist_to_segments(cx, cy, segs) for cx, cy, _ in c_pts), default=9999.0)
                eq_num_m = re.search(r'-(\d{2})', eq_tag)
                same_sys_prefix = (eq_num_m and eq_num_m.group(1) == sys_num)
                if min_d <= 210 * scale or (same_sys_prefix and min_d <= 450 * scale) or (len(p_ana["eq_headers"]) == 1 and same_sys_prefix):
                    c_box = c_pts[0][2] if c_pts else eh["box"]
                    eq_map[eq_tag] = {
                        "tag": eq_tag,
                        "name": eh["name"],
                        "specs": eh["specs"],
                        "dwg": dwg,
                        "box": c_box,
                    }

            # Also check canvas equipment tags that might not have a top header block
            for eq_tag, c_pts in p_ana["canvas_eq_positions"].items():
                if eq_tag in eq_map:
                    continue
                for cx, cy, c_box in c_pts:
                    if min_dist_to_segments(cx, cy, segs) <= 85 * scale:
                        eq_map[eq_tag] = {
                            "tag": eq_tag,
                            "name": "Thiết bị trên bản vẽ P&ID",
                            "specs": [],
                            "dwg": dwg,
                            "box": c_box,
                        }
                        break

            # 2) Match Pipe Line Numbers along segs (<= 36pt)
            for ln in p_ana["pipe_lines"]:
                if min_dist_to_segments(ln["cx"], ln["cy"], segs) <= 36 * scale:
                    line_map[ln["line_no"]] = {
                        "line_no": ln["line_no"],
                        "size": ln["size"],
                        "fluid_code": ln["fluid_code"],
                        "fluid_name": ln["fluid_name"],
                        "spec_class": ln["spec_class"],
                        "dwg": dwg,
                        "box": ln["box"],
                    }

            # 3) Match Bubbles (Valves & Instruments) along segs (<= 68pt)
            for b in p_ana["bubbles"]:
                d_seg = min_dist_to_segments(b["cx"], b["cy"], segs)
                if d_seg > 68 * scale:
                    continue
                tag = b["tag"]
                pref = b["prefix"]
                item = {
                    "tag": tag,
                    "type": pref,
                    "note": b["note"],
                    "dwg": dwg,
                    "box": b["box"],
                }
                if pref in ("PSV", "TSV", "PSE"):
                    if tag not in valve_safety or (b["note"] and not valve_safety[tag]["note"]):
                        valve_safety[tag] = item
                elif pref in ("SDV", "BDV", "ESDV", "XV", "SSV", "UV"):
                    if tag not in valve_sdv or (b["note"] and not valve_sdv[tag]["note"]):
                        valve_sdv[tag] = item
                elif pref in ("PCV", "LCV", "FCV", "TCV", "PDV", "MOV", "AOV", "RO", "FO", "HV"):
                    if tag not in valve_ctrl or (b["note"] and not valve_ctrl[tag]["note"]):
                        valve_ctrl[tag] = item
                elif pref in ("PALL", "PAHH", "PAH", "PAL", "LALL", "LAHH", "LAH", "LAL", "TALL", "TAHH", "TAH", "TAL", "FALL", "FAHH", "FAH", "FAL", "PDIAH", "PDAHH"):
                    inst_trip[tag] = item
                elif pref in ("PG", "LG", "TG", "FG", "PI", "LI", "FI", "TI", "PDI"):
                    inst_gauge[tag] = item
                else:
                    inst_tx[tag] = item

            # 4) Match Manual Valves along segs (<= 34pt)
            for mv in p_ana["manual_valves"]:
                if min_dist_to_segments(mv["cx"], mv["cy"], segs) <= 34 * scale:
                    valve_manual[mv["tag"]] = {
                        "tag": mv["tag"],
                        "type": mv["prefix"],
                        "dwg": dwg,
                        "box": mv["box"],
                    }

            # 5) Match Off-Page Connectors near segs (<= 98pt)
            for op in p_ana["offpage"]:
                if op["target_dwg"] == dwg:
                    continue
                if min_dist_to_segments(op["cx"], op["cy"], segs) <= 98 * scale:
                    tkey = (op["dir"], op["target_dwg"], op["desc"][:30])
                    if tkey not in seen_ties:
                        seen_ties.add(tkey)
                        tie_in_list.append({
                            "dir": op["dir"],
                            "target_dwg": op["target_dwg"],
                            "desc": op["desc"],
                            "on_dwg": dwg,
                            "box": op["box"],
                        })

        extracted = {
            "drawings": dwg_entries,
            "equipment": sorted(eq_map.values(), key=lambda x: x["tag"]),
            "lines": sorted(line_map.values(), key=lambda x: x["line_no"]),
            "valves": {
                "safety_relief": sorted(valve_safety.values(), key=lambda x: x["tag"]),
                "shutdown_blowdown": sorted(valve_sdv.values(), key=lambda x: x["tag"]),
                "control_regulating": sorted(valve_ctrl.values(), key=lambda x: x["tag"]),
                "manual_check": sorted(valve_manual.values(), key=lambda x: x["tag"]),
            },
            "instruments": {
                "transmitters_controllers": sorted(inst_tx.values(), key=lambda x: x["tag"]),
                "alarms_trips": sorted(inst_trip.values(), key=lambda x: x["tag"]),
                "local_gauges": sorted(inst_gauge.values(), key=lambda x: x["tag"]),
            },
            "tie_ins": tie_in_list,
            "tps": s_cat["tps"],
        }

        narrative = build_narrative_for_subsystem(code, desc, sys_num, extracted)
        dossiers[code] = {
            "code": code,
            "desc": desc,
            "hex": s_cat["hex"],
            "rgb": s_cat["rgb"],
            **narrative,
            **extracted,
        }

    print("3/3 Saving subsys_dossiers.json, updated pid_index.json & enriched page_tags.json...")
    with open(DOSSIERS_PATH, "w", encoding="utf-8") as f:
        json.dump(dossiers, f, ensure_ascii=False, separators=(",", ":"))
    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, separators=(",", ":"))
    with open(TAGS_PATH, "w", encoding="utf-8") as f:
        json.dump(page_tags, f, ensure_ascii=False, separators=(",", ":"))

    doc_s.close()
    doc_h.close()
    sz_mb = os.path.getsize(DOSSIERS_PATH) / (1024 * 1024)
    print(f"Done! Saved {len(dossiers)} subsystem dossiers to {DOSSIERS_PATH} ({sz_mb:.2f} MB)")
    # Print sample summary for CPPT-50-05 and CPPT-10-01
    for sample_code in ("CPPT-50-05", "CPPT-10-01", "CPPT-51-04"):
        d_s = dossiers[sample_code]
        print(f"\n--- SAMPLE DOSSIER: {sample_code} ({d_s['desc']}) ---")
        print(f"  Equipment ({len(d_s['equipment'])}): {[e['tag'] + ': ' + e['name'] for e in d_s['equipment']]}")
        print(f"  Lines ({len(d_s['lines'])}): {[l['line_no'] for l in d_s['lines'][:10]]}")
        print(f"  PSVs: {[v['tag'] for v in d_s['valves']['safety_relief']]}")
        print(f"  SDVs: {[v['tag'] for v in d_s['valves']['shutdown_blowdown']]}")
        print(f"  PCVs: {[v['tag'] for v in d_s['valves']['control_regulating']]}")
        print(f"  Manual valves: {len(d_s['valves']['manual_check'])} tags")
        print(f"  Instruments (Tx/Trips/Gauges): {len(d_s['instruments']['transmitters_controllers'])} / {len(d_s['instruments']['alarms_trips'])} / {len(d_s['instruments']['local_gauges'])}")
        print(f"  Tie-ins ({len(d_s['tie_ins'])}): {[(t['dir'], t['target_dwg'], t['desc']) for t in d_s['tie_ins'][:5]]}")


if __name__ == "__main__":
    main()
