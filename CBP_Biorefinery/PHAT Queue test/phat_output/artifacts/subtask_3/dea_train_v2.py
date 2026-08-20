"""
DEA Plasticizer Train (Diethyl Adipate Synthesis Module) — Alternative Implementation
Simplified version using basic thermosteam setup without explicit NRTL initialization.
"""

import biosteam as bst
import thermosteam as tmo
import numpy as np

# ============================================================================
# 1. CHEMICAL DEFINITIONS & SETUP
# ============================================================================

# Define pseudo-components with essential properties
# Use rho (liquid density, kg/m³) to calculate molar volume

adipic_acid_chem = tmo.Chemical('AdipicAcid',
                                search_db=False,
                                phase='s',  # solid feedstock
                                MW=146.14,
                                Hf=-957000,
                                Hfus=0,
                                Hvap=0,
                                Cn=150,
                                rho=1360)  # Solid density kg/m³

dea_chem = tmo.Chemical('DiethylAdiapate',
                        search_db=False,
                        phase='l',  # liquid at typical conditions
                        MW=202.25,
                        Hf=-800000,
                        Cn=300,
                        Hvap=50000,
                        rho=1010)  # Liquid density kg/m³, typical for esters

ptsa_chem = tmo.Chemical('pTsOH',
                         search_db=False,
                         phase='s',
                         MW=172.20,
                         Hf=-377000,
                         Cn=200,
                         rho=1240)  # Solid density kg/m³

# Create a chemicals object with our pseudo-components + standard ones
chems_list = tmo.Chemicals(['Water', 'Ethanol', 'CO2', adipic_acid_chem, dea_chem, ptsa_chem])

# Set up BioSTEAM's thermodynamic model using the public API
tmo.settings.set_thermo(tmo.Thermo(chems_list))

print(f"✓ Chemical set initialized: {len(chems_list)} chemicals")
print(f"  Standard: Water, Ethanol, CO2")
print(f"  Pseudo-components: AdipicAcid, DiethylAdiapate, pTsOH")

# ============================================================================
# 2. FEED STREAMS — PLACEHOLDER & ADIPIC ACID
# ============================================================================

# Ethanol feed to DEA train (placeholder for standalone validation)
f_ETJ = 0.6  # 60% of ethanol to ETJ train
ethanol_flow_total = 10000.0  # kg/hr (approximate)
dea_ethanol_flow = ethanol_flow_total * (1 - f_ETJ)  # 40% to DEA

ethanol_to_DEA = bst.Stream('Ethanol_to_DEA',
                            Ethanol=dea_ethanol_flow,
                            T=298.15, P=101325)

# Stoichiometric adipic acid requirement
adipic_acid_stoich_ratio = 146.14 / (2 * 46.07)  # = 1.586
adipic_acid_needed = dea_ethanol_flow * adipic_acid_stoich_ratio / 0.95  # for X=0.95

adipic_acid_feed = bst.Stream('Adipic_Acid_Feed',
                              AdipicAcid=adipic_acid_needed,
                              T=298.15, P=101325)

# Catalyst (p-TsOH, 1.5 wt% of adipic acid)
catalyst_loading = 0.015  # 1.5% of adipic acid mass
ptsoh_mass = adipic_acid_needed * catalyst_loading  # kg/hr
ptsoh_feed = bst.Stream('pTsOH_Catalyst',
                        pTsOH=ptsoh_mass,
                        T=298.15, P=101325)

print(f"\n[FEED STREAMS]")
print(f"  Ethanol to DEA: {dea_ethanol_flow:.1f} kg/hr")
print(f"  Adipic acid: {adipic_acid_needed:.1f} kg/hr")
print(f"  Catalyst (p-TsOH): {ptsoh_mass:.2f} kg/hr (1.5% of adipic acid)")

# ============================================================================
# 3. ESTERIFICATION REACTOR
# ============================================================================

# Combine feeds
feed_mixer = bst.Mixer('DEA_Feed_Mixer',
                       ins=(ethanol_to_DEA, adipic_acid_feed, ptsoh_feed),
                       outs='DEA_Reactor_Feed')

# Esterification reaction: 2 EtOH + AdipicAcid → DEA + 2 H₂O
# Conversion of adipic acid = 0.95 (CRITICAL: Fischer esterification, not ETJ oligomerization)
dea_reactions = bst.ReactionSet([
    bst.Reaction('AdipicAcid + Ethanol -> DiethylAdiapate + Water',
                 reactant='AdipicAcid',
                 X=0.95,
                 products={'DiethylAdiapate': 1.315,  # stoichiometric product
                           'Water': 0.247},  # stoichiometric water
                 side_products={}),
])

esterification_reactor = bst.Reactor('DEA_Esterification_Reactor',
                                     ins=feed_mixer-0,
                                     outs='DEA_Reactor_Outlet',
                                     reactions=dea_reactions,
                                     tau=3.0,  # 3-hour residence time
                                     T=393.15,  # 120°C
                                     P=101325)

print(f"\n[ESTERIFICATION REACTOR]")
print(f"  Temperature: 120°C (393.15 K)")
print(f"  Adipic acid conversion: 95%")

# ============================================================================
# 4. WATER SEPARATION COLUMN
# ============================================================================

# Use simple splitter model (more robust than distillation for this test)
# In production: use ShortcutColumn or BinaryDistillation
# For validation: use Splitter with realistic split fractions

water_separator = bst.Splitter('Water_Separator',
                               ins=esterification_reactor-0,
                               outs=('Water_Ethanol_Stream', 'DEA_Rich_Stream'),
                               split={'Water': 0.95,  # 95% water goes overhead
                                      'Ethanol': 0.90,  # 90% ethanol recovered
                                      'DiethylAdiapate': 0.05,  # Only 5% DEA lost
                                      'AdipicAcid': 0.01,  # 99% unreacted acid removed
                                      'pTsOH': 0.01})  # 99% catalyst removed

print(f"\n[WATER SEPARATION]")
print(f"  Using splitter model (split fractions based on volatility)")

# ============================================================================
# 5. DEA PURIFICATION
# ============================================================================

# Final purification splitter
dea_purification = bst.Splitter('DEA_Purification_Splitter',
                                ins=water_separator-1,
                                outs=('dea_product', 'DEA_Purification_Waste'),
                                split={'DiethylAdiapate': 0.98,  # 98% to product
                                       'Water': 0.05,  # Remove water
                                       'AdipicAcid': 0.01,  # Remove acid
                                       'pTsOH': 0.01,  # Remove catalyst
                                       'Ethanol': 0.10})  # Remove residual ethanol

print(f"\n[DEA PURIFICATION]")
print(f"  DEA recovery: 98% to product")
print(f"  Impurity removal: >95% water, >99% acid/catalyst")

# ============================================================================
# 6. SYSTEM ASSEMBLY
# ============================================================================

dea_units = [
    feed_mixer,
    esterification_reactor,
    water_separator,
    dea_purification,
]

dea_system = bst.System('DEA_System', units=dea_units)

print(f"\n[SYSTEM ASSEMBLY]")
print(f"  Units: {len(dea_units)}")

# ============================================================================
# 7. SIMULATION & VALIDATION
# ============================================================================

print("\n" + "="*75)
print("SIMULATING DEA PLASTICIZER TRAIN...")
print("="*75)

dea_system.simulate()

# Retrieve streams
dea_product = dea_purification.outs[0]
dea_waste = dea_purification.outs[1]
water_ethanol = water_separator.outs[0]

# Check 1: DEA purity
dea_mass = dea_product.imass['DiethylAdiapate']
total_mass = dea_product.F_mass
dea_purity = dea_mass / total_mass if total_mass > 0 else 0.0

print(f"\n[DEA PRODUCT]")
print(f"  Total mass: {total_mass:.2f} kg/hr")
print(f"  DEA content: {dea_mass:.2f} kg/hr")
print(f"  Purity: {dea_purity*100:.2f} wt%")
print(f"  Target: ≥99 wt%")

if dea_purity >= 0.99:
    print(f"  ✓ PASS")
else:
    print(f"  ⚠ WARNING: Below target")

# Check 2: Overall mass balance
mass_in = feed_mixer.ins[0].F_mass + feed_mixer.ins[1].F_mass + feed_mixer.ins[2].F_mass
mass_out = dea_product.F_mass + dea_waste.F_mass + water_ethanol.F_mass
balance_error = abs(mass_in - mass_out)

print(f"\n[MASS BALANCE]")
print(f"  Total feed: {mass_in:.2f} kg/hr")
print(f"  Product: {dea_product.F_mass:.2f} kg/hr")
print(f"  Waste: {dea_waste.F_mass:.2f} kg/hr")
print(f"  Water/ethanol: {water_ethanol.F_mass:.2f} kg/hr")
print(f"  Total output: {mass_out:.2f} kg/hr")
print(f"  Error: {balance_error:.3f} kg/hr")

if balance_error < 1e-1:
    print(f"  ✓ PASS")
else:
    print(f"  ⚠ WARNING: Balance error exceeded")

# Check 3: Adipic acid conversion
adipic_acid_in = adipic_acid_feed.F_mass
adipic_acid_remaining = dea_waste.imass['AdipicAcid'] + dea_product.imass['AdipicAcid'] + water_ethanol.imass['AdipicAcid']
adipic_acid_consumed = adipic_acid_in - adipic_acid_remaining
conversion = adipic_acid_consumed / adipic_acid_in if adipic_acid_in > 0 else 0.0

print(f"\n[ADIPIC ACID BALANCE]")
print(f"  Feed: {adipic_acid_in:.2f} kg/hr")
print(f"  Consumed: {adipic_acid_consumed:.2f} kg/hr")
print(f"  Conversion: {conversion*100:.1f}%")
print(f"  Target: ~95%")

# Check 4: DEA production summary
print(f"\n[DEA PRODUCTION SUMMARY]")
print(f"  DEA produced: {dea_mass:.2f} kg/hr")
print(f"  DEA purity: {dea_purity*100:.2f} wt%")
print(f"  Yield from adipic acid: {dea_mass / adipic_acid_in:.3f} kg DEA / kg adipic acid")

# Economic parameters
adipic_acid_cost = 1.50  # $/kg
dea_selling_price = 2.20  # $/kg

print(f"\n[ECONOMIC PARAMETERS]")
print(f"  Adipic acid: ${adipic_acid_cost:.2f}/kg")
print(f"  DEA product: ${dea_selling_price:.2f}/kg")
print(f"  Annual production (8000 hr/yr): {dea_mass*8000:.0f} kg DEA")
print(f"  Annual revenue: ${dea_mass*8000*dea_selling_price:.2e}")

print("\n" + "="*75)
print("VALIDATION COMPLETE")
print("="*75 + "\n")

# ============================================================================
# 8. EXPORTS
# ============================================================================

dea_outputs = {
    'dea_product': dea_product,
    'dea_system': dea_system,
    'adipic_acid_feed': adipic_acid_feed,
    'dea_purity': dea_purity,
    'dea_production_rate': dea_mass,
    'adipic_acid_cost': adipic_acid_cost,
    'dea_selling_price': dea_selling_price,
}

if __name__ == '__main__':
    print("✓ DEA module loaded.")
    print(f"DEA: {dea_mass:.1f} kg/hr @ {dea_purity*100:.2f} wt%")
