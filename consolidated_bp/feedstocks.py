
import biosteam as bst
from .config import load_parameters




def create_cornstover_stream(
    chems,
    stream_id="corn_stover",
    price=None,
):
    """Create a BioSTEAM corn stover feedstock stream."""

    # 1. Load feedstock data
    feedstock = load_parameters("feedstock/cornstover.yaml")
    dry_composition = feedstock["dry_composition"]["value"]

    # 2. Define dry-basis feedstock group
    composition_total = sum(dry_composition.values())

    chems.define_group(
        name="CornStover",
        IDs=list(dry_composition),
        composition=[
            value / composition_total
            for value in dry_composition.values()
        ],
        wt=True,
    )

    # Converting DMT/day to kg/hr
    dry_flow = feedstock["total_flow_dry"]["value"] * 1000 / 24

    # Moisture is kg water/kg wet feed.
    moisture = feedstock["as_delivered_moisture"]["value"]
    water_flow = dry_flow * moisture / (1 - moisture)

    if price is None:
        economics = load_parameters("economic.yaml")
        price = (
            economics["cornstover_price"]["value"]
            / 907.15
            * (1 - moisture)
        )


    # 4. Create BioSTEAM stream
    stream = bst.Stream(
        stream_id,
        CornStover=dry_flow,
        Water=water_flow,
        phase="l",
        units="kg/hr",
        price=price,
        thermo=chems,
    )

    return stream



def calc_solids_loading_water(feed_stream, solids_loading):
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