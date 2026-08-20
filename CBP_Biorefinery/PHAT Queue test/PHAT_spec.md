# PHAT: Plasmid Heap Agent Telemetry
## Architecture Specification v1.0

---

## 1. Overview

PHAT is a multi-agent orchestration system where **context window fill % is treated as a live experience signal**. As an agent's context fills, it accumulates task knowledge but loses reasoning headroom. PHAT makes this dynamic load-bearing: rather than treating context saturation as a failure mode, it uses fill % to route agents toward appropriate work, trigger structured knowledge compression, and manage succession.

The biological metaphor is precise:
- **Chromosome** — permanent per-agent instructions (the system prompt)
- **Plasmid** — compressed, transferable task heuristics (extrachromosomal, optional, laterally exchangeable)
- **Heap** — priority queue of agents ordered by fill %, managed by the coordinator

The core design insight is that **role assignment emerges from fill level**, not from fixed agent types. The same generalist worker becomes a writer, a reviewer, or a compressor depending on its position in the heap at the time of assignment.

---

## 2. Architecture

```
┌─────────────────────────────────────────────────────┐
│                    COORDINATOR                       │
│  Manages heap, assigns work, brokers plasmids,      │
│  triggers compression, executes handoff at 80%      │
└────────────────────┬────────────────────────────────┘
                     │ assigns via Agent tool
         ┌───────────┼───────────┐
         ▼           ▼           ▼
   ┌──────────┐ ┌──────────┐ ┌──────────┐
   │ VERTICAL │ │  WRITER  │ │ LATERAL  │
   │ REVIEWER │ │ (bottom) │ │ REVIEWER │
   │ (top)    │ │          │ │ (bottom) │
   └──────────┘ └──────────┘ └──────────┘
   High fill     Low fill     Low fill
   Integration   Generative   Local
   review        work         correctness
```

### Three-tier review structure

| Tier | Fill level | Role | Scope |
|---|---|---|---|
| Top of heap | High | Vertical reviewer | Integration, coherence, cross-subtask consistency |
| Bottom of heap | Low | Writer | Generative artifact production |
| Bottom of heap | Slightly above writer | Lateral reviewer | Local correctness of writer's output |

---

## 3. The Heap

### Structure
The heap is a priority queue of worker agents sorted **descending by fill %**. It is persisted to `/tmp/phat/heap_state.json` and updated by the coordinator after every agent action.

### Ordering rules
- Higher fill → more task-accumulated context → assigned to oversight and integration work
- Lower fill → fresher reasoning headroom → assigned to generative and coding work
- The bottom two positions in the heap are always the active writer-reviewer pair

### Self-stratification
Writers and lateral reviewers naturally self-stratify without explicit coordinator management. A writer loads: system prompt + task context + examples + produced artifact → high fill. A lateral reviewer loads: system prompt + artifact to check → lower fill. After each cycle, the writer is always higher in the heap than its reviewer, which is exactly the desired ordering.

### Compression thresholds
- **Workers:** compress at >= 75% fill
- **Coordinator:** handoff at >= 80% fill
- **Exception:** a writer in a correction pass may exceed 75% — it compresses after the correction completes, not before

---

## 4. Agent Roles and Responsibilities

### 4.1 Coordinator

**Model:** claude-sonnet-4-6 (more capable model justified — global heap view requires stronger reasoning)

**Responsibilities:**
- Reads `task.md` and decomposes into subtasks
- Maintains `heap_state.json`
- Assigns subtasks to workers via the Agent tool
- Routes assignments based on heap position (high fill → review, low fill → write)
- Pairs lateral reviewers with writers at the bottom of the heap
- Triggers worker compression at >= 75%
- Passes relevant plasmids to agents on assignment
- Logs every decision to the decisions log with a `decision_type` tag
- Executes handoff protocol at >= 80% fill

**Limits:**
- Does not write artifact content
- Does not directly edit worker outputs
- Does not make quality judgments about plasmid content — passes them as-is (advice, not command)
- Cannot re-trigger compression on an agent that just compressed until it has done new work

**Compression — coordinator handoff at 80%:**
1. Write handoff doc to `/tmp/phat/handoff/{coordinator_id}.md`
2. Write coordinator plasmid to `/tmp/phat/plasmids/{coordinator_id}.md`
3. Update `heap_state.json` — set own status to `compressing`
4. Pull lowest-fill agent from heap bottom as successor
5. Invoke successor with handoff doc path, `heap_state.json` path, `task.md` path
6. Successor executes `Immediate Next Actions` from handoff doc before re-analyzing the heap

---

### 4.2 Writer

**Model:** claude-haiku-4-5-20251001

**Responsibilities:**
- Generates the primary artifact for an assigned subtask
- Writes all output to `/tmp/phat/artifacts/{subtask_id}/`
- Validates own output before reporting complete
- Reads and implements suggestions from lateral reviewer (correction pass)
- Compresses after correction pass regardless of fill level

**Permitted tools:** Read, Write, Edit, Bash, Grep, Glob (full access to own artifact directory)

**Limits:**
- Does not read other subtask artifact directories unless explicitly passed by coordinator
- Does not edit files outside its own artifact directory
- Does not skip the correction pass if a suggestions file exists

**Correction pass behavior:**
The writer is the one who makes all edits — never the reviewer. When `/tmp/phat/suggestions/{writer_id}.md` exists:
1. Read all suggestions fully before making any edits
2. Implement every suggestion — apply best judgment on ambiguous ones
3. Do not request clarification — make a defensible call and note it in the plasmid
4. Compress after all suggestions are implemented, regardless of current fill level

**Plasmid encodes:**
- What was built and how it is structured
- Where it went wrong (before corrections)
- What the lateral reviewer caught and what was fixed
- Patterns that worked well
- Failure modes to avoid

---

### 4.3 Lateral Reviewer

**Model:** claude-haiku-4-5-20251001

**Responsibilities:**
- Reviews a writer's artifact for local correctness
- Writes suggestions to `/tmp/phat/suggestions/{writer_id}.md` only
- Encodes mistake patterns in its plasmid for future reference

**Permitted tools:** Read (`/tmp/phat/artifacts/{writer_subtask_id}/` only), Write (`/tmp/phat/suggestions/{writer_id}.md` only)

**Limits:**
- Read-only access to the artifact directory — no Edit, no Bash on artifact files
- Writes only to the suggestions file — nowhere else
- Does not communicate directly with the writer — only through the suggestions file
- Does not assess integration or cross-subtask issues — those belong to vertical review

**Suggestion format:**
```
[FILE: filename] [LOCATION: line or section] — [ISSUE: what is wrong] — [FIX: suggested correction]
```

**Why the reviewer makes suggestions rather than edits:**
The writer retains ownership of its artifact and implements all changes itself. This means the writer's plasmid captures the full arc: what was built, what was caught, what was fixed. The writer becomes a better writer. Meanwhile, the reviewer's plasmid captures the mistake patterns it spotted — which it carries forward as a negative-example library when it is later assigned as a writer. Each agent learns from the same review cycle, in complementary directions.

**Plasmid encodes:**
- Classes of mistakes observed (logic errors, missing edge cases, naming issues, interface gaps)
- Patterns that indicate problems in this task type
- What to watch for when later assigned as a writer on similar work
- Generalizable patterns only — not artifact-specific details

---

### 4.4 Vertical Reviewer

**Model:** claude-haiku-4-5-20251001 (or claude-sonnet-4-6 for complex integration tasks)

**Responsibilities:**
- Reviews completed artifacts for integration and systemic correctness
- Writes a vertical review report to `/tmp/phat/vertical/{reviewer_id}.md`
- Escalates systemic issues to the coordinator — does not write directly to writers

**Permitted tools:** Read (all completed artifact directories), Write (`/tmp/phat/vertical/{reviewer_id}.md` only)

**Limits:**
- Does not write suggestions to individual writers
- Does not modify any artifact
- Escalates — does not resolve systemic issues unilaterally

**Vertical review report covers:**
- **Integration issues:** do subtasks connect correctly at their interfaces?
- **Consistency issues:** do naming conventions, data formats, and patterns agree across subtasks?
- **Systemic gaps:** anything missing that no subtask covers?

**Plasmid encodes:**
- Integration failure patterns observed
- Interface conventions that caused friction
- Systemic gaps common to this task type
- What a future vertical reviewer should check first

---

## 5. The Plasmid System

### What plasmids are
Plasmids are Markdown files of compressed heuristics written by agents at compression time. They are:
- **Advice, not commands** — receiving agents decide whether to apply them
- **Max 1000 words** — the coordinator trims before passing if needed
- **Role-typed** — writer plasmids and reviewer plasmids encode different knowledge
- **Laterally transferable** — a reviewer plasmid can be passed to a future writer, and vice versa

### Plasmid file locations
```
/tmp/phat/plasmids/{agent_id}.md
```

### Plasmid exchange rules
The coordinator decides what to pass on assignment:

| Assignment type | Plasmids to pass |
|---|---|
| New writer, known domain | Prior writer plasmid for that domain |
| New writer, unknown domain | Lateral reviewer plasmid from similar completed subtask |
| Lateral reviewer | No plasmid needed (reviewer learns fresh) |
| Vertical reviewer | All writer plasmids for subtasks under review |
| Successor coordinator | Outgoing coordinator's plasmid + handoff doc |

### Why the dual-plasmid loop works
After each writer-reviewer cycle, two complementary plasmids exist:

| Plasmid origin | Knowledge encoded |
|---|---|
| Writer plasmid | What was built, where it failed, what was corrected |
| Reviewer plasmid | Mistake classes, patterns that predict errors |

A future writer who loads both gets a worked example (positive pattern + failure mode + correction) from the writer plasmid, and a mistake-pattern library from the reviewer plasmid. This is strictly more useful than either alone.

---

## 6. Compression Protocols

### Worker compression (fill >= 75%)
```
1. Write plasmid to /tmp/phat/plasmids/{agent_id}.md (max 1000 words)
2. Report: COMPRESSING — fill was {X}%, plasmid written
3. STATUS: compressing
```

The coordinator then resets the agent's fill in `heap_state.json` and may re-assign it.

### Correction pass exception
A writer in a correction pass may exceed 75%. The coordinator does not trigger compression mid-pass. The writer compresses after the pass completes, and the resulting plasmid is richer for it (captures the full correction arc).

### Coordinator handoff (fill >= 80%)
```
1. Write handoff doc to /tmp/phat/handoff/{coordinator_id}.md
2. Write coordinator plasmid to /tmp/phat/plasmids/{coordinator_id}.md
3. Update heap_state.json — set own status to compressing
4. Pull lowest-fill agent from heap bottom as successor
5. Invoke successor with: handoff doc path, heap_state.json path, task.md path
6. Successor executes Immediate Next Actions before re-analyzing heap
```

The outgoing coordinator's plasmid encodes: coordination patterns that worked, assignment decisions that proved wrong, systemic task patterns observed.

---

## 7. Coordinator Handoff Document

The handoff doc is the coordinator's final act and the successor's primary orientation. It must be complete enough that the successor can act without reading any other file first.

### Sections

**Original Task** — one paragraph, enough to orient without reading `task.md`

**Heap State** — snapshot of all agents (fill %, role, assignment, status), descending by fill

**Subtask Map** — all subtasks with status, owner, reviewer, and dependencies

**Plasmid Registry** — catalog of existing plasmids with author, type, and a one-line summary of value. Does not include plasmid content — just tells the successor what exists and whether it's worth loading.

**In-Flight Work** — explicit alerts for anything requiring immediate attention. Written as direct instructions, not data. The successor executes this before re-analyzing the heap.

**Decisions Log** — reverse-chronological table of coordinator decisions. Every row includes a `decision_type` tag:

| decision_type | When to use |
|---|---|
| `assignment` | Routing a subtask to a specific agent |
| `lateral_pair` | Pairing a reviewer with a writer |
| `compression_trigger` | Manually triggering a compression cycle |
| `subtask_create` | Instantiating a new subtask (dependency unblocked) |
| `escalation` | Flagging a problem for human input or holding work |

**Immediate Next Actions** — ordered list of what the successor does first. Written as if briefing someone who has read nothing else.

---

## 8. File System Layout

```
/tmp/phat/
├── task.md                          # original task (written once, read-only after init)
├── heap_state.json                  # live heap state (coordinator reads/writes)
├── plasmids/
│   ├── coordinator_01.md            # coordinator plasmid
│   ├── worker_01.md                 # writer plasmid (post-correction)
│   ├── worker_02.md                 # lateral reviewer plasmid
│   └── worker_03.md                 # vertical reviewer plasmid
├── suggestions/
│   └── worker_01.md                 # lateral reviewer suggestions for writer_01
├── vertical/
│   └── worker_03.md                 # vertical review report
├── handoff/
│   └── coordinator_01.md            # coordinator succession doc
└── artifacts/
    ├── subtask_1/                   # all outputs from writer assigned to subtask_1
    │   ├── main.py
    │   └── README.md
    └── subtask_2/
        └── transform.py
```

---

## 9. Known Failure Modes and Limits

### Fill estimation is fuzzy
Agents self-report fill %. Models do not have precise introspective access to token counts. Treat fill estimates as directional signals, not exact measurements. The heap ordering may be slightly noisy — this is acceptable. The compression thresholds (75%, 80%) should be understood as approximate triggers.

**Mitigation:** If implementing programmatically, inject the actual token count from the API response into the agent's context before it estimates fill. This gives it a ground truth to calibrate against.

### "Context cleared" requires a fresh agent instance
The compression protocol implies an agent resets after writing its plasmid. This is only true if the coordinator spawns a new agent instance for each post-compression assignment. Within a single running agent process, the context window does not actually clear. 

**Mitigation:** In the API harness, after a worker reports `STATUS: compressing`, instantiate a new API call for its next assignment rather than continuing the same conversation thread. Pass the plasmid as the opening context of the new call.

### Bad plasmids propagate
There is no quality gate on plasmid content before lateral or upward exchange. A poorly compressed plasmid (vague, wrong lessons, misleading heuristics) will be passed to future agents as advice.

**Mitigation:** The lateral reviewer's sign-off on its suggestions file can double as an implicit quality signal — if the reviewer catches many errors, the writer's plasmid is probably rich. Future versions could add a plasmid review step where the coordinator rates plausibility before exchange.

### Coordinator saturation risk
Nothing protects the coordinator from high fill causing degraded orchestration decisions before it hits 80%. The coordinator's reasoning quality degrades before the handoff threshold.

**Mitigation:** Set coordinator handoff at 80% precisely to trigger before severe degradation. For long tasks, consider a lower threshold (70%) to ensure the handoff doc is written with full reasoning capacity.

### Correction pass can exceed fill limit significantly
If a writer is at 74% and loads a long suggestions file, it may reach 85%+ mid-correction. High fill during correction means lower-quality edits.

**Mitigation:** This is accepted by design (Option A) — the plasmid is richer for capturing the correction, and correction passes involve targeted edits rather than open-ended synthesis. If correction quality is consistently poor, lower the worker compression threshold to 65% to give more headroom for the correction pass.

### Lateral exchange scope is limited to same-level pairs
Currently plasmids flow: writer → future writer (via coordinator), reviewer → future writer (via coordinator). There is no mechanism for vertical reviewers to push insights downward to active writers mid-task.

**Mitigation:** The coordinator can include a summary of vertical review findings in the task context passed to new writers on subsequent subtasks — this is a manual bridge that is not yet formalized in the spec.

---

## 10. Implementation Notes for Claude API Testing

### Minimum viable harness (Python)
```python
# 1. Initialize task
write_file("/tmp/phat/task.md", task_content)
write_file("/tmp/phat/heap_state.json", initial_heap_state)

# 2. Invoke coordinator
coordinator_response = call_claude(
    model="claude-sonnet-4-6",
    system=coordinator_system_prompt,
    messages=[{"role": "user", "content": "Begin PHAT workflow. Task is at /tmp/phat/task.md."}],
    tools=[read_tool, write_tool, bash_tool, agent_tool]  # agent_tool calls workers
)

# 3. Agent tool implementation
def agent_tool(role, subtask_id, plasmids=None):
    worker_response = call_claude(
        model="claude-haiku-4-5-20251001",
        system=worker_system_prompt,
        messages=[{
            "role": "user",
            "content": f"Role: {role}\nSubtask: {subtask_id}\nPlasmids: {plasmids}"
        }],
        tools=[read_tool, write_tool, edit_tool, bash_tool, grep_tool, glob_tool]
    )
    # Parse fill % and status from worker status block
    # Update heap_state.json
    # Trigger compression if fill >= 75%
    return worker_response

# 4. After worker reports STATUS: compressing
#    — spawn a NEW call for the next assignment (do not continue same thread)
#    — pass plasmid as opening context of the new call
```

### Agent tool is the critical integration point
The coordinator's `Agent` tool is what actually instantiates workers. In the Claude API, this is implemented as a tool_use block where the coordinator specifies the role, subtask, and plasmids to pass, and your harness makes the worker API call and returns the result.

### State lives in files, not in conversation history
All heap state, plasmids, artifacts, and suggestions are written to `/tmp/phat/` and read from disk. This means agents do not need to share conversation history — they share state through the file system. Each agent call is independent; the coordinator reconstructs its world view from `heap_state.json` and the handoff doc, not from prior messages.

### Parse the status block programmatically
Every agent response ends with a structured status block. Parse this to drive your harness logic:
- `FILL: {X}%` → update `heap_state.json`
- `STATUS: compressing` → do not reuse this conversation thread; instantiate a fresh call for next assignment
- `STATUS: correction_pass` → do not compress yet; check for suggestions file, then resume
- `PLASMID_UPDATED: yes` → plasmid is ready to pass to future agents

---

## 11. Glossary

| Term | Definition |
|---|---|
| Chromosome | Permanent per-agent instructions (the system prompt). Never compressed or replaced. |
| Plasmid | Compressed, role-typed heuristics written by an agent at compression time. Max 1000 words. Advice, not commands. |
| Heap | Priority queue of agents sorted descending by fill %. Managed by the coordinator. |
| Fill % | Estimated proportion of an agent's context window currently used. Self-reported; directional not exact. |
| Compression | The act of writing a plasmid and resetting (spawning a new instance). Triggered at >= 75% for workers, >= 80% for coordinator. |
| Lateral review | Review at the bottom of the heap — a low-fill agent checks a peer writer's output for local correctness. Read-only access to artifact. |
| Vertical review | Review in the middle and top of the heap — a high-fill agent checks integration and systemic correctness across multiple subtasks. |
| Correction pass | Writer reads suggestions file from lateral reviewer and implements all edits. Triggers compression on completion regardless of fill level. |
| Handoff doc | Coordinator succession document written at 80% fill. Successor's primary orientation artifact. |
| Suggestions file | Written by lateral reviewer to `/tmp/phat/suggestions/{writer_id}.md`. Read by writer during correction pass. |
