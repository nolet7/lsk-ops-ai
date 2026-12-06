"""Answer generation over retrieved chunks, with citations and a refusal when retrieval is weak."""

from __future__ import annotations

import re

from lsk_ops.assistant import llm
from lsk_ops.assistant.prompts import PROMPT_VERSION, SYSTEM_RAG, SYSTEM_REFLECT
from lsk_ops.assistant.retriever import Hit, get_retriever, tokenize

MIN_VECTOR_SIM = 0.08  # below this, retrieval is too weak to answer: say "I don't know"
MIN_COVERAGE = 0.5  # share of question terms that must appear in the retrieved passages


def _extractive(question: str, hits: list[Hit]) -> str:
    q = set(tokenize(question))
    scored = []
    for h in hits[:3]:
        for sent in re.split(r"(?<=[.!?])\s+|\n", h.chunk.text):
            sent = sent.strip(" -")
            if len(sent) < 25:
                continue
            overlap = len(q & set(tokenize(sent)))
            if overlap:
                scored.append((overlap + h.score, sent, h.chunk.doc_id))
    scored.sort(key=lambda x: -x[0])
    picked, seen = [], set()
    for _, sent, doc in scored:
        if sent not in seen:
            picked.append(f"{sent} [{doc}]")
            seen.add(sent)
        if len(picked) == 3:
            break
    return " ".join(picked)


def answer(question: str, k: int = 4) -> dict:
    hits = get_retriever().search(question, k=k)
    sources = [
        {
            "doc_id": h.chunk.doc_id,
            "title": h.chunk.title,
            "section": h.chunk.section,
            "score": h.score,
            "snippet": h.chunk.text[:220],
        }
        for h in hits
    ]
    q_terms = set(tokenize(question))
    covered = set().union(*(set(tokenize(h.chunk.text + " " + h.chunk.section)) for h in hits[:3]))
    coverage = len(q_terms & covered) / max(len(q_terms), 1)
    if not hits or max(h.vector for h in hits) < MIN_VECTOR_SIM or coverage < MIN_COVERAGE:
        return {
            "answer": "I could not find this in the LSK SOPs and policies. "
            "Please ask the AI CoE or the document owner.",
            "confidence": "low",
            "sources": sources,
            "mode": "refusal",
            "prompt_version": PROMPT_VERSION,
        }

    context = "\n\n".join(f"[{h.chunk.doc_id}] {h.chunk.section}: {h.chunk.text}" for h in hits)
    draft = llm.generate_json(SYSTEM_RAG, f"Context:\n{context}\n\nQuestion: {question}")
    if draft and "answer" in draft:
        checked = llm.generate_json(
            SYSTEM_REFLECT, f"Context:\n{context}\n\nDraft: {draft['answer']}"
        )
        text = checked.get("answer", draft["answer"]) if checked else draft["answer"]
        return {
            "answer": text,
            "confidence": draft.get("confidence", "medium"),
            "sources": sources,
            "mode": "llm",
            "prompt_version": PROMPT_VERSION,
        }

    text = _extractive(question, hits) or hits[0].chunk.text[:400]
    top = max(h.vector for h in hits)
    return {
        "answer": text,
        "confidence": "high" if top > 0.3 else "medium",
        "sources": sources,
        "mode": "extractive",
        "prompt_version": PROMPT_VERSION,
    }
