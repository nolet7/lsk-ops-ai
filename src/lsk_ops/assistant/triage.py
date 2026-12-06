"""IT ticket triage (Modules 6-7).

Default backend: TF-IDF + logistic regression trained on demo tickets (fast, cheap, explainable).
TRIAGE_BACKEND=hf: HuggingFace zero-shot classification (transfer learning, no labels needed).
"""

from __future__ import annotations

import os
from functools import lru_cache

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from lsk_ops.assistant.retriever import get_retriever
from lsk_ops.config import get_settings

ROUTES = {
    "copilot_governance": "AI CoE (Copilot/Power Platform)",
    "access": "Identity & Access",
    "password": "L1 self-service",
    "hardware": "Field IT",
    "network": "Network Operations",
}
LABELS = list(ROUTES)


@lru_cache
def classifier() -> Pipeline:
    df = pd.read_csv(get_settings().demo_dir / "it_tickets.csv")
    pipe = Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            ("clf", LogisticRegression(max_iter=1000, C=5.0)),
        ]
    )
    return pipe.fit(df["text"], df["category"])


@lru_cache
def _hf_pipeline():
    from transformers import pipeline  # optional heavy dependency

    return pipeline("zero-shot-classification", model="facebook/bart-large-mnli")


def classify(text: str) -> tuple[str, float]:
    if os.getenv("TRIAGE_BACKEND") == "hf":
        out = _hf_pipeline()(text, candidate_labels=[label.replace("_", " ") for label in LABELS])
        return out["labels"][0].replace(" ", "_"), float(out["scores"][0])
    probs = classifier().predict_proba([text])[0]
    best = int(probs.argmax())
    return str(classifier().classes_[best]), float(probs[best])


def triage(text: str) -> dict:
    category, confidence = classify(text)
    lowered = text.lower()
    priority = "P3"
    if any(w in lowered for w in ("weighbridge", "scale", "scanner", "truck")):
        priority = "P2"  # stops cane receiving during crop season (KB-SD-100)
    if "urgent" in lowered or "down" in lowered:
        priority = "P2"
    kb = get_retriever().search(text, k=2)
    return {
        "category": category,
        "confidence": round(confidence, 3),
        "priority": priority,
        "route_to": ROUTES.get(category, "L1"),
        "needs_human": confidence < 0.45,
        "suggested_kb": [
            {"doc_id": h.chunk.doc_id, "section": h.chunk.section, "text": h.chunk.text[:300]}
            for h in kb
        ],
    }
