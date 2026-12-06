"""Three-way match drafting (UC6). Drafts exceptions; a human must approve before anything posts."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

import pandas as pd

from lsk_ops.config import get_settings

PRICE_TOLERANCE = 0.02  # SOP-FIN-007
INVOICE_RE = re.compile(
    r"Invoice (?P<invoice_id>INV-\d+) from (?P<vendor>.+?)\. Reference (?P<po>PO-\d+)\. "
    r"Quantity (?P<qty>\d+) at EUR (?P<price>[\d.]+) each"
)

# In-memory audit log of drafts and approvals (Firestore/MongoDB in production).
DRAFTS: dict[str, dict] = {}


def extract_invoice(text: str) -> dict | None:
    """Extract invoice fields. Production swaps in a HuggingFace NER or Document AI model."""
    m = INVOICE_RE.search(text)
    if not m:
        return None
    d = m.groupdict()
    return {
        "invoice_id": d["invoice_id"],
        "vendor": d["vendor"],
        "po_number": d["po"],
        "qty": int(d["qty"]),
        "unit_price": float(d["price"]),
    }


def three_way_match(limit: int | None = None) -> dict:
    demo = get_settings().demo_dir
    pos = pd.read_csv(demo / "purchase_orders.csv").set_index("po_number")
    rec = pd.read_csv(demo / "goods_receipts.csv").set_index("po_number")
    inv = pd.read_csv(demo / "invoices.csv")
    if limit:
        inv = inv.head(limit)

    exceptions, matched = [], 0
    for row in inv.itertuples():
        fields = extract_invoice(row.invoice_text) or {
            "invoice_id": row.invoice_id,
            "po_number": row.po_number,
            "qty": row.qty,
            "unit_price": row.unit_price,
            "vendor": row.vendor,
        }
        reasons = []
        po = fields["po_number"]
        if po not in pos.index:
            reasons.append(f"PO {po} not found")
        else:
            received = int(rec.loc[po, "received_qty"]) if po in rec.index else 0
            if fields["qty"] > received:
                reasons.append(f"Invoiced qty {fields['qty']} > received {received}")
            po_price = float(pos.loc[po, "unit_price"])
            if abs(fields["unit_price"] - po_price) / po_price > PRICE_TOLERANCE:
                reasons.append(f"Unit price {fields['unit_price']} vs PO {po_price} (>2%)")
        if reasons:
            exceptions.append(
                {
                    **fields,
                    "reasons": reasons,
                    "vendor_query": (
                        f"Dear {fields['vendor']}, regarding invoice {fields['invoice_id']}: "
                        + "; ".join(reasons)
                        + ". Could you please confirm or send a corrected invoice?"
                    ),
                }
            )
        else:
            matched += 1

    draft_id = uuid.uuid4().hex[:10]
    draft = {
        "draft_id": draft_id,
        "created_at": datetime.now(UTC).isoformat(),
        "status": "pending_approval",
        "invoices": int(len(inv)),
        "auto_matched": matched,
        "exceptions": exceptions,
    }
    DRAFTS[draft_id] = draft
    return draft


def approve(draft_id: str, approver: str) -> dict:
    draft = DRAFTS.get(draft_id)
    if draft is None:
        raise KeyError(draft_id)
    draft["status"] = "approved"
    draft["approved_by"] = approver
    draft["approved_at"] = datetime.now(UTC).isoformat()
    return {"draft_id": draft_id, "status": "approved", "approved_by": approver}
