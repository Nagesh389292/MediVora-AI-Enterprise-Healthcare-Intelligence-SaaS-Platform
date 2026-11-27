# MediVora AI — System Architecture Specification

## 1. Architectural Philosophy
MediVora AI is structured as a **Modular Monolith**. Rather than fragmenting the domain across microservices prematurely, all domains live within a unified codebase while maintaining strict isolation through domain interfaces, service layers, and schema segregation.

## 2. Bounded Contexts
1. **Identity & Access Management:** User authentication, role-based authorization, Argon2id hashing, and JWT token rotation.
2. **Patient Domain:** Demographics, patient contact info, consent records, and allergy profiles.
3. **Clinical Domain:** Encounters, SOAP notes (Subjective, Objective, Assessment, Plan), and vital signs time-series.
4. **Diagnostics & Laboratory:** Lab test orders, specimen tracking, result entry, reference range analysis, and critical value flags.
5. **Medicine Intelligence:** Standardized drug catalogs, drug-drug interaction detection, allergy contraindications, and digital prescription authorization.
6. **AI Health Insights:** Supervised risk prediction, multiclass disease differential analysis, SHAP feature attributions, and clinician review governance.
7. **Clinical Analytics & Governance:** Department statistics, patient volume forecasting, and append-only audit event logging.

