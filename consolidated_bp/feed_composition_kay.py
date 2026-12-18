# feedstock_composition.py
# Maps INL Bioenergy Feedstock Library (BFL) raw composition data to
# BioSTEAM-compatible stream kwargs for CBP-ETJ SAF TEA.
#
# Author : Kay Glass, Penn State CBP-ETJ SAF TEA
#
# DATA SOURCE:
#   feedstock_master_doc.xlsx, sheet "BFL Composition (Raw)"
#   INL BFL Reference Material Data Sheets:
#     AH-20161128 (Corn Stover Single-Pass), AH-20161129 (Corn Stover Multi-Pass),
#     AH-20190710 (Switchgrass), AH-20180108 (Wheat Straw)
#   All values are % dry weight as reported by INL BFL.
#
# MOISTURE ASSUMPTION:
#   AS_DELIVERED_MOISTURE = 0.20 wt fraction, applied uniformly to ALL feedstocks
#   as a design basis assumption for fair cross-feedstock MFSP comparison.
#   Source: Humbird et al. 2011 (NREL/TP-5100-47764) Table 4;
#           INL feedstock logistics specifications (OBP MYPP)
#
#   NOTE: BFL as-delivered moisture for Hybrid Poplar is 0.35 (field-harvested,
#   Morrow Co OR 2013). The 0.20 assumption reflects a preprocessed/dried
#   design basis consistent with herbaceous feedstocks. This is an explicit
#   modeling choice, not a measured value. Moisture sensitivity can be explored
#   via operational sweep using moisture_override in calc_feedstock_kwargs().
#
# SOLIDS LOADING:
#   0.20 wt fraction insoluble solids at CBP inlet
#   Source: Lynd et al. 2017 Table S.2
#
# MAPPING CONVENTIONS (applied in map_bfl_to_biosteam(), documented inline):
#   Arabinan  : grasses (INL Mannan=0) -> full Arabinan+Mannan assigned to Arabinan
#               woody (poplar, pine)   -> Arabinan+Mannan split 50/50 between
#                                         Arabinan and Mannan, because woody biomass
#                                         contains significant mannan that co-elutes
#                                         with arabinan in INL HPLC method. INL Mannan
#                                         column = 0 for all feedstocks (not resolved).
#               Exception: Lodgepole Pine provenance note states "Arabinan+Mannan
#                          co-elute; all 12.3% assigned to Arabinan" — we override
#                          this and split 50/50 for consistency. Document if changed.
#   Extract   : INL EtOH_Ext + Water_Ext combined into single Extract component
#               per Humbird et al. 2011 Table 4 convention:
#               "water- and ethanol-soluble fractions combined under extractives;
#                assumed organic composition CH2O"
#               WE_Glucan and WE_Xylan excluded: minor fractions, not tracked
#               as separate BioSTEAM chemicals in this model
#   Ash       : INL Struct. Ash column only
#               Extrinsic/soil ash excluded: assumed removed in INL preprocessing
#   Protein   : excluded from BioSTEAM stream; not in model chemicals list
#               INL reports Struct. Protein + Ext. Protein; both excluded
#               Poplar and pine: protein reported as "-" (not measured by INL)
#   Mass balance: dry fractions normalized to sum to 1.0 after mapping
#                 per Humbird et al. 2011 convention. Protein and WE fractions
#                 are now included in mapped components (not excluded).
#                 Remaining closure gap (~4-6%) is analytical wet chemistry error,
#                 redistributed proportionally via normalization.

import pandas as pd
from pathlib import Path

# ==============================================================================
# FILE PATH
# ==============================================================================

FEEDSTOCK_MASTER_DOC = Path(__file__).parent / 'feedstock_master_doc.xlsx'

# ==============================================================================
# DESIGN BASIS PARAMETERS
# ==============================================================================

AS_DELIVERED_MOISTURE = 0.20  # wt fraction water in as-received feedstock
                              # Applied uniformly to ALL feedstocks as design basis
                              # Source: Humbird et al. 2011 Table 4; INL OBP MYPP
                              # NOTE: overrides BFL field moisture (e.g. poplar BFL=0.35)
                              # To vary: pass moisture_override to calc_feedstock_kwargs()

SOLIDS_LOADING = 0.20       # wt fraction insoluble solids at CBP inlet
                            # Source: Lynd et al. 2017 Table S.2

TOTAL_FLOW     = 104229.16  # kg/hr as-received feedstock
                            # Source: Lynd et al. 2017 Table S.1 design throughput

# ==============================================================================
# FEEDSTOCKS THAT HAVE MEANINGFUL MANNAN CONTENT
# INL reports Arabinan+Mannan combined; for these feedstocks we split 50/50
# Grasses: Mannan ~ 0, so entire Arabinan+Mannan assigned to Arabinan
# ==============================================================================

WOODY_FEEDSTOCKS = {'Hybrid Poplar', 'Lodgepole Pine'}

# ==============================================================================
# RAW DATA LOADING
# ==============================================================================

# BFL column names as they appear in the spreadsheet (with embedded newlines)
_COL_GLUCAN    = 'Glucan\n(%)'
_COL_XYLAN     = 'Xylan\n(%)'
_COL_GALACTAN  = 'Galactan\n(%)'
_COL_ARAB_MANN = 'Arabinan+\nMannan (%)'
_COL_LIGNIN    = 'Lignin\n(%)'
_COL_ACETATE   = 'Acetate\n(%)'
_COL_S_PROTEIN = 'Struct.\nProtein (%)'
_COL_E_PROTEIN = 'Ext.\nProtein (%)'
_COL_ETOH_EXT  = 'EtOH\nExt. (%)'
_COL_WATER_EXT = 'Water\nExt. (%)'
_COL_WE_GLUCAN = 'WE\nGlucan (%)'
_COL_WE_XYLAN  = 'WE\nXylan (%)'
_COL_ASH       = 'Struct.\nAsh (%)'


def load_bfl_raw(filepath=FEEDSTOCK_MASTER_DOC):
    """
    Load raw INL BFL composition data from feedstock_master_doc.xlsx.

    Returns
    -------
    pd.DataFrame
        Indexed by feedstock name, columns = INL BFL column names (dry wt %)
    """
    df = pd.read_excel(
        filepath,
        sheet_name='BFL Composition (Raw)',
        header=2,       # row 2 (0-indexed) is column header
        index_col=0,    # feedstock name as index
    )
    return df


def load_moisture_price(filepath=FEEDSTOCK_MASTER_DOC):
    """
    Load moisture content and price from TEA Instantiation Parameters sheet.
    These are the only values taken from that sheet; composition is
    calculated fresh from BFL raw data in this script.

    Returns
    -------
    pd.DataFrame
        Indexed by feedstock name, columns ['Moisture', 'Price_per_dry_ton']
    """
    df = pd.read_excel(
        filepath,
        sheet_name='TEA Instantiation Parameters',
        header=3,       # row 3 (0-indexed) is the actual data header row
        index_col=0,
    )
    # Extract only moisture and price columns (columns 4 and 5, 0-indexed)
    moisture_price = df.iloc[:, [3, 4]].copy()
    moisture_price.columns = ['Moisture', 'Price_per_dry_ton']
    moisture_price = moisture_price[moisture_price['Moisture'].notna()]
    moisture_price['Moisture'] = pd.to_numeric(moisture_price['Moisture'], errors='coerce')
    moisture_price['Price_per_dry_ton'] = pd.to_numeric(
        moisture_price['Price_per_dry_ton'], errors='coerce'
    )
    return moisture_price

# ==============================================================================
# MAPPING FUNCTION: BFL raw % dry weight --> BioSTEAM dry weight fractions
# ==============================================================================

def map_bfl_to_biosteam(feedstock_name, bfl_df=None, filepath=FEEDSTOCK_MASTER_DOC):
    """
    Map raw INL BFL composition data to BioSTEAM chemical component
    dry-weight fractions. All mapping decisions documented inline.

    Parameters
    ----------
    feedstock_name : str
        Must match index in BFL Composition (Raw) sheet
    bfl_df : pd.DataFrame, optional
        Pre-loaded BFL raw data. If None, loads from filepath.
    filepath : Path
        Path to feedstock_master_doc.xlsx

    Returns
    -------
    dict
        BioSTEAM component name -> dry weight fraction (not yet moisture-adjusted)
        Fractions are normalized to sum to 1.0
    """
    if bfl_df is None:
        bfl_df = load_bfl_raw(filepath)

    if feedstock_name not in bfl_df.index:
        available = list(bfl_df.index)
        raise ValueError(
            f"'{feedstock_name}' not found in BFL raw data.\n"
            f"Available feedstocks:\n" + "\n".join(f"  {f}" for f in available)
        )

    r = bfl_df.loc[feedstock_name]

    # Helper: safely read a numeric value; return 0.0 if missing or non-numeric
    def get(col):
        val = r[col]
        try:
            return float(val)
        except (ValueError, TypeError):
            # Catches '-' strings (protein not reported for poplar/pine)
            return 0.0

    is_woody = feedstock_name in WOODY_FEEDSTOCKS

    components = {

        # GLUCAN: mapped directly from INL "Glucan (%)" column
        'Glucan'   : get(_COL_GLUCAN),

        # XYLAN: mapped directly from INL "Xylan (%)" column
        'Xylan'    : get(_COL_XYLAN),

        # GALACTAN: mapped directly from INL "Galactan (%)" column
        'Galactan' : get(_COL_GALACTAN),

        # ARABINAN: grasses -> full Arabinan+Mannan assigned to Arabinan
        #           woody   -> Arabinan+Mannan split 50/50 between Arabinan and Mannan
        #           Rationale: grasses (commelinid monocots) have glucuronoarabinoxylan
        #           as their dominant hemicellulose; (gluco)mannan constitutes only ~2%
        #           of grass primary cell walls and 0-5% of secondary walls, compared to
        #           3-5% in dicots and up to 30% in conifers (Scheller & Ulvskov 2010,
        #           Annu. Rev. Plant Biol. 61:263-89, Table 1). INL HPLC reports Mannan=0
        #           for all grass feedstocks, consistent with this low abundance.
        #           Woody biomass (poplar, pine) contains significant glucomannan in
        #           secondary walls; INL co-elutes arabinan and mannan, so 50/50 split
        #           is applied as a conservative assumption.
        'Arabinan' : get(_COL_ARAB_MANN) / 2 if is_woody
                     else get(_COL_ARAB_MANN),

        # MANNAN: grasses -> 0 (INL Mannan column = 0, consistent with low mannan
        #         abundance in commelinid monocot cell walls; Scheller & Ulvskov 2010,
        #         Annu. Rev. Plant Biol. 61:263-89, Table 1)
        #         woody   -> half of Arabinan+Mannan (see Arabinan rationale above)
        'Mannan'   : get(_COL_ARAB_MANN) / 2 if is_woody else 0.0,

        # LIGNIN: mapped directly from INL "Lignin (%)" column
        'Lignin'   : get(_COL_LIGNIN),

        # ACETATE: mapped directly from INL "Acetate (%)" column
        #          Represents acetate groups in hemicellulose polymer
        #          (converted to acetic acid in pretreatment per Humbird 2011)
        'Acetate'  : get(_COL_ACETATE),

        # ASH: mapped from INL "Struct. Ash (%)" column only
        #      Extrinsic ash (soil, mineral) excluded: assumed removed during
        #      INL preprocessing and feedstock logistics
        'Ash'      : get(_COL_ASH),

        # EXTRACT: INL "EtOH Ext. (%)" + "Water Ext. (%)" + WE Glucan + WE Xylan
        #          per Humbird et al. 2011 Table 4 convention:
        #          "water- and ethanol-soluble fractions combined under extractives;
        #           assumed organic, average composition CH2O"
        #          WE_Glucan and WE_Xylan included here: they are water-extractable
        #          fractions and belong under extractives by definition.
        'Extract'  : (get(_COL_ETOH_EXT) + get(_COL_WATER_EXT)
                      + get(_COL_WE_GLUCAN) + get(_COL_WE_XYLAN)),

        # PROTEIN: Struct. Protein + Ext. Protein combined.
        #          Protein is present in the BioSTEAM chemicals list and flows
        #          through the system as an inert (no fermentation reactions consume it).
        #          Previously excluded in error; included here per Humbird 2011 Table 4.
        'Protein'  : get(_COL_S_PROTEIN) + get(_COL_E_PROTEIN),
    }

    # -- Mass balance report --
    # Closure gap: analytical wet chemistry rarely sums to 100% due to uronic acids,
    # acetyl groups, measurement overlap. Remaining gap after including all tracked
    # components is normalized away proportionally, consistent with Humbird et al. 2011.
    mapped_sum = sum(components.values())
    closure_gap = 100.0 - mapped_sum

    print(f"\n{feedstock_name} — BFL composition mapping:")
    print(f"  {'Component':<12} {'dry wt %':>10}")
    print(f"  {'-'*24}")
    for name, val in components.items():
        print(f"  {name:<12} {val:>10.4f}")
    print(f"  {'-'*24}")
    print(f"  {'Mapped sum':<12} {mapped_sum:>10.4f}")
    print(f"  {'Closure gap':<12} {closure_gap:>10.4f}  "
          f"(analytical, normalized proportionally per Humbird 2011)")

    # -- Normalize to 1.0 per Humbird et al. 2011 convention --
    normalized = {k: v / mapped_sum for k, v in components.items()}

    return normalized

# ==============================================================================
# STREAM KWARGS FUNCTION
# ==============================================================================

def calc_feedstock_kwargs(
        feedstock_name,
        total_flow        = TOTAL_FLOW,
        moisture          = AS_DELIVERED_MOISTURE,
        price_override    = None,
        filepath          = FEEDSTOCK_MASTER_DOC,
):
    """
    Generate BioSTEAM stream kwargs for a feedstock at specified moisture content.
    Composition calculated directly from BFL raw data.

    Moisture defaults to AS_DELIVERED_MOISTURE (0.20) — a uniform design basis
    assumption applied to all feedstocks for fair cross-feedstock comparison.
    Override per feedstock only for sensitivity/operational sweep analysis.

    Parameters
    ----------
    feedstock_name : str   must match BFL Composition (Raw) index
    total_flow     : float as-received mass flow, kg/hr (default: Lynd 2017 Table S.1)
    moisture       : float as-received moisture wt fraction
                          default: AS_DELIVERED_MOISTURE = 0.20
                          Source: Humbird et al. 2011 Table 4; INL OBP MYPP
                          NOTE: BFL field moisture for Hybrid Poplar = 0.35;
                                0.20 used here as uniform design basis assumption
    price_override : float override price $/dry short ton
                          (None = use master doc TEA parameters sheet)
    filepath       : Path  path to feedstock_master_doc.xlsx

    Returns
    -------
    dict : BioSTEAM stream kwargs (mass flows kg/hr, price $/kg)
    """
    # Load raw composition and map to BioSTEAM components
    bfl_df    = load_bfl_raw(filepath)
    dry_fracs = map_bfl_to_biosteam(feedstock_name, bfl_df=bfl_df)

    # Load price from TEA parameters sheet (moisture no longer read from sheet)
    mp = load_moisture_price(filepath)
    price = price_override if price_override is not None             else mp.loc[feedstock_name, 'Price_per_dry_ton']

    # Scale dry fractions to mass flows
    dry_flow   = total_flow * (1 - moisture)   # kg/hr dry biomass
    water_flow = total_flow * moisture          # kg/hr moisture

    kwargs = {component: frac * dry_flow for component, frac in dry_fracs.items()}
    kwargs['Water']      = water_flow
    kwargs['total_flow'] = total_flow
    kwargs['units']      = 'kg/hr'
    # validation checklist Item 11: price/907.185 alone converts $/dry-short-ton
    # to $/kg-DRY-equivalent, but kwargs['price'] prices the STREAM's total
    # (wet) mass -- so it must also be scaled by (1 - moisture) to become a
    # true $/kg-wet-basis price, or every kg of water in the stream gets
    # billed at the dry-solids rate too (a ~1/(1-moisture) = 25% overcharge
    # at the 20% moisture design basis). This mirrors the correction already
    # applied for the Kubis-matched Scenario II build's separate
    # cornstover_price override (see checklist Item 10, $0.0717561/kg).
    kwargs['price']      = price / 907.185 * (1 - moisture)   # $/dry short ton -> $/kg wet-basis

    print(f"\n  Moisture (as-delivered) : {moisture:.1%}"
          f"{'  [design basis]' if moisture == AS_DELIVERED_MOISTURE else '  [overridden]'}")
    print(f"  Total flow              : {total_flow:,.1f} kg/hr")
    print(f"  Dry flow                : {dry_flow:,.1f} kg/hr")
    print(f"  Water flow              : {water_flow:,.1f} kg/hr")
    print(f"  Price                   : ${price:.2f}/dry short ton"
          f"{'  [overridden]' if price_override else ''}")

    return kwargs

# ==============================================================================
# KUBIS ASPEN-DERIVED CORN STOVER COMPOSITION (validation checklist Item 9)
# ==============================================================================
# Source: Kubis's own internal engineering workbook, TEA_Economics_6.22.23.xlsm,
# sheet "Fermentors", rows 39-53 ("Corn stover feed" solid-loading breakdown,
# "Model_B 7.9.21" ASPEN simulation basis). Extracted directly via openpyxl
# (data_only=True); every dry-mass component below sums exactly to the sheet's
# own "sum" checksum cell (row 47, 83,333.3069 kg/hr), confirming no component
# category was missed in the transcription.
#
# This is Kubis's own ASPEN simulation feed composition -- more authoritative
# for a Kubis-matched build than the generic INL BFL library lookup used by
# calc_feedstock_kwargs('Corn Stover (Single-Pass)'). The relative composition
# gaps this implies (code's BFL composition vs. this ASPEN basis) reproduce,
# almost exactly, the gaps already logged in the validation checklist (Item 9):
# Glucan +7.7%, Xylan +21.8%, Arabinan +52.2%, Galactan +14.7%, Mannan
# 0%->0.60%, Lignin +10.6%, Acetate -7.0%, Protein -12.0%, Ash -48.8% -- cross-
# validating both this extraction and that earlier finding.
#
# Total feed mass in the Fermentors sheet (104,166.3369 kg/hr, 20,833 kg/hr
# water) implies a moisture fraction of 19.998% -- consistent with this
# module's existing AS_DELIVERED_MOISTURE = 0.20 design basis, so no separate
# moisture handling is needed; this function reuses the same moisture/
# total_flow conventions as calc_feedstock_kwargs().

KUBIS_ASPEN_CORNSTOVER_DRY_MASS_KG_HR = {
    'Glucan':   29204.880,
    'Xylan':    16273.080,
    'Galactan':  1191.526,
    'Arabinan':  1983.099,
    'Mannan':     499.941,
    'Lignin':   13131.780,
    'Acetate':   1508.155,
    'Protein':   2583.028,
    'Ash':       4107.848,
    'Extract':  12208.300,
    'Sucrose':    641.670,
}
_KUBIS_ASPEN_DRY_TOTAL = sum(KUBIS_ASPEN_CORNSTOVER_DRY_MASS_KG_HR.values())
assert abs(_KUBIS_ASPEN_DRY_TOTAL - 83333.3069) < 0.01, (
    "KUBIS_ASPEN_CORNSTOVER_DRY_MASS_KG_HR no longer sums to the Fermentors "
    "sheet's own checksum (row 47, 83,333.3069 kg/hr) -- check for a "
    "transcription error before using this composition."
)


def calc_feedstock_kwargs_kubis_aspen(
        total_flow=TOTAL_FLOW,
        moisture=AS_DELIVERED_MOISTURE,
        price_override=None,
        filepath=FEEDSTOCK_MASTER_DOC,
):
    """
    Generate BioSTEAM stream kwargs for corn stover using Kubis's own
    ASPEN-derived feed composition (Fermentors sheet, TEA_Economics_
    6.22.23.xlsm) instead of the generic INL BFL library lookup used by
    calc_feedstock_kwargs(). See KUBIS_ASPEN_CORNSTOVER_DRY_MASS_KG_HR's
    module-level comment above for sourcing and cross-validation against
    the checklist's previously-recorded composition gaps.

    Same interface/return shape as calc_feedstock_kwargs() (a drop-in
    replacement at the call site). Price is still read from the master
    doc's TEA Instantiation Parameters sheet for 'Corn Stover (Single-
    Pass)' unless overridden, since Kubis's own $81.37/dry short ton price
    override is applied separately downstream (cornstover_price=... in
    build_integrated_biorefinery()), exactly as with the BFL path.
    """
    dry_fracs = {
        k: v / _KUBIS_ASPEN_DRY_TOTAL
        for k, v in KUBIS_ASPEN_CORNSTOVER_DRY_MASS_KG_HR.items()
    }

    mp = load_moisture_price(filepath)
    price = price_override if price_override is not None \
        else mp.loc['Corn Stover (Single-Pass)', 'Price_per_dry_ton']

    dry_flow = total_flow * (1 - moisture)
    water_flow = total_flow * moisture

    kwargs = {component: frac * dry_flow for component, frac in dry_fracs.items()}
    kwargs['Water']      = water_flow
    kwargs['total_flow'] = total_flow
    kwargs['units']      = 'kg/hr'
    # validation checklist Item 11 fix, mirrored from calc_feedstock_kwargs()
    # above: convert $/dry-short-ton to a true $/kg-WET-basis price (this
    # kwargs['price'] prices the stream's total mass, water included).
    kwargs['price']      = price / 907.185 * (1 - moisture)

    print(f"\nCorn Stover -- Kubis ASPEN composition (Fermentors sheet):")
    print(f"  {'Component':<12} {'dry wt %':>10}")
    print(f"  {'-'*24}")
    for name, frac in dry_fracs.items():
        print(f"  {name:<12} {frac*100:>10.4f}")
    print(f"  {'-'*24}")
    print(f"  {'Sum':<12} {sum(dry_fracs.values())*100:>10.4f}  "
          f"(ASPEN basis -- no closure-gap normalization needed)")
    print(f"\n  Moisture (as-delivered) : {moisture:.1%}"
          f"{'  [design basis]' if moisture == AS_DELIVERED_MOISTURE else '  [overridden]'}")
    print(f"  Total flow              : {total_flow:,.1f} kg/hr")
    print(f"  Dry flow                : {dry_flow:,.1f} kg/hr")
    print(f"  Water flow              : {water_flow:,.1f} kg/hr")
    print(f"  Price                   : ${price:.2f}/dry short ton"
          f"{'  [overridden]' if price_override else ''}")

    return kwargs

# ==============================================================================
# SOLIDS LOADING WATER
# ==============================================================================

def calc_solids_loading_water(feed_stream, solids_loading=SOLIDS_LOADING):
    """
    Calculate additional process water to achieve target insoluble solids
    loading at CBP inlet. Accounts for moisture already in feedstock.

    Parameters
    ----------
    feed_stream    : bst.Stream   as-received feedstock stream
    solids_loading : float        target insoluble solids wt fraction
                                  default 0.20 per Lynd et al. 2017 Table S.2

    Returns
    -------
    float : additional water flow, kg/hr
    """
    dry_mass              = feed_stream.F_mass - feed_stream.imass['Water']
    total_slurry_required = dry_mass / solids_loading
    water_to_add          = total_slurry_required - feed_stream.F_mass

    if water_to_add < 0:
        raise ValueError(
            f"Feedstock moisture already exceeds target solids loading.\n"
            f"  Feedstock moisture : {feed_stream.imass['Water']/feed_stream.F_mass:.1%}\n"
            f"  Target solids      : {solids_loading:.1%}\n"
            f"  Reduce SOLIDS_LOADING or check moisture assumption."
        )

    print(f"\n  Solids loading water (target {solids_loading:.0%} insoluble solids):")
    print(f"    Dry mass              : {dry_mass:>12,.1f} kg/hr")
    print(f"    Total slurry required : {total_slurry_required:>12,.1f} kg/hr")
    print(f"    As-received feed      : {feed_stream.F_mass:>12,.1f} kg/hr")
    print(f"    Additional water      : {water_to_add:>12,.1f} kg/hr")

    return water_to_add

# ==============================================================================
# CONVENIENCE
# ==============================================================================

def list_feedstocks(filepath=FEEDSTOCK_MASTER_DOC):
    """Print all feedstocks available in the BFL raw data sheet."""
    df = load_bfl_raw(filepath)
    print("Available feedstocks in feedstock_master_doc.xlsx (BFL Composition Raw):")
    for name in df.index:
        print(f"  {name}")


if __name__ == '__main__':
    # Quick validation run — prints mapping for all three primary feedstocks
    for feedstock in ['Corn Stover (Single-Pass)', 'Switchgrass', 'Hybrid Poplar']:
        kwargs = calc_feedstock_kwargs(feedstock)
        print()
