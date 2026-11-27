import json
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS_DATA_DIR = os.path.join(BASE_DIR, "docs", "data")
SUBSYS_DOSSIERS_PATH = os.path.join(DOCS_DATA_DIR, "subsys_dossiers.json")
SYSTEM_DOSSIERS_PATH = os.path.join(DOCS_DATA_DIR, "system_dossiers.json")

# Verified Heat & Material Balance Operating Data & Process Topology from Official CPP Topside PFDs
# (PQ-CPPT-PRO-PFD-MPC-00001-01 through PQ-CPPT-PRO-PFD-MPC-00010-01, Rev N02)
PFD_SYSTEM_OPERATING_DATA = {
    "10": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00002-01 (Rev N02)",
        "operating_envelope": "Inlet Manifold & Separator V-1001 Operating: 34.5 → 34.2 barg, 29.8°C (Gas Outlet: 33.6 barg, 29.4°C, ~336.2 MMSCFD; Design: 46.0 barg / 93°C / -46°C)",
        "pfd_flow_chain": "Wellhead Risers / Pig Receivers R-3201/3202/3203 (34.5 barg, 29.8°C) ➔ Inlet Separator No.1 V-1001 (34.2 barg, 29.8°C) ➔ Overhead Gas to Production Compressor Suction Scrubber V-1102 (33.6 barg, 29.4°C) | Hydrocarbon Condensate (Stream 101) to Three-Phase Separator V-3402 (19.0 barg) | Produced Water (Stream 4) to De-oiling/Desanding Hydrocyclones",
    },
    "20": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00002-01 (Rev N02)",
        "operating_envelope": "Inlet Separator V-2001 Operating: 34.5 → 34.2 barg, 29.8°C (Gas Outlet: 33.6 barg, 29.4°C, ~336.2 MMSCFD; Design: 46.0 barg / 93°C / -46°C)",
        "pfd_flow_chain": "Symmetrical Inlet Manifold (34.5 barg, 29.8°C) ➔ Inlet Separator No.2 V-2001 (34.2 barg, 29.8°C) ➔ Overhead Gas to Production Compressor Suction Scrubber V-2102 (33.6 barg, 29.4°C) | Condensate (Stream 102) to Three-Phase Separator V-3402 | Produced Water to Hydrocyclones",
    },
    "32": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00002-01 (Rev N02)",
        "operating_envelope": "Subsea Trunkline Pig Receivers R-3201/3202/3203 (and Future R-3204/3205) Operating: 34.5 barg, 29.8°C (Design: 91.4 barg, FV / 93–121°C, -29°C)",
        "pfd_flow_chain": "KLWA / CVWA / AQWB Subsea Trunklines & AQWA Bridge Riser (34.5 barg, 29.8°C) ➔ Pig Receivers R-3201 / R-3202 / R-3203 ➔ Symmetrical Production Inlet Manifold ➔ Inlet Separators V-1001 & V-2001",
    },
    "11": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00003-01 (Rev N02)",
        "operating_envelope": "Suction Scrubber V-1102: 28.9–29.4 barg, 32.7–33.6°C ➔ Production Compressor C-1101 Discharge: 76.8 barg, 99.9°C ➔ Aftercooler E-1102 Outlet: 76.1 barg, 48.9°C (14.2 MW duty; Design: 88.0 barg / 177°C)",
        "pfd_flow_chain": "Common Suction Manifold (29.4 barg, 33.6°C) ➔ Production Compressor Suction Scrubber No.1 V-1102 (28.9 barg, 32.7°C) ➔ GT-1101 Driven Production Compressor C-1101 (76.8 barg, 99.9°C) ➔ Aftercooler E-1102 (76.1 barg, 48.9°C, 355.4 MMSCFD) ➔ Glycol Contactor No.1 V-1202 (Anti-surge UIC recycle to V-1102; Scrubber condensate to V-3402)",
    },
    "21": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00003-01 (Rev N02)",
        "operating_envelope": "Suction Scrubber V-2102: 28.9–29.4 barg, 32.7–33.6°C ➔ Production Compressor C-2101 Discharge: 76.8 barg, 99.9°C ➔ Aftercooler E-2102 Outlet: 76.1 barg, 48.9°C (14.2 MW duty; Design: 88.0 barg / 177°C)",
        "pfd_flow_chain": "Common Suction Manifold (29.4 barg, 33.6°C) ➔ Production Compressor Suction Scrubber No.2 V-2102 (28.9 barg, 32.7°C) ➔ GT-2101 Driven Production Compressor C-2101 (76.8 barg, 99.9°C) ➔ Aftercooler E-2102 (76.1 barg, 48.9°C) ➔ Glycol Contactor No.2 V-2202",
    },
    "12": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00004-01 (Rev N02)",
        "operating_envelope": "Glycol Contactor V-1202 Inlet: 76.1 barg, 48.9°C ➔ Contactor Overhead: 75.4 barg, 49.8°C ➔ Glycol Cooler E-1202 & Filter Coalescer F-1202 Outlet: 74.0 barg, 50.1°C, 354.7 MMSCFD (Lean TEG feed: 79 barg, 96.1 → 58.8°C; Design: 88.0 barg / 121°C)",
        "pfd_flow_chain": "Production Compressor Aftercooler E-1102 (76.1 barg, 48.9°C) ➔ Glycol Contactor No.1 V-1202 (counter-current TEG absorption) ➔ Lean Glycol/Gas Exchanger E-1202 (326 kW) ➔ Outlet Filter Coalescer F-1202 (74.0 barg, 50.1°C) ➔ DPCU Gas/Gas Exchanger E-1302-01/02 (Rich TEG bottoms to Glycol Flash Drum & Regeneration)",
    },
    "22": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00004-01 (Rev N02)",
        "operating_envelope": "Glycol Contactor V-2202 Inlet: 76.1 barg, 48.9°C ➔ Contactor Overhead: 75.4 barg, 49.8°C ➔ Glycol Cooler E-2202 & Filter Coalescer F-2202 Outlet: 74.0 barg, 50.1°C, 354.7 MMSCFD (Design: 88.0 barg / 121°C)",
        "pfd_flow_chain": "Production Compressor Aftercooler E-2102 (76.1 barg, 48.9°C) ➔ Glycol Contactor No.2 V-2202 ➔ Glycol Cooler E-2202 ➔ Outlet Filter Coalescer F-2202 (74.0 barg, 50.1°C) ➔ DPCU Gas/Gas Exchanger E-2302-01/02",
    },
    "13": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00005-01 (Rev N02)",
        "operating_envelope": "Gas/Gas Exchanger E-1302-01/02 Tube: 74.0 → 72.6 barg, 50.1 → 12.7°C (10.155 MW) ➔ Expander EXP-1301 / Cold Separator V-1303: 58.4 barg, -0.1°C ➔ E-1302 Shell Outlet: 56.8 barg, 38.9°C ➔ Booster Compressor C-1301 Discharge: 63.7 barg, 48.6°C (Liquid Heater E-1303: 19.0 barg, -5.0 → 17.5°C; Design: 88.0 barg / -46°C)",
        "pfd_flow_chain": "Dehydrated Gas from F-1202 (74.0 barg, 50.1°C) ➔ E-1302-01/02 Tube Side (72.6 barg, 12.7°C) ➔ Expander Suction Scrubber V-1302 ➔ Turbo-Expander EXP-1301 / JT Valve (58.4 barg, -0.1°C) ➔ Cold Separator V-1303 ➔ E-1302-01/02 Shell Side (56.8 barg, 38.9°C) ➔ Booster Compressor C-1301 (63.7 barg, 48.6°C) ➔ Mercury Removal Inlet Coalescer F-1401 (Cold liquids via Liquid Heater E-1303 to V-3402)",
    },
    "23": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00005-01 (Rev N02)",
        "operating_envelope": "Gas/Gas Exchanger E-2302-01/02 Tube: 74.0 → 72.6 barg, 50.1 → 12.7°C (10.155 MW) ➔ Expander EXP-2301 / Cold Separator V-2303: 58.4 barg, -0.1°C ➔ E-2302 Shell Outlet: 56.8 barg, 38.9°C ➔ Booster Compressor C-2301 Discharge: 63.7 barg, 48.6°C (Design: 88.0 barg / -46°C)",
        "pfd_flow_chain": "Dehydrated Gas from F-2202 (74.0 barg, 50.1°C) ➔ E-2302-01/02 Tube Side (72.6 barg, 12.7°C) ➔ Expander Suction Scrubber V-2302 ➔ Turbo-Expander EXP-2301 / JT Valve (58.4 barg, -0.1°C) ➔ Cold Separator V-2303 ➔ E-2302-01/02 Shell Side (56.8 barg, 38.9°C) ➔ Booster Compressor C-2301 (63.7 barg, 48.6°C) ➔ Mercury Removal Inlet Coalescer F-2401",
    },
    "14": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00006-01 (Rev N02)",
        "operating_envelope": "MRU Inlet Coalescer F-1401: 63.7 barg, 48.6°C, 350.5 MMSCFD ➔ Mercury Adsorber V-1401 ➔ Dust Filter F-1402 Outlet: 62.4 barg, 47.9°C (Design: 88.0 barg / 121°C / -46°C)",
        "pfd_flow_chain": "Booster Compressor C-1301 (63.7 barg, 48.6°C) ➔ Mercury Inlet Filter Coalescer F-1401 ➔ Fixed-Bed Mercury Adsorber V-1401 ➔ Mercury Outlet Filter F-1402 (62.4 barg, 47.9°C) ➔ Pipeline Compressor Suction Scrubber V-1501 (339.4 MMSCFD) & Low-BTU Fuel Gas System (11.1 MMSCFD)",
    },
    "24": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00006-01 (Rev N02)",
        "operating_envelope": "MRU Inlet Coalescer F-2401: 63.7 barg, 48.6°C, 350.5 MMSCFD ➔ Mercury Adsorber V-2401 ➔ Dust Filter F-2402 Outlet: 62.4 barg, 47.9°C (Design: 88.0 barg / 121°C / -46°C)",
        "pfd_flow_chain": "Booster Compressor C-2301 (63.7 barg, 48.6°C) ➔ Mercury Inlet Filter Coalescer F-2401 ➔ Fixed-Bed Mercury Adsorber V-2401 ➔ Mercury Outlet Filter F-2402 (62.4 barg, 47.9°C) ➔ Pipeline Compressor Suction Scrubber V-2501 & Fuel Gas System",
    },
    "15": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00007-01 (Rev N02)",
        "operating_envelope": "Suction Scrubber V-1501: 61.5–62.4 barg, 47.5–47.9°C (Design 152 barg) ➔ Pipeline Compressor C-1501 Discharge: 140.7 barg, 121.1°C ➔ Aftercooler E-1501 Outlet: 140.0 barg, 54.4°C (17.92 MW duty; Design: 173.0 barg / 204°C)",
        "pfd_flow_chain": "MRU Treated Gas (62.4 barg, 47.9°C) ➔ Pipeline Compressor Suction Scrubber No.1 V-1501 (61.5 barg, 47.5°C) ➔ Pipeline Compressor C-1501 (140.7 barg, 121.1°C) ➔ Pipeline Aftercooler E-1501 (140.0 barg, 54.4°C, 320.2 MMSCFD) ➔ Sales Gas Fiscal Metering Header PK-3101/3102/3103",
    },
    "25": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00007-01 (Rev N02)",
        "operating_envelope": "Suction Scrubber V-2501: 61.5–62.4 barg, 47.5–47.9°C (Design 152 barg) ➔ Pipeline Compressor C-2501 Discharge: 140.7 barg, 121.1°C ➔ Aftercooler E-2501 Outlet: 140.0 barg, 54.4°C (17.92 MW duty; Design: 173.0 barg / 204°C)",
        "pfd_flow_chain": "MRU Treated Gas (62.4 barg, 47.9°C) ➔ Pipeline Compressor Suction Scrubber No.2 V-2501 (61.5 barg, 47.5°C) ➔ Pipeline Compressor C-2501 (140.7 barg, 121.1°C) ➔ Pipeline Aftercooler E-2501 (140.0 barg, 54.4°C) ➔ Sales Gas Fiscal Metering Header PK-3101/3102/3103",
    },
    "31": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00007-01 (Rev N02)",
        "operating_envelope": "Sales Gas Fiscal Metering PK-3101/3102/3103 (3×50%) & Analyser Shelter PK-3104 Operating: 140.0 → 138.9 barg, 54.4 → 54.2°C, 640.5 MMSCFD (Design: 173.0 barg / 121°C)",
        "pfd_flow_chain": "Combined Pipeline Aftercoolers E-1501 & E-2501 Header (140.0 barg, 54.4°C, 640.5 MMSCFD) ➔ Fiscal Ultrasonic Metering Runs PK-3101 / PK-3102 / PK-3103 (sampled continuously by PK-3104 Moisture/BTU/H2S/C1–C9+ Gas Chromatographs) ➔ Sales Gas Pig Launcher L-3301 (138.9 barg, 54.2°C) ➔ SSIV ➔ Export Gas Pipeline to Shore",
    },
    "33": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00007-01 & 00009-01 (Rev N02)",
        "operating_envelope": "Sales Gas Launcher L-3301: 138.9 barg, 54.2°C (Design 173 barg / 121°C) | Condensate Launcher L-3302: 17.2 barg, 48.4°C (Design 31 barg / 121°C)",
        "pfd_flow_chain": "Sales Gas Metering Header (138.9 barg, 54.2°C) ➔ Sales Gas Launcher L-3301 ➔ Subsea Export Gas Trunkline to Shore | Stabilized Condensate Pumps P-3501A/B/C (17.2 barg, 48.4°C) ➔ Condensate Launcher L-3302 ➔ FSO Export Pipeline",
    },
    "34": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00008-01 & 00009-01 (Rev N02)",
        "operating_envelope": "Three-Phase Separator V-3402: 19.0 barg, 26.4°C (Design 28 barg) ➔ Feed/Bottoms Exchanger E-3405A/B: 19.0 → 10.9 barg, 26.4 → 101.5°C ➔ Condensate Stabilizer V-3404: 10.8 barg top (81.6°C) / 11.0 barg bottom (182.5°C, Reboilers E-3402A/B 7.37 MW) ➔ Bottoms Cooler E-3404 Outlet: 8.3 barg, 48.0°C",
        "pfd_flow_chain": "HP/MP Condensate Feeds ➔ Three-Phase Separator V-3402 (19.0 barg, 26.4°C, 23,360 SBPD) ➔ Feed/Bottoms Exchangers E-3405A/B (tube side, preheated to 98.7–101.5°C) ➔ Condensate Stabilizer V-3404 (reboiled via P-3402A/B & Hot-Oil E-3402A/B at 182.5°C; overhead condensed via E-3403 to Reflux Drum V-3405 at 9.5 barg, 60°C & Reflux Pumps P-3403A/B) ➔ Stabilized Bottoms via E-3405A/B (shell, 95.7°C) & Bottoms Cooler E-3404 (8.3 barg, 48.0°C) ➔ Condensate Transfer Pumps P-3501A/B/C",
    },
    "35": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00009-01 (Rev N02)",
        "operating_envelope": "Condensate Transfer Pumps P-3501A/B/C (3×50%, 82 m³/h each) Suction: 8.3 barg, 48.0°C ➔ Discharge: 17.2 barg, 48.4°C, 19,510 SBPD (Design: 46.0 barg / 121°C)",
        "pfd_flow_chain": "Stabilizer Bottoms Cooler E-3404 (8.3 barg, 48.0°C) ➔ Condensate Transfer Pumps P-3501A/B/C (17.2 barg, 48.4°C, RVP-controlled) ➔ Fiscal Condensate Metering & BS&W Analyser ➔ Condensate Pig Launcher L-3302 ➔ FSO Export Line (Minimum flow & off-spec recycle to V-3402)",
    },
    "30": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00010-01 (Rev N02)",
        "operating_envelope": "VRU 1st Stage (V-3001-01 / C-3001-01 / E-3001-01): 8.7–15.7 barg suction, 60°C ➔ 27.1 barg, 113.9°C ➔ cooled to 55°C | VRU 2nd Stage (V-3001-02 / C-3001-02 / E-3001-02): 18.2 barg, 64.2°C suction ➔ 36.9 barg, 82.2°C discharge (Design: 24 / 46 barg, 177°C)",
        "pfd_flow_chain": "Stabilizer Reflux Off-Gas (9.5 → 8.7 barg) ➔ 1st Stage Scrubber V-3001-01 ➔ 1st Stage Compressor C-3001-01 (27.1 barg, 113.9°C) ➔ Intercooler E-3001-01 + V-3402 Flash Gas (19.0 barg) ➔ 2nd Stage Scrubber V-3001-02 (18.2 barg) ➔ 2nd Stage Compressor C-3001-02 ➔ Aftercooler E-3001-02 (36.9 barg, 82.2°C) ➔ Recycled to Inlet Separators V-1001/V-2001 & High-BTU Fuel Gas",
    },
    "36": {
        "pfd_ref": "PQ-CPPT-PRO-PFD-MPC-00001-01 & UFD-00002-01",
        "operating_envelope": "Produced Water Desanding & De-oiling Hydrocyclones, Degassing Drum & Booster/Injection Pumps P-3602A–C / P-3603A–C (Jetting Pumps ED-3601A/B Design: 46.0 barg / 93°C, 40 m³/h)",
        "pfd_flow_chain": "Produced Water from Inlet Separators V-1001/V-2001 & Three-Phase Separator V-3402 ➔ Desanding & De-oiling Hydrocyclones ➔ Produced Water Degassing Drum ➔ PW Booster Pumps P-3602A/B/C ➔ Water Injection Pumps P-3603A/B/C to AQWA Water Injection / Treated Overboard / FSO",
    },
    "54": {
        "pfd_ref": "PQ-CPPT-PRO-UFD-MPC-00008-01 & P&ID 00248–00250",
        "operating_envelope": "Diesel Bunkering Inlet Filter F-5402: 4.0 barg, 22–34°C (Design 10 barg / 74°C) ➔ Bulk Storage Tanks T-5401 & T-5402: Atmospheric, 213 m³ each (22–34°C) ➔ Transfer Pumps P-5401A/B: -0.34 barg suction to 11.49 barg discharge (Design 17 barg / 74°C, 5 m³/h) ➔ Filter Coalescer F-5403",
        "pfd_flow_chain": "Supply Vessel Bunkering Hose Connection (4.0 barg) ➔ Check Valves VC-54001/VC-54002 ➔ Diesel Inlet Filter F-5402 ➔ Check Valve VC-54003 ➔ West Bulk Tank T-5401 ➔ Diesel Centrifuge Package PK-5401 (P-5401-01/CF-5401/P-5401-02/F-5401) ➔ East Bulk Tank T-5402 ➔ Diesel Transfer Pumps P-5401A/B (11.49 barg) ➔ Filter Coalescer F-5403 ➔ Distribution to GTGs, Pedestal Cranes CR-9101/9102, Firewater Pump & CLQU Bridge",
    },
}


def enrich_all():
    with open(SUBSYS_DOSSIERS_PATH, "r", encoding="utf-8") as f:
        sub_db = json.load(f)
    with open(SYSTEM_DOSSIERS_PATH, "r", encoding="utf-8") as f:
        sys_db = json.load(f)

    sub_updated = 0
    for sc, d in sub_db.items():
        parts = sc.split("-")
        sys_num = parts[1] if len(parts) >= 2 else ""
        pfd_info = PFD_SYSTEM_OPERATING_DATA.get(sys_num)
        if not pfd_info:
            continue
        d["pfd_ref"] = pfd_info["pfd_ref"]
        d["pfd_operating_envelope"] = pfd_info["operating_envelope"]
        d["pfd_flow_chain"] = pfd_info["pfd_flow_chain"]

        pfd_bullet = (
            f"**Official PFD Operating Conditions & Process Train Topology ({pfd_info['pfd_ref']}):** "
            f"{pfd_info['operating_envelope']}. **Master Process Flow Path:** {pfd_info['pfd_flow_chain']}."
        )
        # Replace or insert cleanly without duplicating on re-runs
        d["purpose_paragraphs"] = [p for p in d.get("purpose_paragraphs", []) if "Official PFD Operating Conditions" not in p]
        d["purpose_paragraphs"].insert(1, pfd_bullet)
        sub_updated += 1

    sys_updated = 0
    for sysc, d in sys_db.items():
        parts = sysc.split("-")
        sys_num = parts[1] if len(parts) >= 2 else ""
        pfd_info = PFD_SYSTEM_OPERATING_DATA.get(sys_num)
        if not pfd_info:
            continue
        d["pfd_ref"] = pfd_info["pfd_ref"]
        d["pfd_operating_envelope"] = pfd_info["operating_envelope"]
        d["pfd_flow_chain"] = pfd_info["pfd_flow_chain"]

        pfd_bullet = (
            f"**Official PFD Heat & Material Balance Envelope ({pfd_info['pfd_ref']}):** "
            f"{pfd_info['operating_envelope']}. **End-to-End Equipment Flow Topology:** {pfd_info['pfd_flow_chain']}."
        )
        d["purpose_paragraphs"] = [p for p in d.get("purpose_paragraphs", []) if "Official PFD Heat & Material Balance" not in p]
        d["purpose_paragraphs"].insert(1, pfd_bullet)
        sys_updated += 1

    with open(SUBSYS_DOSSIERS_PATH, "w", encoding="utf-8") as f:
        json.dump(sub_db, f, ensure_ascii=False, separators=(",", ":"))
    with open(SYSTEM_DOSSIERS_PATH, "w", encoding="utf-8") as f:
        json.dump(sys_db, f, ensure_ascii=False, separators=(",", ":"))

    print(f"Enriched {sub_updated} Subsystem dossiers and {sys_updated} System dossiers with official PFD P/T & flow data.")


if __name__ == "__main__":
    enrich_all()
