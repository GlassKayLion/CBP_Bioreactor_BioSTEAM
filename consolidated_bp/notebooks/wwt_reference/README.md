# Historical upstream WWT reference

Downloaded unchanged from BioSTEAMDevelopmentGroup/Bioindustrial-Park,
commit `4f554d1840083a0ffcc7cc005f1327166249f1bf`, directory `biorefineries/wwt`.

Source: https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park/tree/4f554d1840083a0ffcc7cc005f1327166249f1bf/biorefineries/wwt

The snapshot includes the upstream Python files and README; the data directory
was not downloaded. `sha256.json` records the downloaded file hashes.
Upstream license and authorship notices are retained in each file.

This reference is for inspection and extraction of exact setter and digestion
functions. It is not installed over the user's biorefineries package. The full
old comparison cannot run unchanged in the current environment (the attempted
import first failed on missing sympy; old API and relative imports also differ).
The runner in ../wwt_examples.py instead runs the installed BioSTEAM documented
cornstover/high-rate example and separately executes functions extracted from
this reference. It does not reproduce the archived paper's full-plant numbers.
