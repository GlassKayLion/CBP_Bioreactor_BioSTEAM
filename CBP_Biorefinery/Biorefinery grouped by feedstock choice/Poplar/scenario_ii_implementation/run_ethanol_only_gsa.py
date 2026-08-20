import pickle
import time

from ethanol_only_gsa import run_ethanol_only_gsa

print("Starting ethanol-only GSA (LHS Monte Carlo + Morris)...", flush=True)
t0 = time.time()
result = run_ethanol_only_gsa(N_samples=2000, morris_iterations=300)
elapsed = time.time() - t0
print(f"GSA completed in {elapsed/60:.1f} minutes", flush=True)

df_lhs = result['df_lhs']
print(f"LHS results table saved to ethanol_only_gsa_lhs_results.csv "
      f"({df_lhs.shape[0]} rows, {df_lhs.shape[1]} columns)", flush=True)
print("Morris results table saved to ethanol_only_gsa_morris_results.csv", flush=True)

try:
    with open('ethanol_only_gsa_result.pkl', 'wb') as f:
        pickle.dump(result, f)
    print("Full result dict pickled to ethanol_only_gsa_result.pkl", flush=True)
except Exception as e:
    print(f"Pickling full result failed ({e}) -- CSVs above are still saved, "
          f"that's the important part.", flush=True)
