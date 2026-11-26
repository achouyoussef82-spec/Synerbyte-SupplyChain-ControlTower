from dataclasses import dataclass
from typing import List, Dict, Any

STAGE_REMAINING_RATIO = {
    "CREATED": 1.00,
    "PICKED_UP": 0.80,
    "IN_TRANSIT_HUB": 0.45,
    "OUT_FOR_DELIVERY": 0.10,
}

CARRIER_SPEED_KMH = {
    "CARRIER_A": 42.0,
    "CARRIER_B": 48.0,
    "CARRIER_C": 55.0,
    "CARRIER_EXP": 68.0,
}

CARRIER_BASE_RELIABILITY = {
    "CARRIER_A": 0.84,
    "CARRIER_B": 0.89,
    "CARRIER_C": 0.92,
    "CARRIER_EXP": 0.97,
}


@dataclass
class RiskAssessment:
    shipment_id: str
    risk_score: int
    status: str  # NORMAL | AT_RISK | CRITICAL
    estimated_delay_hours: float
    slack_hours: float
    risk_factors: List[str]


def evaluate_shipment_risk(shipment: Dict[str, Any]) -> RiskAssessment:
    stage = shipment["current_stage"]
    carrier = shipment["carrier_id"]
    distance_km = float(shipment["distance_km"])
    remaining_hours = float(shipment["hours_until_eta"])
    hours_since_scan = float(shipment["hours_since_last_scan"])
    pallets = int(shipment.get("pallets", 1))
    is_weekend_ahead = bool(shipment.get("is_weekend_ahead", False))

    ratio_left = STAGE_REMAINING_RATIO.get(stage, 0.5)
    remaining_km = distance_km * ratio_left
    speed = CARRIER_SPEED_KMH.get(carrier, 45.0)
    handling_buffer = 3.0 if stage in ("CREATED", "PICKED_UP") else 1.5

    required_hours = (remaining_km / speed) + handling_buffer
    slack_hours = round(remaining_hours - required_hours, 1)

    score = 10.0
    factors: List[str] = []

    if slack_hours < 0:
        deficit = abs(slack_hours)
        score += min(50.0, 22.0 + deficit * 2.5)
        factors.append(f"ETA_DEFICIT_{deficit}H")
    elif slack_hours < 4.0:
        score += 18.0
        factors.append(f"TIGHT_BUFFER_{slack_hours}H")

    if stage == "CREATED" and hours_since_scan > 12:
        score += 22.0
        factors.append(f"PICKUP_OVERDUE_{int(hours_since_scan)}H")
    elif hours_since_scan > 18:
        score += 20.0
        factors.append(f"HUB_STAGNATION_{int(hours_since_scan)}H")

    reliability = CARRIER_BASE_RELIABILITY.get(carrier, 0.85)
    if reliability < 0.86 and distance_km > 700:
        score += 12.0
        factors.append("LONG_HAUL_CARRIER_FRICTION")

    if pallets >= 5:
        score += 8.0
        factors.append(f"HEAVY_FREIGHT_{pallets}_PALLETS")

    if is_weekend_ahead and slack_hours < 8.0:
        score += 10.0
        factors.append("WEEKEND_CUTOFF_RISK")

    final_score = int(min(100, max(0, round(score))))
    est_delay = round(max(0.0, -slack_hours), 1)

    if final_score >= 75:
        status = "CRITICAL"
    elif final_score >= 50:
        status = "AT_RISK"
    else:
        status = "NORMAL"

    if not factors:
        factors.append("ON_SCHEDULE")

    return RiskAssessment(
        shipment_id=shipment["shipment_id"],
        risk_score=final_score,
        status=status,
        estimated_delay_hours=est_delay,
        slack_hours=slack_hours,
        risk_factors=factors,
    )
