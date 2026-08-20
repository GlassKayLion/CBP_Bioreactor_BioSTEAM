#!/bin/bash
# run_consistency_sweep.sh
# ===========================
#
# Runs check_reflux_boilup_consistency.py's SINGLE-run mode (-n 1) N times,
# each as a genuinely separate Python process -- not a loop inside one
# process. Found live tonight: rebuilding this biorefinery multiple times
# in ONE Python process leaves BioSTEAM's global state polluted in a way
# that `bst.main_flowsheet.set_flowsheet()` alone doesn't fully fix --
# confirmed by two DIFFERENT missing-registry AttributeErrors
# ('H2SO4_storage', then 'U101') on the second and later runs, after two
# different isolation attempts. A fresh OS process has zero leftover
# state by construction -- a much stronger guarantee than anything
# achievable by patching the build code's internal assumptions one
# broken reference at a time.
#
# Usage
# ------
#   ./run_consistency_sweep.sh <reflux> <boilup> <n_runs>
#
# Example
# --------
#   ./run_consistency_sweep.sh 0.5 2.0 5
#
# Output
# -------
# Each run's full output goes to run_<i>.log (so nothing is lost if you
# need to dig into a specific failure). A running summary prints to the
# terminal as each run finishes, and a final tally prints at the end.

set -u

REFLUX="${1:?Usage: $0 <reflux> <boilup> <n_runs>}"
BOILUP="${2:?Usage: $0 <reflux> <boilup> <n_runs>}"
N_RUNS="${3:?Usage: $0 <reflux> <boilup> <n_runs>}"

RESULTS_FILE="consistency_sweep_results.txt"
: > "$RESULTS_FILE"  # truncate/create fresh

echo "======================================================================"
echo "Consistency sweep (separate processes): reflux=$REFLUX boilup=$BOILUP n_runs=$N_RUNS"
echo "Each run is its own independent 'python3' invocation -- full log in"
echo "run_<i>.log, one-line result appended to $RESULTS_FILE as it completes."
echo "======================================================================"

for i in $(seq 1 "$N_RUNS"); do
    LOGFILE="run_${i}.log"
    echo -n "  run $i ... "
    START=$(date +%s)
    python3 check_reflux_boilup_consistency.py -r "$REFLUX" -b "$BOILUP" -n 1 > "$LOGFILE" 2>&1
    END=$(date +%s)
    ELAPSED=$((END - START))

    # Pull the one real result line out of this run's full log.
    RESULT_LINE=$(grep -E "^  run\s+1:" "$LOGFILE" | tail -1)

    if [ -n "$RESULT_LINE" ]; then
        echo "$RESULT_LINE" >> "$RESULTS_FILE"
        if echo "$RESULT_LINE" | grep -q "FAILED"; then
            echo "FAILED (${ELAPSED}s) -- see $LOGFILE"
        else
            MESP=$(echo "$RESULT_LINE" | grep -oE 'MESP=\$[0-9.]+' | head -1)
            echo "OK, $MESP (${ELAPSED}s) -- full log: $LOGFILE"
        fi
    else
        echo "NO RESULT LINE FOUND (${ELAPSED}s) -- something else went wrong, check $LOGFILE directly"
        echo "  run $i: NO_RESULT_LINE" >> "$RESULTS_FILE"
    fi
done

echo ""
echo "======================================================================"
echo "SUMMARY"
echo "======================================================================"
TOTAL=$(wc -l < "$RESULTS_FILE" | tr -d ' ')
OK_COUNT=$(grep -c "MESP=\$" "$RESULTS_FILE")
FAIL_COUNT=$((TOTAL - OK_COUNT))
echo "  Completed: $OK_COUNT / $TOTAL (${FAIL_COUNT} failed)"
echo ""
echo "  Successful results:"
grep "MESP=\$" "$RESULTS_FILE" || echo "    (none)"
echo ""
echo "  Unique MESP values among successful runs:"
grep "MESP=\$" "$RESULTS_FILE" | grep -oE 'MESP=\$[0-9.]+' | sort -u
echo ""
echo "  Full results file: $RESULTS_FILE"
echo "  Individual run logs: run_1.log through run_${N_RUNS}.log"
