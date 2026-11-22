import biosteam as bst
from .config import load_all_parameters, load_parameters


def apply_economic_settings(economics=None):
    """Apply economic parameter values to BioSTEAM."""
    if economics is None:
        economics = load_parameters("economic.yaml")

    bst.settings.CEPCI = economics["cepci"]["value"]
    bst.settings.electricity_price = economics["electricity_price"]["value"]


def apply_settings():
    """Load all parameter files and apply supported settings."""
    parameters = load_all_parameters()
    apply_economic_settings(parameters["economic"])
    return parameters