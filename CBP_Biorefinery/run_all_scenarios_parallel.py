"""
run_all_scenarios_parallel.py
==============================
Runs all six CBP biorefinery scenario scripts as independent subprocesses in
parallel, then prints a summary table of results.

Why subprocess isolation?
--------------------------
BioSTEAM maintains a global flowsheet registry. If multiple scenario scripts
are imported or executed within the same Python interpreter they will
contaminate each other's unit operations, streams, and systems. Spawning a
fresh subprocess for every scenario guarantees full isolation with zero shared
BioSTEAM state.

How to run
----------
    python run_all_scenarios_parallel.py

Expected wall-clock time
------------------------
Each individual scenario typically takes 5–20 minutes depending on the number
of Monte Carlo / LHS samples requested. All six scenarios run concurrently, so
total wall-clock time is bounded by the slowest scenario rather than their sum.
"""

import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# ---------------------------------------------------------------------------
# Path constants (module-level so they can be imported by other scripts)
# ---------------------------------------------------------------------------

_CBP_BIOREFINERY = Path(__file__).parent

_FEEDSTOCK_DIR = _CBP_BIOREFINERY / "Biorefinery grouped by feedstock choice"

SCENARIOS = {
    'Cornstover': _FEEDSTOCK_DIR / 'Cornstover' / 'cbp_etj_biorefinery.py',
    'Cornstover IA': _FEEDSTOCK_DIR / 'Cornstover' / 'cbp_etj_biorefinery_cornstover_inflation_adjusted.py',
    'Switchgrass BTR': _FEEDSTOCK_DIR / 'Switchgrass' / 'cbp_etj_biorefinery_switchgrass_BTR.py',
    'Switchgrass BTR IA': _FEEDSTOCK_DIR / 'Switchgrass' / 'cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py',
    'Poplar BTR': _FEEDSTOCK_DIR / 'Poplar' / 'cbp_etj_biorefinery_poplar_BTR.py',
    'Poplar BTR IA': _FEEDSTOCK_DIR / 'Poplar' / 'cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py',
}

SCENARIO_OUTPUT_DIRS = {
    'Cornstover':         _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ',
    'Cornstover IA':      _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_IA',
    'Switchgrass BTR':    _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_Switchgrass_BTR',
    'Switchgrass BTR IA': _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_Switchgrass_BTR_IA',
    'Poplar BTR':         _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_Poplar_BTR',
    'Poplar BTR IA':      _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_Poplar_BTR_IA',
}

# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def _last_mssp_line(stdout: str) -> str:
    """Return the last line from stdout that contains 'MSSP:', or empty string."""
    matches = [line.strip() for line in stdout.splitlines() if 'MSSP:' in line]
    return matches[-1] if matches else ''


def _run_scenario(label: str, script_path: Path) -> dict:
    """
    Run a single scenario script in a subprocess.

    Returns a dict with keys:
        label, returncode, elapsed, stdout, stderr, mssp_line
    """
    t0 = time.monotonic()
    result = subprocess.run(
        [sys.executable, str(script_path)],
        capture_output=True,
        text=True,
        cwd=str(script_path.parent),
    )
    elapsed = time.monotonic() - t0

    # Stream stdout to console with scenario prefix
    for line in result.stdout.splitlines():
        print(f'[{label}] {line}', flush=True)

    return {
        'label': label,
        'returncode': result.returncode,
        'elapsed': elapsed,
        'stdout': result.stdout,
        'stderr': result.stderr,
        'mssp_line': _last_mssp_line(result.stdout),
    }


def _print_summary(results: list[dict]) -> None:
    """Print a formatted summary table of all scenario results."""
    header = f"{'Scenario':<22} {'Return code':>11} {'Wall time (s)':>13} {'Last MSSP line'}"
    separator = '-' * max(len(header), 100)
    print()
    print('=' * max(len(header), 100))
    print('SUMMARY')
    print(separator)
    print(header)
    print(separator)
    for r in results:
        status = r['returncode']
        elapsed_str = f"{r['elapsed']:.1f}"
        mssp = r['mssp_line'] if r['mssp_line'] else '(not found)'
        print(f"{r['label']:<22} {status:>11} {elapsed_str:>13} {mssp}")
    print('=' * max(len(header), 100))
    print()


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    print(f"Launching {len(SCENARIOS)} scenarios in parallel …")
    print(f"Python interpreter: {sys.executable}")
    print()

    # Verify all scripts exist before submitting any work
    missing = [
        (label, path)
        for label, path in SCENARIOS.items()
        if not path.is_file()
    ]
    if missing:
        for label, path in missing:
            print(f"  MISSING script [{label}]: {path}")
        raise FileNotFoundError(
            f"{len(missing)} scenario script(s) not found — aborting."
        )

    futures_map = {}
    all_results = []

    with ThreadPoolExecutor(max_workers=3) as executor:
        for label, script_path in SCENARIOS.items():
            future = executor.submit(_run_scenario, label, script_path)
            futures_map[future] = label

        for future in as_completed(futures_map):
            label = futures_map[future]
            try:
                result = future.result()
                all_results.append(result)
                print(
                    f"[{label}] finished — return code {result['returncode']}, "
                    f"elapsed {result['elapsed']:.1f}s",
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[{label}] raised an exception: {exc}", flush=True)
                all_results.append({
                    'label': label,
                    'returncode': -1,
                    'elapsed': 0.0,
                    'stdout': '',
                    'stderr': str(exc),
                    'mssp_line': '',
                })

    # Sort results to match the original SCENARIOS order
    scenario_order = list(SCENARIOS.keys())
    all_results.sort(key=lambda r: scenario_order.index(r['label']))

    _print_summary(all_results)

    # Report failures
    failures = [r for r in all_results if r['returncode'] != 0]
    if failures:
        print('FAILED SCENARIOS — full stderr output:')
        print()
        for r in failures:
            print(f"{'=' * 60}")
            print(f"[{r['label']}] stderr:")
            print(r['stderr'])
            print()
        failed_labels = [r['label'] for r in failures]
        raise RuntimeError(
            f"The following scenarios exited with non-zero return codes: "
            f"{failed_labels}"
        )

    print("All scenarios completed successfully.")
