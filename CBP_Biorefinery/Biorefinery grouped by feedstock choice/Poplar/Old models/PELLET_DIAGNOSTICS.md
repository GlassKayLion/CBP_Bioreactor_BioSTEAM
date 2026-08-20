# Pellet Scenario Diagnostics — Claude Code Multi-Agent Workflow

## Context

We are integrating a lignin pellet co-product train (Lynd et al. 2017 Case 4) into an existing CBP-ETJ BioSTEAM biorefinery model (`cbp_etj_biorefinery_poplar.py`). The pellet scenario code lives in three files:

- `pellet_train.py` — unit op definitions (Grinder, HammerMill, PelletMill, etc.)
- `pellet_scenario_poplar.py` — integration logic (apply_pellet_scenario, breakeven sweep)
- `cbp_etj_biorefinery_poplar_pellet.py` — runner script

The model runs but MSSP does not change from the baseline ($7.464/gal). We suspect several issues with how BioSTEAM's internal objects handle our modifications. Each agent below should investigate independently, write findings to `diagnostics/`, and not modify production code.

**Environment**: Python 3.9, conda env `py39`. The codebase is at:
```
~/BioSteam_Testing/LCA_TEA_SAF/Biosteam-LCA-TEA-JF/Code_In_Development/Lee Lynd 2017 Validation Case Studies/CBP_Bioreactor_BioSTEAM/CBP_Biorefinery/Biorefinery grouped by feedstock choice/Poplar/
```

All diagnostic scripts should be written to `diagnostics/` inside that directory and import from the existing modules. Every script should be fully self-contained (build the baseline biorefinery, apply the pellet scenario, then probe).

---

## Agent 1: BT internals after cost override

**Goal**: Determine exactly what happens to BT's cost computation when we override cost_items and neuter `_cost`.

**Write**: `diagnostics/probe_bt_costs.py`

**Steps**:

1. Build the baseline biorefinery via `build_integrated_biorefinery()`.
2. Print the BEFORE state:
   - `BT.cost_items` — all keys, their `.cost`, `.n`, `.CE`, `.S` values
   - `BT.F_BM` — the full dict (bare-module factors per cost item)
   - `BT.installed_cost` — total installed cost
   - `BT.purchase_cost` — total purchase cost
   - `BT.purchase_costs` — per-item dict if it exists
   - `BT.utility_cost` — does BT have NG-related operating cost?
   - `BT.material_cost` — any material costs?
   - List every attribute on BT that contains "cost", "price", "utility", or "material" (use `dir(BT)` + filtering)
3. Call `BT._cost()` explicitly. Print cost_items again. Did they change?
4. Now apply the pellet scenario override:
   - Zero all cost_items, set Boiler to $3.3M, neuter `_cost = lambda: None`
   - Print the AFTER state (same attributes as step 2)
5. Access `BT.installed_cost` again. Did it recompute? Is the neutered `_cost` respected?
6. Check: `BT.F_BM` — is there a 'Boiler' key? What value? Is it 1.8 or something else?
7. Print `type(BT)`, `BT.__class__.__mro__` to see the full class hierarchy.
8. Check if BT has `_design` method separate from `_cost`. Call `BT._design()` — does it reset anything?

**Key question to answer**: After our override, what is BT's installed cost, and does F_BM match Lynd's 1.8?

---

## Agent 2: System products/units/feeds cache investigation

**Goal**: Determine exactly how BioSTEAM's System caches products, units, and feeds — and whether our cache-patching approach works.

**Write**: `diagnostics/probe_system_caches.py`

**Steps**:

1. Build the baseline biorefinery. Get `integrated_sys` from the result dict.
2. Print every attribute on `integrated_sys` that starts with `_` and contains "product", "unit", "feed", "ins", "outs", "cost", or "path":
   ```python
   for attr in sorted(dir(integrated_sys)):
       if attr.startswith('_') and any(k in attr.lower() for k in
           ['product', 'unit', 'feed', 'ins', 'outs', 'cost', 'path']):
           val = getattr(integrated_sys, attr, 'N/A')
           print(f"  {attr}: {type(val).__name__}, len={len(val) if hasattr(val,'__len__') else 'n/a'}")
   ```
3. For each candidate attribute, print the actual contents (stream IDs or unit IDs).
4. Check: is `system.products` a property or a stored attribute?
   ```python
   import inspect
   for cls in type(integrated_sys).__mro__:
       if 'products' in cls.__dict__:
           obj = cls.__dict__['products']
           print(f"  products defined in {cls.__name__}: {type(obj)}")
           if isinstance(obj, property):
               print(f"    It's a property — getter: {inspect.getsource(obj.fget)}")
           break
   ```
5. Do the same for `units`, `cost_units`, `feeds`.
6. Now apply the pellet scenario. After the scenario is applied:
   - Check if `pellet_bagged` is in `system.products`
   - Check if pellet units are in `system.cost_units`
   - Check if our cache patching actually modified the right attribute
   - If `products` is a *property* (computed dynamically), patching `_products` won't help — we need to understand what the property reads from
7. If `products` is a property, read its source code and trace what it actually returns. Does it iterate over `_path`? Over `_units`? Over a network graph?

**Key question to answer**: Is `system.products` a cached attribute or a dynamic property? What internal structure does it actually read from, and how do we add pellet_bagged to it?

---

## Agent 3: TEA.solve_price internals

**Goal**: Understand exactly how `tea.solve_price(SAF_stream)` computes MSSP, and where it gets product revenues and system costs.

**Write**: `diagnostics/probe_tea_solve_price.py`

**Steps**:

1. Build the baseline biorefinery. Get `tea` from the result dict.
2. Print `type(tea)`, `tea.__class__.__mro__`.
3. Find the source of `solve_price`:
   ```python
   import inspect
   print(inspect.getsource(tea.solve_price))
   ```
4. Find what `solve_price` calls internally. Likely `_solve_price` or an IRR/NPV root-finder. Get its source too.
5. Trace how product revenues enter the calculation:
   - Does it use `system.products`?
   - Does it use `system.operating_cost`?
   - Does it call `system.simulate()` before solving?
   - Does it iterate over specific stream lists?
6. Print `tea.sales`, `tea.material_cost`, `tea.utility_cost` — where do these come from?
7. Get the source of the `sales` property (or method):
   ```python
   for cls in type(tea).__mro__:
       if 'sales' in cls.__dict__:
           print(inspect.getsource(cls.__dict__['sales'].fget))
           break
   ```
8. Check: after applying the pellet scenario, does `tea.sales` include pellet revenue? If not, what list of streams does `sales` iterate over?
9. Get the source of `installed_equipment_cost` (or equivalent TCI computation). Does it use `system.cost_units`? Or does the TEA have its own unit list?
10. Check: does `tea` have `_OSBL_units` or similar? Print them. Are the pellet units ISBL or OSBL?

**Key question to answer**: What exact list of streams does TEA use for revenue, and what exact list of units does it use for capital costs? How do we add the pellet stream/units to those lists?

---

## Agent 4: Lynd Excel reference extraction

**Goal**: Extract exact parameter values from the Lynd 2017 Excel TEA (`Case4_advanced_case.xlsm`) for cross-validation.

**Write**: `diagnostics/extract_lynd_excel_params.py`

**Steps**:

1. Locate the Excel file. It should be somewhere in the repo — search for `Case4_advanced_case.xlsm` or `Case4` or `advanced_case`:
   ```bash
   find ~/BioSteam_Testing -name "*Case4*" -o -name "*advanced_case*" 2>/dev/null
   ```
2. Open it with openpyxl (read-only mode). List all sheet names.
3. From the CAPEX sheet, extract for each pellet train item:
   - Equipment name
   - Number of units/trains
   - Purchase cost per unit
   - Installation factor
   - Total installed cost
   - Scaling exponent (n)
   - CE basis year
4. From the CAPEX sheet, extract gas boiler parameters:
   - Purchase cost
   - Installation factor
   - Reference scale (steam flow)
   - Scaling exponent
5. From the OPEX sheet (or equivalent), extract:
   - Natural gas price ($/kg or $/MMBtu)
   - Natural gas consumption (kg/hr)
   - Annual NG cost
   - Pellet price ($/Mg)
   - Pellet production (Mg/yr)
   - Annual pellet revenue
6. From any summary/results sheet:
   - MESP for Case 4 (with pellets)
   - TCI for Case 4
   - Any breakdown of cost contributions
7. Save all extracted values to `diagnostics/lynd_excel_params.json` with clear keys.

**Key question to answer**: What are the exact reference values we should match?

---

## Agent 5: Minimal reproduction — can we get solve_price to see a new product?

**Goal**: Build the simplest possible test case where we add a new product stream to an existing BioSTEAM system and get `tea.solve_price` to recognize it. This isolates the "how do I add a co-product" question from all the pellet complexity.

**Write**: `diagnostics/minimal_add_product.py`

**Steps**:

1. Build the baseline biorefinery.
2. Create a simple dummy product stream:
   ```python
   dummy = bst.Stream('dummy_product', Water=1000, units='kg/hr')
   dummy.price = 0.10  # $/kg
   ```
3. Try every method you can think of to make `tea.solve_price(SAF_stream)` change when this stream is added:
   
   **Approach A**: Patch `system._products`
   ```python
   # If _products exists, add dummy to it
   ```
   
   **Approach B**: Patch `system._outs`
   
   **Approach C**: Add a trivial unit (e.g., `bst.Mixer`) that has `dummy` as an outlet, and add it to the system path
   
   **Approach D**: Directly modify the TEA's stream list (if it has one)
   
   **Approach E**: Use BioSTEAM's public API — does `system.add_unit()` or similar exist?
   
   **Approach F**: Create a new System with the dummy unit in the path, and properly register the TEA
   
4. For each approach, record:
   - MSSP before adding the product
   - MSSP after
   - Whether `tea.sales` changed
   - Whether `tea.TCI` changed
   - Any errors
5. Identify which approach(es) actually work.

**Key question to answer**: What is the correct BioSTEAM pattern for adding a co-product to an existing system so that the TEA recognizes its revenue?

---

## Execution order

Agents 1–4 can run in parallel. Agent 5 depends on findings from Agent 2 and Agent 3 (but can start immediately and incorporate findings iteratively).

## Output format

Each agent writes:
1. A diagnostic script: `diagnostics/probe_*.py` or `diagnostics/extract_*.py`
2. A findings file: `diagnostics/findings_agent_N.md`

After all agents complete, synthesize findings into `diagnostics/SYNTHESIS.md` with:
- Confirmed root causes
- Recommended fixes (with exact code changes)
- Remaining open questions
- Parameter corrections needed for Lynd 2017 fidelity
