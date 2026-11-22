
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