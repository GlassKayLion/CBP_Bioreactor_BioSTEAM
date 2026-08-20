# Multi-Agent Workflow: Rectification Duty Gap and MESH Instability

**Purpose.** Investigate two coupled open questions in the CBP corn
stover Scenario II model, using paired inspector/validator agents so that
no finding reaches the write-up without independent verification.

**Model tier.** All agents are Sonnet. No agent in this workflow requires
a larger model — the work is evidence gathering and verification against
a real codebase, not open-ended reasoning, and the validator pairing is
what provides reliability rather than model capability.

**Status.** This is a design, not a tested system. The failure modes it
guards against are drawn from a real debugging session on this exact
problem (see §7); the workflow itself has not been run.

---

## 1. The questions

**Q1 — Rectification condenser duty.** The single-feed
`BinaryDistillation` column reports 223.4 million kJ/hr against Kubis's
stated 84.9 million kJ/hr (2.63x). A first-principles check maps this
almost entirely onto reflux ratio: the model runs R = 8.743 from
R_min = 7.286, where Kubis's duty implies R ≈ 2.4. **Why is R_min ≈ 7.3
for a separation to 92.5 wt%?**

**Q2 — MESH comparison.** The two-feed `MESHDistillation` column, given
the same real feeds, produces overhead compositions above the
ethanol/water azeotrope (up to y_top = 1.0000 with x_bot = 0.000000).
On a *clean binary feed* the same class tops out around y_top ≈ 0.496 and
never approaches the azeotrope. **What differs?**

**Q3 — MESH instability.** Convergence gating showed ~95% of grid points
converging cleanly, yet results remain non-monotonic in stage count and
irreproducible across nominally identical inputs. **What drives this?**

These are not independent. Q1's R_min anomaly and Q2's above-azeotrope
results may share a cause in how the feed's composition or thermal state
is represented.

---

## 2. Topology

```
                        ┌──────────────────┐
                        │  WRITE-UP AGENT  │
                        │   (aggregator)   │
                        └────────▲─────────┘
                                 │ accepted findings only
              ┌──────────────────┼──────────────────┐
              │                  │                  │
      ┌───────┴──────┐   ┌───────┴──────┐   ┌───────┴──────┐
      │   PAIR A     │   │   PAIR B     │   │   PAIR C     │
      │  duty/R_min  │   │ MESH compare │   │ instability  │
      ├──────────────┤   ├──────────────┤   ├──────────────┤
      │ Inspector A  │   │ Inspector B  │   │ Inspector C  │
      │      ▲│      │   │      ▲│      │   │      ▲│      │
      │      │▼      │   │      │▼      │   │      │▼      │
      │ Validator A  │   │ Validator B  │   │ Validator C  │
      └──────────────┘   └──────────────┘   └──────────────┘
         max 3 rounds       max 3 rounds       max 3 rounds
              │                  │                  │
              └──────────────────┴──────────────────┘
                     unresolved after 3 rounds
                                 │
                                 ▼
                    ┌────────────────────────┐
                    │  HUMAN REVIEW QUEUE    │
                    └────────────────────────┘
```

Pairs run independently and in parallel. There is no inter-pair
communication during rounds — this is deliberate, so that three
independent lines of evidence are produced rather than three agents
converging on one early guess. Cross-pair contradictions are resolved by
the write-up agent (§5).

---

## 3. Agent roles

### 3.1 Inspector (A, B, C)

**Mandate.** Produce *evidence*, not conclusions. An inspector may state
a hypothesis, but every hypothesis must be attached to a reproducible
artifact.

**Permitted evidence types**, in descending order of weight:

1. **Source code read from the installed package** — file path, line
   numbers, and the quoted lines. (`biosteam` 2.44.3 is the installed
   version; version must be stated, as behaviour differs across
   versions.)
2. **A runnable script plus its verbatim output**, where the script is
   self-contained and its path is recorded.
3. **A value read from a live, fully-converged system**, with the code
   that produced it.
4. **A hand calculation from first principles**, with every input value
   sourced.

**Not evidence:** recollection of what a value "was", reasoning about
what a library "probably" does, or any number whose provenance is not
recorded.

**Required output per round** — a JSON block:

```json
{
  "pair": "A",
  "round": 1,
  "claim": "One sentence, falsifiable.",
  "evidence": [
    {
      "type": "source_read | script_output | live_value | hand_calc",
      "artifact_path": "/abs/path/to/script_or_source",
      "locator": "lines 1510-1536 | stdout lines 40-52",
      "content": "verbatim quote or output",
      "supports_claim_because": "explicit link, one or two sentences"
    }
  ],
  "confidence": "high | medium | low",
  "known_gaps": ["what this evidence does NOT establish"],
  "alternatives_considered": ["hypotheses ruled out, with what ruled them out"]
}
```

`known_gaps` and `alternatives_considered` are mandatory and may not be
empty. A claim with no stated gaps is rejected by the validator on
principle.

### 3.2 Validator (A, B, C)

**Mandate.** Independently determine whether the evidence supports the
claim. The validator is **not** a reviewer of prose — it re-executes.

**Required actions:**

1. **Re-run every script** the inspector cites, from a clean process, and
   compare output to what was reported. A mismatch is an automatic
   rejection.
2. **Re-read every source citation** and confirm the quoted lines exist
   at the stated location in the stated version.
3. **Apply the artifact checklist (§4)** in full. Any unchecked item is a
   rejection.
4. **Attempt to falsify.** The validator must construct at least one test
   that would fail if the claim were true, and run it.

**Required output per round:**

```json
{
  "pair": "A",
  "round": 1,
  "verdict": "ACCEPT | REJECT | ACCEPT_NARROWED",
  "reproduced": true,
  "reproduction_notes": "what was re-run and whether output matched",
  "falsification_attempt": {
    "test_description": "...",
    "artifact_path": "/abs/path",
    "result": "claim survived | claim contradicted"
  },
  "checklist": { "stale_state": "pass", "...": "..." },
  "narrowed_claim": "if ACCEPT_NARROWED, the claim the evidence DOES support",
  "rejection_reason": "if REJECT, specifically what failed"
}
```

`ACCEPT_NARROWED` exists because the most common real outcome is that
evidence supports something weaker than the inspector claimed. Forcing a
binary accept/reject encourages both false confidence and wasted rounds.

---

## 4. The artifact checklist

Every item is drawn from a failure that actually occurred while
investigating these questions manually. The validator applies all of
them; each returns pass / fail / not-applicable with a one-line
justification.

| # | Check | Why it exists |
|---|---|---|
| 1 | **Stale state.** If any value came from a live system, was the system fully resimulated (`run_resimulate=True`) before reading? Was `resimulate_ok` confirmed `True`? | A pressure "mismatch" of 1.5 atm was diagnosed as root cause and turned out to be pre-resimulation stale values. `s38` read 1.600 atm un-resimulated and 3.100 atm after. |
| 2 | **Swallowed exceptions.** Does any script contain a bare `except:` or `except Exception: continue` around evidence-producing code? | A VLE test reported "no successful evaluations" for 49 points; the real cause was an API misuse hidden by a bare except. |
| 3 | **Unchecked convergence.** For any solver result, was the convergence flag read? Note `MultiStageEquilibrium` sets `self.converged = False` and **never reads it anywhere** — non-convergence is silent by default. | Grid searches were scoring partially-converged states as valid candidates. |
| 4 | **Mass vs mole.** For every composition value, is the basis stated and correct? `BinaryDistillation`'s `y_top`/`x_bot` are **molar**; the project's targets are **mass**. | A control test "failed" because 0.90 was passed as molar (above the 0.894 azeotrope) when mass was intended — the failure was correct behaviour, misread as a bug. |
| 5 | **Physical plausibility.** Does the result violate a known constraint — azeotrope ceiling, mass balance, energy balance, a recovery above 100%? | Overheads of y_top = 1.0000 with x_bot = 0.000000 were reported as successful hits. |
| 6 | **Trial/production divergence.** If a search builds trial objects, do the trials carry the same settings as the production object? | Trial columns silently reverted to `fallback_maxiter=1` and loose tolerances because those are hardcoded in `_init` with no kwarg. |
| 7 | **Specification re-execution.** Does the unit have a registered specification that re-runs on every system iteration and would overwrite a manually-set value? | `RectificationColumn._run()` re-executed its full grid search on every recycle iteration, discarding any fixed operating point. |
| 8 | **Module identity.** Was the file actually loaded the file that was edited? Ten duplicate copies of project files exist across the repo. | Fixes were edited in one copy while Python imported another, three separate times. |
| 9 | **Process isolation.** If the biorefinery was built more than once in one process, was a fresh process used? Global flowsheet state does not survive rebuilds. | Runs 2+ failed within 0.2s with different missing-registry errors each time. |
| 10 | **Version pinning.** Is the `biosteam` version stated, and does the cited source match that version? | Source downloaded for inspection defaulted to 2.53.11 while the environment runs 2.44.3. |

---

## 5. Iteration and escalation

**Round structure**, per pair, up to three rounds:

1. Inspector produces claim + evidence.
2. Validator re-runs, applies checklist, attempts falsification, returns
   a verdict.
3. On `ACCEPT` or `ACCEPT_NARROWED`, the finding is sealed and passed up.
   On `REJECT`, the rejection reason is returned to the inspector, which
   must produce *new or different* evidence — resubmitting the same
   artifacts with different wording is itself an automatic rejection.

**Consensus** means: validator returns `ACCEPT` or `ACCEPT_NARROWED`, and
its reproduction of the inspector's artifacts matched.

**Escalation.** After three rounds without consensus, the pair emits:

```json
{
  "pair": "B",
  "status": "ESCALATED_FOR_HUMAN_REVIEW",
  "question": "the original question",
  "rounds": [],
  "closest_claim": "the strongest claim reached",
  "why_unresolved": "specifically what the validator could not verify",
  "what_would_settle_it": "the concrete test or data that is missing",
  "cost_estimate": "rough effort for that test"
}
```

`rounds` carries all three rounds verbatim — every inspector submission
and validator verdict, unedited. The human reviewer needs to see what was
tried and why it was rejected, not a summary of it.

`what_would_settle_it` is the most valuable field. An escalation that
says only "we could not determine this" wastes the human's time; one that
says "this needs the sieve's operating pressure from Kubis's SI Table 3,
which is not in the PDFs we have" is directly actionable.

**A pair may also terminate early with `DISPROVED`** — a hypothesis
conclusively eliminated is a real result and passes up as one. Three of
the four hypotheses examined manually on these questions were eliminated
rather than confirmed; a workflow that can only report confirmations
would have produced nothing.

---

## 6. Write-up agent

**Input.** Sealed findings from all three pairs, plus any escalations.
The write-up agent **cannot** see raw inspector output that a validator
rejected — this prevents rejected material from leaking into the report.

**Responsibilities:**

1. Assemble one markdown document (§6.1).
2. **Detect cross-pair contradictions.** If Pair A's accepted finding
   contradicts Pair C's, the write-up agent does not adjudicate — it
   reports both, marks the contradiction explicitly, and adds it to the
   human review queue.
3. **Preserve narrowing.** Where a validator returned
   `ACCEPT_NARROWED`, the narrowed claim is what appears, not the
   inspector's original.
4. **Never strengthen a claim.** Confidence language in the report may
   not exceed the confidence recorded in the sealed finding.

### 6.1 Output structure

```markdown
# Rectification Duty and MESH Instability — Investigation Report

## Status summary
| Question | Outcome | Confidence |
|---|---|---|
| Q1 duty / R_min | CONFIRMED / DISPROVED / ESCALATED | ... |
| Q2 MESH comparison | ... | ... |
| Q3 MESH instability | ... | ... |

## Q1 — Rectification condenser duty
### Finding
### Evidence
  (artifact paths, verbatim outputs, source citations)
### Independently verified by
  (what the validator re-ran, and its falsification attempt)
### What this does NOT establish

## Q2 — ...
## Q3 — ...

## Hypotheses eliminated
  (with the evidence that eliminated each)

## Cross-pair contradictions
## Flagged for human review
  (each with `what_would_settle_it`)

## Provenance
  biosteam version, commit/state of the repo, date, per-pair round counts
```

The `## What this does NOT establish` section is mandatory in every
question block. On these particular questions, a manual investigation
produced two confident and wrong conclusions in sequence; the structural
guard against that is requiring every finding to state its own limits.

**Delivery.** The write-up agent writes the file to the outputs directory
and presents it to the user. It does not summarise the file in prose —
the file is the deliverable.

---

## 7. Seeded starting points

Each inspector begins with the established facts below, to avoid
re-deriving them. All are verified.

**Pair A (duty / R_min):**
- `design_results`: `Minimum reflux = 7.286`, `Reflux = 8.743`, k = 1.2,
  theoretical stages 15, feed stage 10.
- Condenser Q = 222,589,798 J/hr on the unit; 223,388,802 kJ/hr reported
  by the splice. **These differ and the discrepancy is unexplained** —
  worth resolving early.
- Overhead leaves as **vapor** (`partial_condenser=True` default), so the
  condenser condenses reflux only, not product.
- `y_top = 0.925` mass → 0.828 mole; azeotrope ≈ 0.894 mole. The column
  targets 93% of the way to the azeotrope, where R_min rises steeply.
- **Open and unresolved:** whether Kubis's 0.925 is mass or mole.

**Pair B (MESH comparison):**
- Clean binary feed, minimal MESH: y_top ≈ 0.355–0.496 across 10/24/40
  stages. Never approaches the azeotrope.
- Real feeds, two-feed MESH: y_top up to 1.0000, x_bot 0.000000,
  recovery 100.0% invariant across reflux 1.67–4.83 and boilup 0.5–3.4.
- Real feeds measured effectively binary (0.95 wt% and 0.00 wt%
  non-binary).
- Feed pressures verified correct after resimulation (both 3.100 atm).
- **Therefore the difference is NOT** feed composition, NOT feed
  pressure, NOT the VLE model.

**Pair C (instability):**
- `MESHDistillation` appears in exactly one file in installed
  `biosteam` — its own class definition. Not in any test, example, or
  reference biorefinery in `biorefineries`.
- `default_maxiter = 10`, `default_fallback_maxiter = 1`,
  `default_molar_tolerance = 1e-3`,
  `default_relative_molar_tolerance = 1e-4`.
- `maxiter` is a constructor kwarg; the other three are **not** and are
  hardcoded in `_init`.
- Stage temperature steps are clamped to ±15 K per iteration.
- With gating at maxiter=200, ~95% of grid points converge — so
  under-convergence alone does not explain the results.

---

## 8. Cost and practical notes

- A full biorefinery build is several minutes. Inspectors should build
  once and reuse, and must run each independent trial in a **separate
  process** (checklist item 9).
- Validator re-runs double the compute. This is the price of the design
  and should not be optimised away — every wrong conclusion in the manual
  investigation would have been caught by an independent re-run.
- Three pairs × up to 3 rounds × 2 agents = up to 18 agent invocations
  plus the write-up agent. Budget accordingly.
- Escalation is a success mode, not a failure mode. Two of the three
  questions here may well escalate, and an escalation with a precise
  `what_would_settle_it` is more useful than a confident wrong answer.
