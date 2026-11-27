import os
import json
from collections import defaultdict, Counter

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS_DATA_DIR = os.path.join(BASE_DIR, "docs", "data")
SUBSYS_DOSSIERS_PATH = os.path.join(DOCS_DATA_DIR, "subsys_dossiers.json")
SYSTEM_DOSSIERS_PATH = os.path.join(DOCS_DATA_DIR, "system_dossiers.json")

from build_subsystem_dossiers import SYSTEM_GROUP_INFO

AREA_INFO = {
    "CPPT": (
        "Central Production Platform Topside (CPPT)",
        "Main offshore Central Production Platform topside facility housing primary three-phase separation, gas compression, TEG dehydration, mercury removal, cryogenic HCDP recovery, condensate stabilization, produced water treatment, power generation, and centralized utilities."
    ),
    "CPB1": (
        "CPP–LQ Interconnecting Bridge (Bridge Link CPB1 to Living Quarters)",
        "Structural interconnecting bridge linking the Central Production Platform (CPPT) with the Living Quarters Platform (LQ), carrying critical life-safety firewater, instrument/utility air, diesel fuel, potable/service water, chemical, and closed-drain headers."
    ),
    "CPB2": (
        "CPP–AQWA Interconnecting Bridge (Bridge Link CPB2 to AQWA Wellhead Platform)",
        "Structural interconnecting bridge linking the Central Production Platform (CPPT) with the bridge-linked AQWA Wellhead Platform, routing multiphase production risers/headers, high-pressure water injection, firewater, instrument/utility air, utility gas, diesel, and potable water."
    ),
    "CPFT": (
        "Offshore Flare Tower Platform (CPFT)",
        "Dedicated remote bridge-supported Offshore Flare Tower structure safely isolating high-radiation thermal relief combustion (HP Flare, LP Flare, and Pilot/Ignition Gas headers) away from manned topside process and accommodation areas."
    ),
}

DISTINCT_SUBSYS_HEX = [
    "#ea580c", "#2563eb", "#059669", "#9333ea", "#0891b2",
    "#db2777", "#ca8a04", "#4f46e5", "#65a30d", "#c026d3",
    "#0284c7", "#0d9488", "#7c3aed", "#15803d", "#475569",
    "#86198f", "#4d7c0f", "#1d4ed8", "#a21caf", "#92400e",
]


def hex_to_rgb(h):
    h = h.lstrip("#")
    return [int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)]


def build_system_dossiers():
    with open(SUBSYS_DOSSIERS_PATH, "r", encoding="utf-8") as f:
        sub_dossiers = json.load(f)

    grouped = defaultdict(list)
    for sc in sorted(sub_dossiers.keys()):
        parts = sc.split("-")
        sys_code = f"{parts[0]}-{parts[1]}" if len(parts) >= 2 else sc
        grouped[sys_code].append(sc)

    system_dossiers = {}

    for sys_code, sub_codes in sorted(grouped.items()):
        parts = sys_code.split("-")
        fac_prefix = parts[0] if parts else "CPPT"
        sys_num = parts[1] if len(parts) > 1 else "00"

        sys_group_title, sys_overview = SYSTEM_GROUP_INFO.get(
            sys_num,
            (f"System {sys_num} — Offshore CPP Process & Utility System",
             "Integrated offshore process and utility system installed on the Central Production Platform complex.")
        )
        area_name, area_desc = AREA_INFO.get(
            fac_prefix,
            ("Offshore CPP Complex", "Central Production Platform offshore complex.")
        )

        # Clean concise title without redundant "System XX — " prefix for display alongside sys_code
        short_title = sys_group_title.split("—", 1)[1].strip() if "—" in sys_group_title else sys_group_title
        if fac_prefix != "CPPT":
            short_title = f"{short_title} ({fac_prefix} Facility Scope)"

        # Aggregate across all constituent subsystems
        subsystems_detail = []
        eq_map = {}
        line_map = {}
        dwg_map = {}
        valves_agg = {
            "safety_relief": {},
            "shutdown_blowdown": {},
            "control_regulating": {},
            "manual_check": {},
        }
        inst_agg = {
            "transmitters_controllers": {},
            "alarms_trips": {},
            "local_gauges": {},
        }
        tie_ins_agg = []
        seen_ties = set()
        tps_agg = []
        seen_tps = set()
        fluid_counter = Counter()
        class_counter = Counter()
        size_counter = Counter()

        for idx_s, sc in enumerate(sub_codes):
            sd = sub_dossiers[sc]
            sub_hex = DISTINCT_SUBSYS_HEX[idx_s % len(DISTINCT_SUBSYS_HEX)]

            sub_eq_tags = [e["tag"] for e in sd.get("equipment", [])]
            subsystems_detail.append({
                "code": sc,
                "desc": sd.get("desc", ""),
                "hex": sub_hex,
                "drawings_count": len(sd.get("drawings", [])),
                "equipment_count": len(sd.get("equipment", [])),
                "lines_count": len(sd.get("lines", [])),
                "tps_count": len(sd.get("tps", [])),
                "key_equipment": sub_eq_tags[:6],
                "drawings": [d["dwg"] for d in sd.get("drawings", [])],
            })

            for e in sd.get("equipment", []):
                etag = e["tag"]
                if etag not in eq_map:
                    eq_map[etag] = {**e, "subsystems": [sc]}
                else:
                    if sc not in eq_map[etag]["subsystems"]:
                        eq_map[etag]["subsystems"].append(sc)
                    if len(e.get("specs", [])) > len(eq_map[etag].get("specs", [])):
                        eq_map[etag]["specs"] = e["specs"]

            for ln in sd.get("lines", []):
                lno = ln["line_no"]
                if lno not in line_map:
                    line_map[lno] = {**ln, "subsys": sc}
                    fluid_counter[f"{ln['fluid_code']} ({ln['fluid_name']})"] += 1
                    class_counter[ln["spec_class"]] += 1
                    size_counter[ln["size"]] += 1

            for dw in sd.get("drawings", []):
                dno = dw["dwg"]
                if dno not in dwg_map:
                    dwg_map[dno] = {
                        "dwg": dno,
                        "title": dw.get("title", ""),
                        "subsys_page": dw.get("subsys_page"),
                        "hydro_page": dw.get("hydro_page"),
                        "zones": list(dw.get("zones", [])),
                        "subsystems": [sc],
                    }
                else:
                    if sc not in dwg_map[dno]["subsystems"]:
                        dwg_map[dno]["subsystems"].append(sc)
                    for z in dw.get("zones", []):
                        if z not in dwg_map[dno]["zones"]:
                            dwg_map[dno]["zones"].append(z)

            for vk in valves_agg:
                for v in sd.get("valves", {}).get(vk, []):
                    vtag = v["tag"]
                    if vtag not in valves_agg[vk]:
                        valves_agg[vk][vtag] = {**v, "subsys": sc}
                    elif v.get("note") and not valves_agg[vk][vtag].get("note"):
                        valves_agg[vk][vtag]["note"] = v["note"]

            for ik in inst_agg:
                for it in sd.get("instruments", {}).get(ik, []):
                    itag = it["tag"]
                    if itag not in inst_agg[ik]:
                        inst_agg[ik][itag] = {**it, "subsys": sc}
                    elif it.get("note") and not inst_agg[ik][itag].get("note"):
                        inst_agg[ik][itag]["note"] = it["note"]

            for ti in sd.get("tie_ins", []):
                tkey = (ti["dir"], ti["target_dwg"], ti["desc"])
                if tkey not in seen_ties:
                    seen_ties.add(tkey)
                    tie_ins_agg.append({**ti, "subsys": sc})

            for tp in sd.get("tps", []):
                if tp not in seen_tps:
                    seen_tps.add(tp)
                    tps_agg.append({"tp": tp, "subsys": sc})

        eq_list = sorted(eq_map.values(), key=lambda x: x["tag"])
        lines_list = sorted(line_map.values(), key=lambda x: x["line_no"])
        dwgs_list = sorted(dwg_map.values(), key=lambda x: (x["subsys_page"] or 999, x["hydro_page"] or 999, x["dwg"]))
        valves_final = {k: sorted(v.values(), key=lambda x: x["tag"]) for k, v in valves_agg.items()}
        inst_final = {k: sorted(v.values(), key=lambda x: x["tag"]) for k, v in inst_agg.items()}

        # Separate external tie-ins vs internal inter-drawing tie-ins
        internal_dwg_set = {d["dwg"] for d in dwgs_list}
        external_ties = [t for t in tie_ins_agg if t["target_dwg"] not in internal_dwg_set]
        final_ties = external_ties if external_ties else tie_ins_agg

        top_fluids = ", ".join(f"{k} [{v} lines]" for k, v in fluid_counter.most_common(5)) or "Vendor Skid / Equipment Trim Piping"
        top_classes = ", ".join(f"{k} [{v} lines]" for k, v in class_counter.most_common(5)) or "Per Project Piping Material Specification"
        eq_summary_tags = ", ".join(f"`{e['tag']}` ({e['name']})" if e.get("name") else f"`{e['tag']}`" for e in eq_list[:8])

        # Build System-Level Purpose Paragraphs
        purpose_paragraphs = [
            f"**System `{sys_code}` ({short_title})** forms an integrated functional system within **{area_name}**, partitioned into **{len(sub_codes)} commissioning subsystem{'s' if len(sub_codes) != 1 else ''}** ({', '.join(f'`{s}`' for s in sub_codes)}) across **{len(dwgs_list)} P&ID drawing{'s' if len(dwgs_list) != 1 else ''}** and **{len(tps_agg)} hydrotest package{'s' if len(tps_agg) != 1 else ''}**.",
            f"**Process Engineering Role & Design Intent:** {sys_overview} {area_desc}",
            (
                f"**Equipment & Piping Scope:** Across all {len(sub_codes)} constituent subsystems, System `{sys_code}` encompasses "
                f"**{len(eq_list)} major tagged equipment item{'s' if len(eq_list) != 1 else ''}** ({eq_summary_tags if eq_summary_tags else 'interconnecting headers and inline valve stations'}), "
                f"**{len(lines_list)} tagged piping lines** (predominant services: *{top_fluids}*), and piping material classes **{top_classes}**."
            ),
        ]

        # Build System-Level Multi-Subsystem Flow & Operating Steps
        flow_steps = []
        from_ties = [t for t in final_ties if t["dir"] == "FROM"]
        to_ties = [t for t in final_ties if t["dir"] == "TO"]
        if from_ties:
            src_str = "; ".join(f"**{t['desc']}** (`{t['target_dwg']}` via `{t['subsys']}`)" for t in from_ties[:4])
            flow_steps.append(f"**Upstream System Battery Limits & Feed Supply:** Process/utility media enter System `{sys_code}` from upstream interfaced facilities including {src_str}.")
        else:
            flow_steps.append(f"**System Feed & Origination:** System `{sys_code}` originates directly at dedicated topside machinery/storage packages or riser battery limits within **{area_name}**.")

        for idx_s, sdet in enumerate(subsystems_detail, 1):
            eq_note = f" — incorporating {', '.join(f'`{k}`' for k in sdet['key_equipment'])}" if sdet["key_equipment"] else ""
            flow_steps.append(
                f"**Subsystem `{sdet['code']}` ({sdet['desc']}):** Operates as functional stage {idx_s}/{len(subsystems_detail)} of System `{sys_code}`{eq_note}, "
                f"comprising {sdet['lines_count']} tagged piping lines and {sdet['tps_count']} pressure test pack{'s' if sdet['tps_count'] != 1 else ''} across {sdet['drawings_count']} P&ID sheet{'s' if sdet['drawings_count'] != 1 else ''}."
            )

        if to_ties:
            dst_str = "; ".join(f"**{t['desc']}** (`{t['target_dwg']}` from `{t['subsys']}`)" for t in to_ties[:4])
            flow_steps.append(f"**Downstream Distribution & Off-System Discharges:** Conditioned streams exit System `{sys_code}` to downstream consumers and disposal headers including {dst_str}.")

        # Build System-Level Safety, Control & Safeguarding Philosophy
        psv_list = valves_final["safety_relief"]
        sdv_list = valves_final["shutdown_blowdown"]
        pcv_list = valves_final["control_regulating"]
        trip_list = inst_final["alarms_trips"]
        tx_list = inst_final["transmitters_controllers"]

        psv_str = ", ".join(
            f"`{v['tag']}` [{v['subsys']}]" + (f" ({v['note']})" if v.get("note") else "")
            for v in psv_list[:8]
        )
        sdv_str = ", ".join(f"`{v['tag']}` [{v['subsys']}]" for v in sdv_list[:8])
        pcv_str = ", ".join(f"`{v['tag']}`" for v in pcv_list[:6])
        trip_str = ", ".join(f"`{t['tag']}`" for t in trip_list[:6])

        safety_points = [
            (
                f"**Overpressure Protection (API RP 520 / 521):** "
                + (
                    f"System `{sys_code}` incorporates **{len(psv_list)} safety relief device{'s' if len(psv_list) != 1 else ''}** "
                    f"({psv_str}) "
                    f"protecting pressure vessels, heat exchangers, and blocked-in piping sections against blocked-outlet, thermal expansion, and external fire scenarios."
                    if psv_list else
                    f"Overpressure protection for System `{sys_code}` is governed by piping design pressure ratings exceeding maximum upstream shut-in head and interfaced header relief protection."
                )
            ),
            (
                f"**Emergency Shutdown (ESD / PSD) & Depressurization (SIS):** "
                + (
                    f"Equipped with **{len(sdv_list)} automated shutdown / blowdown valve{'s' if len(sdv_list) != 1 else ''}** "
                    f"({sdv_str}) actuated by the Safety Instrumented System (SIS / ICSS) to isolate inventory boundaries and execute controlled depressurization upon confirmed process upset or Fire & Gas detection."
                    if sdv_list else
                    f"Boundary isolation across System `{sys_code}` is achieved via double-block-and-bleed / positive mechanical isolation valves (`{len(valves_final['manual_check'])}` manual & check valves) and upstream package trip interlocks."
                )
            ),
            (
                f"**Modulating Process Control & SIS Trip Initiators:** "
                f"Continuous pressure, flow, temperature, and level regulation across the {len(sub_codes)} subsystems is maintained by "
                f"**{len(pcv_list)} control/regulating valve{'s' if len(pcv_list) != 1 else ''}** "
                + (f"({pcv_str}), " if pcv_list else ", ")
                + f"**{len(tx_list)} process transmitters/controllers**, and **{len(trip_list)} alarm/shutdown trip functions** "
                + (f"({trip_str})." if trip_list else "monitored continuously in the Central Control Room (CCR).")
            ),
        ]

        # Build 4-Stage System Block Flow Diagram
        up_nodes = [{"title": t["target_dwg"], "sub": f"FROM: {t['desc']} ({t['subsys']})"} for t in from_ties[:5]]
        if not up_nodes:
            up_nodes = [{"title": f"{sys_code} Feed Battery Limit", "sub": area_name}]

        core_nodes = [
            {
                "title": f"{sdet['code']} ({sdet['lines_count']} lines • {sdet['tps_count']} TPs)",
                "sub": sdet["desc"] + (f" | Key Eq: {', '.join(sdet['key_equipment'][:3])}" if sdet["key_equipment"] else "")
            }
            for sdet in subsystems_detail[:8]
        ]
        if len(subsystems_detail) > 8:
            core_nodes.append({
                "title": f"+ {len(subsystems_detail) - 8} Additional Subsystems",
                "sub": ", ".join(s["code"] for s in subsystems_detail[8:])
            })

        ctrl_nodes = []
        for v in (psv_list[:2] + sdv_list[:2] + pcv_list[:2]):
            ctrl_nodes.append({"title": f"{v['tag']} ({v['subsys']})", "sub": v.get("note") or "Safeguarding / Control Valve"})
        if not ctrl_nodes:
            ctrl_nodes = [{"title": f"{len(valves_final['manual_check'])} Isolation / Check Valves", "sub": f"{len(inst_final['local_gauges']) + len(tx_list)} Field Instruments"}]

        dn_nodes = [{"title": t["target_dwg"], "sub": f"TO: {t['desc']} ({t['subsys']})"} for t in to_ties[:5]]
        if not dn_nodes:
            dn_nodes = [{"title": f"{sys_code} Downstream Consumers", "sub": "Platform Distribution & Safe Disposal"}]

        comm_checklist = [
            f"**Subsystem-by-Subsystem Mechanical Completion (MC):** Verify P&ID line-walk punch clearance across all {len(dwgs_list)} drawings and {len(sub_codes)} subsystems ({', '.join(f'`{s}`' for s in sub_codes)}) prior to System `{sys_code}` turnover.",
            f"**Hydrostatic / Pneumatic Pressure Testing:** Complete and certify all **{len(tps_agg)} Hydrotest Test Packs (`TP-...`)** within System `{sys_code}`, ensuring 100% reinstatement of spades, blinds, orifice plates, inline instruments, and PSVs at red boundary flags.",
            f"**Flushing, Blowing, Drying & Gross Leak Testing:** Execute system-wide cleanliness verification, dew-point drying / N2-He service leak testing across inter-subsystem tie-in welds before introducing live process or utility fluids.",
            f"**ICSS / SIS Loop & Cause-and-Effect Verification:** Function-test all {len(tx_list)} transmitters, {len(pcv_list)} modulating control loops, {len(sdv_list)} ESD/BDV shutdown valves, and {len(psv_list)} relief certificates across System `{sys_code}` for Ready-for-Commissioning (RFC) handover.",
        ]

        primary_hex = "#f59e0b"
        system_dossiers[sys_code] = {
            "is_system": True,
            "code": sys_code,
            "desc": short_title,
            "sys_group_title": sys_group_title,
            "area_name": area_name,
            "hex": primary_hex,
            "rgb": hex_to_rgb(primary_hex),
            "subsystems": sub_codes,
            "subsystems_detail": subsystems_detail,
            "purpose_paragraphs": purpose_paragraphs,
            "flow_steps": flow_steps,
            "safety_points": safety_points,
            "flow_diagram": {
                "upstream": up_nodes,
                "core": core_nodes,
                "control_safety": ctrl_nodes,
                "downstream": dn_nodes,
            },
            "comm_checklist": comm_checklist,
            "drawings": dwgs_list,
            "equipment": eq_list,
            "lines": lines_list,
            "valves": valves_final,
            "instruments": inst_final,
            "tie_ins": final_ties,
            "tps": tps_agg,
        }

    with open(SYSTEM_DOSSIERS_PATH, "w", encoding="utf-8") as f:
        json.dump(system_dossiers, f, ensure_ascii=False, separators=(",", ":"))

    size_mb = os.path.getsize(SYSTEM_DOSSIERS_PATH) / (1024 * 1024)
    print(f"Generated {len(system_dossiers)} System dossiers -> {SYSTEM_DOSSIERS_PATH} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    build_system_dossiers()
