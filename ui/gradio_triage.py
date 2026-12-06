"""Quick Gradio playground for L1 agents (Module 10). Run: python ui/gradio_triage.py"""

from __future__ import annotations

import os

import gradio as gr
import httpx

URL = os.getenv("ASSISTANT_URL", "http://localhost:8003")
KEY = os.getenv("LSK_API_KEY", "dev-api-key")


def triage(text: str) -> tuple[str, str]:
    r = httpx.post(f"{URL}/triage", json={"text": text}, headers={"X-API-Key": KEY}, timeout=30)
    r.raise_for_status()
    d = r.json()
    head = f"{d['category']} ({d['confidence']:.0%}) · {d['priority']} · route: {d['route_to']}" + (
        " · NEEDS HUMAN REVIEW" if d["needs_human"] else ""
    )
    kb = "\n\n".join(f"[{k['doc_id']}] {k['section']}\n{k['text']}" for k in d["suggested_kb"])
    return head, kb


demo = gr.Interface(
    fn=triage,
    inputs=gr.Textbox(lines=3, label="Ticket text"),
    outputs=[gr.Textbox(label="Classification"), gr.Textbox(label="Suggested KB answer")],
    title="LSK Service Desk Triage",
    examples=[
        ["My Power Automate flow is in Default, which environment should I use?"],
        ["Printer at the weighbridge is jammed again"],
        ["VPN disconnects every few minutes"],
    ],
)

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=int(os.getenv("PORT", "7860")))
