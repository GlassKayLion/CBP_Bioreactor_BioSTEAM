#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
notebook_template.py
====================
Source builders for the offline-exploration Jupyter notebook produced by
notebook_generator.build_notebook. Each function returns the source string for
a single notebook cell (markdown or code). All hydration (slider values,
timestamps, session results) is injected as Python literals so the resulting
notebook is self-contained and reproducible without the demo backend.

The BioSTEAM handle wiring (R337 reactor, solubilization / fermentation
ParallelReaction indices, per-reactant conversion caps, stream IDs, SAF
density) is copied verbatim from Worker A's wrapper.py / mc_wrapper.py so the
notebook applies parameters identically to the live demo.
"""

from typing import Any, Dict, List, Optional

CONVERSION_CAP: float = 0.99
SAF_DENSITY_FALLBACK_KG_PER_GAL: float = 2.97
DECOMP_ORDER: List[str] = [
    "Feedstock",
    "Other variable op. costs",
    "Utilities (net)",
    "Co-product credits",
    "Fixed operating costs",
    "Depreciation",
    "Interest",
    "Taxes",
    "Avg. return on investment",
]


def _f(value: Any) -> str:
    return repr(float(value))


def title_markdown(timestamp_iso: str) -> str:
    return (
        "# CBP-ETJ biorefinery -- offline exploration\n"
        "\n"
        "Generated: {ts}\n"
        "\n"
        "This notebook was exported from the agent-in-the-loop CBP-ETJ demo and "
        "reproduces the deterministic minimum fuel selling price (MFSP), the cost "
        "decomposition, and a small Monte Carlo against your local BioSTEAM "
        "install.".format(ts=timestamp_iso)
    )


def setup_markdown() -> str:
    return (
        "## Setup\n"
        "\n"
        "This notebook drives the read-only biorefinery model directly, so "
        "BioSTEAM (2.44.x) and its dependencies must be importable in the active "
        "kernel. If you do not already have a working BioSTEAM environment, "
        "install the scientific stack with:\n"
        "\n"
        "```\n"
        "pip install biosteam scipy pandas matplotlib openpyxl\n"
        "```\n"
        "\n"
        "Place the three read-only source files alongside this notebook before "
        "running it:\n"
        "\n"
        "- `cbp_etj_biorefinery_cornstover_regenerated.py`\n"
        "- `CBP_Modified_Biorefinery.py` (and its `cbp_reactor_hafi` dependency)\n"
        "- `parameters.py`\n"
        "\n"
        "The Cornstover source folder that ships these modules must be on "
        "`sys.path`; the import cell below prepends the notebook directory and a "
        "sibling `Cornstover` folder if present."
    )


def imports_code(demo_dir: str) -> str:
    return (
        "import sys\n"
        "from pathlib import Path\n"
        "from typing import Any, Dict, List, Tuple\n"
        "\n"
        "import numpy as np\n"
        "import pandas as pd\n"
        "import matplotlib.pyplot as plt\n"
        "\n"
        "_demo_dir = Path({demo_dir})\n"
        "_here = _demo_dir if _demo_dir.exists() else Path.cwd()\n"
        "_candidates = [\n"
        "    _here,\n"
        "    _here.parent / 'Biorefinery grouped by feedstock choice' / 'Cornstover',\n"
        "    _here / 'Cornstover',\n"
        "]\n"
        "for _p in _candidates:\n"
        "    _s = str(_p)\n"
        "    if _p.exists() and _s not in sys.path:\n"
        "        sys.path.insert(0, _s)\n"
        "\n"
        "import biosteam as bst\n"
        "from cbp_etj_biorefinery_cornstover_regenerated import "
        "build_integrated_biorefinery".format(demo_dir=repr(demo_dir))
    )


def params_code(parameters: Dict[str, Any]) -> str:
    glucose = parameters.get("glucose_to_ethanol_yield", 0.88)
    titer = parameters.get("ethanol_titer_gL", 55.0)
    feedstock = parameters.get("feedstock_price_usd_per_kg", 0.0454)
    h2 = parameters.get("h2_price_usd_per_kg", 5.32)
    electricity = parameters.get("electricity_price_usd_kwh", 0.0782)
    solub = parameters.get("solubilization_fraction", 0.88)
    return (
        "PARAMS: Dict[str, float] = {{\n"
        "    'glucose_to_ethanol_yield': {glucose},\n"
        "    'ethanol_titer_gL': {titer},\n"
        "    'feedstock_price_usd_per_kg': {feedstock},\n"
        "    'h2_price_usd_per_kg': {h2},\n"
        "    'electricity_price_usd_kwh': {electricity},\n"
        "    'solubilization_fraction': {solub},\n"
        "}}\n"
        "\n"
        "CONVERSION_CAP: float = {cap}\n"
        "SAF_DENSITY_FALLBACK_KG_PER_GAL: float = {dens}\n"
        "TITER_TOLERANCE_GL: float = 0.5".format(
            glucose=_f(glucose),
            titer=_f(titer),
            feedstock=_f(feedstock),
            h2=_f(h2),
            electricity=_f(electricity),
            solub=_f(solub),
            cap=_f(CONVERSION_CAP),
            dens=_f(SAF_DENSITY_FALLBACK_KG_PER_GAL),
        )
    )


def build_and_apply_code() -> str:
    return (
        "result = build_integrated_biorefinery()\n"
        "integrated_sys = result['sys']\n"
        "tea = result['tea']\n"
        "flowsheet = result['F']\n"
        "saf_stream = result['SAF_stream']\n"
        "reactor = flowsheet.R337\n"
        "\n"
        "import cbp_etj_biorefinery_cornstover_regenerated as _biorefinery\n"
        "saf_density_kggal = getattr(\n"
        "    _biorefinery, 'SAF_density_kggal', SAF_DENSITY_FALLBACK_KG_PER_GAL\n"
        ")\n"
        "operating_hours = getattr(_biorefinery, 'operating_hours', 8410)\n"
        "\n"
        "flowsheet.stream['corn_stover'].price = PARAMS['feedstock_price_usd_per_kg']\n"
        "flowsheet.stream.Hydrogen_In.price = PARAMS['h2_price_usd_per_kg']\n"
        "bst.settings.electricity_price = PARAMS['electricity_price_usd_kwh']\n"
        "\n"
        "def sibling_conversion_sum(parallel_rxn: Any, idx: int) -> float:\n"
        "    reactant = parallel_rxn[idx].reactant\n"
        "    return sum(\n"
        "        rxn.X for j, rxn in enumerate(parallel_rxn)\n"
        "        if j != idx and rxn.reactant == reactant\n"
        "    )\n"
        "\n"
        "def max_primary_conversion(parallel_rxn: Any, idx: int) -> float:\n"
        "    return max(0.0, CONVERSION_CAP - sibling_conversion_sum(parallel_rxn, idx))\n"
        "\n"
        "_sol = PARAMS['solubilization_fraction']\n"
        "reactor.solubilization[0].X = min(_sol, max_primary_conversion(reactor.solubilization, 0))\n"
        "reactor.solubilization[8].X = min(_sol, max_primary_conversion(reactor.solubilization, 8))\n"
        "reactor.fermentation[0].X = min(\n"
        "    PARAMS['glucose_to_ethanol_yield'],\n"
        "    max_primary_conversion(reactor.fermentation, 0),\n"
        ")\n"
        "\n"
        "def ethanol_titer_gL(rx: Any) -> float:\n"
        "    effluent = rx.outs[1]\n"
        "    vol = effluent.F_vol\n"
        "    if vol <= 0:\n"
        "        return 0.0\n"
        "    return float(effluent.imass['Ethanol'] / vol)\n"
        "\n"
        "SOL_IDX = [0, 8]\n"
        "FERM_IDX = [0, 4]\n"
        "_x_sol_base = [reactor.solubilization[i].X for i in SOL_IDX]\n"
        "_x_ferm_base = [reactor.fermentation[i].X for i in FERM_IDX]\n"
        "_sol_caps = [max_primary_conversion(reactor.solubilization, i) for i in SOL_IDX]\n"
        "_ferm_caps = [max_primary_conversion(reactor.fermentation, i) for i in FERM_IDX]\n"
        "\n"
        "def solve_titer(target_gL: float) -> float:\n"
        "    from scipy.optimize import brentq\n"
        "\n"
        "    def set_k(k: float) -> None:\n"
        "        for i, base, cap in zip(SOL_IDX, _x_sol_base, _sol_caps):\n"
        "            reactor.solubilization[i].X = max(0.0, min(cap, k * base))\n"
        "        for i, base, cap in zip(FERM_IDX, _x_ferm_base, _ferm_caps):\n"
        "            reactor.fermentation[i].X = max(0.0, min(cap, k * base))\n"
        "\n"
        "    def titer_error(k: float) -> float:\n"
        "        set_k(k)\n"
        "        integrated_sys.simulate()\n"
        "        return ethanol_titer_gL(reactor) - target_gL\n"
        "\n"
        "    ratios = [\n"
        "        cap / base\n"
        "        for base, cap in zip(_x_sol_base + _x_ferm_base, _sol_caps + _ferm_caps)\n"
        "        if base > 0\n"
        "    ]\n"
        "    if not ratios:\n"
        "        return ethanol_titer_gL(reactor)\n"
        "    k_max = max(ratios)\n"
        "    k_lo = 0.1\n"
        "    err_lo = titer_error(k_lo)\n"
        "    err_hi = titer_error(k_max)\n"
        "    if abs(err_lo) <= TITER_TOLERANCE_GL or err_lo * err_hi > 0:\n"
        "        if abs(err_hi) < abs(err_lo):\n"
        "            set_k(k_max)\n"
        "        else:\n"
        "            set_k(k_lo)\n"
        "        integrated_sys.simulate()\n"
        "        return ethanol_titer_gL(reactor)\n"
        "    k_star = brentq(titer_error, k_lo, k_max, xtol=1e-4, rtol=1e-4, maxiter=60)\n"
        "    set_k(k_star)\n"
        "    integrated_sys.simulate()\n"
        "    return ethanol_titer_gL(reactor)"
    )


def simulate_code() -> str:
    return (
        "integrated_sys.simulate()\n"
        "_current_titer = ethanol_titer_gL(reactor)\n"
        "_target_titer = PARAMS['ethanol_titer_gL']\n"
        "if abs(_current_titer - _target_titer) > TITER_TOLERANCE_GL:\n"
        "    achieved_titer = solve_titer(_target_titer)\n"
        "else:\n"
        "    achieved_titer = _current_titer\n"
        "\n"
        "mfsp_usd_per_kg = tea.solve_price(saf_stream)\n"
        "saf_stream.price = mfsp_usd_per_kg\n"
        "mfsp_usd_per_gal = mfsp_usd_per_kg * saf_density_kggal\n"
        "saf_production_mm_gal_yr = (\n"
        "    saf_stream.F_mass / saf_density_kggal * operating_hours / 1e6\n"
        ")\n"
        "\n"
        "print('Achieved titer:    {:.2f} g/L'.format(achieved_titer))\n"
        "print('MFSP:              ${:.2f}/gal'.format(mfsp_usd_per_gal))\n"
        "print('SAF production:    {:.2f} MM gal/yr'.format(saf_production_mm_gal_yr))"
    )


def session_results_markdown(results: Optional[Dict[str, Any]]) -> str:
    if not results or "mfsp_usd_per_gal" not in results:
        return (
            "## Session results\n"
            "\n"
            "No point simulation was recorded for this session; the cell above "
            "will produce fresh values when you run it."
        )
    mfsp = float(results["mfsp_usd_per_gal"])
    saf = float(results.get("saf_production_mm_gal_yr", 0.0))
    titer = float(results.get("achieved_titer_gL", 0.0))
    return (
        "## Session results\n"
        "\n"
        "Your session produced MFSP ${mfsp:.2f}/gal at {saf:.2f} MM gal/yr of "
        "SAF, with an achieved ethanol titer of {titer:.2f} g/L. Re-running the "
        "simulation cell above should reproduce these values to rounding.".format(
            mfsp=mfsp, saf=saf, titer=titer
        )
    )


def decomposition_code(decomposition: Optional[Dict[str, Any]]) -> str:
    if decomposition and decomposition.get("components"):
        names = [c["name"] for c in decomposition["components"]]
        values = [float(c["usd_per_gal"]) for c in decomposition["components"]]
        mssp = float(decomposition.get("mssp_usd_per_gal", sum(values)))
        return (
            "decomp_names: List[str] = {names}\n"
            "decomp_values: List[float] = {values}\n"
            "decomp_mssp: float = {mssp}\n"
            "\n"
            "fig, ax = plt.subplots(figsize=(7, 5))\n"
            "_bottom_pos = 0.0\n"
            "_bottom_neg = 0.0\n"
            "for name, value in zip(decomp_names, decomp_values):\n"
            "    if value >= 0:\n"
            "        ax.bar('MFSP', value, bottom=_bottom_pos, label=name)\n"
            "        _bottom_pos += value\n"
            "    else:\n"
            "        ax.bar('MFSP', value, bottom=_bottom_neg, label=name)\n"
            "        _bottom_neg += value\n"
            "ax.axhline(decomp_mssp, color='black', linestyle='--', linewidth=1)\n"
            "ax.set_ylabel('USD per gallon SAF')\n"
            "ax.set_title('MFSP cost decomposition (session)')\n"
            "ax.legend(loc='center left', bbox_to_anchor=(1.0, 0.5), fontsize=8)\n"
            "plt.tight_layout()\n"
            "plt.show()".format(
                names=repr(names),
                values=repr(values),
                mssp=_f(mssp),
            )
        )
    return (
        "decomp_order: List[str] = {order}\n"
        "saf_gal_yr = saf_stream.F_mass / saf_density_kggal * operating_hours\n"
        "saf_kg_yr = saf_stream.F_mass * operating_hours\n"
        "mssp_kg = mfsp_usd_per_gal / saf_density_kggal\n"
        "\n"
        "feed_cost = sum(\n"
        "    s.cost for s in integrated_sys.feeds\n"
        "    if s.ID == 'corn_stover' and s.price\n"
        ") * operating_hours\n"
        "other_mat = tea.material_cost - feed_cost\n"
        "coproduct_rev = sum(\n"
        "    s.cost for s in integrated_sys.products\n"
        "    if s.price and s is not saf_stream\n"
        ") * operating_hours\n"
        "\n"
        "cf = tea.get_cashflow_table()\n"
        "op = cf[cf['Sales [MM$]'] > 0]\n"
        "avg_dep = float(op['Depreciation [MM$]'].mean()) * 1e6\n"
        "avg_int = float(op['Loan interest payment [MM$]'].mean()) * 1e6\n"
        "avg_tax = float(op['Tax [MM$]'].mean()) * 1e6\n"
        "saf_revenue = mssp_kg * saf_kg_yr\n"
        "roi = saf_revenue - (tea.VOC + tea.FOC + avg_dep + avg_int + avg_tax) + coproduct_rev\n"
        "\n"
        "bars = {{\n"
        "    'Feedstock': feed_cost,\n"
        "    'Other variable op. costs': other_mat,\n"
        "    'Utilities (net)': tea.utility_cost,\n"
        "    'Co-product credits': -coproduct_rev,\n"
        "    'Fixed operating costs': tea.FOC,\n"
        "    'Depreciation': avg_dep,\n"
        "    'Interest': avg_int,\n"
        "    'Taxes': avg_tax,\n"
        "    'Avg. return on investment': roi,\n"
        "}}\n"
        "decomp_names = [n for n in decomp_order if n in bars]\n"
        "decomp_values = [bars[n] / saf_gal_yr for n in decomp_names]\n"
        "decomp_mssp = mfsp_usd_per_gal\n"
        "\n"
        "fig, ax = plt.subplots(figsize=(7, 5))\n"
        "_bottom_pos = 0.0\n"
        "_bottom_neg = 0.0\n"
        "for name, value in zip(decomp_names, decomp_values):\n"
        "    if value >= 0:\n"
        "        ax.bar('MFSP', value, bottom=_bottom_pos, label=name)\n"
        "        _bottom_pos += value\n"
        "    else:\n"
        "        ax.bar('MFSP', value, bottom=_bottom_neg, label=name)\n"
        "        _bottom_neg += value\n"
        "ax.axhline(decomp_mssp, color='black', linestyle='--', linewidth=1)\n"
        "ax.set_ylabel('USD per gallon SAF')\n"
        "ax.set_title('MFSP cost decomposition (recomputed)')\n"
        "ax.legend(loc='center left', bbox_to_anchor=(1.0, 0.5), fontsize=8)\n"
        "plt.tight_layout()\n"
        "plt.show()".format(order=repr(DECOMP_ORDER))
    )


def mc_intro_markdown() -> str:
    return (
        "## Monte Carlo uncertainty\n"
        "\n"
        "The cell below runs a small Monte Carlo (N=20 by default; raise N for "
        "tighter distributions). It varies feedstock price, hydrogen price, RN "
        "price, and RD price across +/- 25% bounds around the hydrated slider "
        "values using a Latin Hypercube design, resolving the titer and MFSP for "
        "each draw."
    )


def mc_code() -> str:
    return (
        "MC_N: int = 20\n"
        "MC_FRACTION: float = 0.25\n"
        "rng = np.random.default_rng(0)\n"
        "\n"
        "_base = {\n"
        "    'feedstock_price': PARAMS['feedstock_price_usd_per_kg'],\n"
        "    'h2_price': PARAMS['h2_price_usd_per_kg'],\n"
        "    'rn_price': getattr(flowsheet.stream, 'RN', None),\n"
        "    'rd_price': getattr(flowsheet.stream, 'RD', None),\n"
        "}\n"
        "rn_base = float(_base['rn_price'].price) if _base['rn_price'] is not None else None\n"
        "rd_base = float(_base['rd_price'].price) if _base['rd_price'] is not None else None\n"
        "\n"
        "def latin_hypercube(n: int, d: int) -> np.ndarray:\n"
        "    cut = np.linspace(0.0, 1.0, n + 1)\n"
        "    u = rng.uniform(size=(n, d))\n"
        "    points = cut[:n, None] + u * (1.0 / n)\n"
        "    for j in range(d):\n"
        "        rng.shuffle(points[:, j])\n"
        "    return points\n"
        "\n"
        "_dims = ['feedstock_price', 'h2_price']\n"
        "if rn_base is not None:\n"
        "    _dims.append('rn_price')\n"
        "if rd_base is not None:\n"
        "    _dims.append('rd_price')\n"
        "_lhs = latin_hypercube(MC_N, len(_dims))\n"
        "\n"
        "mc_samples: List[float] = []\n"
        "for row in _lhs:\n"
        "    draw: Dict[str, float] = {}\n"
        "    for name, q in zip(_dims, row):\n"
        "        if name == 'feedstock_price':\n"
        "            base = PARAMS['feedstock_price_usd_per_kg']\n"
        "        elif name == 'h2_price':\n"
        "            base = PARAMS['h2_price_usd_per_kg']\n"
        "        elif name == 'rn_price':\n"
        "            base = rn_base\n"
        "        else:\n"
        "            base = rd_base\n"
        "        draw[name] = base * (1.0 - MC_FRACTION + 2.0 * MC_FRACTION * q)\n"
        "    flowsheet.stream['corn_stover'].price = draw['feedstock_price']\n"
        "    flowsheet.stream.Hydrogen_In.price = draw['h2_price']\n"
        "    if 'rn_price' in draw:\n"
        "        flowsheet.stream.RN.price = draw['rn_price']\n"
        "    if 'rd_price' in draw:\n"
        "        flowsheet.stream.RD.price = draw['rd_price']\n"
        "    integrated_sys.simulate()\n"
        "    mc_samples.append(float(tea.solve_price(saf_stream) * saf_density_kggal))\n"
        "\n"
        "mc_samples_arr = np.array(mc_samples, dtype=float)\n"
        "print('N =', len(mc_samples_arr))\n"
        "print('median ${:.2f}/gal'.format(float(np.median(mc_samples_arr))))\n"
        "print('mean   ${:.2f}/gal'.format(float(np.mean(mc_samples_arr))))"
    )


def mc_plot_code() -> str:
    return (
        "fig, ax = plt.subplots(figsize=(7, 4))\n"
        "ax.hist(mc_samples_arr, bins=min(15, max(5, MC_N // 2)), alpha=0.7)\n"
        "ax.axvline(float(np.median(mc_samples_arr)), color='red', linestyle='--',\n"
        "           label='MC median')\n"
        "ax.axvline(mfsp_usd_per_gal, color='black', linestyle='-',\n"
        "           label='Deterministic point')\n"
        "ax.set_xlabel('MFSP (USD/gal)')\n"
        "ax.set_ylabel('Count')\n"
        "ax.set_title('Monte Carlo MFSP distribution (N={})'.format(MC_N))\n"
        "ax.legend()\n"
        "plt.tight_layout()\n"
        "plt.show()"
    )


def session_mc_markdown(mc_results: Dict[str, Any]) -> str:
    dist = mc_results.get("mssp_distribution", {})
    n = mc_results.get("n_samples", len(mc_results.get("samples", [])))
    median = float(dist.get("median", 0.0))
    p5 = float(dist.get("p5", 0.0))
    p95 = float(dist.get("p95", 0.0))
    return (
        "## Session Monte Carlo (N={n})\n"
        "\n"
        "Your session ran a larger Monte Carlo of N={n} samples with a median "
        "MFSP of ${median:.2f}/gal and a 5th-95th percentile range of "
        "${p5:.2f}-${p95:.2f}/gal. The embedded samples below are plotted "
        "against the quick N=20 run above.".format(
            n=n, median=median, p5=p5, p95=p95
        )
    )


def session_mc_code(mc_results: Dict[str, Any]) -> str:
    samples = [float(s) for s in mc_results.get("samples", [])]
    return (
        "session_mc_samples: List[float] = {samples}\n"
        "session_arr = np.array(session_mc_samples, dtype=float)\n"
        "\n"
        "fig, ax = plt.subplots(figsize=(7, 4))\n"
        "ax.hist(session_arr, bins=20, alpha=0.5, density=True,\n"
        "        label='Session N={n}')\n"
        "ax.hist(mc_samples_arr, bins=min(15, max(5, MC_N // 2)), alpha=0.5,\n"
        "        density=True, label='Quick N=20')\n"
        "ax.axvline(float(np.median(session_arr)), color='red', linestyle='--',\n"
        "           label='Session median')\n"
        "ax.axvline(mfsp_usd_per_gal, color='black', linestyle='-',\n"
        "           label='Deterministic point')\n"
        "ax.set_xlabel('MFSP (USD/gal)')\n"
        "ax.set_ylabel('Density')\n"
        "ax.set_title('Session vs quick Monte Carlo')\n"
        "ax.legend()\n"
        "plt.tight_layout()\n"
        "plt.show()".format(
            samples=repr(samples),
            n=len(samples),
        )
    )


def wrapup_markdown() -> str:
    return (
        "## Where to go next\n"
        "\n"
        "Try sweeping a single parameter by editing `PARAMS` and re-running the "
        "simulation cell, widening the Monte Carlo bounds beyond +/- 25%, or "
        "raising `MC_N` for a smoother distribution. Add equipment-cost scaling "
        "exponents or co-product prices to the Monte Carlo dimensions to explore "
        "their leverage on MFSP. See the demo `README.md` for the full parameter "
        "surface, the agent tool definitions, and how the deterministic and "
        "Monte Carlo wrappers are wired to the read-only BioSTEAM model."
    )
