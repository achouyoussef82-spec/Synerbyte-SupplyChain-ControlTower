# Synerbyte Logistics — SLA & Carrier Rerouting Rules

## 1. Customer Tiers & SLA Commitments
- **VIP / Express Pallet (TIER_1)**: Maximum tolerated delay is 0h. Any risk score >= 65 requires immediate carrier switch or dedicated express van rerouting, plus proactive email + SMS notification within 30 minutes.
- **Standard B2B (TIER_2)**: Maximum tolerated delay is 12h. Risk score >= 75 triggers hub priority escalation and proactive customer email with updated ETA.
- **Economy / E-commerce (TIER_3)**: Maximum tolerated delay is 24h. Risk score >= 80 triggers automated tracking update email; rerouting only if delay exceeds 36h.

## 2. Carrier Performance & Rerouting Matrix
- **TransEuro Fret (CARRIER_A)**: Strong on domestic France (< 600 km), prone to cross-border hub bottlenecks (Spain/Germany). Fallback: **ChronoPallet Express (CARRIER_EXP)**.
- **LogiSud Cargo (CARRIER_B)**: High reliability on South-North corridors, slow pickup cut-off after 15:00. Fallback: **Veloce Fret (CARRIER_C)**.
- **Veloce Fret (CARRIER_C)**: Fast regional relay, limited capacity for > 4 pallets. Fallback: **ChronoPallet Express (CARRIER_EXP)**.

## 3. Operational Escalation Thresholds
- **CRITICAL (score >= 75)**: Mandatory operator alert + pre-drafted customer apology/new-ETA email + rerouting proposal.
- **AT_RISK (50 <= score < 75)**: Hub monitoring flag + internal operator warning.
- **NORMAL (score < 50)**: Standard automated tracking, no intervention required.
