"""LSK Ops AI - client-facing demo (Module 10). Run: streamlit run ui/streamlit_app.py"""

from __future__ import annotations

import os

import httpx
import pandas as pd
import streamlit as st

API_KEY = os.getenv("LSK_API_KEY", "dev-api-key").strip()
URLS = {
    "validator": os.getenv("VALIDATOR_URL", "http://localhost:8001").strip(),
    "forecast": os.getenv("FORECAST_URL", "http://localhost:8002").strip(),
    "assistant": os.getenv("ASSISTANT_URL", "http://localhost:8003").strip(),
    "governance": os.getenv("GOVERNANCE_URL", "http://localhost:8004").strip(),
}

st.set_page_config(page_title="LSK Ops AI", layout="wide")


def call(service: str, method: str, path: str, **kw) -> dict | list | None:
    """API call with retries and a friendly error (UX pattern: retries + transparency)."""
    for attempt in range(3):
        try:
            r = httpx.request(
                method, URLS[service] + path, headers={"X-API-Key": API_KEY}, timeout=60, **kw
            )
            if r.status_code >= 400:
                st.error(f"{service} returned {r.status_code}: {r.json().get('detail', r.text)}")
                return None
            return r.json()
        except httpx.HTTPError as exc:
            if attempt == 2:
                st.error(f"Could not reach the {service} service ({exc}). Is it running?")
    return None


st.title("LSK Ops AI")
st.caption("Forward Deployed Engineer capstone · demo data only · every answer shows its source")

tabs = st.tabs(
    [
        "Scale tickets",
        "Freight & planning",
        "Ask LSK Ops",
        "Service desk",
        "Finance",
        "Governance",
        "Adoption",
    ]
)

with tabs[0]:
    st.subheader("Cane scale ticket validation (Service 1 · rules)")
    s = call("validator", "GET", "/tickets/exceptions/summary")
    if s:
        c1, c2, c3 = st.columns(3)
        c1.metric("Tickets this season", s["total_tickets"])
        c2.metric("Exception rate", f"{s['exception_rate_pct']}%")
        c3.metric("Blocked from payment", s["status"].get("blocked", 0))
        st.bar_chart(pd.Series(s["by_rule"], name="hits"))
    st.markdown("**Check a ticket**")
    with st.form("ticket"):
        a, b, c = st.columns(3)
        gross = a.number_input("Gross kg", value=36000.0)
        tare = b.number_input("Tare kg", value=14000.0)
        net = c.number_input("Net kg", value=22000.0)
        sucrose = a.number_input("Sucrose %", value=13.0)
        when = b.text_input("Delivered at", "2026-01-05T09:00")
        if st.form_submit_button("Validate"):
            res = call(
                "validator",
                "POST",
                "/tickets/validate",
                json={
                    "ticket_id": "UI-1",
                    "truck_id": "TRK-001",
                    "grower_id": "G001",
                    "delivered_at": when,
                    "gross_kg": gross,
                    "tare_kg": tare,
                    "net_kg": net,
                    "sucrose_pct": sucrose,
                },
            )
            if res:
                (st.success if res["status"] == "ok" else st.warning)(f"Status: {res['status']}")
                for h in res["hits"]:
                    st.write(f"- **{h['rule_id']}** ({h['severity']}): {h['message']}")
    ex = call("validator", "GET", "/tickets/exceptions?limit=20")
    if ex:
        st.dataframe(pd.DataFrame(ex), width="stretch")

with tabs[1]:
    st.subheader("Freight bid scoring and tonnage forecast (Service 2 · ML)")
    bids = call("forecast", "GET", "/bids/demo")
    if bids:
        scored = call("forecast", "POST", "/bids/score", json={"bids": bids})
        if scored:
            st.dataframe(pd.DataFrame(scored["bids"]), width="stretch")
    weeks = st.slider("Forecast weeks", 1, 12, 4)
    fc = call("forecast", "GET", f"/forecast/tonnage?weeks={weeks}")
    if fc:
        hist = pd.DataFrame(fc["history_tail"])[["week", "shipped_t"]].rename(
            columns={"shipped_t": "actual"}
        )
        pred = pd.DataFrame(fc["forecast"]).rename(columns={"shipped_t_forecast": "forecast"})
        st.line_chart(pd.concat([hist, pred]).set_index("week"))
    with st.expander("Model card"):
        st.json(call("forecast", "GET", "/models/card") or {})

with tabs[2]:
    st.subheader("Ask LSK Ops (Service 3 · RAG + agent)")
    mode = st.radio("Mode", ["Policy & SOP answer", "Agent (uses tools)"], horizontal=True)
    q = st.text_input(
        "Question", "How do I migrate my Copilot agent out of the Default environment?"
    )
    if st.button("Ask") and q:
        with st.spinner("Retrieving and answering..."):
            if mode.startswith("Policy"):
                res = call("assistant", "POST", "/ask", json={"question": q})
                if res:
                    st.markdown(res["answer"])
                    st.caption(
                        f"confidence: {res['confidence']} · mode: {res['mode']} · "
                        f"prompt {res['prompt_version']}"
                    )
                    for src in res["sources"]:
                        st.write(f"[{src['doc_id']}] {src['section']} - score {src['score']}")
            else:
                res = call("assistant", "POST", "/agent", json={"question": q})
                if res:
                    st.markdown(res["answer"])
                    st.json(res["trace"])

with tabs[3]:
    st.subheader("Service desk ticket triage")
    t = st.text_area("Ticket text", "Barcode scanner at the weighbridge not reading truck tags")
    if st.button("Triage"):
        res = call("assistant", "POST", "/triage", json={"text": t})
        if res:
            st.write(
                f"**{res['category']}** · {res['confidence']:.0%} · priority {res['priority']}"
                f" · route to {res['route_to']}"
            )
            if res["needs_human"]:
                st.warning("Low confidence: a human should review this classification.")
            for kb in res["suggested_kb"]:
                st.info(f"[{kb['doc_id']}] {kb['section']}: {kb['text']}")

with tabs[4]:
    st.subheader("Invoice three-way match (agent drafts, human approves)")
    if st.button("Draft reconciliation"):
        st.session_state["draft"] = call("assistant", "POST", "/reconcile/draft")
    d = st.session_state.get("draft")
    if d:
        st.metric("Auto-matched", f"{d['auto_matched']} / {d['invoices']}")
        st.dataframe(pd.DataFrame(d["exceptions"]), width="stretch")
        st.caption(f"Draft {d['draft_id']} · status {d['status']} · approval needs a finance login")

with tabs[5]:
    st.subheader("Workload governance: migrate or retire (solo capstone)")
    g = call("governance", "GET", "/workloads/summary")
    if g:
        c1, c2, c3 = st.columns(3)
        c1.metric("Workloads in Default", g["total"])
        c2.metric("Without owner", g["without_owner"])
        c3.metric("Credits reclaimable / month", g["credits_reclaimable_month"])
        st.bar_chart(pd.Series(g["decisions"], name="workloads"))
    decision = st.selectbox("Filter", ["", "assign_owner", "retire", "migrate_prod", "migrate_dev"])
    rows = call("governance", "GET", "/workloads", params={"decision": decision or None})
    if rows:
        df = pd.DataFrame(rows)
        st.dataframe(
            df[
                [
                    "workload_id",
                    "name",
                    "type",
                    "department",
                    "value_score",
                    "risk_score",
                    "decision",
                    "notes",
                ]
            ],
            width="stretch",
        )
        pick = st.selectbox("Draft owner email for", df["workload_id"])
        if st.button("Draft email"):
            st.code(call("governance", "GET", f"/workloads/{pick}/owner-email")["draft"])

with tabs[6]:
    st.subheader("Adoption and value (IT Performance & IT Relations view)")
    usage = call("assistant", "GET", "/llm/usage")
    if usage:
        st.json(usage)
    st.markdown(
        "Track: weekly active users per service, answers with citations, tickets auto-triaged, "
        "invoices auto-matched, exceptions caught before payment. In GCP these come from "
        "Cloud Logging log-based metrics (see deploy/gcp/README.md)."
    )
