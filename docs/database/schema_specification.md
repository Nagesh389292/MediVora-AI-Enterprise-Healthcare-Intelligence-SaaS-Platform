# MediVora AI — Database Schema Specification

## 1. Relational Integrity & Multi-Tenancy
* Every tenant entity is partitioned by `organization_id`.
* Primary keys use standard UUIDv4 strings for universal portability and collision avoidance across distributed health networks.
* Audit events are strictly append-only, capturing user identity, IP address, action, and JSON payload.

## 2. Entities & Cardinalities
* `organizations (1) ── (N) users`
* `organizations (1) ── (N) patients`
* `patients (1) ── (N) allergies`
* `patients (1) ── (N) vital_signs`
* `patients (1) ── (N) encounters`
* `encounters (1) ── (1) clinical_notes`
* `encounters (1) ── (N) lab_orders (1) ── (N) lab_results`
* `encounters (1) ── (N) prescriptions (1) ── (N) prescription_items`
* `patients (1) ── (N) inference_records`
* `organizations (1) ── (N) audit_logs`

