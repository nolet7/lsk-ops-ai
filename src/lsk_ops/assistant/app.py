"""FastAPI app for Service 3. Run: uvicorn lsk_ops.assistant.app:app --port 8003"""

from __future__ import annotations

import time

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from lsk_ops.assistant import agent, guardrails, llm, rag, reconcile, triage
from lsk_ops.common import create_app
from lsk_ops.security import require_auth

app = create_app(
    "lsk-assistant",
    "Service 3 - Ask LSK Ops (RAG with citations), IT ticket triage, reconciliation agent.",
)

_CACHE: dict[str, tuple[float, dict]] = {}  # tiny TTL cache; Memorystore (Redis) in production
CACHE_TTL_S = 600


class Question(BaseModel):
    question: str = Field(..., min_length=3, examples=["What is the receiving window at the mill?"])
    session_id: str = "default"


class TicketText(BaseModel):
    text: str = Field(..., min_length=3, examples=["My Copilot agent is in Default, what now?"])


def _guard(text: str) -> str:
    g = guardrails.check_input(text)
    if not g.allowed:
        raise HTTPException(400, f"Request blocked by guardrails: {', '.join(g.reasons)}")
    return g.text


@app.post("/ask", tags=["rag"])
def ask(body: Question, _: dict = Depends(require_auth)) -> dict:
    q = _guard(body.question)
    key = q.lower().strip()
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL_S:
        return {**hit[1], "cached": True}
    result = rag.answer(q)
    result["answer"] = guardrails.check_output(result["answer"]).text
    _CACHE[key] = (time.time(), result)
    return {**result, "cached": False}


@app.post("/triage", tags=["service-desk"])
def triage_ticket(body: TicketText, _: dict = Depends(require_auth)) -> dict:
    return triage.triage(_guard(body.text))


@app.post("/agent", tags=["agent"])
def run_agent(body: Question, _: dict = Depends(require_auth)) -> dict:
    return agent.run(_guard(body.question), body.session_id)


@app.post("/reconcile/draft", tags=["finance"])
def reconcile_draft(_: dict = Depends(require_auth)) -> dict:
    return reconcile.three_way_match()


@app.post("/reconcile/{draft_id}/approve", tags=["finance"])
def reconcile_approve(draft_id: str, identity: dict = Depends(require_auth)) -> dict:
    if identity.get("role") not in {"finance", "admin"}:
        raise HTTPException(403, "Only finance users can approve reconciliation drafts")
    try:
        return reconcile.approve(draft_id, identity["sub"])
    except KeyError as exc:
        raise HTTPException(404, "draft not found") from exc


@app.get("/llm/usage", tags=["ops"])
def llm_usage(_: dict = Depends(require_auth)) -> dict:
    return {"provider_enabled": llm.enabled(), **llm.usage.as_dict()}
