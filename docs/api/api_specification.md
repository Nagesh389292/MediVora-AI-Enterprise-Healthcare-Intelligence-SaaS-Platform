# MediVora AI — REST API Specification

## 1. Protocol Standards
* Base URI: `/api/v1`
* Content-Type: `application/json`
* Authentication: `Bearer <JWT_ACCESS_TOKEN>`

## 2. API Response Envelope
```json
{
  "success": true,
  "data": {},
  "error": null,
  "timestamp": "2026-11-11T02:30:00Z"
}
```

## 3. Endpoints by Domain
* `POST /api/v1/auth/login` — Login with credentials (Argon2id verified)
* `GET  /api/v1/auth/me` — Current authenticated user context
* `GET  /api/v1/patients` — List patients with query filtering
* `POST /api/v1/patients` — Register new patient
* `GET  /api/v1/patients/{id}/chart` — Longitudinal clinical chart
* `POST /api/v1/encounters` — Start consultation encounter
* `PUT  /api/v1/encounters/{id}/notes` — Update SOAP notes
* `POST /api/v1/encounters/{id}/vitals` — Record vitals
* `POST /api/v1/labs/orders` — Create laboratory test order
* `PUT  /api/v1/labs/orders/{order_id}/results` — Submit lab results
* `POST /api/v1/medications/check-interactions` — Drug interaction & allergy screen
* `POST /api/v1/prescriptions` — Sign and issue prescription
* `POST /api/v1/ai/risk-assessment` — ML risk assessment & differential
* `PUT  /api/v1/ai/inferences/{id}/feedback` — Clinician validation feedback
* `GET  /api/v1/dashboard/metrics` — Aggregate clinical dashboard KPIs

