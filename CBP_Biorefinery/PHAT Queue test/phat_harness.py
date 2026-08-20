"""
phat_harness.py
Plasmid Heap Agent Telemetry — Python harness for the Claude API.

Usage:
    python phat_harness.py single              # single PHAT run
    python phat_harness.py evaluate [n_runs]   # comparative evaluation (default 3 runs)
    python phat_harness.py inject <file> [errors...]  # seed errors for testing
    python phat_harness.py plasmids            # print plasmid index for current run

Environment:
    ANTHROPIC_API_KEY  required

Files expected in same directory as this script:
    coordinator.md     coordinator system prompt
    worker.md          worker system prompt
    PHAT_task_2.md       filled-out task template

Output written to:
    phat_output/                 all run state (heap, artifacts, suggestions)
    phat_output/plasmids/        human-readable .md plasmid files  ← browse these
    phat_output/PLASMID_INDEX.md index of all plasmids after each run
    phat_output/run_report.json  cost and token metrics
"""

import os
import sys
import re
import json
import glob
import shutil
import subprocess
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, field
from typing import Optional

import anthropic

# ─── Configuration ────────────────────────────────────────────────────────────

SCRIPT_DIR          = Path(__file__).parent
PHAT_DIR            = SCRIPT_DIR / "phat_output"
PLASMID_DIR         = PHAT_DIR / "plasmids"      # human-readable .md files — browse here

COORDINATOR_MODEL   = "claude-sonnet-4-6"
WORKER_MODEL        = "claude-haiku-4-5-20251001"
WORKER_COMPRESS_AT  = 75    # % fill threshold for worker compression
COORD_COMPRESS_AT   = 80    # % fill threshold for coordinator handoff
MAX_TURNS           = 50    # max agentic loop iterations per agent
MAX_WORKERS         = 3     # fixed agent pool size — coordinator must reuse, never exceed
WORKER_POOL         = [f"worker_{i:02d}" for i in range(1, MAX_WORKERS + 1)]
WORKER_WARN_AT      = 35    # inject urgency warning to worker after this many turns
COORD_COMPACT_AT    = 30000 # compact coordinator history when input tokens exceeds this

# ── Ground-truth fill grounding ────────────────────────────────────────────────
# Real context windows for the models in use. Fill % is now computed from these,
# not trusted from agent self-report. Self-report is still collected and injected
# with the ground truth number each turn — that combination is what makes the
# "how good is Haiku at introspecting when given the true number" experiment
# possible instead of just discarding self-report outright.
MODEL_CONTEXT_WINDOW = {
    "claude-sonnet-4-6":          200_000,
    "claude-haiku-4-5-20251001":  200_000,
    "claude-opus-4-6":            200_000,
}
# PHAT_WORKER_CONTEXT_WINDOW overrides the denominator used for fill % — set this
# lower than the real window to deliberately stress-test compression/plasmid
# exchange without needing an artificially bloated task. A real 20-30K-token
# debugging session is only ~10-15% of the true 200K window; against a 30K
# synthetic window the same real usage is 70-100%, which actually exercises the
# compression → plasmid → lateral exchange → succession machinery cheaply.
# Pool size does NOT control this — every Agent() dispatch starts a fresh
# conversation regardless of worker_id reuse, so shrinking the pool changes how
# often a worker gets reassigned, not how much any single session accumulates.
WORKER_CONTEXT_WINDOW = int(
    os.environ.get("PHAT_WORKER_CONTEXT_WINDOW", MODEL_CONTEXT_WINDOW[WORKER_MODEL])
)
COORD_CONTEXT_WINDOW  = MODEL_CONTEXT_WINDOW[COORDINATOR_MODEL]

# ── Verification gates ─────────────────────────────────────────────────────────
MAX_CORRECTION_CYCLES   = 2      # re-review passes after the first, before escalating
VALIDATION_SCRIPT_NAME  = "validate.py"   # writer must provide this; harness executes it
REQUIRE_VALIDATION_PASS = True   # a subtask cannot reach "complete" without exit code 0

# ── Known recurring failure modes (fed into every writer's opening context) ────
# These were not in the original seed plasmids and were independently rediscovered
# by three separate writers in the same run. Seeding them removes the "same bug
# found three times" failure mode without waiting for lateral review to catch it
# after the fact.
KNOWN_FAILURE_MODES = """
KNOWN RECURRING FAILURE MODES (seeded from a prior run — read before writing any code):

1. GLOBAL THERMO RESET: Do not call `tmo.settings.set_thermo(...)` or
   `bst.settings.set_thermo(...)` if a thermo object may already exist from an
   upstream subtask. This silently destroys chemicals registered by other subtasks.
   Accept a `thermo` parameter; extend it if provided, only create+set a new one
   if it is None.

2. NO-OP REACTIONS: A `bst.Reaction('X -> X', ...)` or a `bst.Splitter` with
   `split=1.0` standing in for a reactor does NOT create new chemical species in
   the outlet stream — it is a mass-preserving no-op, not a synthesis step. If your
   subtask requires a chemical not in the current thermo set, you must (a) add the
   chemical to the thermo set first, then (b) write a reaction whose product is
   that new chemical, e.g. 'A + B -> C'. Verify post-simulation that
   `outlet_stream.imass['YourNewProduct'] > 0` — a validation print derived from a
   separate analytical/float calculation does NOT prove the stream actually
   contains the product.
"""

# Token pricing (per million tokens): (input, output)
MODEL_PRICING = {
    "claude-sonnet-4-6":          (3.00, 15.00),
    "claude-haiku-4-5-20251001":  (1.00,  5.00),  # corrected from 0.80/4.00 (was Haiku 3.5 pricing)
    "claude-opus-4-6":            (15.00, 75.00),
}

# ─── Data Classes ─────────────────────────────────────────────────────────────

@dataclass
class AgentState:
    id: str
    fill: float = 0.0
    role: str = "idle"
    assignment: str = ""
    status: str = "idle"
    # statuses: idle | in_progress | correction_pass | awaiting_writer | compressing


@dataclass
class SubtaskState:
    id: str
    description: str
    status: str = "pending"
    # statuses: pending | in_progress | correction_pass | in_review | complete | blocked
    owner: str = ""
    reviewer: str = ""
    depends_on: list = field(default_factory=list)


@dataclass
class RunMetrics:
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    api_calls: int = 0
    coord_tokens: int = 0       # tokens spent in coordinator (coordination overhead)
    errors_caught: int = 0
    errors_seeded: int = 0
    errors_detail: list = field(default_factory=list)   # per-error catch/miss records
    call_log: list = field(default_factory=list)
    fill_telemetry: list = field(default_factory=list)  # real vs self-reported fill, per turn
    degraded_subtasks: list = field(default_factory=list)  # subtasks that hit stub-substitution
    correction_cycles: list = field(default_factory=list)  # re-review cycle counts per subtask

    def record(self, model: str, in_tok: int, out_tok: int, agent_id: str, is_coord: bool = False):
        in_p, out_p = MODEL_PRICING.get(model, (3.0, 15.0))
        cost = (in_tok * in_p + out_tok * out_p) / 1_000_000
        self.input_tokens += in_tok
        self.output_tokens += out_tok
        self.cost_usd += cost
        self.api_calls += 1
        if is_coord:
            self.coord_tokens += in_tok + out_tok
        self.call_log.append({
            "ts": datetime.now().isoformat(),
            "agent": agent_id,
            "model": model,
            "in_tok": in_tok,
            "out_tok": out_tok,
            "cost": round(cost, 5),
        })

    def record_fill(self, agent_id: str, turn: int, real_fill_pct: float,
                     self_reported_fill_pct: Optional[float], injected: bool):
        """
        Log ground-truth fill (from resp.usage.input_tokens) alongside whatever
        the agent self-reported on that same turn, so calibration can be measured
        post-hoc: does self-report converge toward ground truth once the real
        number has been injected into context on prior turns?
        """
        self.fill_telemetry.append({
            "agent":            agent_id,
            "turn":             turn,
            "real_fill_pct":    round(real_fill_pct, 2),
            "self_reported_pct": self_reported_fill_pct,
            "ground_truth_injected_this_turn": injected,
            "abs_error": (
                round(abs(real_fill_pct - self_reported_fill_pct), 2)
                if self_reported_fill_pct is not None else None
            ),
        })

    def summary(self) -> dict:
        total = self.input_tokens + self.output_tokens
        return {
            "total_input_tokens":       self.input_tokens,
            "total_output_tokens":      self.output_tokens,
            "total_tokens":             total,
            "total_cost_usd":           round(self.cost_usd, 4),
            "api_calls":                self.api_calls,
            "coord_overhead_pct":       round(100 * self.coord_tokens / max(total, 1), 1),
            "errors_seeded":            self.errors_seeded,
            "errors_caught":            self.errors_caught,
            "error_catch_rate":         round(self.errors_caught / max(self.errors_seeded, 1), 3),
            "errors_detail":            self.errors_detail,
            "degraded_subtasks":        self.degraded_subtasks,
            "correction_cycles":        self.correction_cycles,
            "fill_calibration":         self._fill_calibration_summary(),
            "call_log":                 self.call_log,
        }

    def _fill_calibration_summary(self) -> dict:
        """Aggregate stats on self-report accuracy — the actual research output
        of the 'does grounding help introspection' experiment."""
        errs = [t["abs_error"] for t in self.fill_telemetry if t["abs_error"] is not None]
        pre  = [t["abs_error"] for t in self.fill_telemetry
                if t["abs_error"] is not None and not t["ground_truth_injected_this_turn"]]
        post = [t["abs_error"] for t in self.fill_telemetry
                if t["abs_error"] is not None and t["ground_truth_injected_this_turn"]]
        def _mean(xs): return round(sum(xs) / len(xs), 2) if xs else None
        return {
            "n_observations":            len(errs),
            "mean_abs_error_pct":        _mean(errs),
            "mean_abs_error_pre_injection_pct":  _mean(pre),
            "mean_abs_error_post_injection_pct": _mean(post),
            "raw": self.fill_telemetry,
        }


# ─── File System ──────────────────────────────────────────────────────────────

class FS:
    """Thin wrapper around phat_output/ with permission enforcement."""

    SUBDIRS = ["plasmids", "suggestions", "vertical", "handoff", "artifacts"]

    def __init__(self, base: Path = PHAT_DIR):
        self.base = base
        for d in self.SUBDIRS:
            (base / d).mkdir(parents=True, exist_ok=True)

    # ── core ops ──────────────────────────────────────────────────────────────

    def read(self, path: str) -> str:
        p = Path(path)
        if not p.exists():
            return f"[ERROR] File not found: {path}"
        try:
            return p.read_text(encoding="utf-8")
        except Exception as e:
            return f"[ERROR] Could not read {path}: {e}"

    def write(self, path: str, content: str) -> str:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"[OK] Written: {path} ({len(content)} chars)"

    def edit(self, path: str, old: str, new: str) -> str:
        content = self.read(path)
        if content.startswith("[ERROR]"):
            return content
        if old not in content:
            return f"[ERROR] Pattern not found in {path}"
        self.write(path, content.replace(old, new, 1))
        return f"[OK] Edited: {path}"

    def bash(self, command: str, timeout: int = 30) -> str:
        try:
            result = subprocess.run(
                command, shell=True, capture_output=True, text=True,
                timeout=timeout, cwd=str(self.base)
            )
            out = (result.stdout + result.stderr).strip()
            return out if out else "[OK] Command completed with no output"
        except subprocess.TimeoutExpired:
            return "[ERROR] Command timed out"
        except Exception as e:
            return f"[ERROR] {e}"

    def grep(self, pattern: str, path: str) -> str:
        return self.bash(f"grep -rn {json.dumps(pattern)} {json.dumps(path)}")

    def glob_files(self, pattern: str) -> str:
        matches = glob.glob(pattern)
        return "\n".join(matches) if matches else "[OK] No matches found"

    # ── permission enforcement ─────────────────────────────────────────────────

    def check_write_permission(self, path: str, role: str, writer_id: str = "") -> Optional[str]:
        """Returns an error string if the write is not permitted, else None."""
        p = str(path)
        if role == "lateral_reviewer":
            allowed = str(self.base / f"suggestions/{writer_id}.md")
            if p != allowed:
                return (
                    f"[PERMISSION DENIED] lateral_reviewer may only write to "
                    f"{allowed}. Attempted: {p}"
                )
        elif role == "vertical_reviewer":
            if "vertical" not in p:
                return (
                    f"[PERMISSION DENIED] vertical_reviewer may only write to "
                    f"{PHAT_DIR}/vertical/. Attempted: {p}"
                )
        return None  # permitted


# ─── Plasmid Index Builder ────────────────────────────────────────────────────

def build_plasmid_index() -> str:
    """
    Reads all plasmid files in phat_output/plasmids/ and writes a human-readable
    PLASMID_INDEX.md listing each one with its metadata and a content preview.
    Returns the index path.
    """
    index_path = PHAT_DIR / "PLASMID_INDEX.md"
    plasmid_files = sorted(PLASMID_DIR.glob("*.md"))

    lines = [
        "# PHAT Plasmid Index",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Total plasmids: {len(plasmid_files)}",
        "",
        "Each plasmid is compressed heuristic knowledge written by an agent at",
        "compression time. Read individual files in `phat_output/plasmids/` for",
        "full content. This index gives an overview of what each contains.",
        "",
        "---",
        "",
    ]

    if not plasmid_files:
        lines.append("*No plasmids written yet.*")
    else:
        for f in plasmid_files:
            content = f.read_text(encoding="utf-8")
            word_count = len(content.split())
            # Extract first non-empty, non-header line as a preview
            preview_lines = [
                l.strip() for l in content.splitlines()
                if l.strip() and not l.startswith("#") and not l.startswith("---")
            ]
            preview = preview_lines[0][:120] + "…" if preview_lines else "(empty)"

            lines += [
                f"## {f.stem}",
                f"**File:** `phat_output/plasmids/{f.name}`  ",
                f"**Words:** {word_count}  ",
                f"**Preview:** {preview}",
                "",
            ]

    index_content = "\n".join(lines)
    index_path.write_text(index_content, encoding="utf-8")
    return str(index_path)


# ─── Status Block Parser ──────────────────────────────────────────────────────

def parse_status(text: str) -> dict:
    """
    Extract the agent status block from a response.
    Three-strategy approach handles: well-formed blocks, unclosed blocks,
    and fields scattered anywhere in the text (common when workers compress
    their status block into prose rather than a delimited section).

    IMPORTANT: "fill" defaults to None, not 0.0. A missing self-report and a
    genuine self-report of "0%" are different things — collapsing them to the
    same value silently corrupts any downstream calibration analysis that
    compares self-reported fill against ground truth (a None-that-became-0.0
    looks identical to a real zero). Callers that need a numeric fallback
    handle that explicitly at the point they need one, not here.
    """
    defaults = {
        "fill": None, "role": "", "plasmid_updated": False, "status": "complete"
    }
    if not text:
        return defaults

    # Strategy 1: proper --- delimited block (ideal case)
    block_match = re.search(r"---\s*\n(.*?)\n\s*---", text, re.DOTALL)
    search_text = block_match.group(1) if block_match else ""

    # Strategy 2: unclosed block — starts with --- but text ends before closing ---
    if not search_text:
        unclosed = re.search(r"---\s*\n((?:FILL|ROLE|STATUS|PLASMID).+?)$",
                             text, re.DOTALL | re.IGNORECASE)
        if unclosed:
            search_text = unclosed.group(1)

    # Strategy 3: fields anywhere in the text (fallback)
    if not search_text:
        search_text = text

    # Strip markdown emphasis characters (**FILL:** 25%, `FILL: 25%`) so they
    # don't break the \s* gap between the field name and its value.
    search_text = re.sub(r"[*_`]+", "", search_text)

    # Extract each field — try primary patterns, then variants
    fill = (
        re.search(r"(?:FILL|COORDINATOR_FILL):\s*([\d.]+)\s*%", search_text) or
        re.search(r"FILL[_\s]ESTIMATE[:\s]+([\d.]+)\s*%", search_text, re.IGNORECASE) or
        re.search(r"fill(?:\s+is|\s*[:=])\s*([\d.]+)\s*%", search_text, re.IGNORECASE)
    )
    role = re.search(r"ROLE:\s*(\w+)", search_text, re.IGNORECASE)
    plasmid = re.search(r"PLASMID_UPDATED:\s*(yes|no)", search_text, re.IGNORECASE)
    status = (
        re.search(r"STATUS:\s*(complete|compressing|correction_pass|in_progress|awaiting_writer)",
                  search_text, re.IGNORECASE) or
        re.search(r"STATUS:\s*(\w+(?:[_\s]\w+)*)", search_text, re.IGNORECASE)
    )

    fill_val = None
    if fill:
        try:
            fill_val = float(fill.group(1))
        except (ValueError, IndexError):
            fill_val = None

    status_val = "complete"
    if status:
        status_val = status.group(1).lower().replace(" ", "_").strip()

    return {
        "fill":            fill_val,
        "role":            role.group(1) if role else "",
        "plasmid_updated": plasmid.group(1).lower() == "yes" if plasmid else False,
        "status":          status_val,
    }


# ─── Tool Definitions ─────────────────────────────────────────────────────────

COORDINATOR_TOOLS = [
    {
        "name": "Read",
        "description": "Read a file from the filesystem.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Absolute file path"}},
            "required": ["path"],
        },
    },
    {
        "name": "Write",
        "description": "Write content to a file (creates parent directories).",
        "input_schema": {
            "type": "object",
            "properties": {
                "path":    {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "Bash",
        "description": "Execute a bash command. Working directory is phat_output/.",
        "input_schema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
    {
        "name": "Agent",
        "description": (
            "Spawn a worker agent. The worker runs its full agentic loop and returns "
            "a status summary. Use this to delegate subtasks."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "agent_id": {
                    "type": "string",
                    "description": "Unique agent ID, e.g. 'worker_01'",
                },
                "role": {
                    "type": "string",
                    "enum": ["writer", "lateral_reviewer", "vertical_reviewer"],
                },
                "subtask_id": {"type": "string"},
                "assignment": {
                    "type": "string",
                    "description": "Full description of what the agent must do.",
                },
                "writer_id": {
                    "type": "string",
                    "description": "(lateral_reviewer only) The agent_id of the writer being reviewed.",
                },
                "plasmid_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Paths to plasmid files to pass as advice.",
                },
            },
            "required": ["agent_id", "role", "subtask_id", "assignment"],
        },
    },
]


def worker_tools(role: str) -> list:
    base = [
        {
            "name": "Read",
            "description": "Read a file.",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
        {
            "name": "Write",
            "description": "Write content to a file.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path":    {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    ]

    if role == "writer":
        base += [
            {
                "name": "Edit",
                "description": "Replace a unique string in a file.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "path":        {"type": "string"},
                        "old_content": {"type": "string"},
                        "new_content": {"type": "string"},
                    },
                    "required": ["path", "old_content", "new_content"],
                },
            },
            {
                "name": "Bash",
                "description": "Execute a bash command.",
                "input_schema": {
                    "type": "object",
                    "properties": {"command": {"type": "string"}},
                    "required": ["command"],
                },
            },
            {
                "name": "Grep",
                "description": "Search for a pattern in files.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string"},
                        "path":    {"type": "string"},
                    },
                    "required": ["pattern", "path"],
                },
            },
            {
                "name": "Glob",
                "description": "List files matching a glob pattern.",
                "input_schema": {
                    "type": "object",
                    "properties": {"pattern": {"type": "string"}},
                    "required": ["pattern"],
                },
            },
        ]

    if role in ("lateral_reviewer", "vertical_reviewer"):
        base += [
            {
                "name": "Inspect",
                "description": (
                    "Check a factual claim about an installed Python package's real API "
                    "— e.g. whether a class/method exists, its signature, or its return "
                    "convention — by introspecting the actual installed package. Use this "
                    "instead of asserting API behavior from memory. Read-only: cannot "
                    "write, edit, or execute artifact code, only import and introspect."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "module":       {"type": "string", "description": "e.g. 'biosteam' or 'biosteam.units'"},
                        "attribute":    {"type": "string", "description": "e.g. 'Flash' or 'TEA.__init__'"},
                    },
                    "required": ["module", "attribute"],
                },
            },
        ]

    return base


# ─── Worker Runner ────────────────────────────────────────────────────────────

class WorkerRunner:
    def __init__(self, client: anthropic.Anthropic, fs: FS, metrics: RunMetrics, system: str):
        self.client  = client
        self.fs      = fs
        self.metrics = metrics
        self.system  = system

    def _exec_tool(self, name: str, inp: dict, role: str, writer_id: str) -> str:
        # Enforce write permissions
        if name in ("Write", "Edit"):
            path = inp.get("path", "")
            err = self.fs.check_write_permission(path, role, writer_id)
            if err:
                return err

        if name == "Read":
            if "path" not in inp:
                return "[ERROR] Read requires 'path'"
            return self.fs.read(inp["path"])
        if name == "Write":
            if "path" not in inp or "content" not in inp:
                return "[ERROR] Write requires 'path' and 'content'"
            return self.fs.write(inp["path"], inp["content"])
        if name == "Edit":
            if not all(k in inp for k in ("path", "old_content", "new_content")):
                return "[ERROR] Edit requires 'path', 'old_content', and 'new_content'"
            return self.fs.edit(inp["path"], inp["old_content"], inp["new_content"])
        if name == "Bash":
            if "command" not in inp:
                return "[ERROR] Bash requires 'command'"
            return self.fs.bash(inp["command"])
        if name == "Grep":
            if "pattern" not in inp or "path" not in inp:
                return "[ERROR] Grep requires 'pattern' and 'path'"
            return self.fs.grep(inp["pattern"], inp["path"])
        if name == "Glob":
            if "pattern" not in inp:
                return "[ERROR] Glob requires 'pattern'"
            return self.fs.glob_files(inp["pattern"])
        if name == "Inspect":
            if role not in ("lateral_reviewer", "vertical_reviewer"):
                return "[PERMISSION DENIED] Inspect is only available to reviewer roles."
            if "module" not in inp or "attribute" not in inp:
                return "[ERROR] Inspect requires 'module' and 'attribute'"
            return self._inspect(inp["module"], inp["attribute"])
        return f"[ERROR] Unknown tool: {name}"

    def _inspect(self, module_name: str, attribute: str) -> str:
        """
        Read-only introspection of an installed package's real API — no code
        execution, no writes. Lets reviewers verify claims like "does Flash.outs[0]
        return vapor or liquid" against the actual installed BioSTEAM instead of
        guessing from training data, which is what produced unverified 'critical'
        fixes in the run this replaced.
        """
        import importlib
        import inspect as _inspect_mod

        # Only allow dotted module paths — no arbitrary expressions.
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_.]*$", module_name):
            return "[ERROR] Invalid module name"
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_.]*$", attribute):
            return "[ERROR] Invalid attribute path"

        try:
            mod = importlib.import_module(module_name)
        except Exception as e:
            return f"[ERROR] Could not import {module_name}: {e}"

        obj = mod
        try:
            for part in attribute.split("."):
                obj = getattr(obj, part)
        except AttributeError as e:
            return f"[NOT FOUND] {module_name}.{attribute} does not exist: {e}"

        out = [f"{module_name}.{attribute}:"]
        try:
            out.append(f"  type: {type(obj).__name__}")
            if callable(obj):
                try:
                    out.append(f"  signature: {_inspect_mod.signature(obj)}")
                except (ValueError, TypeError):
                    pass
            doc = _inspect_mod.getdoc(obj)
            if doc:
                out.append(f"  docstring (first 500 chars): {doc[:500]}")
            if _inspect_mod.isclass(obj):
                members = [m for m in dir(obj) if not m.startswith("_")]
                out.append(f"  public members: {members[:40]}")
        except Exception as e:
            out.append(f"  [warning] introspection partially failed: {e}")

        return "\n".join(out)

    def run(
        self,
        agent_id: str,
        role: str,
        subtask_id: str,
        assignment: str,
        writer_id: str = "",
        plasmid_paths: list = None,
    ) -> dict:
        """Run one worker through its full agentic loop. Returns parsed status dict."""

        # Assemble initial message — inject actual PHAT_DIR paths
        neighbor_plasmids = ""
        for p in (plasmid_paths or []):
            content = self.fs.read(p)
            if not content.startswith("[ERROR]"):
                neighbor_plasmids += f"\n\n### Neighbor plasmid ({p}):\n{content}"

        init_msg = (
            f"Agent ID: {agent_id}\n"
            f"Role: {role}\n"
            f"Subtask ID: {subtask_id}\n"
            f"Assignment:\n{assignment}\n\n"
            f"Working directory: {PHAT_DIR}\n"
            f"Your plasmid path: {PHAT_DIR}/plasmids/{agent_id}.md\n"
            f"Artifact directory: {PHAT_DIR}/artifacts/{subtask_id}/\n"
        )
        if writer_id:
            init_msg += (
                f"Writer you are reviewing: {writer_id}\n"
                f"Artifact to review: {PHAT_DIR}/artifacts/{subtask_id}/\n"
                f"Suggestions file to write: {PHAT_DIR}/suggestions/{writer_id}.md\n"
            )
        if neighbor_plasmids:
            init_msg += f"\nNeighbor plasmids passed by coordinator:{neighbor_plasmids}\n"
        init_msg += "\nBegin your assignment."

        messages = [{"role": "user", "content": init_msg}]
        tools    = worker_tools(role)
        final_text = ""
        real_fill_pct = 0.0
        last_self_reported = None

        for turn in range(MAX_TURNS):
            resp = self.client.messages.create(
                model=WORKER_MODEL,
                max_tokens=16000,         # Haiku 4.5 supports 64K; 16K avoids SDK pre-flight timeout
                system=self.system,
                messages=messages,
                tools=tools,
                timeout=600,              # explicit timeout bypasses SDK's streaming enforcement
            )
            self.metrics.record(WORKER_MODEL, resp.usage.input_tokens, resp.usage.output_tokens, agent_id)

            # ── Ground-truth fill, computed from the real API usage number ─────────
            # This is the authoritative fill used for every downstream decision.
            # Self-report is still parsed and logged, but never gates anything.
            real_fill_pct = round(100 * resp.usage.input_tokens / WORKER_CONTEXT_WINDOW, 2)

            texts     = [b.text for b in resp.content if b.type == "text"]
            tool_uses = [b for b in resp.content if b.type == "tool_use"]
            final_text = "\n".join(texts)

            # Best-effort parse of this turn's self-reported fill, if the agent
            # narrated one (agents don't always emit the status block until their
            # final turn — that's fine, we log None for turns where it's absent).
            # NOTE: gate on parse_status actually finding a numeric value, not on
            # the word "fill" appearing anywhere in prose ("I need to fill in the
            # reactor conditions..." would otherwise be misread as a status block
            # and silently recorded as a false self-report of 0%).
            turn_self_report = parse_status(final_text)
            self_reported_this_turn = turn_self_report["fill"]   # None if not genuinely found
            if self_reported_this_turn is not None:
                last_self_reported = self_reported_this_turn

            self.metrics.record_fill(
                agent_id, turn, real_fill_pct, self_reported_this_turn,
                injected=(turn > 0),   # ground truth has been injected since turn 1
            )

            messages.append({"role": "assistant", "content": resp.content})

            if not tool_uses or resp.stop_reason == "end_turn":
                print(f"      {agent_id} done ({turn + 1} turns) — "
                      f"real_fill={real_fill_pct}% self_reported={last_self_reported}")
                break

            results = []
            for tu in tool_uses:
                result = self._exec_tool(tu.name, tu.input, role, writer_id)
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": result})
                print(f"      {agent_id} → {tu.name}({list(tu.input.keys())})")

            # Inject the real, measured context usage before the agent's next turn.
            # This is the spec's originally-proposed mitigation, actually wired in:
            # the agent sees ground truth every turn, so its next self-report can be
            # measured for calibration rather than assumed accurate.
            ground_truth_note = (
                f"\n\n[HARNESS: your actual context usage is now "
                f"{resp.usage.input_tokens:,}/{WORKER_CONTEXT_WINDOW:,} tokens "
                f"= {real_fill_pct}% of your context window. This is the measured "
                f"value from the API, not an estimate. Use it — your own FILL "
                f"estimate in the status block should now match this number; if it "
                f"doesn't, say why in your plasmid.]"
            )

            # Inject urgency warning into first tool result when turns are running high
            warning = ""
            if turn >= WORKER_WARN_AT:
                warning = (
                    f"\n\n[HARNESS WARNING — turn {turn + 1}/{MAX_TURNS}] "
                    f"You are using many turns. Prioritise finishing now: "
                    f"write any remaining output to disk, write your plasmid to "
                    f"{PHAT_DIR}/plasmids/{agent_id}.md, then output your status block. "
                    f"Stop re-reading files you have already read."
                )

            if results:
                first = results[0]
                results[0] = {**first, "content": str(first.get("content", "")) + ground_truth_note + warning}

            messages.append({"role": "user", "content": results})
        else:
            print(f"      {agent_id} hit MAX_TURNS ({MAX_TURNS}) without a final status block")

        status = parse_status(final_text)
        # Ground truth overrides self-report for every decision the harness makes.
        # Self-report is preserved alongside it purely for the calibration record —
        # use the value tracked turn-by-turn (last_self_reported), not a fresh
        # re-parse of final_text, since a fresh parse_status() call here would
        # silently re-derive from the same text and defeat the None-vs-0 fix above
        # if the final turn itself didn't contain a genuine status block.
        status["self_reported_fill"] = last_self_reported   # may be None — that's honest
        status["fill"] = real_fill_pct
        status.update({"agent_id": agent_id, "response_text": final_text})
        return status


# ─── Heap Manager ─────────────────────────────────────────────────────────────

class HeapManager:
    def __init__(self, fs: FS, coordinator_id: str = "coordinator_01"):
        self.fs             = fs
        self.coordinator_id = coordinator_id
        self.agents: list[AgentState] = []

    def upsert(self, agent_id: str, **kwargs):
        agent = next((a for a in self.agents if a.id == agent_id), None)
        if agent is None:
            agent = AgentState(id=agent_id)
            self.agents.append(agent)
        for k, v in kwargs.items():
            if hasattr(agent, k):
                setattr(agent, k, v)

    def sorted(self) -> list[AgentState]:
        return sorted(self.agents, key=lambda a: a.fill, reverse=True)

    def lowest_fill_agent(self) -> Optional[AgentState]:
        available = [a for a in self.agents if a.status == "idle"]
        return min(available, key=lambda a: a.fill) if available else None

    def save(self):
        state = {
            "coordinator": {"id": self.coordinator_id, "status": "active"},
            "agents": [
                {"id": a.id, "fill": a.fill, "role": a.role,
                 "assignment": a.assignment, "status": a.status}
                for a in self.sorted()
            ],
        }
        self.fs.write(str(PHAT_DIR / "heap_state.json"), json.dumps(state, indent=2))


# ─── Task Decomposition Parser (no LLM call) ──────────────────────────────────

def parse_subtask_decomposition(task_content: str) -> dict:
    """
    Parses the '## Suggested subtask decomposition' section of a PHAT_task_2.md
    file directly into SubtaskState objects — no coordinator LLM call needed for
    this. The task author has already done the decomposition judgment; routing
    it through an LLM a second time just to re-derive the same list is the kind
    of coordinator-mediated step that adds overhead and a second point of
    (mis)judgment without adding decision quality.

    Dependencies come ONLY from an explicit '[depends: subtask_1, subtask_2]'
    tag anywhere in the bullet. There is deliberately no keyword-based
    inference (an earlier version guessed "downstream" subtasks from words
    like "validate" or "TEA" appearing in the description) — that heuristic
    produced a real false positive: a bullet that internally says "validate
    DEA product purity" as its own QA step, not as a cross-subtask dependency
    signal, got the whole subtask wrongly serialized behind an unrelated
    sibling. Silent, guessed dependencies are worse than an author having to
    write one explicitly — a subtask with no tag defaults to no dependencies
    (fully parallel-eligible), which is a safe default to get wrong (worst
    case: two subtasks that could have waited for each other run concurrently
    against an agreed interface contract instead) versus the keyword
    heuristic's failure mode (worst case: silently over-serializing unrelated
    work, which just showed up as a real bug in this exact file).

    Bullets are matched as everything from '- subtask_x:' up to (not including)
    the next '- subtask_' line or the next '##' heading, so a naturally
    word-wrapped multi-line bullet doesn't lose its tag to a first-line-only
    regex (that was the other real bug this replaced).
    """
    lines = re.findall(
        r"^-\s*(subtask_\w+):\s*(.*?)(?=^-\s*subtask_\w+:|^##|\Z)",
        task_content, re.MULTILINE | re.DOTALL
    )
    subtasks: dict[str, SubtaskState] = {}

    for sid, desc in lines:
        desc = desc.strip()
        explicit = re.search(r"\[depends:\s*([^\]]+)\]", desc, re.DOTALL)
        desc_clean = re.sub(r"\[depends:[^\]]+\]", "", desc, flags=re.DOTALL)
        desc_clean = re.sub(r"\s+", " ", desc_clean).strip()

        deps = (
            [d.strip() for d in explicit.group(1).replace("\n", " ").split(",") if d.strip()]
            if explicit else []
        )

        subtasks[sid] = SubtaskState(id=sid, description=desc_clean, depends_on=deps)

    return subtasks


# ─── Verification Gates ────────────────────────────────────────────────────────

def _looks_like_real_execution(script_text: str) -> tuple[bool, str]:
    """
    Rejects validate.py scripts that only grep/regex their own source file for
    expected strings instead of actually running the module. A validator that
    does `open('cbp_upstream.py').read()` and checks for `"outs='biogas_to_CHP'"`
    as a substring proves the writer typed the right words, not that the
    simulation produces the claimed stream data — it can pass with a
    completely broken build function.

    Heuristic, not a proof: requires evidence of (a) importing the actual
    subtask module and (b) calling simulate() or a build_* function, AND
    penalizes scripts that primarily re.search/read their own .py source as text.
    """
    text = script_text

    imports_own_module = bool(re.search(r"^\s*(from|import)\s+\w+", text, re.MULTILINE))
    calls_simulate = bool(re.search(r"\.simulate\s*\(", text))
    calls_build_fn = bool(re.search(r"build_\w+\s*\(", text))
    reads_source_as_text = bool(re.search(
        r"open\s*\([^)]*\.py[^)]*\)|\.read_text\s*\(\s*\)|readlines\s*\(\s*\)", text
    ))
    greps_own_source = reads_source_as_text and bool(
        re.search(r"re\.search|re\.findall|in\s+\w*content|in\s+\w*text\b", text)
    )

    if not (imports_own_module and (calls_simulate or calls_build_fn)):
        return False, (
            "[VALIDATION REJECTED] validate.py does not appear to import and "
            "execute the subtask module (no import + no simulate()/build_*() call "
            "found). A script that only inspects source code as text does not "
            "prove the artifact actually works."
        )
    if greps_own_source and not (calls_simulate or calls_build_fn):
        return False, (
            "[VALIDATION REJECTED] validate.py appears to check its own source "
            "code for expected strings/patterns rather than running it."
        )
    return True, ""


def run_validation_gate(fs: FS, subtask_id: str) -> tuple[bool, str]:
    """
    Executes the writer-provided validation script for a subtask, if present.
    A subtask cannot be marked complete unless this passes (when
    REQUIRE_VALIDATION_PASS is set) — this is what closes the gap where a writer's
    own validation prints came from a parallel analytical calculation rather than
    the actual simulated BioSTEAM stream. The validation script is expected to
    exit non-zero and print a reason if the artifact's real output doesn't match
    its own claims.
    """
    artifact_dir = PHAT_DIR / "artifacts" / subtask_id
    script = artifact_dir / VALIDATION_SCRIPT_NAME
    if not script.exists():
        return (not REQUIRE_VALIDATION_PASS,
                f"[NO VALIDATION SCRIPT] {script} not found — "
                f"writer did not provide {VALIDATION_SCRIPT_NAME}")

    script_text = script.read_text(encoding="utf-8", errors="ignore")
    real_exec, reject_reason = _looks_like_real_execution(script_text)
    if not real_exec:
        return False, reject_reason

    # fs.bash doesn't surface a return code, so call subprocess directly once —
    # we need the exit code to know pass/fail, not just captured text.
    try:
        check = subprocess.run(
            f"cd {artifact_dir} && python3 {VALIDATION_SCRIPT_NAME}",
            shell=True, capture_output=True, text=True, timeout=120,
        )
    except subprocess.TimeoutExpired:
        return False, "[ERROR] Validation script timed out"
    passed = check.returncode == 0
    detail = (check.stdout + check.stderr).strip() or "[OK] Validation script completed with no output"
    return passed, detail


STUB_PATTERNS = [
    r"_stub\b",
    r"#\s*stub",
    r"[Ss]tub (stream|ethanol|jet_fuel|dea_product)",
    r"[Uu]sing stub",
]

def detect_stub_substitution(artifact_dir: Path) -> list[str]:
    """
    Scans an artifact directory for the silent graceful-degradation pattern —
    hardcoded placeholder streams substituted in when a real subsystem import or
    build fails. This exists so a subtask that quietly fell back to fabricated
    numbers is flagged as degraded rather than allowed to pass a downstream
    validation check that's actually checking the stub, not the real model.
    """
    hits = []
    for f in artifact_dir.glob("**/*.py"):
        try:
            text = f.read_text(encoding="utf-8")
        except Exception:
            continue
        for pat in STUB_PATTERNS:
            if re.search(pat, text):
                hits.append(f"{f.name}: matched /{pat}/")
    return hits


class Scheduler:
    """
    Pure data-structure-driven dispatcher. Given the current AgentState heap and
    SubtaskState graph, decides the single next action to take. No LLM call is
    involved in this decision — agents are routed by reading state, not by asking
    a coordinator agent to judge who should do what. This directly replaces the
    per-assignment 'Agent' tool calls the Sonnet coordinator used to make; the
    only LLM judgment retained elsewhere is the one-time initial decomposition
    (and that's now handled by parse_subtask_decomposition with no LLM call
    either, since the task file already contains it) and escalation handling
    when a subtask exhausts its correction budget.
    """

    def __init__(self, heap: HeapManager, subtasks: dict[str, SubtaskState]):
        self.heap = heap
        self.subtasks = subtasks
        self.vertical_review_done = False
        self.correction_counts: dict[str, int] = {}

    def _idle_agents(self) -> list[AgentState]:
        return [a for a in self.heap.agents if a.status in ("idle", "complete")]

    def _ready_pending(self) -> list[SubtaskState]:
        done = {sid for sid, s in self.subtasks.items() if s.status == "complete"}
        return [
            s for s in self.subtasks.values()
            if s.status == "pending" and all(d in done for d in s.depends_on)
        ]

    def next_action(self) -> Optional[dict]:
        idle = self._idle_agents()
        if not idle:
            return None

        # Priority 1: subtasks whose writer just finished a correction pass need
        # the *same* lateral reviewer to re-check before anything else happens.
        # This is the re-verification loop that didn't exist before — a writer's
        # "I implemented every suggestion" is no longer taken on faith.
        for s in self.subtasks.values():
            if s.status == "awaiting_reverify":
                reviewer = next((a for a in idle if a.id == s.reviewer), None) or (
                    min(idle, key=lambda a: a.fill)
                )
                return {"action": "reverify", "subtask": s, "agent": reviewer}

        # Priority 2: writer just completed initial pass, needs lateral review
        for s in self.subtasks.values():
            if s.status == "awaiting_review":
                candidates = [a for a in idle if a.id != s.owner] or idle
                reviewer = min(candidates, key=lambda a: a.fill)
                return {"action": "lateral_review", "subtask": s, "agent": reviewer}

        # Priority 3: reviewer left suggestions, writer needs to do a correction pass
        for s in self.subtasks.values():
            if s.status == "correction_pending":
                writer = next((a for a in idle if a.id == s.owner), None)
                if writer:
                    return {"action": "correction", "subtask": s, "agent": writer}

        # Priority 4: fresh pending subtasks whose dependencies are satisfied —
        # assign to the LOWEST-fill idle agent (freshest reasoning headroom goes
        # to generative work, per the heap's ordering rule).
        ready = self._ready_pending()
        if ready:
            s = ready[0]
            writer = min(idle, key=lambda a: a.fill)
            return {"action": "write", "subtask": s, "agent": writer}

        # Priority 5: everything is complete or blocked -> one vertical review pass
        if not self.vertical_review_done:
            statuses = {s.status for s in self.subtasks.values()}
            if statuses and statuses <= {"complete", "blocked"}:
                reviewer = max(idle, key=lambda a: a.fill)  # highest fill = most accumulated context
                return {"action": "vertical_review", "subtask": None, "agent": reviewer}

        return None


# ─── PHAT Harness ─────────────────────────────────────────────────────────────

class PHATHarness:
    def __init__(self, api_key: str, coordinator_prompt: str, worker_prompt: str):
        self.client     = anthropic.Anthropic(api_key=api_key, timeout=600)
        self.fs         = FS()
        self.metrics    = RunMetrics()
        self.heap       = HeapManager(self.fs)
        self.worker_runner = WorkerRunner(self.client, self.fs, self.metrics, worker_prompt)
        self.coord_prompt  = coordinator_prompt
        self.coord_id      = "coordinator_01"

    # ── coordinator history compaction ───────────────────────────────────────

    def _compact_history(self, messages: list) -> list:
        """
        Truncate content of old tool_result messages to control coordinator context.
        Preserves the full message structure (required by the API) but compresses
        content in older user messages so the coordinator stops re-reading old results.

        Keeps: opening message + last KEEP_RECENT exchange pairs at full fidelity.
        Compresses: everything in between to 120-char snippets.
        """
        KEEP_RECENT = 3
        if len(messages) < 2 + KEEP_RECENT * 2:
            return messages

        cutoff = len(messages) - (KEEP_RECENT * 2)
        compacted = []

        for i, msg in enumerate(messages):
            if i == 0 or i >= cutoff:
                compacted.append(msg)
            elif msg["role"] == "user":
                content = msg["content"]
                if isinstance(content, list):
                    new_items = []
                    for item in content:
                        if isinstance(item, dict) and item.get("type") == "tool_result":
                            old = item.get("content", "")
                            if isinstance(old, str) and len(old) > 120:
                                item = {**item, "content": old[:120] + " … [compacted]"}
                        new_items.append(item)
                    compacted.append({**msg, "content": new_items})
                else:
                    compacted.append(msg)
            else:
                compacted.append(msg)  # keep assistant messages intact (tool_use structure required)

        return compacted

    # ── coordinator tool dispatch ─────────────────────────────────────────────

    def _exec_coord_tool(self, name: str, inp: dict) -> str:
        if name == "Read":
            return self.fs.read(inp["path"])
        if name == "Write":
            return self.fs.write(inp["path"], inp["content"])
        if name == "Bash":
            return self.fs.bash(inp["command"])

        if name == "Agent":
            agent_id      = inp["agent_id"]
            role          = inp["role"]
            subtask_id    = inp["subtask_id"]
            assignment    = inp["assignment"]
            writer_id     = inp.get("writer_id", "")
            plasmid_paths = inp.get("plasmid_paths", [])

            # Hard-enforce fixed worker pool — coordinator must reuse, never invent new IDs
            if agent_id not in WORKER_POOL:
                idle = [a.id for a in self.heap.agents if a.status in ("idle", "complete")]
                return (
                    f"[ERROR] '{agent_id}' is outside the fixed worker pool {WORKER_POOL}. "
                    f"You must reuse pool agents. "
                    f"Currently idle/complete: {idle if idle else 'none — wait for an in-progress agent to finish'}. "
                    f"Check heap_state.json and assign an available pool agent."
                )

            self.heap.upsert(agent_id, role=role, assignment=subtask_id, status="in_progress")
            self.heap.save()

            print(f"  ▶ Agent({agent_id}, role={role}, subtask={subtask_id})")

            result = self.worker_runner.run(
                agent_id, role, subtask_id, assignment, writer_id, plasmid_paths
            )

            # Update heap
            self.heap.upsert(
                agent_id,
                fill=result.get("fill", 0.0),
                status=result.get("status", "complete"),
            )
            self.heap.save()

            fill = result.get("fill", 0.0)
            if fill >= WORKER_COMPRESS_AT:
                print(f"  ⚡ {agent_id}: fill={fill}% — compression threshold reached")

            # Return a lean summary — coordinator reads plasmid directly if it wants details.
            # Keeping this short is critical to prevent coordinator context explosion.
            plasmid_path = str(PHAT_DIR / f"plasmids/{agent_id}.md")
            plasmid_exists = Path(plasmid_path).exists()

            return json.dumps({
                "agent_id":        agent_id,
                "status":          result.get("status"),
                "fill_pct":        result.get("fill"),
                "plasmid_updated": result.get("plasmid_updated"),
                "plasmid_path":    plasmid_path if plasmid_exists else None,
                "summary":         (result.get("response_text") or "")[:200],
            })

        return f"[ERROR] Unknown coordinator tool: {name}"

    # ── main run ──────────────────────────────────────────────────────────────

    def run(self, task_content: str) -> dict:
        self.fs.write(str(PHAT_DIR / "task.md"), task_content)
        self.heap.save()

        print(f"\n══ PHAT Workflow Starting ══")
        print(f"   Output directory: {PHAT_DIR}")
        print(f"   Plasmids:         {PLASMID_DIR}\n")

        # Inject actual directory paths so coordinator doesn't use hardcoded /tmp/phat/
        messages = [{
            "role": "user",
            "content": (
                f"Begin PHAT workflow.\n\n"
                f"WORKER POOL (fixed — never exceed this list): {WORKER_POOL}\n"
                f"You have exactly {MAX_WORKERS} workers. Reuse them across subtasks and review passes.\n"
                f"Check heap_state.json before spawning — only assign idle or complete agents.\n"
                f"Attempting to spawn an agent outside the pool will return an error.\n\n"
                f"Working directory for all files: {PHAT_DIR}\n"
                f"Task file:        {PHAT_DIR}/task.md\n"
                f"Heap state:       {PHAT_DIR}/heap_state.json\n"
                f"Plasmids:         {PHAT_DIR}/plasmids/{{agent_id}}.md\n"
                f"Artifacts:        {PHAT_DIR}/artifacts/{{subtask_id}}/\n"
                f"Suggestions:      {PHAT_DIR}/suggestions/{{writer_id}}.md\n"
                f"Vertical reports: {PHAT_DIR}/vertical/{{reviewer_id}}.md\n"
                f"Handoff docs:     {PHAT_DIR}/handoff/{{coordinator_id}}.md\n\n"
                f"Read the task, decompose into subtasks, initialize heap_state.json, "
                f"and begin assigning work."
            ),
        }]

        final_text = ""
        for turn in range(MAX_TURNS):
            resp = self.client.messages.create(
                model=COORDINATOR_MODEL,
                max_tokens=8192,          # raised from 4096
                system=self.coord_prompt,
                messages=messages,
                tools=COORDINATOR_TOOLS,
            )
            self.metrics.record(
                COORDINATOR_MODEL, resp.usage.input_tokens,
                resp.usage.output_tokens, self.coord_id, is_coord=True
            )

            texts     = [b.text for b in resp.content if b.type == "text"]
            tool_uses = [b for b in resp.content if b.type == "tool_use"]
            final_text = "\n".join(texts)

            messages.append({"role": "assistant", "content": resp.content})

            if not tool_uses or resp.stop_reason == "end_turn":
                print(f"\n══ Coordinator finished ({turn + 1} turns) ══")
                break

            results = []
            for tu in tool_uses:
                print(f"  Coordinator → {tu.name}")
                res = self._exec_coord_tool(tu.name, tu.input)
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": res})
            messages.append({"role": "user", "content": results})

            # Compact history if coordinator context is growing too large
            if resp.usage.input_tokens > COORD_COMPACT_AT:
                before = len(str(messages))
                messages = self._compact_history(messages)
                after = len(str(messages))
                if after < before:
                    print(f"  ⚙ Coordinator history compacted "
                          f"({resp.usage.input_tokens:,} tokens → trimmed old tool results)")
        else:
            print(f"\n⚠ Coordinator hit MAX_TURNS ({MAX_TURNS}) — increase if task needs more turns")

        # Build plasmid index for human browsing
        index_path = build_plasmid_index()
        print(f"Plasmid index  → {index_path}")

        report = self.metrics.summary()
        report["coordinator_turns"]  = turn + 1
        report["hit_max_turns"]      = (turn + 1) >= MAX_TURNS

        # Prefer heap_state.json for fill values — coordinator writes these directly
        # and they are more accurate than parse_status() from worker responses
        try:
            heap_json = json.loads(self.fs.read(str(PHAT_DIR / "heap_state.json")))
            report["heap_final"] = heap_json.get("agents", [])
            report["coordinator_fill"] = heap_json.get("coordinator", {}).get("fill", 0)
        except Exception:
            report["heap_final"] = [
                {"id": a.id, "fill": a.fill, "role": a.role, "status": a.status}
                for a in self.heap.sorted()
            ]

        report_path = str(PHAT_DIR / "run_report.json")
        self.fs.write(report_path, json.dumps(report, indent=2))
        print(f"Run report     → {report_path}")
        return report

    # ── self-routed run: data-structure dispatch, no coordinator agent ────────

    def _seed_writer_context(self, subtask: SubtaskState) -> str:
        return (
            f"{subtask.description}\n\n{KNOWN_FAILURE_MODES}\n\n"
            f"You must provide a {VALIDATION_SCRIPT_NAME} in your artifact directory "
            f"that runs your module end-to-end and exits non-zero with a printed reason "
            f"if any claimed result (product mass, purity, MSSP, etc.) does not actually "
            f"hold against the real simulated output. A subtask is not accepted until "
            f"this script exits 0."
        )

    def _recent_plasmid_paths(self, limit: int = 6) -> list:
        files = sorted(PLASMID_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
        return [str(p) for p in files[:limit]]

    def _maybe_seed_error(self, subtask_id: str, artifact_dir: Path,
                           injector: "ErrorInjector", sample_rate: float) -> Optional[dict]:
        import random
        if random.random() > sample_rate:
            return None
        py_files = list(artifact_dir.glob("*.py"))
        if not py_files:
            return None
        target = max(py_files, key=lambda p: p.stat().st_size)
        content = target.read_text(encoding="utf-8", errors="ignore")
        applicable = [
            k for k, v in injector.ERRORS.items()
            if ("pattern" in v and re.search(v["pattern"], content)) or "append" in v
        ]
        if not applicable:
            return None
        error_key = random.choice(applicable)
        if not injector.inject(str(target), error_key):
            return None
        self.metrics.errors_seeded += 1
        return {"subtask_id": subtask_id, "file": str(target), "error_key": error_key,
                "error_type": injector.ERRORS[error_key]["type"]}

    def _check_error_survival(self, seed: dict, injector: "ErrorInjector") -> bool:
        err = injector.ERRORS[seed["error_key"]]
        try:
            content = Path(seed["file"]).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            content = ""
        if "pattern" in err:
            broken_marker = re.sub(r"\\g<\d+>", "", err["replacement"])
            caught = broken_marker not in content
        else:
            caught = err["append"].strip() not in content
        seed["caught"] = caught
        self.metrics.errors_detail.append(seed)
        if caught:
            self.metrics.errors_caught += 1
        return caught

    def run_self_routed(self, task_content: str, inject_errors: bool = True,
                         error_sample_rate: float = 0.6) -> dict:
        """
        Dispatch loop with NO coordinator agent making per-assignment decisions.
        Routing comes entirely from Scheduler.next_action(), which reads
        AgentState + SubtaskState — a data structure, not an LLM's judgment call.
        The initial subtask graph comes from parsing the task file's own
        'Suggested subtask decomposition' section (also no LLM call). The only
        agent calls in this path are: writers writing artifacts, reviewers
        reviewing them, and (optionally) one vertical review pass at the end.

        This is the condition to run if you want to isolate "does PHAT's routing
        idea work" from "is a Sonnet coordinator good at making routing decisions" —
        those were previously the same experiment.
        """
        self.fs.write(str(PHAT_DIR / "task.md"), task_content)

        subtasks = parse_subtask_decomposition(task_content)
        if not subtasks:
            raise ValueError(
                "No '- subtask_x: description' lines found in task content. "
                "Self-routed mode requires the task file's own decomposition."
            )

        for wid in WORKER_POOL:
            self.heap.upsert(wid, status="idle", fill=0.0, role="idle")
        self.heap.save()

        scheduler = Scheduler(self.heap, subtasks)
        injector  = ErrorInjector() if inject_errors else None
        seeds: dict[str, dict] = {}
        escalations: list[dict] = []

        print(f"\n══ PHAT Self-Routed Workflow Starting ══")
        print(f"   Subtasks parsed from task file: {list(subtasks.keys())}")
        print(f"   Output directory: {PHAT_DIR}\n")

        MAX_DISPATCHES = 200   # hard ceiling so a scheduling bug can't loop forever
        dispatches = 0

        while dispatches < MAX_DISPATCHES:
            action = scheduler.next_action()
            if action is None:
                if all(s.status in ("complete", "blocked") for s in subtasks.values()) and \
                   scheduler.vertical_review_done:
                    break
                # No idle agent available for a ready action — in this synchronous
                # harness that only happens if every pool agent is mid-assignment,
                # which can't occur here since run() is sequential. Treat as done.
                break

            dispatches += 1
            kind, s, agent = action["action"], action["subtask"], action["agent"]

            if kind == "write":
                s.status = "in_progress"
                s.owner  = agent.id
                self.heap.upsert(agent.id, status="in_progress", role="writer", assignment=s.id)
                self.heap.save()

                result = self.worker_runner.run(
                    agent.id, "writer", s.id, self._seed_writer_context(s),
                    plasmid_paths=self._recent_plasmid_paths(),
                )
                self.heap.upsert(agent.id, status="complete", role="writer",
                                  fill=result.get("fill", 0.0))
                self.heap.save()

                artifact_dir = PHAT_DIR / "artifacts" / s.id
                if injector is not None:
                    seed = self._maybe_seed_error(s.id, artifact_dir, injector, error_sample_rate)
                    if seed:
                        seeds[s.id] = seed

                s.status = "awaiting_review"

            elif kind == "lateral_review":
                s.reviewer = agent.id
                self.heap.upsert(agent.id, status="in_progress", role="lateral_reviewer", assignment=s.id)
                self.heap.save()

                result = self.worker_runner.run(
                    agent.id, "lateral_reviewer", s.id,
                    f"Review {s.owner}'s artifact for subtask {s.id}.",
                    writer_id=s.owner,
                    plasmid_paths=self._recent_plasmid_paths(),
                )
                self.heap.upsert(agent.id, status="complete", role="lateral_reviewer",
                                  fill=result.get("fill", 0.0))
                self.heap.save()

                s.status = self._route_after_review(s, first_pass=True)

            elif kind == "correction":
                self.heap.upsert(agent.id, status="in_progress", role="writer", assignment=s.id)
                self.heap.save()

                result = self.worker_runner.run(
                    agent.id, "writer", s.id,
                    f"Correction pass for subtask {s.id}.",
                    plasmid_paths=self._recent_plasmid_paths(),
                )
                self.heap.upsert(agent.id, status="complete", role="writer",
                                  fill=result.get("fill", 0.0))
                self.heap.save()

                s.status = "awaiting_reverify"

            elif kind == "reverify":
                # Same reviewer, same writer — the re-check the original design lacked.
                self.heap.upsert(agent.id, status="in_progress", role="lateral_reviewer", assignment=s.id)
                self.heap.save()

                # Clear the old suggestions file so a clean re-check isn't confused
                # with stale suggestions from before the correction pass.
                sugg_path = PHAT_DIR / "suggestions" / f"{s.owner}.md"
                pre_existing = sugg_path.exists()
                if pre_existing:
                    sugg_path.rename(str(sugg_path) + ".prior")

                result = self.worker_runner.run(
                    agent.id, "lateral_reviewer", s.id,
                    f"Re-review {s.owner}'s CORRECTED artifact for subtask {s.id}. "
                    f"Confirm each previously-flagged issue is actually fixed — "
                    f"check the real artifact content, don't assume the writer's "
                    f"plasmid claim is accurate.",
                    writer_id=s.owner,
                    plasmid_paths=self._recent_plasmid_paths(),
                )
                self.heap.upsert(agent.id, status="complete", role="lateral_reviewer",
                                  fill=result.get("fill", 0.0))
                self.heap.save()

                self.correction_cycles_for = getattr(self, "correction_cycles_for", {})
                cycle_n = self.correction_cycles_for.get(s.id, 0) + 1
                self.correction_cycles_for[s.id] = cycle_n

                if cycle_n >= MAX_CORRECTION_CYCLES:
                    still_bad = self._suggestions_nonempty(s.owner)
                    if still_bad:
                        s.status = "blocked"
                        escalations.append({
                            "subtask_id": s.id, "reason": "exceeded MAX_CORRECTION_CYCLES",
                            "cycles": cycle_n,
                        })
                        self.metrics.correction_cycles.append(
                            {"subtask_id": s.id, "cycles": cycle_n, "outcome": "escalated"}
                        )
                    else:
                        s.status = self._route_after_review(s, first_pass=False)
                        self.metrics.correction_cycles.append(
                            {"subtask_id": s.id, "cycles": cycle_n, "outcome": "resolved"}
                        )
                else:
                    s.status = self._route_after_review(s, first_pass=False)
                    if s.status == "complete":
                        self.metrics.correction_cycles.append(
                            {"subtask_id": s.id, "cycles": cycle_n, "outcome": "resolved"}
                        )

            elif kind == "vertical_review":
                self.heap.upsert(agent.id, status="in_progress", role="vertical_reviewer")
                self.heap.save()

                completed = [sid for sid, st in subtasks.items() if st.status == "complete"]
                result = self.worker_runner.run(
                    agent.id, "vertical_reviewer", "ALL",
                    f"Vertical review across completed subtasks: {completed}",
                    plasmid_paths=self._recent_plasmid_paths(),
                )
                self.heap.upsert(agent.id, status="complete", role="vertical_reviewer",
                                  fill=result.get("fill", 0.0))
                self.heap.save()
                scheduler.vertical_review_done = True

        # ── post-run error-catch scoring ────────────────────────────────────────
        if injector is not None:
            for sid, seed in seeds.items():
                self._check_error_survival(seed, injector)

        # ── degraded-subtask scan (stub substitution) ───────────────────────────
        for sid in subtasks:
            artifact_dir = PHAT_DIR / "artifacts" / sid
            if artifact_dir.exists():
                hits = detect_stub_substitution(artifact_dir)
                if hits:
                    self.metrics.degraded_subtasks.append({"subtask_id": sid, "matches": hits})

        index_path = build_plasmid_index()
        print(f"Plasmid index  → {index_path}")

        report = self.metrics.summary()
        report["mode"]        = "self_routed"
        report["dispatches"]  = dispatches
        report["hit_max_dispatches"] = (dispatches >= MAX_DISPATCHES)
        report["escalations"] = escalations
        report["subtask_final_states"] = {
            sid: {"status": s.status, "owner": s.owner, "reviewer": s.reviewer}
            for sid, s in subtasks.items()
        }
        report["heap_final"] = [
            {"id": a.id, "fill": a.fill, "role": a.role, "status": a.status}
            for a in self.heap.sorted()
        ]

        report_path = str(PHAT_DIR / "run_report.json")
        self.fs.write(report_path, json.dumps(report, indent=2))
        print(f"Run report     → {report_path}")
        return report

    def _route_after_review(self, s: SubtaskState, first_pass: bool) -> str:
        """
        Applies the hard checks that used to not exist: the reviewer's own
        sign-off is necessary but not sufficient. Validation-script exit code and
        a stub-substitution scan are checked independently of what the reviewer
        claims, because reviewers are Haiku agents too and can be wrong or can be
        satisfied by a writer's plasmid claim without checking the real artifact.
        """
        suggestions_nonempty = self._suggestions_nonempty(s.owner)

        artifact_dir = PHAT_DIR / "artifacts" / s.id
        val_passed, val_detail = run_validation_gate(self.fs, s.id)
        stub_hits = detect_stub_substitution(artifact_dir) if artifact_dir.exists() else []

        if suggestions_nonempty:
            return "correction_pending"

        if not val_passed:
            # Reviewer signed off but the artifact doesn't actually validate —
            # write a harness-authored suggestion so the writer has something
            # concrete to act on next correction pass.
            self.fs.write(
                str(PHAT_DIR / "suggestions" / f"{s.owner}.md"),
                f"# Harness validation gate FAILED for {s.id}\n\n"
                f"Your lateral reviewer signed off, but running "
                f"{VALIDATION_SCRIPT_NAME} did not exit cleanly:\n\n```\n{val_detail}\n```\n\n"
                f"Fix the underlying issue — do not just make the validation script "
                f"stop checking it.\n"
            )
            return "correction_pending"

        if stub_hits:
            self.fs.write(
                str(PHAT_DIR / "suggestions" / f"{s.owner}.md"),
                f"# Harness stub-substitution scan FAILED for {s.id}\n\n"
                f"The following files still contain fallback/stub substitution "
                f"patterns, meaning a failure may be silently masked:\n\n"
                + "\n".join(f"- {h}" for h in stub_hits) +
                f"\n\nEither fix the real import/build failure, or if a stub is "
                f"genuinely intentional, raise a hard error instead of silently "
                f"substituting so this doesn't pass validation with fabricated data.\n"
            )
            return "correction_pending"

        return "complete"

    def _suggestions_nonempty(self, writer_id: str) -> bool:
        path = PHAT_DIR / "suggestions" / f"{writer_id}.md"
        if not path.exists():
            return False
        content = path.read_text(encoding="utf-8", errors="ignore").strip()
        # A reviewer that found nothing should say so explicitly and briefly;
        # treat very short "all clear" notes as empty, anything substantive as
        # containing real suggestions.
        return len(content) > 80 and "no issues" not in content.lower()[:200]


# ─── Traditional Harness (baseline comparison) ────────────────────────────────

class TraditionalHarness:
    """
    Simple writer → reviewer pipeline (no heap, no plasmids).
    Used for conditions B and C in the evaluation.
    """

    def __init__(self, api_key: str, worker_prompt: str, model: str = WORKER_MODEL):
        self.client  = anthropic.Anthropic(api_key=api_key, timeout=600)
        self.fs      = FS()
        self.metrics = RunMetrics()
        self.system  = worker_prompt
        self.model   = model

    def _call(self, agent_id: str, role: str, user_message: str) -> str:
        resp = self.client.messages.create(
            model=self.model,
            max_tokens=16000,         # Haiku 4.5 supports 64K; 16K avoids SDK pre-flight timeout
            system=self.system,
            messages=[{"role": "user", "content": f"Role: {role}\n\n{user_message}"}],
            timeout=600,              # explicit timeout bypasses SDK's streaming enforcement
        )
        self.metrics.record(self.model, resp.usage.input_tokens, resp.usage.output_tokens, agent_id)
        return resp.content[0].text

    def run(self, task_content: str) -> dict:
        self.fs.write(str(PHAT_DIR / "task.md"), task_content)

        print(f"\n══ Traditional ({self.model}) Starting ══")

        # Writer
        print("  ▶ writer_01")
        writer_output = self._call("writer_01", "writer", f"Task:\n{task_content}\n\nWrite the full solution.")
        self.fs.write(str(PHAT_DIR / "artifacts/traditional/output.md"), writer_output)

        # Reviewer
        print("  ▶ reviewer_01")
        reviewer_output = self._call(
            "reviewer_01", "reviewer",
            f"Review the following solution for errors and correctness:\n\n{writer_output}"
        )
        self.fs.write(str(PHAT_DIR / "artifacts/traditional/review.md"), reviewer_output)

        # Validator
        print("  ▶ validator_01")
        validator_output = self._call(
            "validator_01", "validator",
            (
                "You are a final validator. Check that the writer's solution addresses "
                "all reviewer concerns and meets the original task requirements.\n\n"
                f"Original task:\n{task_content}\n\n"
                f"Writer output:\n{writer_output}\n\n"
                f"Reviewer notes:\n{reviewer_output}"
            )
        )
        self.fs.write(str(PHAT_DIR / "artifacts/traditional/validation.md"), validator_output)

        report = self.metrics.summary()
        self.fs.write(str(PHAT_DIR / "trad_run_report.json"), json.dumps(report, indent=2))
        return report


# ─── Error Injector ───────────────────────────────────────────────────────────

class ErrorInjector:
    """
    Seeds known errors into artifact files for evaluation.
    Each error has a type (local | integration) for stratified catch-rate analysis.
    """

    ERRORS = {
        "split_fraction_polarity": {
            "description": "Split fraction sends ethanol to wrong outlet (1-f instead of f)",
            "type": "local",
            "pattern": r"(split\s*=\s*)(f_ETJ)",
            "replacement": r"\g<1>(1 - f_ETJ)",
        },
        "stream_balance_missing": {
            "description": "Branch point mass balance assertion absent",
            "type": "integration",
            "append": "\n# Stream conservation check omitted — balance not verified\n",
        },
        "capital_double_counted": {
            "description": "Esterification reactor capital added to equipment list twice",
            "type": "local",
            "pattern": r"(esterification_reactor\.installed_cost)",
            "replacement": r"\g<1> + esterification_reactor.installed_cost  # duplicate",
        },
        "wrong_esterification_conversion": {
            "description": "Esterification conversion set to oligomerization value (0.85 not 0.95)",
            "type": "local",
            "pattern": r"(conversion\s*=\s*)0\.95",
            "replacement": r"\g<1>0.85",
        },
        "plasticizer_utilities_missing": {
            "description": "Utility sizing loop excludes plasticizer train units",
            "type": "integration",
            "append": "\n# TODO: plasticizer train utility loads not included in summary\n",
        },
        "biogas_disconnected": {
            "description": "Biogas stream from anaerobic digestion not connected to CHP",
            "type": "integration",
            "pattern": r"(chp\.ins\s*=\s*\[)(biogas)",
            "replacement": r"\g<1>",
        },
        "wrong_cepci_year": {
            "description": "Plasticizer equipment escalated with wrong CEPCI (567 not 800)",
            "type": "local",
            "pattern": r"(CEPCI\s*=\s*)800",
            "replacement": r"\g<1>567",
        },
        "allocation_sums_wrong": {
            "description": "Economic allocation fractions computed from costs not revenue",
            "type": "integration",
            "pattern": r"(allocation_ETJ\s*=\s*)(ETJ_revenue\s*/\s*total_revenue)",
            "replacement": r"\g<1>ETJ_cost / total_cost  # wrong: using costs not revenue",
        },
        # ── PHAT Task 2 (tiny arithmetic interpreter) domain ────────────────────
        # These target the exact naming conventions specified in PHAT_task_2.md's
        # seed plasmid, on the assumption the writer follows them — same
        # approximate, best-effort matching approach as the BioSTEAM set above.
        "wrong_operator_precedence": {
            "description": "Multiplication given the same precedence as addition (breaks 2+3*4)",
            "type": "local",
            "pattern": r"('\*':\s*)2",
            "replacement": r"\g<1>1",
        },
        "wrong_associativity": {
            "description": "Precedence-climbing loop uses > instead of >= (breaks left-associativity, e.g. 10-3-2)",
            "type": "local",
            "pattern": r"(PRECEDENCE\[[^\]]+\]\s*)>=(\s*min_prec)",
            "replacement": r"\g<1>>\g<2>",
        },
        "division_guard_checks_ast_node": {
            "description": "Zero-division check compares the AST node instead of the evaluated value (never triggers)",
            "type": "local",
            "pattern": r"(if\s+right\w*\s*==\s*)0(\s*:\s*\n\s*raise\s+ZeroDivisionError)",
            "replacement": r"\g<1>-999999\g<2>  # bug: never matches a real zero",
        },
        "env_not_persisted": {
            "description": "Variable environment re-initialized per call instead of persisted on the instance",
            "type": "integration",
            "pattern": r"(def evaluate\([^)]*\):\s*\n\s*)self\.env\s*=\s*\{\}",
            "replacement": r"\g<1>self.env = {}  # bug: resets env every call, breaks 'x=5' then 'x*x'",
        },
        "unary_minus_missing": {
            "description": "Unary minus not handled as a grammar rule",
            "type": "local",
            "append": "\n# TODO: unary minus not implemented as a grammar rule; '3 - -2' will misparse\n",
        },
    }

    def inject(self, file_path: str, error_key: str) -> bool:
        if error_key not in self.ERRORS:
            print(f"  [INJECTOR] Unknown error key: {error_key}")
            return False

        p = Path(file_path)
        if not p.exists():
            print(f"  [INJECTOR] File not found: {file_path}")
            return False

        error   = self.ERRORS[error_key]
        content = p.read_text()

        if "pattern" in error:
            new_content = re.sub(error["pattern"], error["replacement"], content)
            if new_content == content:
                print(f"  [INJECTOR] Pattern not found for '{error_key}' — skipped")
                return False
            p.write_text(new_content)
        elif "append" in error:
            p.write_text(content + error["append"])
        else:
            return False

        print(f"  [INJECTOR] Injected '{error_key}' ({error['type']}) into {file_path}")
        return True

    def inject_set(self, file_path: str, error_keys: list) -> dict:
        return {k: self.inject(file_path, k) for k in error_keys}

    def inject_all_local(self, file_path: str) -> dict:
        keys = [k for k, v in self.ERRORS.items() if v["type"] == "local"]
        return self.inject_set(file_path, keys)

    def inject_all_integration(self, file_path: str) -> dict:
        keys = [k for k, v in self.ERRORS.items() if v["type"] == "integration"]
        return self.inject_set(file_path, keys)

    def list_errors(self):
        print("\nAvailable errors:")
        for k, v in self.ERRORS.items():
            print(f"  [{v['type']:12s}] {k}: {v['description']}")


# ─── Evaluation Runner ────────────────────────────────────────────────────────

CONDITIONS = {
    "A_phat_haiku": {
        "description": "5× Haiku | PHAT structure",
        "harness":     "phat",
        "model":       WORKER_MODEL,
    },
    "B_traditional_sonnet": {
        "description": "2× Sonnet | Traditional writer-reviewer-validator",
        "harness":     "traditional",
        "model":       COORDINATOR_MODEL,
    },
    "C_traditional_haiku": {
        "description": "2× Haiku | Traditional writer-reviewer-validator",
        "harness":     "traditional",
        "model":       WORKER_MODEL,
    },
    "D_phat_self_routed": {
        "description": "5× Haiku | PHAT structure, data-structure routing (no coordinator agent)",
        "harness":     "phat_self_routed",
        "model":       WORKER_MODEL,
    },
}


class EvaluationRunner:
    def __init__(self, api_key: str, coordinator_prompt: str, worker_prompt: str):
        self.api_key         = api_key
        self.coord_prompt    = coordinator_prompt
        self.worker_prompt   = worker_prompt

    def _fresh_phat_dir(self, keep_plasmids: bool = False):
        """Reset phat_output/. Optionally preserve plasmids for longitudinal tests."""
        if keep_plasmids and PLASMID_DIR.exists():
            saved = {
                f.name: f.read_text()
                for f in PLASMID_DIR.iterdir()
                if f.suffix == ".md"
            }
        else:
            saved = {}

        shutil.rmtree(PHAT_DIR, ignore_errors=True)
        FS()  # reinitialise directories

        for name, content in saved.items():
            (PLASMID_DIR / name).write_text(content)

    def run_condition(
        self,
        condition_key: str,
        task_content: str,
        n_runs: int = 3,
        keep_plasmids: bool = False,
    ) -> list[dict]:
        cond = CONDITIONS[condition_key]
        print(f"\n{'═'*60}")
        print(f"Condition {condition_key}: {cond['description']}")
        print(f"{'═'*60}")

        results = []
        for i in range(n_runs):
            print(f"\n── Run {i+1}/{n_runs} ──")
            self._fresh_phat_dir(keep_plasmids and i > 0)

            if cond["harness"] == "phat":
                harness = PHATHarness(self.api_key, self.coord_prompt, self.worker_prompt)
                report  = harness.run(task_content)
            elif cond["harness"] == "phat_self_routed":
                harness = PHATHarness(self.api_key, self.coord_prompt, self.worker_prompt)
                report  = harness.run_self_routed(task_content)
            else:
                harness = TraditionalHarness(self.api_key, self.worker_prompt, cond["model"])
                report  = harness.run(task_content)

            report["condition"] = condition_key
            report["run"]       = i + 1
            results.append(report)
            print(f"  Cost: ${report['total_cost_usd']:.4f} | "
                  f"Tokens: {report['total_tokens']:,} | "
                  f"Catch rate: {report['error_catch_rate']:.2%}")

        return results

    def run_all(
        self,
        task_content: str,
        conditions: list = None,
        n_runs: int = 3,
        keep_plasmids: bool = False,
    ) -> dict:
        if conditions is None:
            conditions = list(CONDITIONS.keys())

        all_results = {}
        for key in conditions:
            all_results[key] = self.run_condition(key, task_content, n_runs, keep_plasmids)

        summary = {}
        for key, runs in all_results.items():
            costs  = [r["total_cost_usd"] for r in runs]
            rates  = [r["error_catch_rate"] for r in runs]
            tokens = [r["total_tokens"] for r in runs]
            summary[key] = {
                "description":            CONDITIONS[key]["description"],
                "n_runs":                 len(runs),
                "mean_cost_usd":          round(sum(costs) / len(costs), 4),
                "mean_total_tokens":      int(sum(tokens) / len(tokens)),
                "mean_error_catch_rate":  round(sum(rates) / len(rates), 3),
            }

        report = {
            "summary":      summary,
            "full_results": all_results,
            "timestamp":    datetime.now().isoformat(),
        }

        out = SCRIPT_DIR / "phat_eval_report.json"
        out.write_text(json.dumps(report, indent=2))
        print(f"\n✓ Evaluation report → {out.resolve()}")

        print("\n── Summary ──")
        print(f"{'Condition':<30} {'Cost':>10} {'Tokens':>12} {'Catch Rate':>12}")
        print("─" * 66)
        for key, s in summary.items():
            print(
                f"{key:<30} "
                f"${s['mean_cost_usd']:>9.4f} "
                f"{s['mean_total_tokens']:>12,} "
                f"{s['mean_error_catch_rate']:>11.1%}"
            )

        return report


# ─── Entry Point ──────────────────────────────────────────────────────────────

def load_prompts():
    """Load prompt files from same directory as this script."""
    coord_file  = SCRIPT_DIR / "coordinator.md"
    worker_file = SCRIPT_DIR / "worker.md"
    task_file   = SCRIPT_DIR / "PHAT_task_2.md"

    for f in [coord_file, worker_file, task_file]:
        if not f.exists():
            print(f"ERROR: Required file not found: {f}")
            sys.exit(1)

    return coord_file.read_text(), worker_file.read_text(), task_file.read_text()


def main():
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY environment variable not set")
        sys.exit(1)

    mode = sys.argv[1] if len(sys.argv) > 1 else "single"
    coord_prompt, worker_prompt, task_content = load_prompts()

    if mode == "single":
        harness = PHATHarness(api_key, coord_prompt, worker_prompt)
        report  = harness.run(task_content)
        print(json.dumps(report["heap_final"], indent=2))
        print(f"\nTotal cost:   ${report['total_cost_usd']:.4f}")
        print(f"Total tokens:  {report['total_tokens']:,}")
        print(f"Max turns hit: {report.get('hit_max_turns', False)}")
        print(f"\nBrowse plasmids: {PLASMID_DIR}")

    elif mode == "self_routed":
        # Data-structure-routed PHAT — no coordinator agent makes per-assignment
        # decisions. Compare this condition's run_report.json against 'single'
        # (coordinator-routed) to isolate whether the coordinator LLM was adding
        # routing quality or just overhead.
        no_inject = "--no-inject" in sys.argv
        harness = PHATHarness(api_key, coord_prompt, worker_prompt)
        report  = harness.run_self_routed(task_content, inject_errors=not no_inject)
        print(json.dumps(report["subtask_final_states"], indent=2))
        print(f"\nTotal cost:      ${report['total_cost_usd']:.4f}")
        print(f"Total tokens:     {report['total_tokens']:,}")
        print(f"Error catch rate: {report['error_catch_rate']:.2%} "
              f"({report['errors_caught']}/{report['errors_seeded']})")
        print(f"Degraded subtasks: {len(report['degraded_subtasks'])}")
        print(f"Escalations:       {len(report['escalations'])}")
        fc = report["fill_calibration"]
        print(f"Fill self-report mean abs error: {fc['mean_abs_error_pct']}% "
              f"(pre-injection: {fc['mean_abs_error_pre_injection_pct']}%, "
              f"post-injection: {fc['mean_abs_error_post_injection_pct']}%)")
        print(f"\nBrowse plasmids: {PLASMID_DIR}")

    elif mode == "traditional":
        model   = sys.argv[2] if len(sys.argv) > 2 else WORKER_MODEL
        harness = TraditionalHarness(api_key, worker_prompt, model)
        report  = harness.run(task_content)
        print(f"\nTotal cost:  ${report['total_cost_usd']:.4f}")
        print(f"Total tokens: {report['total_tokens']:,}")

    elif mode == "evaluate":
        n_runs        = int(sys.argv[2]) if len(sys.argv) > 2 else 3
        keep_plasmids = "--longitudinal" in sys.argv
        conditions    = [a for a in sys.argv[3:] if not a.startswith("--")] or None

        runner = EvaluationRunner(api_key, coord_prompt, worker_prompt)
        runner.run_all(task_content, conditions, n_runs, keep_plasmids)

    elif mode == "plasmids":
        # Print plasmid index to terminal for quick inspection
        index_path = build_plasmid_index()
        print(Path(index_path).read_text())
        print(f"\nFull plasmids in: {PLASMID_DIR}")

    elif mode == "inject":
        injector = ErrorInjector()
        if len(sys.argv) < 3:
            injector.list_errors()
            sys.exit(0)
        target = sys.argv[2]
        keys   = sys.argv[3:] if len(sys.argv) > 3 else list(injector.ERRORS.keys())
        result = injector.inject_set(target, keys)
        print(json.dumps(result, indent=2))

    else:
        print(f"Unknown mode: {mode}")
        print("Usage: python phat_harness.py [single|traditional|evaluate|plasmids|inject]")
        sys.exit(1)


if __name__ == "__main__":
    main()
