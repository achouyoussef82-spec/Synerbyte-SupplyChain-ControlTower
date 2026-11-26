import csv
import io
from pathlib import Path
from typing import List, Dict, Any
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app.risk_scorer import evaluate_shipment_risk
from app.ops_agent import generate_remediation_plan

app = FastAPI(title="Synerbyte Supply Chain Control Tower", version="1.1.0")

CSV_FEED_PATH = Path(__file__).resolve().parent.parent / "data" / "shipments_feed.csv"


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


def parse_csv_content(text: str) -> List[Dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text.strip()))
    rows: List[Dict[str, Any]] = []
    for row in reader:
        rows.append({
            "shipment_id": row["shipment_id"].strip(),
            "customer_name": row["customer_name"].strip(),
            "route": row["route"].strip(),
            "customer_tier": row["customer_tier"].strip(),
            "carrier_id": row["carrier_id"].strip(),
            "distance_km": float(row["distance_km"]),
            "current_stage": row["current_stage"].strip(),
            "hours_until_eta": float(row["hours_until_eta"]),
            "hours_since_last_scan": float(row["hours_since_last_scan"]),
            "pallets": int(row.get("pallets", 1)),
            "is_weekend_ahead": str(row.get("is_weekend_ahead", "false")).strip().lower() in ("true", "1", "yes", "oui"),
            "operator_approved": False,
        })
    return rows


def load_default_csv() -> List[Dict[str, Any]]:
    if CSV_FEED_PATH.exists():
        return parse_csv_content(CSV_FEED_PATH.read_text(encoding="utf-8-sig"))
    return []


SHIPMENTS_DB: List[Dict[str, Any]] = load_default_csv()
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


@app.post("/api/shipments/reload-csv")
def reload_csv():
    global SHIPMENTS_DB
    PLANS_CACHE.clear()
    SHIPMENTS_DB = load_default_csv()
    return {"status": "reloaded", "count": len(SHIPMENTS_DB)}


@app.post("/api/shipments/upload-csv")
async def upload_csv(file: UploadFile = File(...)):
    global SHIPMENTS_DB
    raw_bytes = await file.read()
    try:
        decoded = raw_bytes.decode("utf-8-sig")
        parsed_rows = parse_csv_content(decoded)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid CSV format: {exc}")
    if not parsed_rows:
        raise HTTPException(status_code=400, detail="CSV file is empty")
    PLANS_CACHE.clear()
    SHIPMENTS_DB = parsed_rows
    return {"status": "uploaded", "count": len(SHIPMENTS_DB)}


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
            .topbar {{ display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:16px; margin-bottom:24px; }}
            h1 {{ color:#38bdf8; margin:0 0 6px 0; font-size:26px; }}
            .subtitle {{ color:#94a3b8; font-size:14px; }}
            .toolbar {{ display:flex; gap:10px; align-items:center; }}
            .btn-csv {{ background:#1e293b; color:#38bdf8; border:1px solid #38bdf8; padding:9px 14px; border-radius:6px; cursor:pointer; font-weight:600; font-size:13px; }}
            .btn-csv:hover {{ background:#0f172a; }}
            .btn-reload {{ background:#1e293b; color:#e2e8f0; border:1px solid #334155; padding:9px 14px; border-radius:6px; cursor:pointer; font-weight:600; font-size:13px; }}
            .btn-reload:hover {{ background:#334155; }}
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
        <div class="topbar">
            <div>
                <h1>Synerbyte — Supply Chain Control Tower (Predictive Delay & AI Remediation)</h1>
                <div class="subtitle">Source active : data/shipments_feed.csv • Détection prédictive + Agent RAG SLA (Human-in-the-Loop)</div>
            </div>
            <div class="toolbar">
                <input type="file" id="csvFileInput" accept=".csv" style="display:none;" onchange="uploadCsvFile(this)" />
                <button class="btn-csv" onclick="document.getElementById('csvFileInput').click()">Importer Fichier CSV</button>
                <button class="btn-reload" onclick="reloadDefaultCsv()">Recharger CSV Défaut</button>
            </div>
        </div>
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
            async function reloadDefaultCsv() {{
                await fetch('/api/shipments/reload-csv', {{ method: 'POST' }});
                location.reload();
            }}
            async function uploadCsvFile(input) {{
                if (!input.files || !input.files[0]) return;
                const formData = new FormData();
                formData.append('file', input.files[0]);
                const res = await fetch('/api/shipments/upload-csv', {{
                    method: 'POST',
                    body: formData
                }});
                if (res.ok) {{
                    location.reload();
                }} else {{
                    const err = await res.json();
                    alert('Erreur import CSV : ' + (err.detail || 'Format invalide'));
                }}
            }}
        </script>
    </body>
    </html>
    """
