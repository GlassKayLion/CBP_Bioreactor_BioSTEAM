# CBP-ETJ Biorefinery — Agent-in-the-Loop Demo

An interactive techno-economic demo for the corn-stover Consolidated Bioprocessing +
Ethanol-to-Jet (CBP-ETJ) biorefinery built in BioSTEAM. A user moves sliders for six
named parameters; a Claude (`claude-sonnet-4-6`) agent reasons about which values
changed, applies them through a fixed tool surface, runs the real BioSTEAM simulation
via subprocess, and explains the result. The agent's streaming thoughts are the
centerpiece, delivered to a single-file browser frontend over Server-Sent Events.

Beyond the point simulation the demo also produces:
- A static MFSP cost decomposition (Figure 2 style stacked bar).
- A Monte Carlo uncertainty analysis (N=100) with an MSSP distribution and Spearman
  tornado of cost drivers.
- A "Download notebook" button that generates a self-contained Jupyter `.ipynb` hydrated
  with the current slider values and most recent results.

---

## Quick start

```bash
# 1. Navigate into the demo directory
cd "Lee Lynd 2017 Validation Case Studies/CBP_Bioreactor_BioSTEAM/CBP_Biorefinery/demo"

# 2. Install Python dependencies (BioSTEAM must already be installed separately)
pip install -r requirements.txt

# 3. Export your Anthropic API key — the backend reads it from the environment only
export ANTHROPIC_API_KEY="sk-ant-..."

# 4. Start the server
uvicorn backend:app --port 8000
```

Open **http://localhost:8000/** in a browser.

---

## Prerequisites

| Requirement | Notes |
|-------------|-------|
| Python 3.9+ | Tested on 3.9.18; spec targets 3.11+ |
| BioSTEAM 2.x | Already installed in your environment; not in `requirements.txt` |
| Anthropic API key | Required for the agent loop; no `.env` fallback |
| `uvicorn`, `fastapi`, `anthropic`, `scipy`, `nbformat` | Installed via `pip install -r requirements.txt` |

To verify BioSTEAM is importable in the same environment you plan to use:

```bash
python -c "import biosteam; print(biosteam.__version__)"
```

---

## What each file does

```
demo/
├── backend.py          FastAPI app: agent loop, SSE streaming, all endpoints
├── wrapper.py          Single-point BioSTEAM simulation (run as subprocess)
├── mc_wrapper.py       Monte Carlo sweep, N=100 (run as subprocess)
├── notebook_generator.py  Builds the offline .ipynb on GET /notebook
├── notebook_template.py   Cell definitions for the generated notebook
├── parameters.json     Current slider values (read/written by the agent)
├── results.json        Written after each point simulation
├── decomposition.json  Cost component breakdown, written with results.json
├── mc_results.json     Written after each Monte Carlo run
├── frontend.html       Single-file browser UI (vanilla JS, Chart.js, EventSource)
├── cbp_etj_biorefinery_cornstover_regenerated.py  READ-ONLY biorefinery script
├── gsa_saf_hafi.py     READ-ONLY GSA infrastructure (used by mc_wrapper.py)
├── parameters.py       READ-ONLY uncertainty bounds
└── requirements.txt
```

The three `READ-ONLY` files are never modified by the demo. The agent only edits the
six named values in `parameters.json` through the `set_parameter` tool (each value is
clipped to allowed bounds before writing).

---

## Running a simulation

### Single point simulation (30–60 s)

1. Set sliders to desired values.
2. Select **Single point** in the action selector (default).
3. Click **Run**.
4. Watch the agent's reasoning stream in real time. When it finishes the results card
   and cost decomposition chart populate.

### Monte Carlo uncertainty analysis (~35–60 s on this hardware, longer on slower machines)

1. Select **Monte Carlo** in the action selector.
2. Click **Run**.
3. A progress bar tracks sample completion. When done the MSSP distribution histogram
   and Spearman tornado chart populate.

### Both at once

Select **Both** to run the point simulation first, then Monte Carlo in the same request.

### Standalone simulation (no API key needed)

You can run `wrapper.py` directly to get a single deterministic result without the
agent or the server:

```bash
cd demo
python wrapper.py
# writes results.json and decomposition.json
```

Similarly for Monte Carlo:

```bash
cd demo
python mc_wrapper.py
# writes mc_results.json; prints progress to stderr every 10 samples
```

---

## Download notebook

The **Download notebook** button calls `GET /notebook`, which runs
`notebook_generator.build_notebook()` and returns `cbp_etj_demo.ipynb` — a
self-contained Jupyter notebook hydrated with the current `parameters.json`,
`results.json`, `mc_results.json`, and `decomposition.json`.

The notebook requires a local BioSTEAM environment. Place these three files alongside
it before running:
- `cbp_etj_biorefinery_cornstover_regenerated.py`
- `gsa_saf_hafi.py`
- `parameters.py`

Run a simulation first to get the richest notebook (decomposition and MC sections are
skipped if the corresponding JSON files have not yet been created).

---

## Verified runs (2026-06-17, BioSTEAM 2.44.3)

| Run | Result |
|-----|--------|
| Standalone `python wrapper.py` (defaults) | MFSP **$4.38/gal**, SAF **25.74 MM gal/yr**, titer **55.0 g/L**, sim time **12 s** |
| Monte Carlo N=100 (defaults) | Median MSSP **$4.74/gal**, elapsed **36 s** |
| Top MC driver | Feedstock price ρ=**0.742** |
| Second MC driver | H2 price ρ=**0.616** |

> **Note on the two MFSP figures.** The standalone biorefinery module's console banner
> prints ~$5.21/gal; `wrapper.py`'s DCF recompute writes **$4.38/gal** to `results.json`.
> Both are internally self-consistent. The difference arises from different price/solver
> passes inside the read-only module vs. the wrapper's own decomposition. The wrapper's
> `results.json`/`decomposition.json` values are authoritative for the UI. Investigate
> before publishing a single headline number.

### Cost decomposition at defaults (USD/gal)

| Component | USD/gal |
|-----------|---------|
| Feedstock | 1.546 |
| Other variable op. costs | 1.117 |
| Utilities (net) | −0.932 |
| Co-product credits | −0.993 |
| Fixed operating costs | 0.577 |
| Depreciation | 0.788 |
| Interest | 0.247 |
| Taxes | 0.316 |
| Avg. return on investment | 1.713 |
| **MSSP** | **4.379** |

---

## Common failure modes

| Symptom | Fix |
|---------|-----|
| SSE stream opens and immediately returns an error event | `ANTHROPIC_API_KEY` is not set. Export it before starting uvicorn. |
| `ModuleNotFoundError: No module named 'fastapi'` | Run `pip install -r requirements.txt` in the active environment. |
| `ModuleNotFoundError: No module named 'biosteam'` | BioSTEAM is not installed in the active interpreter. Install it or switch to the right environment. |
| Port 8000 already in use | Use `uvicorn backend:app --port 8001` and open `http://localhost:8001/`. |
| Stream appears to hang for 15–60 s | Normal — the simulation is running. Do not refresh mid-run (one simulation at a time per session). |
| `GET /notebook` returns 503 | `notebook_generator.py` is missing from the demo directory. |

---

## Architecture

```
  Browser (frontend.html)
  vanilla JS + EventSource + Chart.js
        |  POST /simulate {parameters, session_id, action}
        |  GET  /stream/{session_id}   SSE: thought, tool_call,
        v                                   tool_result, mc_progress, final, error
  +---------------------------------------------------------+
  |  FastAPI backend (backend.py)                           |
  |    per-session asyncio queue + SSE generator            |
  |    Claude agent loop (claude-sonnet-4-6)                |
  |      tools: get_parameters, set_parameter,              |
  |             run_simulation, get_last_results,           |
  |             run_decomposition, run_monte_carlo,         |
  |             get_drivers                                 |
  |    GET /         -> frontend.html                       |
  |    GET /notebook -> notebook_generator.build_notebook() |
  +---------------------------------------------------------+
        |  subprocess                    |  subprocess
        v                                v
  wrapper.py                       mc_wrapper.py
    one deterministic solve          N=100 Latin hypercube samples
    -> results.json                  -> mc_results.json
    -> decomposition.json               (samples, distribution,
                                         Spearman top_drivers)
        |
        v
  cbp_etj_biorefinery_cornstover_regenerated.py  (READ-ONLY)
    build_integrated_biorefinery() -> {sys, tea, F, SAF_stream}
        |
        v
  BioSTEAM flowsheet solve
```

---

## Known limitations

- **N=100 Monte Carlo noise floor.** With 100 samples the MSSP median carries ±~$0.1/gal
  run-to-run variation and Spearman ρ values shift by ±~0.05. The top two drivers
  (Feedstock price, H2 price) are robustly ranked; coefficients below |ρ|≈0.2 are within
  the noise band and should not be interpreted as real effects.
- **One simulation at a time per session.** Concurrent runs in the same browser session
  return HTTP 409.
- **Achievable titer range.** Very high titer values are not physically attainable in the
  CBP configuration; the slider solves numerically but results outside the calibrated
  range are not experimentally grounded.
- **Mixed-vintage stream prices.** Hydrogen and ETJ feed prices are on a ~2022 USD basis;
  CBP streams use 2024 USD. The absolute MSSP carries that inconsistency.
