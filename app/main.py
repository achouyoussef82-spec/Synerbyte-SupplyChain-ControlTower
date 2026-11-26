import os
from typing import List, Dict, Any
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app.risk_scorer import evaluate_shipment_risk
from app.ops_agent import generate_remediation_plan

app = FastAPI(title="Synerbyte Supply Chain Control Tower", version="1.0.0")


class ShipmentInput(BaseModel):
    shipment_id: str
    customer_name: str
    route: str
    customer_tier: str
    carrier_id: str
    distance_km: float
    current_stage: str
    hours_until_eta: float
    hours_since_last_scan: float
    pallets: int = 1
    is_weekend_ahead: bool = False


SHIPMENTS_DB: List[Dict[str, Any]] = [
    {
        "shipment_id": "SHP-2026-8841",
        "customer_name": "Industrie Auto Lyon",
        "route": "Lyon -> Madrid",
        "customer_tier": "TIER_1",
        "carrier_id": "CARRIER_A",
        "distance_km": 1120,
        "current_stage": "CREATED",
        "hours_until_eta": 20.0,
        "hours_since_last_scan": 16.0,
        "pallets": 6,
        "is_weekend_ahead": True,
        "operator_approved": False,
    },
    {
        "shipment_id": "SHP-2026-8842",
        "customer_name": "PharmaDistrib Sud",
        "route": "Marseille -> Paris",
        "customer_tier": "TIER_1",
        "carrier_id": "CARRIER_B",
        "distance_km": 775,
        "current_stage": "IN_TRANSIT_HUB",
        "hours_until_eta": 9.5,
        "hours_since_last_scan": 19.0,
        "pallets": 4,
        "is_weekend_ahead": False,
        "operator_approved": False,
    },
    {
        "shipment_id": "SHP-2026-8843",
        "customer_name": "Retail Nord Logistique",
        "route": "Lille -> Bordeaux",
        "customer_tier": "TIER_2",
        "carrier_id": "CARRIER_C",
        "distance_km": 780,
        "current_stage": "IN_TRANSIT_HUB",
        "hours_until_eta": 14.0,
        "hours_since_last_scan": 3.0,
        "pallets": 2,
        "is_weekend_ahead": False,
        "operator_approved": False,
    },
    {
        "shipment_id": "SHP-2026-8844",
        "customer_name": "AgroFrais Ouest",
        "route": "Nantes -> Strasbourg",
        "customer_tier": "TIER_2",
        "carrier_id": "CARRIER_A",
        "distance_km": 830,
        "current_stage": "PICKED_UP",
        "hours_until_eta": 15.0,
        "hours_since_last_scan": 6.0,
        "pallets": 5,
        "is_weekend_ahead": False,
        "operator_approved": False,
    },
]

PLANS_CACHE: Dict[str, Dict[str, Any]] = {}


def process_all_shipments() -> List[Dict[str, Any]]:
    results = []
    for shp in SHIPMENTS_DB:
        sid = shp["shipment_id"]
        risk = evaluate_shipment_risk(shp)
        if sid not in PLANS_CACHE:
            plan = generate_remediation_plan(shp, risk)
            PLANS_CACHE[sid] = plan.model_dump()
        results.append({
            "shipment": shp,
            "risk": {
                "risk_score": risk.risk_score,
                "status": risk.status,
                "estimated_delay_hours": risk.estimated_delay_hours,
                "slack_hours": risk.slack_hours,
                "risk_factors": risk.risk_factors,
            },
            "plan": PLANS_CACHE[sid],
        })
    return results


@app.get("/api/shipments")
def get_shipments():
    return process_all_shipments()


@app.post("/api/shipments")
def add_shipment(payload: ShipmentInput):
    data = payload.model_dump()
    data["operator_approved"] = False
    SHIPMENTS_DB.insert(0, data)
    PLANS_CACHE.pop(payload.shipment_id, None)
    return {"status": "created", "shipment_id": payload.shipment_id}


@app.post("/api/shipments/{shipment_id}/approve")
def approve_action(shipment_id: str):
    for shp in SHIPMENTS_DB:
        if shp["shipment_id"] == shipment_id:
            shp["operator_approved"] = True
            return {"status": "approved", "shipment_id": shipment_id}
    raise HTTPException(status_code=404, detail="Shipment not found")


@app.get("/", response_class=HTMLResponse)
def control_tower_ui():
    items = process_all_shipments()
    total = len(items)
    critical_count = sum(1 for i in items if i["risk"]["status"] == "CRITICAL")
    at_risk_count = sum(1 for i in items if i["risk"]["status"] == "AT_RISK")
    normal_count = sum(1 for i in items if i["risk"]["status"] == "NORMAL")
    avg_score = round(sum(i["risk"]["risk_score"] for i in items) / max(1, total), 1)

    rows_html = ""
    for item in items:
        shp = item["shipment"]
        risk = item["risk"]
        plan = item["plan"]
        status = risk["status"]
        badge_cls = "badge-crit" if status == "CRITICAL" else ("badge-warn" if status == "AT_RISK" else "badge-ok")
        factors = ", ".join(risk["risk_factors"])
        approved = shp.get("operator_approved", False)

        if status == "NORMAL":
            action_cell = "<span style='color:#64748b;'>Suivi nominal</span>"
        elif approved:
            action_cell = "<span class='badge-ok'>VALIDÉ & EXÉCUTÉ</span>"
        else:
            action_cell = f"<button class='btn-approve' onclick=\"approveShipment('{shp['shipment_id']}')\">Approuver Action</button>"

        rows_html += f"""
        <tr>
            <td><strong>{shp['shipment_id']}</strong><br><span class='sub'>{shp['customer_name']} ({shp['customer_tier']})</span></td>
            <td>{shp['route']}<br><span class='sub'>{shp['distance_km']} km • {shp['pallets']} pal. • {shp['carrier_id']}</span></td>
            <td><span class='stage-pill'>{shp['current_stage']}</span><br><span class='sub'>ETA dans {shp['hours_until_eta']}h</span></td>
            <td><span class='{badge_cls}'>{status} ({risk['risk_score']}/100)</span><br><span class='sub'>Retard est.: +{risk['estimated_delay_hours']}h</span></td>
            <td><span class='sub'>{factors}</span></td>
            <td style='max-width:340px;'><strong>Diagnostic :</strong> {plan['root_cause_summary']}<br><span style='color:#38bdf8;'><strong>Action SLA :</strong> {plan['recommended_action']}</span></td>
            <td>{action_cell}</td>
        </tr>
        """

    return f"""
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="UTF-8">
        <title>Synerbyte — Supply Chain Control Tower</title>
        <style>
            body {{ background:#0b1120; color:#e2e8f0; font-family:'Segoe UI',system-ui,sans-serif; margin:0; padding:28px; }}
            h1 {{ color:#38bdf8; margin:0 0 6px 0; font-size:26px; }}
            .subtitle {{ color:#94a3b8; margin-bottom:24px; font-size:14px; }}
            .kpi-grid {{ display:grid; grid-template-columns:repeat(5,1fr); gap:16px; margin-bottom:28px; }}
            .kpi-card {{ background:#111827; border:1px solid #1e293b; border-radius:10px; padding:18px; }}
            .kpi-title {{ color:#94a3b8; font-size:11px; text-transform:uppercase; letter-spacing:0.06em; margin-bottom:8px; }}
            .kpi-val {{ font-size:28px; font-weight:700; color:#f8fafc; }}
            table {{ width:100%; border-collapse:collapse; background:#111827; border-radius:10px; overflow:hidden; border:1px solid #1e293b; }}
            th {{ text-align:left; padding:14px; color:#38bdf8; font-size:12px; border-bottom:1px solid #1e293b; background:#0f172a; }}
            td {{ padding:14px; border-bottom:1px solid #1e293b; font-size:13px; vertical-align:top; line-height:1.45; }}
            .sub {{ color:#94a3b8; font-size:12px; }}
            .stage-pill {{ background:#1e293b; padding:3px 8px; border-radius:4px; font-size:11px; font-weight:600; }}
            .badge-crit {{ background:#7f1d1d; color:#fecaca; padding:4px 10px; border-radius:999px; font-weight:700; font-size:11px; display:inline-block; }}
            .badge-warn {{ background:#78350f; color:#fde68a; padding:4px 10px; border-radius:999px; font-weight:700; font-size:11px; display:inline-block; }}
            .badge-ok {{ background:#064e3b; color:#a7f3d0; padding:4px 10px; border-radius:999px; font-weight:700; font-size:11px; display:inline-block; }}
            .btn-approve {{ background:#0284c7; color:white; border:none; padding:8px 12px; border-radius:6px; cursor:pointer; font-weight:600; font-size:12px; }}
            .btn-approve:hover {{ background:#0369a1; }}
        </style>
    </head>
    <body>
        <h1>Synerbyte — Supply Chain Control Tower (Predictive Delay & AI Remediation)</h1>
        <div class="subtitle">Détection prédictive déterministe + Agent RAG SLA (Human-in-the-Loop)</div>
        <div class="kpi-grid">
            <div class="kpi-card"><div class="kpi-title">Expéditions Actives</div><div class="kpi-val">{total}</div></div>
            <div class="kpi-card"><div class="kpi-title">Risque Moyen</div><div class="kpi-val">{avg_score}%</div></div>
            <div class="kpi-card"><div class="kpi-title">Critiques (SLA)</div><div class="kpi-val" style="color:#f87171;">{critical_count}</div></div>
            <div class="kpi-card"><div class="kpi-title">Sous Surveillance</div><div class="kpi-val" style="color:#fbbf24;">{at_risk_count}</div></div>
            <div class="kpi-card"><div class="kpi-title">Nominales</div><div class="kpi-val" style="color:#34d399;">{normal_count}</div></div>
        </div>
        <table>
            <thead>
                <tr>
                    <th>Expédition / Client</th>
                    <th>Axe & Fret</th>
                    <th>Étape & Échéance</th>
                    <th>Prédiction Retard</th>
                    <th>Facteurs Déclencheurs</th>
                    <th>Diagnostic & Action RAG (IA)</th>
                    <th>Décision Exploitant</th>
                </tr>
            </thead>
            <tbody>{rows_html}</tbody>
        </table>
        <script>
            async function approveShipment(id) {{
                await fetch('/api/shipments/' + id + '/approve', {{ method: 'POST' }});
                location.reload();
            }}
        </script>
    </body>
    </html>
    """
