# 15-minute demo script (problem -> insight -> solution -> impact)

**Audience:** VP & CTO, Director Infrastructure & Collaboration, CoE leads.
**Setup:** UI open on the Cloud Run URL; Swagger `/docs` open in a second tab; a recorded
fallback video ready in case the network fails.

| Time | Beat | What you show | What you say |
| --- | --- | --- | --- |
| 0:00 | Problem | Governance tab: 150 workloads in Default, about 1 in 5 without an owner | "AI is already everywhere here, ungoverned. Meanwhile clerks and analysts still reconcile by hand." |
| 2:00 | Insight | The use-case table (job title -> use case -> KPI) | "The value sits in four repetitive, data-rich handoffs." |
| 3:00 | Service 1 | Scale tickets tab: exception rate, then validate a ticket with gross < tare | "Rules, not AI, because a grower dispute needs a reason you can read out." |
| 5:00 | Service 2 | Freight tab: bids flagged "negotiate"; tonnage forecast vs actual | "The model beats the spreadsheet baseline. See the model card." |
| 7:00 | Service 3 | Ask: "How do I migrate my Copilot agent out of Default?"; show citations. Ask an off-topic question to show the refusal | "It answers from policy and cites it; when it doesn't know, it says so." |
| 9:00 | Agent | Agent mode: "Which carrier bids should we negotiate?"; show the trace | "It chooses a tool, calls the forecast service and explains the result." |
| 10:00 | Finance | Draft reconciliation; show it is pending approval | "Agents draft. Finance approves." |
| 11:00 | Capstone | Governance: decisions, owner email draft | "This is how we meet the migrate-or-retire deadline." |
| 12:00 | Impact | KPIs and ROI slide; cost per answer from `/llm/usage` | "Here is the gate decision we need from you: PoC -> MVP." |
| 13:00 | Q&A | Hard-questions sheet | |

## Hard questions to rehearse

- *What if the model is wrong on a grower payment?* Payments only post from rule-checked tickets;
  the ML anomaly score only flags tickets for review.
- *Why not just Copilot Studio?* Use it for simple departmental agents. These services need
  tested logic, ML models, CI gates and cost control, and Copilot agents can call these APIs too.
- *What does it cost at scale?* Everything scales to zero; the main variable cost is LLM tokens,
  which are tracked per call and capped by rate limits and caching.
- *Who supports it?* Owner per service, runbooks in `deploy/gcp/README.md`, alerts in Cloud Monitoring.
- *How do you keep production data out of Dev?* Separate projects and secrets per environment,
  synthetic data in Dev, DLP on Prod.
