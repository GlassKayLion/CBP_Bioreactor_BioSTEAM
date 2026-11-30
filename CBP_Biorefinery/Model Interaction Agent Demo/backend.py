#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#Written by Kay Glass 2026 MIT License
"""
backend.py
==========
FastAPI backend for the CBP-ETJ biorefinery agent-in-the-loop demo.

Endpoints:
  POST /simulate            start an agent run for a session
  GET  /stream/{session_id} Server-Sent Events stream of the agent run
  GET  /                    serve frontend.html
  GET  /notebook            download a hydrated Jupyter notebook

The agent (claude-sonnet-4-6) is given exactly seven tools and decides which
to call based on the requested action. Its streaming text is forwarded to the
browser as `thought` SSE events; tool calls and results are forwarded as
`tool_call` / `tool_result` events; Monte Carlo progress is streamed as
`mc_progress` events parsed live from mc_wrapper.py's stderr.

Run:
    uvicorn backend:app --host 0.0.0.0 --port 8000
"""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# Paths and constants
# ---------------------------------------------------------------------------
_HERE = Path(__file__).resolve().parent
PARAMS_PATH = _HERE / "parameters.json"
RESULTS_PATH = _HERE / "results.json"
DECOMP_PATH = _HERE / "decomposition.json"
MC_RESULTS_PATH = _HERE / "mc_results.json"
FRONTEND_PATH = _HERE / "frontend.html"

AGENT_MODEL = "claude-sonnet-4-6"
MAX_ITERATIONS = 8
SIMULATION_TIMEOUT_S = 120
MONTE_CARLO_TIMEOUT_S = 600

# Allowed parameters and their clip bounds. These can be edited if there is a need, but for now, I used these bounds.
PARAM_BOUNDS: Dict[str, tuple] = {
    "glucose_to_ethanol_yield": (0.30, 0.95),
    "ethanol_titer_gL": (20.0, 120.0),
    "feedstock_price_usd_per_kg": (0.01, 0.12),
    "h2_price_usd_per_kg": (1.50, 12.00),
    "electricity_price_usd_kwh": (0.04, 0.15),
    "solubilization_fraction": (0.30, 0.95),
}

AGENT_SYSTEM_PROMPT = """You are the simulation controller for a CBP-ETJ biorefinery techno-economic model. A user is exploring how fermentation performance and input prices affect the minimum fuel selling price (MFSP) of sustainable aviation fuel.

You receive a set of parameter values from the user interface along with an action: "point" (single deterministic simulation), "monte_carlo" (uncertainty analysis), or "all" (both).

Your job:
1. Briefly think about which parameters have actually changed from the current model state. Use get_parameters to check.
2. Call set_parameter for each one that needs to change. Skip parameters that are already at the requested value.
3. Branch on the action:
   - "point": call run_simulation, then call run_decomposition to get the cost component breakdown for the frontend.
   - "monte_carlo": call run_monte_carlo (this takes ~1-5 minutes; the user sees a progress bar). When it finishes, call get_drivers to retrieve the top-5 Spearman drivers for the frontend tornado plot.
   - "all": run_simulation, run_decomposition, then run_monte_carlo, then get_drivers. Summarize both the point estimate and the distribution.
4. Read the result(s) and explain to the user, in two or three sentences, what the MFSP came out to (for a point run), or where the deterministic point sits in the uncertainty distribution and what drives it (for MC). Comment on the most likely reason the result moved given the parameter changes.

Constraints:
- One run of each compute tool per user request. Do not call run_simulation or run_monte_carlo more than once per request.
- Do not invent parameters that are not in the allowed list.
- If a tool returns an error, surface it to the user and stop.
- Keep your reasoning brief and oriented toward the user. They are watching your thoughts stream live; be informative but not verbose.
- Numbers should be reported with 2 decimals for MFSP (USD/gal) and production rates (MM gal/yr).
- For Monte Carlo summaries, mention only drivers with |rho| >= 0.2; below that threshold, with N=100 samples, the ranking is noise-dominated and should not be commented on individually."""

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "get_parameters",
        "description": "Return the current parameter values (parameters.json) for the model.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "set_parameter",
        "description": (
            "Set a single named parameter to a value. The value is clipped to "
            "the allowed bounds and written to parameters.json. Allowed names: "
            "glucose_to_ethanol_yield, ethanol_titer_gL, feedstock_price_usd_per_kg, "
            "h2_price_usd_per_kg, electricity_price_usd_kwh, solubilization_fraction."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Parameter name."},
                "value": {"type": "number", "description": "New value."},
            },
            "required": ["name", "value"],
        },
    },
    {
        "name": "run_simulation",
        "description": (
            "Run one deterministic BioSTEAM simulation with the current "
            "parameters. Returns MFSP (USD/gal), SAF and ethanol production "
            "(MM gal/yr), and any warnings."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_last_results",
        "description": "Return the most recent deterministic simulation results (results.json), or null.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "run_decomposition",
        "description": "Return the MFSP cost-component breakdown (decomposition.json) from the last simulation, or null.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "run_monte_carlo",
        "description": (
            "Run a Latin Hypercube Monte Carlo uncertainty analysis (N=100, "
            "~5 minutes). Returns the MSSP distribution summary."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_drivers",
        "description": "Return the top-5 Spearman drivers (tornado plot data) from the last Monte Carlo run, or null.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
]

# ---------------------------------------------------------------------------
# Per-session state
# ---------------------------------------------------------------------------
app = FastAPI(title="CBP-ETJ Biorefinery Agent Demo")

# session_id -> asyncio.Queue of SSE event dicts
_queues: Dict[str, "asyncio.Queue[Optional[Dict[str, Any]]]"] = {}
# session_id -> running bool
_running: Dict[str, bool] = {}
# Only one simulation at a time per process.
_compute_lock = asyncio.Lock()


class SimulateRequest(BaseModel):
    parameters: Dict[str, float] = {}
    session_id: str
    action: str = "point"
    user_message: Optional[str] = None


def _read_json(path: Path) -> Optional[Any]:
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, OSError):
        return None


def _write_parameters(params: Dict[str, float]) -> None:
    with open(PARAMS_PATH, "w", encoding="utf-8") as fh:
        json.dump(params, fh, indent=2)


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------
async def _tool_get_parameters() -> Dict[str, Any]:
    return _read_json(PARAMS_PATH) or {}


async def _tool_set_parameter(name: str, value: float) -> Dict[str, Any]:
    if name not in PARAM_BOUNDS:
        return {"error": "Unknown parameter '{}'.".format(name)}
    lo, hi = PARAM_BOUNDS[name]
    clipped = max(lo, min(hi, float(value)))
    was_clipped = clipped != float(value)
    params = _read_json(PARAMS_PATH) or {}
    params[name] = clipped
    _write_parameters(params)
    return {"name": name, "value": clipped, "clipped": was_clipped}


async def _spawn(script: str, timeout_s: int) -> "asyncio.subprocess.Process":
    return await asyncio.create_subprocess_exec(
        sys.executable,
        script,
        cwd=str(_HERE),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )


async def _tool_run_simulation() -> Dict[str, Any]:
    async with _compute_lock:
        proc = await _spawn("wrapper.py", SIMULATION_TIMEOUT_S)
        try:
            await asyncio.wait_for(proc.communicate(), timeout=SIMULATION_TIMEOUT_S)
        except asyncio.TimeoutError:
            proc.kill()
            return {"error": "Simulation timed out after {}s.".format(SIMULATION_TIMEOUT_S)}
    results = _read_json(RESULTS_PATH)
    if results is None:
        return {"error": "Simulation produced no results.json."}
    return results


async def _tool_get_last_results() -> Optional[Any]:
    return _read_json(RESULTS_PATH)


async def _tool_run_decomposition() -> Optional[Any]:
    return _read_json(DECOMP_PATH)


async def _tool_run_monte_carlo(
    queue: "asyncio.Queue[Optional[Dict[str, Any]]]",
) -> Dict[str, Any]:
    async with _compute_lock:
        proc = await _spawn("mc_wrapper.py", MONTE_CARLO_TIMEOUT_S)

        async def _pump_stderr() -> None:
            assert proc.stderr is not None
            async for raw in proc.stderr:
                line = raw.decode("utf-8", errors="replace").strip()
                if "complete, MFSP=" in line:
                    progress = _parse_mc_progress(line)
                    if progress is not None:
                        await queue.put({"event": "mc_progress", "data": progress})

        pump_task = asyncio.create_task(_pump_stderr())
        try:
            await asyncio.wait_for(proc.wait(), timeout=MONTE_CARLO_TIMEOUT_S)
        except asyncio.TimeoutError:
            proc.kill()
            pump_task.cancel()
            return {"error": "Monte Carlo timed out after {}s.".format(MONTE_CARLO_TIMEOUT_S)}
        finally:
            try:
                await asyncio.wait_for(pump_task, timeout=2)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                pump_task.cancel()
    results = _read_json(MC_RESULTS_PATH)
    if results is None:
        return {"error": "Monte Carlo produced no mc_results.json."}
    return results


async def _tool_get_drivers() -> Optional[Any]:
    mc = _read_json(MC_RESULTS_PATH)
    if mc is None:
        return None
    return mc.get("top_drivers")


def _parse_mc_progress(line: str) -> Optional[Dict[str, Any]]:
    """Parse 'Sample 30/100 complete, MFSP=$5.21/gal, elapsed 92s'."""
    try:
        # current/total
        head = line.split("Sample", 1)[1].strip()
        frac = head.split("complete", 1)[0].strip()
        current_s, total_s = frac.split("/")
        current = int(current_s.strip())
        total = int(total_s.strip())
        # MFSP
        mfsp_part = line.split("MFSP=$", 1)[1]
        current_mfsp = float(mfsp_part.split("/gal", 1)[0])
        # elapsed
        elapsed_part = line.split("elapsed", 1)[1].strip()
        elapsed_seconds = float(elapsed_part.rstrip("s").strip())
        return {
            "current": current,
            "total": total,
            "current_mfsp": round(current_mfsp, 2),
            "elapsed_seconds": round(elapsed_seconds, 1),
        }
    except (IndexError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Agent run
# ---------------------------------------------------------------------------
async def _execute_tool(
    name: str,
    tool_input: Dict[str, Any],
    queue: "asyncio.Queue[Optional[Dict[str, Any]]]",
) -> Any:
    if name == "get_parameters":
        return await _tool_get_parameters()
    if name == "set_parameter":
        return await _tool_set_parameter(
            tool_input.get("name", ""), tool_input.get("value", 0.0)
        )
    if name == "run_simulation":
        return await _tool_run_simulation()
    if name == "get_last_results":
        return await _tool_get_last_results()
    if name == "run_decomposition":
        return await _tool_run_decomposition()
    if name == "run_monte_carlo":
        return await _tool_run_monte_carlo(queue)
    if name == "get_drivers":
        return await _tool_get_drivers()
    return {"error": "Unknown tool '{}'.".format(name)}


def _initial_user_message(
    parameters: Dict[str, float],
    action: str,
    user_message: Optional[str] = None,
) -> str:
    slider_block = (
        "Current slider values (the user's intended baseline):\n"
        + json.dumps(parameters, indent=2)
    )
    if user_message:
        return (
            slider_block
            + "\n\nThe user's request: "
            + user_message
            + "\n\nDecide which tools to call based on what they asked. "
            "Set any parameters that should differ from the current slider values. "
            "Run only the analyses (single point, Monte Carlo, or both) the user asked for."
        )
    return slider_block + "\n\nRequested action: {}".format(action)


async def _run_agent(
    session_id: str,
    parameters: Dict[str, float],
    action: str,
    queue: "asyncio.Queue[Optional[Dict[str, Any]]]",
    user_message: Optional[str] = None,
) -> None:
    try:
        try:
            from anthropic import AsyncAnthropic
        except ImportError:
            await queue.put({
                "event": "error",
                "data": {"message": "anthropic SDK not installed (pip install anthropic)."},
            })
            return

        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            await queue.put({
                "event": "error",
                "data": {"message": "ANTHROPIC_API_KEY is not set."},
            })
            return

        client = AsyncAnthropic(api_key=api_key)
        messages: List[Dict[str, Any]] = [
            {"role": "user", "content": _initial_user_message(parameters, action, user_message)}
        ]

        for _iteration in range(MAX_ITERATIONS):
            assistant_blocks: List[Dict[str, Any]] = []
            tool_uses: List[Dict[str, Any]] = []
            current_text = {"text": ""}

            async with client.messages.stream(
                model=AGENT_MODEL,
                max_tokens=2048,
                system=AGENT_SYSTEM_PROMPT,
                tools=TOOLS,
                messages=messages,
            ) as stream:
                async for event in stream:
                    etype = getattr(event, "type", "")
                    if etype == "content_block_delta":
                        delta = getattr(event, "delta", None)
                        if delta is not None and getattr(delta, "type", "") == "text_delta":
                            text = getattr(delta, "text", "")
                            if text:
                                current_text["text"] += text
                                await queue.put({"event": "thought", "data": {"text": text}})
                final_message = await stream.get_final_message()

            # Reconstruct assistant content blocks for the running transcript.
            for block in final_message.content:
                btype = getattr(block, "type", "")
                if btype == "text":
                    assistant_blocks.append({"type": "text", "text": block.text})
                elif btype == "tool_use":
                    tu = {
                        "type": "tool_use",
                        "id": block.id,
                        "name": block.name,
                        "input": block.input,
                    }
                    assistant_blocks.append(tu)
                    tool_uses.append(tu)

            messages.append({"role": "assistant", "content": assistant_blocks})

            if final_message.stop_reason != "tool_use" or not tool_uses:
                # Agent produced its final natural-language answer.
                await queue.put({
                    "event": "final",
                    "data": {"text": current_text["text"]},
                })
                return

            # Execute each requested tool and feed results back.
            tool_results: List[Dict[str, Any]] = []
            for tu in tool_uses:
                await queue.put({
                    "event": "tool_call",
                    "data": {"name": tu["name"], "input": tu["input"]},
                })
                result = await _execute_tool(tu["name"], tu["input"], queue)
                await queue.put({
                    "event": "tool_result",
                    "data": {"name": tu["name"], "result": result},
                })
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tu["id"],
                    "content": json.dumps(result),
                })

            messages.append({"role": "user", "content": tool_results})

        # Exhausted iterations without a final text block.
        await queue.put({
            "event": "final",
            "data": {"text": "Reached the maximum number of agent steps."},
        })

    except Exception as exc:  # noqa: BLE001 - surface any failure to the client
        await queue.put({"event": "error", "data": {"message": str(exc)}})
    finally:
        _running[session_id] = False
        await queue.put(None)  # sentinel: close the stream


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.post("/simulate")
async def simulate(req: SimulateRequest) -> Dict[str, str]:
    if req.action not in ("point", "monte_carlo", "all"):
        # Allow any action when a free-form user message is present; the agent decides.
        if not req.user_message:
            raise HTTPException(status_code=400, detail="Invalid action.")
    if _running.get(req.session_id):
        raise HTTPException(status_code=409, detail="A run is already in progress for this session.")

    queue: "asyncio.Queue[Optional[Dict[str, Any]]]" = asyncio.Queue()
    _queues[req.session_id] = queue
    _running[req.session_id] = True
    asyncio.create_task(
        _run_agent(
            req.session_id, req.parameters, req.action, queue, req.user_message
        )
    )
    return {"session_id": req.session_id, "status": "started"}


@app.get("/stream/{session_id}")
async def stream(session_id: str, request: Request) -> StreamingResponse:
    queue = _queues.get(session_id)
    if queue is None:
        raise HTTPException(status_code=404, detail="No such session.")

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    # Heartbeat comment keeps the connection alive.
                    yield ": keep-alive\n\n"
                    continue
                if item is None:
                    break
                payload = json.dumps(item["data"])
                yield "event: {}\ndata: {}\n\n".format(item["event"], payload)
                if item["event"] in ("final", "error"):
                    break
        finally:
            _queues.pop(session_id, None)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/")
async def index() -> Response:
    if not FRONTEND_PATH.exists():
        return Response(content="frontend.html not found.", status_code=404)
    return FileResponse(str(FRONTEND_PATH), media_type="text/html")


@app.get("/notebook")
async def notebook() -> Response:
    try:
        import notebook_generator
    except ImportError:
        raise HTTPException(status_code=503, detail="notebook_generator not available.")

    parameters = _read_json(PARAMS_PATH) or {}
    results = _read_json(RESULTS_PATH)
    mc_results = _read_json(MC_RESULTS_PATH)
    decomposition = _read_json(DECOMP_PATH)
    nb_json = notebook_generator.build_notebook(
        parameters, results, mc_results, decomposition
    )
    if not isinstance(nb_json, (str, bytes)):
        nb_json = json.dumps(nb_json)
    return Response(
        content=nb_json,
        media_type="application/x-ipynb+json",
        headers={
            "Content-Disposition": 'attachment; filename="cbp_etj_biorefinery.ipynb"'
        },
    )
