import os
import json
from pathlib import Path
from typing import Dict, Any
from pydantic import BaseModel, Field
from groq import Groq
from dotenv import load_dotenv

from app.risk_scorer import RiskAssessment

load_dotenv()

SLA_FILE_PATH = Path(__file__).resolve().parent.parent / "data" / "carrier_sla_rules.md"


class RemediationPlan(BaseModel):
    shipment_id: str
    urgency_level: str = Field(description="CRITICAL, AT_RISK, or NORMAL")
    root_cause_summary: str = Field(description="Concise technical diagnosis of why delay is predicted")
    recommended_action: str = Field(description="Exact rerouting or hub escalation action based on SLA rules")
    proactive_customer_email: str = Field(description="Ready-to-send proactive customer notification email")
    confidence_score: float = Field(ge=0.0, le=1.0)


def load_sla_knowledge() -> str:
    if SLA_FILE_PATH.exists():
        return SLA_FILE_PATH.read_text(encoding="utf-8")
    return "Standard SLA: Escalate delays above 12 hours and notify customer proactively."


def generate_remediation_plan(
    shipment: Dict[str, Any],
    assessment: RiskAssessment,
) -> RemediationPlan:
    if assessment.status == "NORMAL":
        return RemediationPlan(
            shipment_id=shipment["shipment_id"],
            urgency_level="NORMAL",
            root_cause_summary="Shipment is tracking within planned transit window.",
            recommended_action="No manual intervention required. Continue automated milestone tracking.",
            proactive_customer_email="N/A (No delay predicted)",
            confidence_score=0.99,
        )

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return RemediationPlan(
            shipment_id=shipment["shipment_id"],
            urgency_level=assessment.status,
            root_cause_summary=f"Predicted delay of {assessment.estimated_delay_hours}h due to {', '.join(assessment.risk_factors)}.",
            recommended_action="Configure GROQ_API_KEY in .env to enable live LLM RAG rerouting recommendations.",
            proactive_customer_email="API key missing — fallback deterministic alert generated.",
            confidence_score=0.80,
        )

    client = Groq(api_key=api_key)
    sla_context = load_sla_knowledge()

    system_prompt = f"""You are a Senior Supply Chain Operations AI Agent for Synerbyte Logistics.
You receive deterministic delay predictions and must apply the exact company SLA & Rerouting Rules below.

=== COMPANY SLA & REROUTING RULES (RAG CONTEXT) ===
{sla_context}
===================================================

Respond ONLY with a valid JSON object matching this exact schema:
{{
  "shipment_id": "string",
  "urgency_level": "CRITICAL or AT_RISK",
  "root_cause_summary": "string",
  "recommended_action": "string",
  "proactive_customer_email": "string",
  "confidence_score": 0.95
}}
Do not invent carriers not listed in the SLA matrix. Keep the customer email polite, concrete, and concise."""

    user_payload = {
        "shipment": shipment,
        "predictive_risk_assessment": {
            "risk_score": assessment.risk_score,
            "status": assessment.status,
            "estimated_delay_hours": assessment.estimated_delay_hours,
            "slack_hours": assessment.slack_hours,
            "triggered_factors": assessment.risk_factors,
        },
    }

    completion = client.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
        temperature=0.1,
        response_format={"type": "json_object"},
    )

    raw_json = completion.choices[0].message.content
    parsed = json.loads(raw_json)
    return RemediationPlan(**parsed)
