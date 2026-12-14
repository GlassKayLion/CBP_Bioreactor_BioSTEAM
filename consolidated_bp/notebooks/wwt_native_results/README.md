# Native BioSTEAM biodegradability audit

Run from the repository root:

```powershell
python consolidated_bp/notebooks/wwt_examples.py
```

This runs the installed BioSTEAM documented cornstover biorefinery example with
`cs.create_system(WWT_kwargs=dict(kind='high-rate', process_ID=6))`. It uses actual
simulated cornstover wastewater and native BioSTEAM reactors. It does not import
the local `consolidated_bp` WWT factory or corrected reactor subclasses.
Only stream balances are simulated; design/cost and TEA are outside this audit.

Three scenarios are written to `arabinose_streams.csv` and
`biodegradability_audit.json`:

1. `native_default`: no biodegradability override or fix.
2. `historical_example_BD_1`: IC and AnMBR are explicitly set to 1, matching the
   setting in all seven linked historical biorefinery examples. This uses the
   current cornstover plant, not an exact archived full-plant reproduction.
3. `corrected_dictionary_diagnostic`: the component dictionary is retained in
   IC and AnMBR and reactions are rebuilt, bypassing the defective setters only
   in these diagnostic objects. Installed package files are not changed.

The source audit separately executes the exact archived dictionary setters,
`get_BD_dct`, and `get_digestion_rxns` extracted from the unchanged snapshot at
commit `4f554d1840083a0ffcc7cc005f1327166249f1bf`. The full archived WWT package
cannot import unchanged in the installed environment.

## Why the native defaults behave like BD=1

Both archived and installed IC and AnMBR setters contain:

```python
self._biodegradability = dict.fromkeys(self.chemicals.IDs, i).update(i)
```

`dict.update` returns `None`, so the component dictionary is lost. In installed
BioSTEAM, `get_digestion_rxns` then executes `BD = 1. if not BD else BD`, silently
replacing that `None` with 1. The archived helper has no such fallback: the
same `None` would instead cause an AttributeError at `BD.get(...)`.

The historical examples independently specify `biodegradability=1`, so those
runs do not exercise the defective dictionary branch. Their explicit override
is distinct from the bug in the native component-specific default path.

For arabinose the intended dictionary value is `0.2/0.86`, about 0.232558.
IC applies growth before biogas conversion, yielding remaining fractions of
`(1 - BD*0.05)*(1 - BD*0.86)`. Thus consumption is 86.7% at BD=1 and about
20.9302% with the intended arabinose dictionary value. These percentages are
checked against the simulated IC inlet and all three outlets by the runner.

The earlier `../wwt_arabinose_results/` came from a custom standalone example
and should not be used as evidence for native BioSTEAM behavior.
