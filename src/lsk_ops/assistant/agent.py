"""Tool-calling agent (Module 9): plan -> act -> observe, max 3 steps, human approval for writes.

Planner: an LLM in JSON mode when LLM_PROVIDER=vertex (ReAct), otherwise a transparent keyword
router. Both use the same tool registry, so behavior is testable offline. LangChain/LlamaIndex
equivalents are in docs/FRAMEWORKS.md; this custom loop is kept for control and debuggability.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from lsk_ops.assistant import llm, rag, reconcile, triage
from lsk_ops.assistant.prompts import SYSTEM_AGENT
from lsk_ops.config import get_settings

MAX_STEPS = 3
MEMORY: dict[str, list[dict]] = {}  # session_id -> turns (Firestore/MongoDB in production)


def _call(base_url: str, method: str, path: str, **kwargs) -> dict:
    """Service-to-service call with API key, timeout and retries (exponential backoff)."""
    headers = {"X-API-Key": get_settings().api_key}
    last: Exception | None = None
    for attempt in range(3):
        try:
            r = httpx.request(method, f"{base_url}{path}", headers=headers, timeout=10, **kwargs)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as exc:
            last = exc
            time.sleep(0.2 * 2**attempt)
    raise RuntimeError(f"{path} unavailable: {last}")


def tool_search_kb(query: str) -> dict:
    return rag.answer(query)


def tool_validate_ticket(**ticket) -> dict:
    try:
        return _call(get_settings().validator_url, "POST", "/tickets/validate", json=ticket)
    except RuntimeError:
        from lsk_ops.validator.rules import validate_many  # in-process fallback for the demo
        from lsk_ops.validator.schemas import ScaleTicket

        return validate_many([ScaleTicket(**ticket)], {})[0].model_dump()


def tool_score_bids() -> dict:
    s = get_settings()
    bids = json.loads((s.demo_dir / "carrier_bids.json").read_text())
    try:
        return _call(s.forecast_url, "POST", "/bids/score", json={"bids": bids})
    except RuntimeError:
        from lsk_ops.forecast import app as fc  # in-process fallback for the demo

        return fc.score_bids(fc.BidRequest(bids=bids), {})


def tool_forecast_tonnage(weeks: int = 4) -> dict:
    try:
        return _call(
            get_settings().forecast_url, "GET", "/forecast/tonnage", params={"weeks": weeks}
        )
    except RuntimeError:
        from lsk_ops.forecast import app as fc

        return fc.forecast_tonnage(weeks, {})


def tool_reconcile() -> dict:
    draft = reconcile.three_way_match()
    return {**draft, "exceptions": draft["exceptions"][:10], "note": "Draft only - needs approval"}


def tool_triage(text: str) -> dict:
    return triage.triage(text)


@dataclass
class Tool:
    name: str
    description: str
    fn: Callable[..., dict]
    writes: bool = False


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in [
        Tool(
            "search_kb", "Answer policy/SOP questions with citations. args: {query}", tool_search_kb
        ),
        Tool(
            "validate_ticket",
            "Validate a scale ticket. args: ScaleTicket fields",
            tool_validate_ticket,
        ),
        Tool("score_bids", "Score current carrier bids vs fair rate. args: {}", tool_score_bids),
        Tool(
            "forecast_tonnage", "Forecast raw sugar shipped. args: {weeks}", tool_forecast_tonnage
        ),
        Tool("reconcile", "Draft invoice three-way-match exceptions. args: {}", tool_reconcile),
        Tool("triage", "Classify and route an IT ticket. args: {text}", tool_triage),
    ]
}

ROUTER = [
    (re.compile(r"\b(bid|carrier|freight|lane|rate)s?\b", re.I), "score_bids", lambda q: {}),
    (
        re.compile(r"\b(forecast|tonnage|shipment|ship)\b", re.I),
        "forecast_tonnage",
        lambda q: {"weeks": int(m.group(1)) if (m := re.search(r"(\d+)\s*week", q)) else 4},
    ),
    (re.compile(r"\b(invoice|reconcil\w*|three.way|match)\b", re.I), "reconcile", lambda q: {}),
    (
        re.compile(
            r"\b(ticket|incident|locked|vpn|printer|password)\b.*\b(route|triage|classify)\b"
            r"|\b(route|triage|classify)\b",
            re.I,
        ),
        "triage",
        lambda q: {"text": q},
    ),
]


def _keyword_plan(question: str) -> tuple[str, dict, str]:
    for pattern, tool, args in ROUTER:
        if pattern.search(question):
            return tool, args(question), f"Matched '{pattern.pattern[:40]}...' -> {tool}"
    return "search_kb", {"query": question}, "No specialised tool matched -> search the SOPs"


def run(question: str, session_id: str = "default") -> dict:
    history = MEMORY.setdefault(session_id, [])
    trace: list[dict] = []
    observation: dict | None = None
    final: str | None = None

    for step in range(MAX_STEPS):
        plan = None
        if llm.enabled():
            tool_list = "; ".join(f"{t.name}: {t.description}" for t in TOOLS.values())
            context = json.dumps({"history": history[-4:], "last_observation": observation})[:4000]
            plan = llm.generate_json(
                SYSTEM_AGENT.format(tools=tool_list), f"{context}\nUser: {question}"
            )
        if plan is None:
            if step > 0:  # keyword planner makes one call, then answers from the observation
                break
            tool, args, thought = _keyword_plan(question)
            plan = {"thought": thought, "tool": tool, "args": args}
        if "final" in plan:
            final = plan["final"]
            trace.append({"step": step + 1, "thought": plan.get("thought", ""), "final": True})
            break
        tool = TOOLS.get(plan.get("tool", ""))
        if tool is None:
            trace.append({"step": step + 1, "error": f"unknown tool {plan.get('tool')}"})
            break
        if tool.writes:
            trace.append({"step": step + 1, "blocked": f"{tool.name} needs human approval"})
            break
        try:
            observation = tool.fn(**(plan.get("args") or {}))
        except Exception as exc:  # noqa: BLE001 - surface tool errors to the trace, don't crash
            observation = {"error": str(exc)}
        trace.append(
            {
                "step": step + 1,
                "thought": plan.get("thought", ""),
                "action": tool.name,
                "args": plan.get("args") or {},
            }
        )

    if final is None:
        final = summarize(trace[-1].get("action", "") if trace else "", observation or {})
    history.append({"user": question, "assistant": final})
    return {"answer": final, "trace": trace, "observation": observation, "session_id": session_id}


def summarize(tool: str, obs: dict) -> str:
    if "error" in obs:
        return f"The {tool} tool failed: {obs['error']}. Please try again or contact the CoE."
    if tool == "search_kb":
        return obs.get("answer", "")
    if tool == "score_bids":
        flagged = [b for b in obs.get("bids", []) if b["action"] != "acceptable"]
        lines = [
            f"{b['bid_id']} {b['carrier']} {b['delta_pct']:+}% -> {b['action']}" for b in flagged
        ]
        return f"{len(flagged)} of {len(obs.get('bids', []))} bids need attention: " + "; ".join(
            lines
        )
    if tool == "forecast_tonnage":
        pts = ", ".join(
            f"{p['week']}: {p['shipped_t_forecast']} t" for p in obs.get("forecast", [])
        )
        return f"Forecast raw sugar shipped - {pts}."
    if tool == "reconcile":
        return (
            f"Drafted reconciliation {obs['draft_id']}: {obs['auto_matched']} of {obs['invoices']} "
            f"invoices matched; {len(obs['exceptions'])}+ exceptions listed. Awaiting approval."
        )
    if tool == "triage":
        return (
            f"Category {obs['category']} ({obs['confidence']:.0%}), priority {obs['priority']}, "
            f"route to {obs['route_to']}."
        )
    if tool == "validate_ticket":
        return f"Ticket {obs.get('ticket_id')} status: {obs.get('status')}."
    return json.dumps(obs)[:500]
