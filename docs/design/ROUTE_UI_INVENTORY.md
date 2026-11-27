# MediVora AI — Route-by-Route UI Audit & Inventory (UI Phase 1)

**Audited Baseline:** `v1.7.0-local.1` (`frontend/src/App.tsx`, `tailwind.config.js`, `index.css`, `Header.tsx`, `Sidebar.tsx`, and `27` routes)  
**Before Screenshots:** `docs/portfolio/screenshots/01_landing_page.png` through `10_saas_super_admin.png`

---

## 1. Visual & Architectural Findings (Audit Summary)

1. **Brand Color Fragmentation:** `tailwind.config.js` and existing components (`Header.tsx`, `Sidebar.tsx`, `LoginPage.tsx`, `LandingPage.tsx`) rely heavily on bright purple/indigo gradients (`purple-600`, `purple-700`, `indigo-600`, `rounded-3xl` cards), creating an "AI demo template" feel rather than restrained enterprise healthcare precision (`#0F172A` Midnight Navy, `#0D9488` Clinical Teal, `#2563EB` Intelligence Blue).
2. **Hardcoded / Legacy Identity Strings in Shell:** `Header.tsx` currently hardcodes `"Apollo Hospital Systems"` instead of reading the active authenticated tenant/organization context from `AuthContext`/branding API; `LoginPage.tsx` still defaults email/password inputs to legacy dev credentials (`dr.sharma@medivora.ai`).
3. **Public vs. Workspace Surface Contrast:** `LandingPage.tsx` uses dark `bg-slate-950` with purple radial glows while `DashboardLayout.tsx` uses light `#F8FAFC` without a cohesive shared light/dark design token layer (`tokens.css` / `themes.css`).
4. **Inconsistent Primitive Reuse:** Only `Badge.tsx` and `Modal.tsx` exist in `components/common/`; buttons, inputs, tables, tabs, empty states, skeletons, and clinical warning banners are styled ad hoc across individual pages, leading to inconsistent border radii (`rounded-lg`, `rounded-xl`, `rounded-2xl`, `rounded-3xl`) and shadows.
5. **Sidebar Hierarchy & SaaS Control Plane Navigation:** `Sidebar.tsx` mixes clinical navigation (`Patient Directory`, `Diagnostics`) with Phase badges (`Phase 3`, `Phase 5`, `Phase 4B`, `Phase 6E`) and omits clean grouped navigation sections (`WORKSPACE`, `INTELLIGENCE`, `MANAGEMENT`, `SAAS CONTROL PLANE`) plus collapsible desktop rail (`248px` ↔ `72px`).
6. **Dark Mode Absence:** No CSS custom property theming exists (`themes.css`), preventing coherent dark mode support without brittle per-component `dark:` overrides.

---

## 2. Complete Route Inventory (`27` Routes in `App.tsx`)

| Route | Component | Audience / Roles | Current Visual Issues Identified | Before Screenshot |
|---|---|---|---|---|
| `/` | `LandingPage` | Public | Purple hero gradients, dark-only surface, lacks structured capability/architecture/evidence sections | `01_landing_page.png` |
| `/pricing` | `PricingPage` | Public | Standalone styling decoupled from shared design tokens | `02_pricing_page.png` |
| `/register` | `OnboardingWizardPage` | Public | Needs clean 4-step indicator (`Organization`, `Administrator`, `Plan`, `Review`) & accessible inline validation | — |
| `/login` | `LoginPage` | Public | Purple gradient backdrop, `rounded-3xl`, hardcoded legacy email/password defaults | — |
| `/dashboard` | `DashboardPage` | All authenticated | Ad-hoc KPI cards, purple accents, lacks unified `PageHeader` / `MetricCard` | — |
| `/patients` | `PatientDirectoryPage` | Clinical & Admin | Inline table markup without standardized `DataTable`, filter bar, or skeleton loader | — |
| `/patients/:id` | `PatientDetailPage` | Clinical & Admin | Needs persistent patient identity header + prominent allergy warning & explicit measurement units | — |
| `/diagnostics` | `DiagnosticsPage` | Clinical & Lab | Ad-hoc table/tab styling | — |
| `/appointments` | `AppointmentsPage` | Clinical & Patient | Inconsistent card padding/spacing | — |
| `/sentinel/operations` | `OperationsCommandCentrePage` | Clinical & Admin | Heavy purple accents alongside 3D telemetry; needs crisp operational KPI hierarchy & 2D/3D toggle | `03_sentinel_command_center.png` |
| `/my-journey` | `PatientJourneyPage` | All | Timeline styling not tokenized | — |
| `/portal`, `/care-companion/patient` | `PatientPortalPage` | Patient, Admin | Needs calmer consumer typography, 44–48px touch targets, reduced jargon | — |
| `/caregiver`, `/care-companion/caregiver` | `CaregiverPortalPage` | Caregiver, Admin | Needs clearer delegation/consent cards & larger controls | — |
| `/analytics` | `AnalyticsPage` | Clinical & Admin | Overlaps semantically with Predictive AI; needs consistent chart containers | — |
| `/settings` | `SettingsPage` | Clinical & Admin | Audit log table needs unified `DataTable` & filter styling | — |
| `/care-companion` | `CareCompanionDashboardPage` | Clinical & Admin | Purple badge accents; needs unified governance summary cards | `05_care_companion_governance.png` |
| `/care-companion/instructions` | `PatientInstructionManagementPage` | Clinical & Admin | Form inputs lack unified primitive wrapper | — |
| `/care-companion/approvals` | `ClinicalApprovalWorkflowPage` | Clinical & Admin | Approval queue actions need explicit status badges | — |
| `/care-companion/translations` | `TranslationGovernancePage` | Clinical & Admin | Table & status inconsistencies | — |
| `/care-companion/emergency-profile` | `EmergencyProfileAdminPage` | Clinical & Admin | Needs clear clinical safety alert hierarchy | — |
| `/predictive-intelligence` | `PredictiveIntelligencePage` | Clinical & Admin | Needs restrained clinical-grade risk cards, signed SHAP explainability clarity, prominent abstention/review states | `04_predictive_intelligence_governance.png` |
| `/capacity-planning` | `WorkforceCapacityStudioPage` | Clinical & Admin | Scenario controls & comparison charts need analytical studio layout | `06_workforce_intelligence.png` |
| `/interoperability` | `InteroperabilityPage` | Clinical & Admin | Needs crisp integration console tabs, monospace JSON viewer, DLQ replay clarity, explicit ABDM synthetic notice | `07_interoperability_hub.png` |
| `/admin`, `/admin/operations` | `SystemOperationsPage` | Admin | Needs clear telemetry cards distinguishing unavailable telemetry from zero values | `08_system_operations.png` |
| `/saas/admin` | `SuperAdminDashboardPage` | Platform Super Admin | Needs distinct control-plane visual identity & tenant lifecycle badges | `10_saas_super_admin.png` |
| `/saas/billing` | `SubscriptionBillingPage` | Org Admin | Needs Stripe-grade plan card & invoice table clarity | `09_saas_subscription_billing.png` |
| `/saas/usage` | `UsageDashboardPage` | Org Admin | Quota bars need semantic warning thresholds | — |
| `/saas/branding` | `TenantBrandingPage` | Org Admin | Needs live workspace header preview using design tokens | — |
| `/saas/support` | `SupportTicketsPage` | Org Admin, Super Admin | Ticket table & priority badges need standardization | — |
