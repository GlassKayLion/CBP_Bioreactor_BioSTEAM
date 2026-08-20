import time
from scenario_ii_gsa_sweep import run_scenario_ii_gsa_sweep

print("Starting full 2000-sample Tier A GSA sweep...", flush=True)
t0 = time.time()
result = run_scenario_ii_gsa_sweep(N_samples=2000, run_morris=True, morris_iterations=300)
elapsed = time.time() - t0
print(f"Sweep completed in {elapsed/60:.1f} minutes", flush=True)

model, problem, samples = result['simulations'][0]
df = model.table
df.to_csv('tier_a_full_sweep_results.csv')
print("Results table saved to tier_a_full_sweep_results.csv", flush=True)

mssp = df[('-', 'Minimum SAF selling price [USD/Gal]')]
print(f"MSSP summary: mean={mssp.mean():.3f}  median={mssp.median():.3f}  "
      f"min={mssp.min():.3f}  max={mssp.max():.3f}  std={mssp.std():.3f}", flush=True)

try:
    import pickle
    with open('tier_a_full_sweep_result.pkl', 'wb') as f:
        pickle.dump(result, f)
    print("Full result dict pickled to tier_a_full_sweep_result.pkl", flush=True)
except Exception as e:
    print(f"Pickling full result failed ({e}) -- CSV above is still saved, that's the important part.", flush=True)
