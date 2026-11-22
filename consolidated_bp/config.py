
# config.py is used to read YAML code

from pathlib import Path
import yaml

PARAMETERS_DIR = Path(__file__).resolve().parent / "parameters"


def load_parameters(filename):
    """Load a parameter file, preserving values and metadata."""
    path = PARAMETERS_DIR / filename

    with path.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


def load_all_parameters():
    """Load all .yaml files, grouped by filename."""
    return {
        path.stem: load_parameters(path.name)
        for path in sorted(PARAMETERS_DIR.glob("*.yaml"))
    }