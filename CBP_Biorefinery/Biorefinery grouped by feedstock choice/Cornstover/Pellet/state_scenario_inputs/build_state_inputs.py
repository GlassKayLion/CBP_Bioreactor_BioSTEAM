"""Build state_inputs_2024.csv for the SAF A / SAF B state scenario analysis.

Sources (2026-11-17, verified as noted in the run notes):
  Electricity: EIA, "2024 Total Electric Industry - Average Retail Price (cents/kWh)",
    Electric Sales, Revenue, and Average Price, Table 4 (forms EIA-861, -861S, -861U),
    Industrial column. U.S. total 8.13 = the model's ELECTRICITY_PRICE (parameters.py).
  Natural gas: EIA, Natural Gas Annual 2024, Table 23, "Average price of natural gas
    delivered to consumers by state and sector, 2024", Industrial, $/Mcf.
    $/Mcf -> $/MMBtu with the U.S. heat content 1.036 MMBtu/Mcf (EIA Natural Gas
    Monthly, 2024 monthly values 1,035-1,039 Btu/cf); $/MMBtu -> $/kg with the model's
    own factor 0.050128 kg^-1 per ($/MMBtu)^-1 (parameters.py NATURAL_GAS_PRICE note).
  Labor: model formula (cbp_etj_biorefinery_cornstover_kubis.py LABOR_COST_2024):
    9 supervisory x chemical-engineer wage (SOC 17-2041) + 51 hourly x industrial
    machinery mechanic wage (SOC 49-9041), Humbird 2011 Table 31 headcounts; state
    mean annual wages from BLS OEWS May 2025 (feedstock_master_doc.xlsx, 'State Cost
    Summary'; TX 17-2041 $144,350 checked against BLS May 2025). Where BLS publishes no
    17-2041 wage (10 areas), the all-state mean $120,824 the baseline uses (Kay 2026-11-17).
  Corn stover: BT23 mm-med, $70/dt, summed by state (feedstock_master_doc.xlsx,
    'County Pivot (dt by Scenario)'); plant demand 83,383.33 kg/h dry x 8,410 h.
"""
import sys
import pandas as pd

MASTER = sys.argv[1]
OUT = sys.argv[2]

ELEC_CENTS_2024 = {  # EIA Table 4, 2024, Industrial
    'Connecticut': 17.12, 'Maine': 12.46, 'Massachusetts': 18.19, 'New Hampshire': 16.21,
    'Rhode Island': 19.70, 'Vermont': 11.58, 'New Jersey': 11.93, 'New York': 9.17,
    'Pennsylvania': 7.87, 'Illinois': 8.83, 'Indiana': 8.15, 'Michigan': 8.26, 'Ohio': 7.10,
    'Wisconsin': 8.54, 'Iowa': 6.80, 'Kansas': 7.73, 'Minnesota': 9.15, 'Missouri': 7.87,
    'Nebraska': 7.66, 'North Dakota': 7.25, 'South Dakota': 8.28, 'Delaware': 8.49,
    'District of Columbia': 10.80, 'Florida': 8.50, 'Georgia': 7.21, 'Maryland': 10.01,
    'North Carolina': 7.77, 'South Carolina': 6.84, 'Virginia': 8.99, 'West Virginia': 7.81,
    'Alabama': 7.25, 'Kentucky': 6.50, 'Mississippi': 6.81, 'Tennessee': 6.21,
    'Arkansas': 6.61, 'Louisiana': 5.61, 'Oklahoma': 5.84, 'Texas': 6.12, 'Arizona': 7.90,
    'Colorado': 8.62, 'Idaho': 7.69, 'Montana': 7.59, 'Nevada': 8.64, 'New Mexico': 5.43,
    'Utah': 7.86, 'Wyoming': 7.96, 'California': 21.53, 'Oregon': 8.05, 'Washington': 6.61,
    'Alaska': 19.31, 'Hawaii': 34.13}
ELEC_US = 8.13
NG_USD_PER_MCF_2024 = {  # EIA NGA 2024 Table 23, Industrial ('--' for DC -> omitted)
    'Alabama': 4.14, 'Alaska': 6.35, 'Arizona': 5.33, 'Arkansas': 7.84, 'California': 11.48,
    'Colorado': 7.61, 'Connecticut': 6.80, 'Delaware': 10.83, 'Florida': 6.00, 'Georgia': 4.84,
    'Hawaii': 28.35, 'Idaho': 5.08, 'Illinois': 6.62, 'Indiana': 5.53, 'Iowa': 5.77,
    'Kansas': 4.29, 'Kentucky': 3.66, 'Louisiana': 3.32, 'Maine': 8.74, 'Maryland': 12.07,
    'Massachusetts': 13.17, 'Michigan': 7.60, 'Minnesota': 5.10, 'Mississippi': 4.50,
    'Missouri': 8.46, 'Montana': 6.25, 'Nebraska': 4.48, 'Nevada': 10.69,
    'New Hampshire': 9.28, 'New Jersey': 8.62, 'New Mexico': 5.63, 'New York': 11.75,
    'North Carolina': 5.47, 'North Dakota': 2.21, 'Ohio': 7.73, 'Oklahoma': 3.03,
    'Oregon': 6.91, 'Pennsylvania': 9.19, 'Rhode Island': 13.05, 'South Carolina': 4.88,
    'South Dakota': 5.29, 'Tennessee': 4.01, 'Texas': 2.52, 'Utah': 7.75, 'Vermont': 4.52,
    'Virginia': 4.35, 'Washington': 12.13, 'West Virginia': 3.93, 'Wisconsin': 5.78,
    'Wyoming': 4.73}
NG_US = 4.07
MMBTU_PER_MCF = 1.036
KG_FACTOR = 0.050128            # $/kg per $/MMBtu (parameters.py)
CHEM_ENG_ALLSTATE = 120824      # baseline all-state mean (cbp_etj_biorefinery_cornstover_kubis.py)
MACH_MECH_ALLSTATE = 69824
N_SUP, N_HOURLY = 9, 51
PLANT_DT = 83383.33 * 8410 / 907.18474

assert len(ELEC_CENTS_2024) == 51 and len(NG_USD_PER_MCF_2024) == 50

def ng_kg(mcf):
    return mcf / MMBTU_PER_MCF * KG_FACTOR

scs = pd.read_excel(MASTER, sheet_name='State Cost Summary', header=2)
scs.columns = ['abbr', 'state', 'elec_sheet', 'elec_mwh_sheet', 'ng_sheet', 'chem_eng', 'mach_mech',
               'r1', 'r2']
scs['state'] = scs['state'].fillna('District of Columbia')
cp = pd.read_excel(MASTER, sheet_name='County Pivot (dt by Scenario)')
stover = cp[cp['Model Feedstock'] == 'Corn Stover'].groupby('State')['mm-med (dt/yr)'].sum()

rows = []
for _, r in scs.iterrows():
    st = r.state
    ce = r.chem_eng if pd.notna(r.chem_eng) else CHEM_ENG_ALLSTATE
    mm = r.mach_mech
    rows.append(dict(
        state=st, abbr=r.abbr,
        electricity_usd_per_kwh=ELEC_CENTS_2024[st] / 100,
        ng_usd_per_mcf=NG_USD_PER_MCF_2024.get(st),
        ng_usd_per_kg=ng_kg(NG_USD_PER_MCF_2024[st]) if st in NG_USD_PER_MCF_2024 else None,
        chem_eng_wage=ce, chem_eng_wage_imputed=pd.isna(r.chem_eng), mach_mech_wage=mm,
        labor_cost_usd_per_yr=N_SUP * ce + N_HOURLY * mm,
        cornstover_mm_med_dt_per_yr=float(stover.get(st, 0.0)),
        stover_supports_one_plant=float(stover.get(st, 0.0)) >= PLANT_DT,
        elec_sheet_cents=r.elec_sheet, ng_sheet_usd_per_mcf=r.ng_sheet))
df = pd.DataFrame(rows).sort_values('state')
ref = pd.DataFrame([
    dict(state='US average (same basis)', abbr='US', electricity_usd_per_kwh=ELEC_US / 100,
         ng_usd_per_mcf=NG_US, ng_usd_per_kg=ng_kg(NG_US), chem_eng_wage=CHEM_ENG_ALLSTATE,
         chem_eng_wage_imputed=False, mach_mech_wage=MACH_MECH_ALLSTATE,
         labor_cost_usd_per_yr=N_SUP * CHEM_ENG_ALLSTATE + N_HOURLY * MACH_MECH_ALLSTATE),
    dict(state='Model baseline (Henry Hub NG)', abbr='BASE', electricity_usd_per_kwh=0.0813,
         ng_usd_per_mcf=None, ng_usd_per_kg=0.1099, chem_eng_wage=CHEM_ENG_ALLSTATE,
         chem_eng_wage_imputed=False, mach_mech_wage=MACH_MECH_ALLSTATE,
         labor_cost_usd_per_yr=N_SUP * CHEM_ENG_ALLSTATE + N_HOURLY * MACH_MECH_ALLSTATE)])
df = pd.concat([ref, df], ignore_index=True)
assert abs(df.loc[1, 'labor_cost_usd_per_yr'] - 4648440) < 1, df.loc[1, 'labor_cost_usd_per_yr']
df.to_csv(OUT, index=False)

# report: sheet vs EIA
d = df.iloc[2:].copy()
d['elec_diff'] = d.electricity_usd_per_kwh * 100 - d.elec_sheet_cents
d['ng_diff'] = d.ng_usd_per_mcf - d.ng_sheet_usd_per_mcf
print(f'rows: {len(df)} (2 reference + {len(d)} states/DC); plant demand {PLANT_DT:,.0f} dt/yr')
print(f'electricity: sheet off by > 0.05 c/kWh in {(d.elec_diff.abs() > 0.05).sum()} of '
      f'{d.elec_sheet_cents.notna().sum()} states')
print(d.loc[d.elec_diff.abs() > 0.05, ['abbr', 'elec_sheet_cents', 'electricity_usd_per_kwh', 'elec_diff']]
      .assign(electricity_usd_per_kwh=lambda x: x.electricity_usd_per_kwh * 100).round(2).to_string(index=False))
print(f'natural gas: sheet off by > $0.05/Mcf in {(d.ng_diff.abs() > 0.05).sum()} of '
      f'{d.ng_sheet_usd_per_mcf.notna().sum()} states')
print('imputed chem-eng wage:', ', '.join(d.loc[d.chem_eng_wage_imputed, 'abbr']))
print('states supporting one plant:', ', '.join(d.loc[d.stover_supports_one_plant == True, 'abbr']))
