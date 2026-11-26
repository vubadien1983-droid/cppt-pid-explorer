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

FALLBACK_SUBSYS_DESC = {
    "CPB1-80-04": "Firewater Supply Connection Line (CPP to LQ Bridge)",
    "CPPT-13-05": "Turbo-Expander Compressor No.1 Auxiliaries, Lube Oil & Seal Gas System (Train 1)",
    "CPPT-23-05": "Turbo-Expander Compressor No.2 Auxiliaries, Lube Oil & Seal Gas System (Train 2)",
    "CPPT-36-05": "Produced Water Injection Pump Discharge & Disposal Header",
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
    "CPPT-55-03": "Sewage Treatment Unit (STU) Treated Effluent Overboard Disposal",
    "CPPT-60-01": "Main Gas Turbine Generator A (PK-6001) Fuel, Lube Oil, Air & Utility System",
    "CPPT-60-02": "Main Gas Turbine Generator B (PK-6002) Fuel, Lube Oil, Air & Utility System",
    "CPPT-60-03": "Main Gas Turbine Generator C (PK-6003) Fuel, Lube Oil, Air & Utility System",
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
    "G": "Process Gas / Sales Gas (Hydrocarbon Gas)",
    "PG": "Process Gas",
    "FG": "Conditioned Fuel Gas",
    "UG": "Utility / Blanket Gas",
    "IG": "Flare Ignition Gas",
    "SG": "Compressor Dry Gas Seal Supply",
    "C": "Hydrocarbon Condensate / Cleaning Fluid",
    "PC": "Process Condensate",
    "L": "Hydrocarbon Liquid / Condensate",
    "PW": "Produced Water",
    "WI": "Treated Water Injection",
    "JW": "Desander Jetting Water",
    "OW": "Oily Water",
    "AI": "Dry Instrument Air (-40°C PDP)",
    "AU": "Plant Utility Air",
    "N": "High-Purity Nitrogen (N2)",
    "AV": "Atmospheric Vent (Safe Location)",
    "VF": "Process Flare Vent",
    "VH": "High-Pressure (HP) Flare Header",
    "VL": "Low-Pressure (LP) Flare Header",
    "F": "Flare Header / Relief Gas",
    "DF": "Diesel Fuel",
    "LO": "Lubricating Oil (Lube Oil)",
    "SO": "Seal Oil",
    "HO": "Hot Oil / Therminol Heating Medium",
    "HF": "Hydraulic Power Fluid",
    "RO": "Recovered Oil / Slop Oil",
    "EG": "Triethylene Glycol (Lean/Rich TEG)",
    "TEG": "Triethylene Glycol (TEG)",
    "CI": "Chemical Injection",
    "SH": "Sodium Hypochlorite Solution",
    "SW": "Raw Seawater",
    "FW": "Firewater",
    "UW": "Service / Utility Water",
    "DW": "Potable / Drinking Water",
    "WW": "Washdown Water",
    "HW": "Hot Potable Water",
    "BW": "Black & Grey Sanitary Wastewater",
    "DC": "Closed Drain (Gravity/Low-Pressure)",
    "DP": "Pressurized Closed Drain",
    "DG": "Open Gravity Drain",
    "TR": "Equipment Bridle / Instrument Trim",
}

PIPING_CLASS_MAP = {
    "B2": "ASME Class 150# — Carbon Steel (CS + 3.0mm CA), Utility & Low-Pressure Service",
    "B1": "ASME Class 150# — Carbon Steel (0.0/1.5mm CA), Non-Corrosive Utility Service",
    "BS1": "ASME Class 150# — Austenitic Stainless Steel SS316L (Corrosive / Clean Service)",
    "BS2": "ASME Class 150# — Austenitic Stainless Steel SS316L (Sour / Chemical Service)",
    "C4": "ASME Class 300# — Carbon Steel (CS + 3.0mm CA), Medium-Pressure Process Service",
    "C4N": "ASME Class 300# — Carbon Steel NACE MR0175 / ISO 15156 (Wet Sour H2S/CO2 Service)",
    "C6L": "ASME Class 300# — Low-Temperature Carbon Steel (LTCS -46°C) + NACE Sour Service",
    "CS2": "ASME Class 300# — Stainless Steel SS316L NACE Service",
    "D4": "ASME Class 600# — Carbon Steel (CS + 3.0mm CA), High-Pressure Process Service",
    "D4N": "ASME Class 600# — Carbon Steel NACE MR0175 Sour Hydrocarbon Service",
    "D6L": "ASME Class 600# — Low-Temperature Carbon Steel (LTCS -46°C) Cryogenic/JT Service",
    "DS2": "ASME Class 600# — Stainless Steel SS316L High-Pressure Corrosive Service",
    "E4": "ASME Class 900# — High-Pressure Carbon Steel (Compression & Export Service)",
    "F4": "ASME Class 1500# — Very High-Pressure Carbon Steel Service",
    "JS2": "ASME Class 2500#/1500# — Stainless Steel SS316L (Chemical Injection & Hydraulic Tubing)",
    "A10": "ASME Class 150# — CuNi 90/10 or GRE/FRP (Offshore Seawater & Firewater Service)",
    "A9": "ASME Class 150# — Non-Metallic / Corrosion-Resistant Gravity Drain Service",
}

BUBBLE_PREFIXES = {
    "PSV", "TSV", "PSE", "PCV", "LCV", "FCV", "TCV", "PDV",
    "SDV", "BDV", "ESDV", "XV", "SSV", "MOV", "AOV", "UV", "HV",
    "PIT", "LIT", "FIT", "TIT", "PDT", "AIT",
    "PIC", "LIC", "FIC", "TIC", "PDIC", "HIC",
    "PI", "LI", "FI", "TI", "PDI",
    "PG", "LG", "TG", "FG",
    "PAH", "PAL", "PAHH", "PALL",
    "LAH", "LAL", "LAHH", "LALL",
    "TAH", "TAL", "TAHH", "TALL",
    "FAH", "FAL", "FAHH", "FALL",
    "PDIAH", "PDAHH",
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
EQ_TAG_RE = re.compile(r'^([VPECTKRFH]|PK|TK|CR|FIL|WHRU|AD|ST|SK)-\d{3,4}[A-Z0-9/-]*$')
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
    w, h = float(page.rect.width), float(page.rect.height)
    scale = w / 2384.0
    rot_mat = page.rotation_matrix

    raw_words = page.get_text("words")
    words = []
    for wd in raw_words:
        txt = wd[4].strip()
        if not txt:
            continue
        r = fitz.Rect(wd[0], wd[1], wd[2], wd[3]) * rot_mat
        r.normalize()
        words.append((r.x0, r.y0, r.x1, r.y1, txt, (r.x0 + r.x1) / 2.0, (r.y0 + r.y1) / 2.0))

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

    eq_headers = {}
    for x0, y0, x1, y1, t, cx, cy in text_lines:
        if y0 < h * 0.24 or y0 > h * 0.74:
            tok = t.split()[0].strip(".,:()") if t.split() else ""
            if EQ_TAG_RE.match(tok) and len(t) < 38:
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

    canvas_eq_positions = defaultdict(list)
    for x0, y0, x1, y1, t, cx, cy in words:
        tu = t.upper().strip("(),.")
        if EQ_TAG_RE.match(tu):
            canvas_eq_positions[tu].append((cx, cy, [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)]))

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

    offpage = []
    for x0, y0, x1, y1, t, cx, cy in text_lines:
        if (x0 > w * 0.70 and y0 > h * 0.82) or (x0 < w * 0.16 and y0 < h * 0.07):
            continue
        for m in DWG_RE.finditer(t):
            ref_dwg = m.group(0)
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
                "desc": desc_str or "Inter-Drawing Off-Page Connector",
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
    "04": (
        "System 04 — Wellhead & Pipeline Hydraulic Power Unit (HPU / TUTU)",
        "Provides high-pressure hydraulic fluid power and Topside Umbilical Termination Unit (TUTU) control to actuate subsea/wellhead surface safety valves, pipeline shutdown valves, and emergency isolation valves."
    ),
    "10": (
        "System 10 — Primary Inlet Separation (Train 1 — 50% Capacity)",
        "Receives multiphase wellstream fluids (raw gas, gas condensate, and produced water) from the Inlet Manifold under slugging conditions (~34.5 barg), performing primary three-phase separation to route gas to compression, condensate to stabilization, and produced water to treatment."
    ),
    "11": (
        "System 11 — Production & Pipeline Gas Compression Package (Train 1)",
        "Gas-turbine-driven centrifugal compressor train boosting wet gas from primary separation through dehydration/hydrocarbon dew-point conditioning and compressing sales gas to export pipeline pressure, complete with Lube Oil, Dry Gas Seal, and Anti-Surge control systems."
    ),
    "12": (
        "System 12 — Triethylene Glycol (TEG) Gas Dehydration & Regeneration (Train 1)",
        "Removes water vapor from the compressed process gas in a structured-packing TEG Contactor Column using lean Triethylene Glycol to meet pipeline water dew-point specifications and prevent hydrate formation, paired with a Hot-Oil-heated TEG Reconcentrator / Regeneration skid."
    ),
    "13": (
        "System 13 — Cryogenic Turbo-Expander & Booster Compressor Package (Train 1)",
        "Chills dehydrated gas via isentropic expansion in the Turbo-Expander (supplemented by Joule-Thomson expansion) to condense and recover C3+/C5+ heavy hydrocarbons for Hydrocarbon Dew Point (HCDP) control, while driving the direct-coupled Booster Recompressor."
    ),
    "14": (
        "System 14 — Fixed-Bed Mercury Removal Unit (MRU Train 1)",
        "Chemisorbs trace elemental and organic mercury from the process gas stream across a non-regenerable sulfur/metal-sulfide adsorbent guard bed to prevent liquid-metal embrittlement (LME) of downstream aluminum heat exchangers and meet sales gas mercury limits (<0.01 µg/Nm³)."
    ),
    "15": (
        "System 15 — Export Pipeline Compressor Suction & Discharge System (Train 1)",
        "Conditions gas through the Pipeline Compressor Suction Scrubber, elevates gas pressure in the Pipeline Compressor stage, cools discharge gas in the Aftercooler, and provides fast-acting Anti-Surge recycle protection prior to Custody Transfer Metering."
    ),
    "20": (
        "System 20 — Primary Inlet Separation (Train 2 — 50% Capacity)",
        "Parallel 50% capacity primary three-phase inlet separator train designed for slug absorption, momentum reduction, and bulk separation of wellstream gas, hydrocarbon condensate, and produced water."
    ),
    "21": (
        "System 21 — Production & Pipeline Gas Compression Package (Train 2)",
        "Parallel gas-turbine-driven centrifugal Production and Pipeline Compressor train (Train 2) with dedicated lube oil console, seal gas system, suction scrubbers, aftercoolers, and Unit Control Panel (UCP)."
    ),
    "22": (
        "System 22 — Triethylene Glycol (TEG) Gas Dehydration & Regeneration (Train 2)",
        "Parallel Train 2 TEG Contactor absorption tower and Hot-Oil-heated TEG Regeneration package removing moisture from Train 2 process gas."
    ),
    "23": (
        "System 23 — Cryogenic Turbo-Expander & Booster Compressor Package (Train 2)",
        "Parallel Train 2 Turbo-Expander / Recompressor package and cold separation circuit for Hydrocarbon Dew Point (HCDP) control and NGL/Condensate recovery."
    ),
    "24": (
        "System 24 — Fixed-Bed Mercury Removal Unit (MRU Train 2)",
        "Parallel Train 2 fixed-bed catalytic/adsorbent Mercury Guard Bed protecting downstream cryogenic aluminum internals and ensuring export gas quality compliance."
    ),
    "25": (
        "System 25 — Export Pipeline Compressor Suction & Discharge System (Train 2)",
        "Parallel Train 2 Pipeline Compressor suction scrubbing, high-pressure gas compression, discharge cooling, and recycle anti-surge control loop."
    ),
    "30": (
        "System 30 — Vapour Recovery Unit (VRU) Compressor Package",
        "Captures and recompresses low-pressure flash gas evolved from the Condensate Stabilizer overhead, Three-Phase Separator, and Produced Water Degasser back into the main process train to maximize hydrocarbon recovery and minimize routine flaring."
    ),
    "31": (
        "System 31 — Sales Gas Custody Transfer Metering & Online Analyzer Shelter",
        "High-accuracy multi-run Ultrasonic Custody Transfer Metering skids (Streams 1/2/3) paired with an Online Gas Analyzer Shelter (Gas Chromatographs, Moisture/H2O Dewpoint, H2S, Hydrocarbon Dewpoint, and Mercury analyzers) for fiscal export verification."
    ),
    "32": (
        "System 32 — Subsea Infield Pipeline Risers, Pig Receivers & Inlet Manifold",
        "Entry battery limit of the Central Production Platform receiving multiphase production from remote Wellhead Platforms (KLWA, CVWA, AQWA, and Future WHPs) via subsea risers, ESDV isolation valves, Pig Receivers, and the multi-header Inlet Manifold."
    ),
    "33": (
        "System 33 — Sales Gas & Stabilized Condensate Pig Launchers & Export Risers",
        "Export battery limit of the CPP platform routing metered Sales Gas and stabilized Condensate through dedicated Pig Launchers, Subsea Isolation / Emergency Shutdown Valves (ESDV/SSIV), and export risers."
    ),
    "34": (
        "System 34 — Three-Phase Condensate Separation & Condensate Stabilization Column",
        "Flashes and degasses unstabilized liquid hydrocarbons from the inlet/cold separators in the Three-Phase Separator, preheats the feed, and fractionates light ends (C1–C4) in a trayed/packed Condensate Stabilizer Column with a Hot-Oil Reboiler to meet export RVP/TVP specifications."
    ),
    "35": (
        "System 35 — Stabilized Condensate Transfer & Export Pumping System",
        "Pumps cooled, RVP-stabilized bottom condensate from the stabilizer circuit via multi-stage centrifugal Condensate Transfer Pumps to the export pipeline / injection tie-in."
    ),
    "36": (
        "System 36 — Produced Water Treatment, Desanding, Hydrocyclone Deoiling & Water Injection",
        "Treats produced water separated across the platform using Desander cyclones (with Jetting Water flush), Liquid-Liquid Deoiling Hydrocyclones, and a Produced Water Degasser Drum, followed by Booster & High-Pressure Water Injection Pumps for disposal/reinjection at AQWA or overboard discharge (<30 mg/L OIW)."
    ),
    "37": (
        "System 37 — High-Pressure Water Injection Supply across Bridge to AQWA",
        "Transfers treated, boosted produced water across the CPP–AQWA Bridge (CPB2) to the AQWA Wellhead Platform for disposal well injection."
    ),
    "38": (
        "System 38 — Fuel Gas Conditioning Package & High/Low-Pressure Fuel Gas Distribution",
        "Conditions dry gas via pressure letdown, fine coalescing filtration, and electric/hot-oil superheating (>20–25°C above hydrocarbon dew point) to supply clean, condensate-free fuel gas to the Turbo-Compressors, Main Gas Turbine Generators (GTGs), and Flare pilots."
    ),
    "40": (
        "System 40 — Utility Gas, Vessel Blanketing & Flare Pilot/Ignition Gas Distribution",
        "Distributes low-pressure dry hydrocarbon gas for storage tank/vessel gas blanketing, closed drain purging, and continuous pilot/flame-front ignition gas to the HP and LP Flare tips."
    ),
    "42": (
        "System 42 — High-Pressure (HP) Flare Collection Header, KO Drum & Flare Tip",
        "Safety relief and blowdown disposal network collecting high-pressure discharges from PSVs, BDVs, and PCVs across the process trains into the HP Flare Knock-Out Drum (separating liquid droplets >300–600 µm) before safe combustion at the sonic HP Flare Tip on the Flare Tower (CPFT)."
    ),
    "43": (
        "System 43 — Low-Pressure (LP) Flare Collection Header, KO Drum & Flare Tip",
        "Segregated low-pressure relief and vent header collecting low-pressure gas discharges from atmospheric/low-pressure vessels, degassers, and closed drain drums into the LP Flare KO Drum and LP Flare Tip without back-pressure interference from HP blowdowns."
    ),
    "45": (
        "System 45 — Non-Hazardous Open Drain Collection Network",
        "Gravity deck drainage system collecting rainwater, washdown water, and non-hydrocarbon utility drains from unclassified/non-hazardous platform zones through water-sealed tundishes to the Open Drain Caisson."
    ),
    "47": (
        "System 47 — Segregated LP / MP / HP Closed Drain Headers, Closed Drain Drum & Caisson",
        "Hard-piped, gas-tight hydrocarbon maintenance drainage network segregated into Low-Pressure (LP), Medium-Pressure (MP), and High-Pressure (HP) Closed Drain headers routing vessel/piping drains to the Closed Drain Drum (degassing to LP Flare) and Closed Drain Transfer Pumps / Caisson."
    ),
    "48": (
        "System 48 — Hazardous Open Drain Collection Network & Open Drain Caisson Pump",
        "Collects oily deck washdown, skid drip-pan drains, and bund drainage from classified hazardous process areas via liquid-sealed seal pots (preventing vapor migration between fire zones) into the Open Drain Caisson for oil skimming and recovery."
    ),
    "49": (
        "System 49 — CPP Office Building Potable Cold/Hot Water & Sanitary Utilities",
        "Supplies cold and hot potable water and utility connections to the Central Production Platform Office & Control Building."
    ),
    "50": (
        "System 50 — Instrument Air Desiccant Dryers, Receiver (V-5001) & Distribution",
        "Dual-tower heatless/heated regenerative desiccant Instrument Air Dryers (achieving Pressure Dew Point ≤ -40°C), wet/dry particulate & coalescing filters, dedicated Instrument Air Receiver (V-5001), priority isolation SDV, and redundant PCV regulation feeding all pneumatic control valves, ESDVs, SDVs, and BDVs."
    ),
    "51": (
        "System 51 — Main Air Compressors (3×50%), Utility Air Receiver (V-5101) & Distribution",
        "Three rotary-screw Air Compressor packages coordinated by a Master Control Panel supplying compressed air to both the Utility Air Receiver (V-5101: feeding Nitrogen Generation, air hoists, diaphragm pumps, and utility stations) and the prioritized Instrument Air system."
    ),
    "52": (
        "System 52 — Membrane Nitrogen Generator, HP N2 Booster, Receiver (V-5201) & Distribution",
        "Produces 97–99% pure gaseous Nitrogen from utility air via hollow-fiber Membrane separation, storing LP Nitrogen in Receiver V-5201 (for process purging, hot oil/chemical tank blanketing) and boosting HP Nitrogen for compressor Dry Gas Seal backup."
    ),
    "53": (
        "System 53 — Chemical Storage, Metering Injection Skids & Electrochlorination (Hypochlorite)",
        "Centralized chemical storage and positive-displacement metering pumps injecting gas/liquid Corrosion Inhibitors, Demulsifiers, Antifoam, Flocculant, and Make-up TEG, plus an Electrochlorination package generating Sodium Hypochlorite for seawater biofouling control."
    ),
    "54": (
        "System 54 — Diesel Fuel Bunkering, Centrifuge Purification, Bulk Storage & Distribution",
        "Receives marine gas oil / diesel from supply vessels through bunkering filters/meters into West and East Bulk Storage Tanks, removes water and sediment via a disc-stack Diesel Centrifuge, and transfers clean diesel to the GTGs (dual-fuel startup), Diesel Firewater Pumps, and Platform Cranes."
    ),
    "55": (
        "System 55 — Sanitary Black & Grey Water Collection & Sewage Treatment Unit (STU)",
        "Collects sanitary black and grey wastewater and processes it through biological aeration, clarification, and disinfection in the Sewage Treatment Unit prior to MARPOL-compliant overboard discharge."
    ),
    "56": (
        "System 56 — Waste Heat Recovery Units (WHRU 1 & 2) & Hot Oil (Therminol) Heating Medium Loop",
        "Closed-loop synthetic thermal fluid (Therminol) heating medium system recovering exhaust heat from the main Gas Turbines via WHRU No.1 & No.2 (equipped with N2-blanketed Expansion Tank, Circulation Pumps, Storage Tank, and Trim Cooler) to supply process heat to the Condensate Stabilizer Reboiler, TEG Reboiler, and Fuel Gas Heater."
    ),
    "57": (
        "System 57 — Platform Service / Utility Water Distribution Network",
        "Distributes general service water (supplied from the Living Quarters platform via Bridge CPB1) to chemical dilution skids, utility hose stations, cooling makeup, and deck maintenance points."
    ),
    "58": (
        "System 58 — Potable Water, Washdown Water & Demineralized Turbine Wash Water System",
        "Pressurized storage and distribution of Potable Water (feeding all platform Emergency Safety Showers, Eyewash Stations, and washrooms), Washdown Water, and ultra-pure Demineralized Turbine Wash Water for online/crank washing of Gas Turbine compressors."
    ),
    "60": (
        "System 60 — Main Gas Turbine Generator Packages A, B & C (PK-6001 / PK-6002 / PK-6003)",
        "Three dual-fuel (Fuel Gas / Diesel) Main Gas Turbine Generator sets providing primary electrical power generation for the entire CPP complex, complete with fuel gas/liquid fuel modules, lube oil cooling, fire suppression, online/crank water wash, and unit control panels."
    ),
    "80": (
        "System 80 — Diesel Firewater Pump Packages & Platform Firewater Ring Main Network",
        "NFPA-compliant offshore active fire protection backbone comprising independent Diesel-Engine-Driven Firewater Lift Pumps supplying a pressurized CuNi/GRE Firewater Ring Main across the Sub-Cellar, Cellar, Main, and Weather Decks, plus bridge interconnections to LQ (CPB1) and AQWA (CPB2)."
    ),
    "82": (
        "System 82 — Automatic Firewater Deluge & Spray Systems (Fire Zones 1 through 8)",
        "Dedicated Fire Zone Deluge Valve skid stations (FZ 1–4B on Cellar Deck, FZ 5 on Mezzanine Deck, FZ 6A–6C on Main Deck, FZ 7 on Weather Deck, FZ 8 on Sub-Cellar Deck) triggered automatically by the Fire & Gas (F&G / ICSS) system to provide high-density water spray cooling and fire suppression."
    ),
    "91": (
        "System 91 — West & East Offshore Pedestal Cranes",
        "Primary diesel-hydraulic West and East Offshore Pedestal Cranes for marine supply vessel cargo handling, connected to platform diesel fuel, utility air, and washdown water headers."
    ),
}


def build_narrative_for_subsystem(code, desc, sys_num, extracted):
    """Synthesize an authoritative, deeply detailed English Oil & Gas Process Engineering Dossier tailored to this subsystem."""
    sys_title, sys_overview = SYSTEM_GROUP_INFO.get(
        sys_num,
        (f"System {sys_num} — Offshore CPP Process & Utility System", "Core process and utility system installed on the Central Production Platform (CPP).")
    )

    eq_list = extracted["equipment"]
    lines_list = extracted["lines"]
    valves = extracted["valves"]
    insts = extracted["instruments"]
    tie_ins = extracted["tie_ins"]
    dwgs = extracted["drawings"]
    tps = extracted["tps"]

    if code.startswith("CPB1-"):
        area_name = "CPP–LQ Interconnecting Bridge (Bridge Link CPB1 to Living Quarters)"
    elif code.startswith("CPB2-"):
        area_name = "CPP–AQWA Interconnecting Bridge (Bridge Link CPB2 to AQWA Wellhead Platform)"
    elif code.startswith("CPFT-"):
        area_name = "Offshore Flare Tower Platform (CPFT)"
    else:
        area_name = "Central Production Platform Topside (CPPT)"

    fluid_counts = Counter(ln["fluid_code"] for ln in lines_list)
    class_counts = Counter(ln["spec_class"] for ln in lines_list)
    size_counts = Counter(ln["size"] for ln in lines_list)

    if fluid_counts:
        top_fluids = [f"{fc} ({FLUID_CODE_MAP.get(fc, fc)})" for fc, _ in fluid_counts.most_common(4)]
        fluid_summary = ", ".join(top_fluids)
    else:
        tp_fcs = Counter()
        for tp in tps:
            parts = tp.split("-")
            if len(parts) >= 5:
                tp_fcs[parts[4]] += 1
        top_fluids = [f"{fc} ({FLUID_CODE_MAP.get(fc, fc)})" for fc, _ in tp_fcs.most_common(3)]
        fluid_summary = ", ".join(top_fluids) if top_fluids else "Process / Utility Fluid per System Design"

    class_summary = ", ".join(
        f"{pc} [{PIPING_CLASS_MAP.get(pc, 'Piping Class ' + pc)}]"
        for pc, _ in class_counts.most_common(3)
    ) if class_counts else "As per P&ID Piping Material Specification"

    size_summary = ", ".join(f"{sz} ({cnt} lines)" for sz, cnt in size_counts.most_common(6)) if size_counts else "Multi-diameter process/utility headers & branches"

    psv_citations = [f"{v['tag']}" + (f" [{v['note']}]" if v.get("note") else "") for v in valves["safety_relief"][:6]]
    sdv_citations = [f"{v['tag']}" + (f" [{v['note']}]" if v.get("note") else "") for v in valves["shutdown_blowdown"][:6]]
    pcv_citations = [f"{v['tag']}" + (f" [{v['note']}]" if v.get("note") else "") for v in valves["control_regulating"][:8]]
    trip_citations = [i["tag"] for i in insts["alarms_trips"][:10]]
    tx_citations = [i["tag"] for i in insts["transmitters_controllers"][:10]]
    gauge_citations = [i["tag"] for i in insts["local_gauges"][:8]]

    from_ties = [t for t in tie_ins if t["dir"] == "FROM"]
    to_ties = [t for t in tie_ins if t["dir"] == "TO"]
    other_ties = [t for t in tie_ins if t["dir"] not in ("FROM", "TO")]

    # Section 1: Process Purpose & System Role
    purpose_paragraphs = [
        f"Subsystem **{code} ({desc})** is an integral part of **{sys_title}**, installed within the **{area_name}**, spanning **{len(dwgs)} P&ID drawings** and subdivided into **{len(tps)} Hydrotest Packages (`TP-...`)** for pre-commissioning mechanical integrity verification.",
        f"**Process Function & Platform Role:** {sys_overview}",
        f"**Fluid Service & Piping Specification Envelope:** This subsystem handles **{fluid_summary}**, utilizing line sizes of **{size_summary}** across piping material classes **{class_summary}**."
    ]
    if eq_list:
        eq_specs_preview = []
        for e in eq_list[:4]:
            sp_txt = "; ".join(e.get("specs", [])[:3])
            eq_specs_preview.append(f"**{e['tag']}** (*{e.get('name', 'Major Process Equipment')}*{(f' — {sp_txt}' if sp_txt else '')})")
        purpose_paragraphs.append(
            "**Associated Major Equipment on P&ID:** Key tagged equipment directly serviced by or integrated within this subsystem includes: " + "; ".join(eq_specs_preview) + "."
        )

    # Section 2: Detailed Step-by-Step Operating Philosophy & Process Flow
    flow_steps = []
    if from_ties:
        src_strs = [f"**{t['desc']}** (Drawing `{t['target_dwg']}`)" for t in from_ties[:5]]
        flow_steps.append(
            f"**1. Upstream Feed & Battery Limit Tie-Ins:** Process/utility fluid enters the battery limit of Subsystem `{code}` via off-page inter-drawing connections from: " + ", ".join(src_strs) + "."
        )
    elif other_ties:
        src_strs = [f"**{t['desc']}** (`{t['target_dwg']}`)" for t in other_ties[:4]]
        flow_steps.append(
            f"**1. System Interface Connections:** Subsystem `{code}` interfaces with adjacent P&ID circuits via: " + ", ".join(src_strs) + "."
        )
    else:
        flow_steps.append(
            f"**1. Upstream Supply & Isolation:** Feed enters Subsystem `{code}` from the upstream generation/separation header on drawing `{dwgs[0]['dwg'] if dwgs else 'P&ID'}` through manual/automated battery-limit isolation valves."
        )

    sample_lines = [f"`{ln['line_no']}`" for ln in lines_list[:8]]
    if eq_list:
        eq_detail_lines = []
        for e in eq_list[:4]:
            sp_str = " | ".join(e.get("specs", []))
            eq_detail_lines.append(f"**{e['tag']} — {e.get('name', '')}** ({sp_str if sp_str else 'on drawing ' + e['dwg']})")
        flow_steps.append(
            f"**2. Core Equipment Routing & Process Operation:** Fluid is routed through primary process piping ({', '.join(sample_lines) if sample_lines else 'highlighted on P&ID'}) into the main equipment: "
            + "; ".join(eq_detail_lines)
            + ". Within this equipment envelope, the system performs residence-time holdup, phase separation, heat transfer, or pressure boosting in accordance with the design operating pressure and temperature envelope."
        )
    else:
        flow_steps.append(
            f"**2. Header Distribution & Interconnecting Piping Network:** Subsystem `{code}` operates as a critical collection/distribution piping network comprising **{len(lines_list)} tagged lines** (including {', '.join(sample_lines) if sample_lines else 'the color-highlighted branches on P&ID'}), routing fluid across **{len(dwgs)} P&ID sheets** with double-block or manual isolation valves at each branch take-off."
        )

    if pcv_citations or tx_citations:
        ctrl_parts = []
        if pcv_citations:
            ctrl_parts.append("control / regulating valves **" + ", ".join(pcv_citations) + "**")
        if tx_citations:
            ctrl_parts.append("process transmitters & controllers **" + ", ".join(tx_citations) + "**")
        flow_steps.append(
            f"**3. Dynamic Process Control (Pressure, Level & Flow Regulation):** Steady-state operating parameters within `{code}` are automatically modulated by "
            + " operating in closed-loop feedback with ".join(ctrl_parts)
            + ". Control valve stations are configured with isolation block valves and manual globe bypass valves (`VGL`) to permit online maintenance without interrupting platform operations."
        )

    drain_lines = [f"`{ln['line_no']}`" for ln in lines_list if ln["fluid_code"] in ("DG", "DC", "DP", "AV", "VH", "VL", "VF")][:6]
    if to_ties:
        dst_strs = [f"**{t['desc']}** (Drawing `{t['target_dwg']}`)" for t in to_ties[:6]]
        flow_steps.append(
            f"**4. Downstream Distribution, Venting & Drainage:** Conditioned fluid from `{code}` is delivered downstream to: "
            + ", ".join(dst_strs)
            + (f". Auxiliary drain and vent branches ({', '.join(drain_lines)}) route accumulated liquids or relief gas to the respective Closed/Open Drain or Flare headers." if drain_lines else ".")
        )
    elif drain_lines:
        flow_steps.append(
            f"**4. Downstream Delivery & Auxiliary Drains/Vents:** Main flow is distributed to downstream platform consumers, while low-point liquid drains and high-point vents ({', '.join(drain_lines)}) discharge safely to the platform drainage and vent collection headers."
        )

    # Section 3: Process Control, ESD/PSD Interlocks & Overpressure Protection
    safety_points = []
    if psv_citations:
        safety_points.append(
            f"**Overpressure Protection (PSV / TSV Relief Philosophy):** Equipment and piping within `{code}` are protected against blocked-outlet, control-valve failure, thermal expansion, and external fire-case overpressure per API RP 520/521 by pressure relief valves **{', '.join(psv_citations)}**. Upstream/downstream isolation block valves on dual PSV configurations incorporate Castell/Fortress mechanical key interlocks (`SPKY` / `CSO` / `LO`) to guarantee 100% relief capacity online at all times."
        )
    if sdv_citations or trip_citations:
        safety_points.append(
            f"**Emergency Shutdown (ESD), Process Shutdown (PSD) & SIS Interlocks:** Upon detection of abnormal process excursions by Safety Instrumented System (SIS) initiators ({'such as **' + ', '.join(trip_citations) + '**' if trip_citations else 'PAHH / PALL / LAHH / LALL voting logic'}), the Integrated Control and Safety System (ICSS) de-energizes solenoid valves (`SDY`/`BDY`) to drive automated shutdown/blowdown valves (**{', '.join(sdv_citations) if sdv_citations else 'associated SDV/BDV/XV valves'}**) to their fail-safe state (`Fail-Close` for isolation or `Fail-Open` for depressurization/priority shedding)."
        )
    if gauge_citations:
        safety_points.append(
            f"**Local Field Monitoring & Operator Verification:** Field operators monitor real-time local pressure, differential pressure, temperature, and liquid level directly at the skid/vessel via local gauges and sight glasses: **{', '.join(gauge_citations)}**."
        )
    if not safety_points:
        safety_points.append(
            "**Mechanical Isolation & Piping Integrity:** The piping circuit is designed to the governing ASME B31.3 pressure-temperature rating (Piping Class), equipped with manual block valves (`VB`), non-return check valves (`VC`) to prevent backflow, and high-point vents / low-point drains for positive LOTO (Lock-Out / Tag-Out) isolation."
        )

    # Section 4: Flow Diagram Blocks
    flow_diagram = {
        "upstream": [
            {"title": t["desc"][:46] or "Upstream Feed Tie-In", "sub": t["target_dwg"]}
            for t in (from_ties[:3] or other_ties[:2])
        ] or [{"title": f"System {sys_num} Upstream Supply", "sub": dwgs[0]["dwg"] if dwgs else "Upstream Battery Limit"}],
        "core": (
            [{"title": f"{e['tag']} — {e.get('name','')[:32]}", "sub": e["dwg"]} for e in eq_list[:3]]
            + [{"title": f"Line {ln['line_no']}", "sub": f"Size {ln['size']} • Class {ln['spec_class']}"} for ln in lines_list[:3]]
        )[:4] or [{"title": f"Subsystem {code} Piping", "sub": f"Across {len(dwgs)} P&ID Drawings"}],
        "control_safety": (
            [{"title": v["tag"], "sub": v.get("note") or "Overpressure Relief Valve"} for v in valves["safety_relief"][:2]]
            + [{"title": v["tag"], "sub": v.get("note") or "Automated Shutdown / Blowdown"} for v in valves["shutdown_blowdown"][:2]]
            + [{"title": v["tag"], "sub": v.get("note") or "Modulating Control Valve"} for v in valves["control_regulating"][:2]]
        )[:4] or [{"title": f"{len(valves['manual_check'])} Block & Check Valves", "sub": "Branch Isolation & Backflow Prevention"}],
        "downstream": [
            {"title": t["desc"][:46] or "Downstream Consumer Tie-In", "sub": t["target_dwg"]}
            for t in (to_ties[:3] or other_ties[2:4])
        ] or [{"title": "Downstream Consumers & Headers", "sub": dwgs[-1]["dwg"] if dwgs else "Downstream Battery Limit"}],
    }

    # Section 5: Pre-Commissioning, Commissioning & Operations Checklist
    if sys_num in ("50", "51", "52"):
        comm_checklist = [
            "Execute high-velocity dry air blowing and cleanliness inspection of all piping headers and internal coating of air/nitrogen receivers (`V-5001` / `V-5101` / `V-5201`) prior to final manhole boxing-up.",
            "Verify Instrument Air Pressure Dew Point (PDP ≤ -40°C at operating pressure) and Nitrogen purity (≥ 97–99% N2) before energizing pneumatic instrument headers.",
            "Complete pneumatic/service leak testing of all Hydrotest Packages (`TP-...`) strictly within the red boundary flags indicated on the P&ID markup drawings.",
            "Perform functional loop & cause-and-effect testing of priority load-shedding interlocks (e.g., low-low pressure trip `PALL-5005` closing `SDV-5004` at `8.62 barg`) and verify staged `PCV` pressure setpoints.",
            "Verify mechanical key-interlock sequences (`SPKY`) on dual `PSV` isolation block valves (`CSO`/`CSC`)."
        ]
    elif sys_num in ("80", "82"):
        comm_checklist = [
            "Complete hydrostatic pressure testing and high-velocity flushing of all Firewater Ring Main (`CPPT-80-*`) and Deluge (`CPPT-82-*`) piping prior to installing spray nozzles to prevent nozzle plugging.",
            "Conduct Deluge Valve trip testing across all activation modes: automatic F&G solenoid actuation, Local Manual Release Station (LMRS), and manual bypass line operation.",
            "Perform full-flow wet discharge or nozzle air-test verification for each Fire Zone (`FZ 1` through `FZ 8`) and confirm free gravity drainage (`DG`) after system reset."
        ]
    elif sys_num in ("42", "43", "45", "47", "48"):
        comm_checklist = [
            "Verify continuous positive free-draining slope across all HP/LP Flare headers and Closed/Open Drain headers toward the KO Drums / Closed Drain Drum / Caissons with zero liquid pockets.",
            "For Flare and Closed Drain circuits: perform Nitrogen purging to reduce oxygen concentration below < 1.0% vol O2 prior to hydrocarbon introduction.",
            "For Hazardous and Non-Hazardous Open Drain networks: fill and verify liquid levels in all deck water-seal pots / seal loops to prevent vapor migration between fire zones."
        ]
    else:
        comm_checklist = [
            f"Complete hydrostatic / pneumatic pressure testing across all **{len(tps)} Hydrotest Packages (`TP-...`)** belonging to Subsystem `{code}` between the designated red boundary flags, followed by de-spading and final gasket reinstatement (Flange Management / Joint Integrity).",
            "Execute line flushing, chemical cleaning (where required), drying, and Nitrogen purging / inerting (< 1% vol O2) of all hydrocarbon-wetted equipment and piping.",
            "Perform full-stroke testing, fail-safe closure verification, and ICSS loop checks for all `SDV`, `BDV`, `PCV`, and `LCV` valves, and calibrate field transmitters (`PIT`, `LIT`, `FIT`, `TIT`).",
            "Verify Car-Seal-Open (`CSO` / `LO`) and Car-Seal-Closed (`CSC` / `LC`) valve lineup and valid `PSV` bench-test certification prior to Hydrocarbon-In / RFSU (Ready For Start-Up)."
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

    print("2/3 Building detailed English Oil & Gas P&ID dossiers for all 167 Subsystems...")
    dossiers = {}

    for code, s_cat in sorted(idx["subsystems"].items()):
        desc = s_cat["desc"] or FALLBACK_SUBSYS_DESC.get(code, f"Subsystem {code}")
        s_cat["desc"] = desc
        parts = code.split("-")
        sys_num = parts[1] if len(parts) >= 2 else "00"

        page_tasks = []
        seen_dwgs = set()
        for pref in s_cat["pages"]:
            sp = pref["page"]
            dwg = pref["dwg"]
            seen_dwgs.add(dwg)
            sp_info = idx["subsys_pages"][str(sp)]
            s_geom = sp_info["subsystems"].get(code, {})
            page_tasks.append(("subsys", sp, dwg, s_geom.get("polys", []), s_geom.get("full_bbox"), pref.get("zones", [])))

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

            for eq_tag, eh in p_ana["eq_headers"].items():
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

            for eq_tag, c_pts in p_ana["canvas_eq_positions"].items():
                if eq_tag in eq_map:
                    continue
                for cx, cy, c_box in c_pts:
                    if min_dist_to_segments(cx, cy, segs) <= 85 * scale:
                        eq_map[eq_tag] = {
                            "tag": eq_tag,
                            "name": "Process Equipment / Package on P&ID",
                            "specs": [],
                            "dwg": dwg,
                            "box": c_box,
                        }
                        break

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

            for mv in p_ana["manual_valves"]:
                if min_dist_to_segments(mv["cx"], mv["cy"], segs) <= 34 * scale:
                    valve_manual[mv["tag"]] = {
                        "tag": mv["tag"],
                        "type": mv["prefix"],
                        "dwg": dwg,
                        "box": mv["box"],
                    }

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

    print("3/3 Saving English subsys_dossiers.json, updated pid_index.json & enriched page_tags.json...")
    with open(DOSSIERS_PATH, "w", encoding="utf-8") as f:
        json.dump(dossiers, f, ensure_ascii=False, separators=(",", ":"))
    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, separators=(",", ":"))
    with open(TAGS_PATH, "w", encoding="utf-8") as f:
        json.dump(page_tags, f, ensure_ascii=False, separators=(",", ":"))

    doc_s.close()
    doc_h.close()
    sz_mb = os.path.getsize(DOSSIERS_PATH) / (1024 * 1024)
    print(f"Done! Saved {len(dossiers)} English subsystem dossiers to {DOSSIERS_PATH} ({sz_mb:.2f} MB)")


if __name__ == "__main__":
    main()
