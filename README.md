# Synerbyte — Supply Chain Control Tower (Predictive Delay & AI Remediation)

A containerized Forward Deployed Engineering (FDE) application that predicts supply chain shipment delays **before** the scheduled ETA and generates SLA-compliant remediation plans using deterministic risk scoring + Groq LLM + RAG.

## Architecture

1. **Deterministic Predictive Risk Engine (app/risk_scorer.py)**:
   - Computes remaining kinematic transit time vs. SLA window (slack_hours).
   - Flags pickup cut-off misses, hub stagnation, multi-pallet friction, and weekend bottlenecks.
   - Produces an explainable 0–100 risk score (NORMAL, AT_RISK, CRITICAL) with explicit trigger codes.
2. **RAG SLA Remediation Agent (app/ops_agent.py)**:
   - Injects company SLA & carrier fallback rules (data/carrier_sla_rules.md) into Groq (openai/gpt-oss-20b).
   - Enforces strict JSON output via **Pydantic** (RemediationPlan) with root-cause diagnosis, carrier rerouting action, and proactive customer email draft.
3. **Human-in-the-Loop Control Tower (app/main.py)**:
   - FastAPI REST API (GET /api/shipments, POST /api/shipments, POST /api/shipments/{id}/approve) + real-time dark-mode operations dashboard for operator review and one-click approval.

## Quickstart

### Docker (Recommended)

    cp .env.example .env      # Add your GROQ_API_KEY
    docker compose up --build

### Local (Python)

    python -m venv venv
    source venv/bin/activate  # Windows: .\venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    cp .env.example .env      # Add your GROQ_API_KEY
    uvicorn app.main:app --reload --port 8000
