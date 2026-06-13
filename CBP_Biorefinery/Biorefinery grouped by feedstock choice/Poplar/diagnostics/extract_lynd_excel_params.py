"""
Extract reference parameters from Lynd 2017 Case 4 Excel TEA.
File: Case4 advanced case.xlsm
Output: diagnostics/lynd_excel_params.json
"""

import openpyxl
import json
import os

EXCEL_PATH = (
    "/Users/kmg6685/BioSteam_Testing/LCA_TEA_SAF/Biosteam-LCA-TEA-JF/"
    "Code_In_Development/Lee Lynd 2017 Validation Case Studies/"
    "CBP_Bioreactor_BioSTEAM/CBP_Biorefinery/Case4 advanced case.xlsm"
)

OUTPUT_DIR = (
    "/Users/kmg6685/BioSteam_Testing/LCA_TEA_SAF/Biosteam-LCA-TEA-JF/"
    "Code_In_Development/Lee Lynd 2017 Validation Case Studies/"
    "CBP_Bioreactor_BioSTEAM/CBP_Biorefinery/Biorefinery grouped by feedstock choice/"
    "Poplar/diagnostics"
)

OUTPUT_JSON = os.path.join(OUTPUT_DIR, "lynd_excel_params.json")

results = {
    "source_file": EXCEL_PATH,
    "sheet_names": [],
    "capex": {},
    "opex": {},
    "pellets": {},
    "dcfror_results": {},
    "boiler": {},
    "parameter_table": {},
    "raw_sheets": {}
}

print(f"Opening {EXCEL_PATH} ...")
wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, keep_vba=False, data_only=True)
results["sheet_names"] = wb.sheetnames
print(f"Sheets: {wb.sheetnames}")

# ─────────────────────────────────────────────────
# Helper: dump entire sheet as list of rows (non-empty)
# ─────────────────────────────────────────────────
def dump_sheet(ws, max_rows=300):
    rows_out = []
    # Chart sheets don't have iter_rows
    if not hasattr(ws, 'iter_rows'):
        return [["[CHART SHEET - no tabular data]"]]
    try:
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= max_rows:
                break
            if any(c is not None for c in row):
                rows_out.append([str(c) if c is not None else "" for c in row])
    except Exception as e:
        rows_out.append([f"[ERROR reading sheet: {e}]"])
    return rows_out

# ─────────────────────────────────────────────────
# CAPEX sheet
# ─────────────────────────────────────────────────
print("\n--- CAPEX sheet ---")
ws_capex = wb["CAPEX"]
capex_rows = dump_sheet(ws_capex, max_rows=400)
results["raw_sheets"]["CAPEX"] = capex_rows

print(f"  Total non-empty rows: {len(capex_rows)}")
for r in capex_rows[:50]:
    print("  ", r)

# ─────────────────────────────────────────────────
# OPEX sheet
# ─────────────────────────────────────────────────
print("\n--- OPEX sheet ---")
ws_opex = wb["OPEX"]
opex_rows = dump_sheet(ws_opex, max_rows=300)
results["raw_sheets"]["OPEX"] = opex_rows

print(f"  Total non-empty rows: {len(opex_rows)}")
for r in opex_rows[:60]:
    print("  ", r)

# ─────────────────────────────────────────────────
# Pellets sheet
# ─────────────────────────────────────────────────
print("\n--- Pellets sheet ---")
ws_pellets = wb["Pellets"]
pellets_rows = dump_sheet(ws_pellets, max_rows=200)
results["raw_sheets"]["Pellets"] = pellets_rows

print(f"  Total non-empty rows: {len(pellets_rows)}")
for r in pellets_rows:
    print("  ", r)

# ─────────────────────────────────────────────────
# new (advanced) DCFROR sheet
# ─────────────────────────────────────────────────
dcfror_sheet_name = "new (advanced) DCFROR "
print(f"\n--- {dcfror_sheet_name} sheet ---")
ws_dcf = wb[dcfror_sheet_name]
dcf_rows = dump_sheet(ws_dcf, max_rows=200)
results["raw_sheets"]["DCFROR"] = dcf_rows

print(f"  Total non-empty rows: {len(dcf_rows)}")
for r in dcf_rows[:80]:
    print("  ", r)

# ─────────────────────────────────────────────────
# parameter table sheet
# ─────────────────────────────────────────────────
print("\n--- parameter table sheet ---")
ws_param = wb["parameter table"]
param_rows = dump_sheet(ws_param, max_rows=300)
results["raw_sheets"]["parameter_table"] = param_rows

print(f"  Total non-empty rows: {len(param_rows)}")
for r in param_rows:
    print("  ", r)

# ─────────────────────────────────────────────────
# TCI sheet
# ─────────────────────────────────────────────────
print("\n--- TCI sheet ---")
ws_tci = wb["TCI"]
tci_rows = dump_sheet(ws_tci, max_rows=100)
results["raw_sheets"]["TCI"] = tci_rows

print(f"  Total non-empty rows: {len(tci_rows)}")
for r in tci_rows:
    print("  ", r)

# ─────────────────────────────────────────────────
# old DCFROR sheet (for baseline comparison)
# ─────────────────────────────────────────────────
print("\n--- old DCFROR sheet ---")
ws_old_dcf = wb["old DCFROR"]
old_dcf_rows = dump_sheet(ws_old_dcf, max_rows=150)
results["raw_sheets"]["old_DCFROR"] = old_dcf_rows

print(f"  Total non-empty rows: {len(old_dcf_rows)}")
for r in old_dcf_rows[:80]:
    print("  ", r)

# ─────────────────────────────────────────────────
# MESP vs Scale sheet
# ─────────────────────────────────────────────────
print("\n--- MESP vs Scale sheet ---")
ws_mesp = wb["MESP vs Scale"]
mesp_rows = dump_sheet(ws_mesp, max_rows=100)
results["raw_sheets"]["MESP_vs_Scale"] = mesp_rows

print(f"  Total non-empty rows: {len(mesp_rows)}")
for r in mesp_rows:
    print("  ", r)

# ─────────────────────────────────────────────────
# Efficiency sheet
# ─────────────────────────────────────────────────
print("\n--- Efficiency sheet ---")
ws_eff = wb["Efficiency"]
eff_rows = dump_sheet(ws_eff, max_rows=100)
results["raw_sheets"]["Efficiency"] = eff_rows

print(f"  Total non-empty rows: {len(eff_rows)}")
for r in eff_rows:
    print("  ", r)

# ─────────────────────────────────────────────────
# Cotreatment sheet (may have boiler / steam info)
# ─────────────────────────────────────────────────
print("\n--- Cotreatment sheet ---")
ws_co = wb["Cotreatment"]
co_rows = dump_sheet(ws_co, max_rows=200)
results["raw_sheets"]["Cotreatment"] = co_rows

print(f"  Total non-empty rows: {len(co_rows)}")
for r in co_rows[:60]:
    print("  ", r)

# ─────────────────────────────────────────────────
# NREL assumptions sheet
# ─────────────────────────────────────────────────
print("\n--- NREL assumptions sheet ---")
ws_nrel = wb["NREL assumptions"]
nrel_rows = dump_sheet(ws_nrel, max_rows=200)
results["raw_sheets"]["NREL_assumptions"] = nrel_rows

print(f"  Total non-empty rows: {len(nrel_rows)}")
for r in nrel_rows:
    print("  ", r)

# ─────────────────────────────────────────────────
# Save JSON
# ─────────────────────────────────────────────────
os.makedirs(OUTPUT_DIR, exist_ok=True)
with open(OUTPUT_JSON, "w") as f:
    json.dump(results, f, indent=2, default=str)

print(f"\n\nSaved to {OUTPUT_JSON}")
wb.close()
