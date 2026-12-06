"""RAG + triage evaluation (Modules 7-8): retrieval hit rate, answer term recall, refusals, latency.

Run: PYTHONPATH=src python scripts/eval_rag.py   (exits non-zero if below thresholds -> CI gate)
"""

from __future__ import annotations

import json
import sys
import time

from lsk_ops.assistant import rag, triage

GOLDEN = [
    ("What hours can cane trucks be received?", "SOP-WB-001", ["05:00", "22:00"]),
    ("What is the maximum gross weight on the weighbridge?", "SOP-WB-001", ["45,000"]),
    ("What sucrose range requires a re-test?", "SOP-WB-001", ["8%", "18%"]),
    ("Can I create a new agent in the Default environment?", "POL-IT-014", ["Default"]),
    ("What are the steps to migrate a workload to Dev?", "POL-IT-014", ["Solution"]),
    ("Which workloads need a security review before Prod?", "POL-IT-014", ["sensitive"]),
    ("When are bids flagged for negotiation?", "SOP-SC-021", ["10%"]),
    ("Which months are freight peak season?", "SOP-SC-021", ["October"]),
    ("What price difference is allowed between invoice and PO?", "SOP-FIN-007", ["2%"]),
    ("When are intercompany balances reconciled?", "SOP-FIN-007", ["day 3"]),
    ("When is the daily downtime report due?", "SOP-OPS-033", ["09:00"]),
    ("What counts as a downtime event?", "SOP-OPS-033", ["10 minutes"]),
    ("How does L1 handle an MFA problem?", "KB-SD-100", ["authenticator"]),
    ("Who can grant maker access in Prod?", "KB-SD-100", ["CoE"]),
]
OFF_TOPIC = ["Who won the football match?", "What is the weather in Paris tomorrow?"]
TRIAGE = [
    ("Need to move my Copilot agent from Default", "copilot_governance"),
    ("Cannot log in, account locked", "password"),
    ("Wi-Fi is down in the warehouse", "network"),
    ("Scanner at the scale house broken", "hardware"),
    ("Please give me access to the finance drive", "access"),
]


def main() -> int:
    hits = recall = 0
    latencies = []
    failures = []
    for q, doc, terms in GOLDEN:
        t0 = time.perf_counter()
        res = rag.answer(q)
        latencies.append((time.perf_counter() - t0) * 1000)
        top_docs = [s["doc_id"] for s in res["sources"][:3]]
        hit = doc in top_docs
        found = all(t.lower() in res["answer"].lower() for t in terms)
        hits += hit
        recall += found
        if not (hit and found):
            failures.append(
                {"q": q, "expected": doc, "got": top_docs, "answer": res["answer"][:160]}
            )
    refusals = sum(rag.answer(q)["mode"] == "refusal" for q in OFF_TOPIC)
    triage_acc = sum(triage.triage(t)["category"] == c for t, c in TRIAGE) / len(TRIAGE)

    report = {
        "retrieval_hit_rate_at_3": round(hits / len(GOLDEN), 3),
        "answer_term_recall": round(recall / len(GOLDEN), 3),
        "off_topic_refusal_rate": refusals / len(OFF_TOPIC),
        "triage_accuracy": triage_acc,
        "p95_latency_ms": round(sorted(latencies)[int(0.95 * (len(latencies) - 1))], 1),
        "failures": failures,
    }
    print(json.dumps(report, indent=2))
    ok = (
        report["retrieval_hit_rate_at_3"] >= 0.85
        and report["answer_term_recall"] >= 0.7
        and report["off_topic_refusal_rate"] == 1.0
        and report["triage_accuracy"] >= 0.8
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
