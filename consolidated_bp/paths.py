from dataclasses import dataclass
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent
OUTPUT_ROOT = REPO_ROOT / "outputs"


@dataclass(frozen=True)
class AnalysisPaths:
    root: Path
    figures: Path
    tables: Path
    data: Path


def output_paths(analysis_name: str) -> AnalysisPaths:
    if not analysis_name:
        raise ValueError("analysis_name cannot be empty")

    root = OUTPUT_ROOT / analysis_name
    paths = AnalysisPaths(
        root=root,
        figures=root / "figures",
        tables=root / "tables",
        data=root / "data",
    )

    paths.figures.mkdir(parents=True, exist_ok=True)
    paths.tables.mkdir(parents=True, exist_ok=True)
    paths.data.mkdir(parents=True, exist_ok=True)

    return paths