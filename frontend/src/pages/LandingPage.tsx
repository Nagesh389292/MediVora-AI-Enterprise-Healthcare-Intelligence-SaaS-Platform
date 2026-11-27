import React from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  ArrowRight,
  Building2,
  CheckCircle2,
  Cpu,
  Database,
  HeartPulse,
  Lock,
  Network,
  ShieldCheck,
  Stethoscope,
  Users,
} from 'lucide-react';

export const LandingPage: React.FC = () => {
  const capabilities = [
    {
      icon: Cpu,
      title: 'Clinical AI & Predictive Intelligence',
      tag: 'Calibrated ML',
      description:
        'Real-time patient risk stratification, readmission forecasting, and drift-monitored model governance.',
      span: 'lg:col-span-2',
    },
    {
      icon: Building2,
      title: 'Multi-Tenant Hospital Isolation',
      tag: 'PostgreSQL RLS',
      description:
        'Dedicated tenant workspaces with organization-scoped branding, RBAC enforcement, and strict row-level boundaries.',
      span: 'lg:col-span-1',
    },
    {
      icon: Network,
      title: 'FHIR R4 & HL7 v2 Interoperability',
      tag: 'Standards Ready',
      description:
        'Standards-based clinical data exchange, terminology mapping, and dead-letter replay telemetry.',
      span: 'lg:col-span-1',
    },
    {
      icon: Users,
      title: 'Care Companion & Family Portals',
      tag: 'Patient Safety',
      description:
        'Multilingual post-discharge instructions, teach-back comprehension checks, and fail-closed caregiver delegation.',
      span: 'lg:col-span-2',
    },
    {
      icon: Activity,
      title: '300-Bed Operations Command Centre',
      tag: 'Live Telemetry',
      description:
        'Simulated ward capacity, surgical readiness checklists, discharge pipelines, and bottleneck resolution queues.',
      span: 'lg:col-span-2',
    },
    {
      icon: Lock,
      title: 'Enterprise Security & Audit Trails',
      tag: 'Zero-Trust RBAC',
      description:
        'HIPAA-aligned architecture with immutable audit trails, JWT session validation, and zero silent fallbacks.',
      span: 'lg:col-span-1',
    },
  ];

  const solutions = [
    {
      role: 'Physicians & Specialists',
      icon: Stethoscope,
      points: [
        'Longitudinal EHR charts with structured SOAP documentation',
        'Allergy reconciliation safety gates and STAT lab ordering',
        'Explainable deterioration risk scores with clinician override',
      ],
    },
    {
      role: 'Hospital Operations & Admin',
      icon: Building2,
      points: [
        '300-bed department capacity matrix and turnover tracking',
        'OR readiness verification and discharge bottleneck alerts',
        'Multi-tenant SaaS billing, usage metering, and SLA support',
      ],
    },
    {
      role: 'Patients & Caregivers',
      icon: HeartPulse,
      points: [
        'Plain-language recovery instructions and teach-back check-ins',
        'One-tap medication dose logging with caregiver attribution',
        'Consent-gated family access with immediate fail-closed revocation',
      ],
    },
  ];

  const validationMetrics = [
    { label: 'Backend Tests Passing', value: '297' },
    { label: 'Backend Code Coverage', value: '91.58%' },
    { label: 'Playwright Browser Tests', value: '50' },
    { label: 'Simulated Hospital Beds', value: '300' },
  ];

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] flex flex-col">
      {/* Top Navigation */}
      <header className="border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/95 backdrop-blur-md sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <Link to="/" className="flex items-center gap-2.5 shrink-0">
            <div className="w-9 h-9 rounded-lg bg-navy-900 flex items-center justify-center border border-tealbrand-600/30">
              <HeartPulse className="w-5 h-5 text-teal-400" aria-hidden="true" />
            </div>
            <div className="flex items-center gap-2">
              <span className="text-base font-bold tracking-tight text-[var(--text-primary)]">
                MediVora AI
              </span>
              <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[var(--status-warning-bg)] text-[var(--status-warning)] border border-amber-500/30">
                SYNTHETIC DEMO
              </span>
            </div>
          </Link>

          <nav aria-label="Public navigation" className="flex items-center gap-3 sm:gap-6 text-sm">
            <a
              href="#platform"
              className="hidden md:inline-block text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors font-medium"
            >
              Platform
            </a>
            <a
              href="#solutions"
              className="hidden md:inline-block text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors font-medium"
            >
              Solutions
            </a>
            <Link
              to="/pricing"
              className="text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors font-medium"
            >
              Pricing
            </Link>
            <Link
              to="/login"
              className="text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors font-medium"
            >
              Sign In
            </Link>
            <Link
              to="/login"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-tealbrand-600 hover:bg-tealbrand-700 text-white font-medium text-xs sm:text-sm transition-colors shadow-xs"
            >
              Explore Live Demo
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </Link>
          </nav>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1">
        {/* Hero Section */}
        <section className="relative overflow-hidden border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] py-16 sm:py-24">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 text-center space-y-8">
            <div className="inline-flex flex-wrap items-center justify-center gap-2 px-3 py-1 rounded-full bg-[var(--status-warning-bg)] border border-amber-500/30 text-[var(--status-warning)] text-xs font-semibold">
              <span>SYNTHETIC VALIDATION ENVIRONMENT</span>
              <span className="opacity-50" aria-hidden="true">
                •
              </span>
              <span className="font-normal text-[var(--text-secondary)]">
                No real PHI, live EHR links, or payment processing
              </span>
            </div>

            <div className="space-y-4 max-w-4xl mx-auto">
              <h1 className="text-4xl sm:text-5xl lg:text-6xl font-bold tracking-tight text-navy-900 dark:text-white leading-[1.12]">
                Governed Clinical Intelligence for{' '}
                <span className="text-tealbrand-600 dark:text-teal-400">
                  Modern Health Systems
                </span>
              </h1>
              <p className="max-w-2xl mx-auto text-base sm:text-lg text-[var(--text-secondary)] leading-relaxed">
                Unify hospital operations, predictive risk governance, FHIR R4 interoperability, and
                patient-centered recovery portals in a single multi-tenant clinical SaaS platform.
              </p>
            </div>

            <div className="flex flex-col sm:flex-row items-center justify-center gap-3.5 pt-2">
              <Link
                to="/register"
                className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 px-6 py-3 rounded-lg bg-tealbrand-600 hover:bg-tealbrand-700 text-white font-semibold text-sm shadow-xs transition-colors"
              >
                Start Tenant Onboarding
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Link>
              <Link
                to="/pricing"
                className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 px-6 py-3 rounded-lg bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] border border-[var(--border-strong)] text-[var(--text-primary)] font-semibold text-sm transition-colors"
              >
                View Demonstration Pricing
              </Link>
            </div>

            {/* Verified Synthetic Validation Metrics */}
            <div className="pt-8">
              <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-5 sm:p-6 max-w-4xl mx-auto">
                <div className="flex items-center justify-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-4">
                  <ShieldCheck className="w-3.5 h-3.5 text-tealbrand-600" aria-hidden="true" />
                  <span>Synthetic Validation Environment Benchmarks</span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 divide-y sm:divide-y-0 sm:divide-x divide-[var(--border-subtle)]">
                  {validationMetrics.map((metric) => (
                    <div key={metric.label} className="px-3 pt-2 sm:pt-0 text-center">
                      <div className="text-2xl sm:text-3xl font-bold text-navy-900 dark:text-white tabular-nums">
                        {metric.value}
                      </div>
                      <div className="text-xs text-[var(--text-secondary)] mt-1">
                        {metric.label}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Platform Capabilities Bento */}
        <section id="platform" className="py-16 sm:py-20">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl mb-10 space-y-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-tealbrand-600 dark:text-teal-400">
                Platform Capabilities
              </span>
              <h2 className="text-2xl sm:text-3xl font-bold text-[var(--text-primary)] tracking-tight">
                One Clinical Control Plane Across Care & Operations
              </h2>
              <p className="text-sm text-[var(--text-secondary)]">
                Built with strict tenant isolation, human-in-the-loop clinical safeguards, and
                calibrated operational telemetry.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {capabilities.map((item) => {
                const Icon = item.icon;
                return (
                  <div
                    key={item.title}
                    className={`${item.span} rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-[var(--shadow-card)] hover:border-tealbrand-600/40 transition-colors space-y-3`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="w-10 h-10 rounded-lg bg-tealbrand-50 dark:bg-tealbrand-600/15 border border-tealbrand-600/20 flex items-center justify-center text-tealbrand-600 dark:text-teal-300">
                        <Icon className="w-5 h-5" aria-hidden="true" />
                      </div>
                      <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-[var(--bg-subtle)] text-[var(--text-secondary)] border border-[var(--border-subtle)]">
                        {item.tag}
                      </span>
                    </div>
                    <h3 className="text-base font-semibold text-[var(--text-primary)]">
                      {item.title}
                    </h3>
                    <p className="text-sm text-[var(--text-secondary)] leading-relaxed">
                      {item.description}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* Role-Based Solutions */}
        <section
          id="solutions"
          className="py-16 sm:py-20 border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]"
        >
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl mb-10 space-y-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-intel-600 dark:text-blue-400">
                Role-Based Solutions
              </span>
              <h2 className="text-2xl sm:text-3xl font-bold text-[var(--text-primary)] tracking-tight">
                Tailored Workflows for Every Clinical Stakeholder
              </h2>
              <p className="text-sm text-[var(--text-secondary)]">
                Least-privilege access surfaces exactly what physicians, administrators, patients,
                and caregivers need.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              {solutions.map((sol) => {
                const Icon = sol.icon;
                return (
                  <div
                    key={sol.role}
                    className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-6 space-y-4"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 rounded-lg bg-navy-900 text-white flex items-center justify-center shrink-0">
                        <Icon className="w-5 h-5 text-teal-400" aria-hidden="true" />
                      </div>
                      <h3 className="text-base font-semibold text-[var(--text-primary)]">
                        {sol.role}
                      </h3>
                    </div>
                    <ul className="space-y-2.5 text-sm text-[var(--text-secondary)]">
                      {sol.points.map((pt) => (
                        <li key={pt} className="flex items-start gap-2">
                          <CheckCircle2
                            className="w-4 h-4 text-tealbrand-600 shrink-0 mt-0.5"
                            aria-hidden="true"
                          />
                          <span>{pt}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* AI Governance, Interoperability & Security / RLS */}
        <section className="py-16 sm:py-20 border-t border-[var(--border-subtle)]">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 sm:p-8 space-y-4">
              <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full text-xs font-semibold bg-intel-50 text-intel-700 border border-intel-600/20 dark:bg-intel-600/15 dark:text-blue-300">
                <Network className="w-3.5 h-3.5" aria-hidden="true" />
                <span>AI Governance & Interoperability</span>
              </div>
              <h3 className="text-xl font-bold text-[var(--text-primary)]">
                Auditable ML & Standards-First Exchange
              </h3>
              <p className="text-sm text-[var(--text-secondary)] leading-relaxed">
                Every predictive alert logs calibrated confidence, abstention thresholds, and drift
                metrics alongside FHIR R4 bundles and HL7 v2 dead-letter replay controls.
              </p>
              <div className="grid grid-cols-2 gap-3 pt-2 text-xs">
                <div className="p-3 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-subtle)]">
                  <div className="font-semibold text-[var(--text-primary)]">FHIR R4 & ABDM</div>
                  <div className="text-[var(--text-muted)] mt-0.5">
                    CapabilityStatement & terminology checks
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-subtle)]">
                  <div className="font-semibold text-[var(--text-primary)]">Champion / Challenger</div>
                  <div className="text-[var(--text-muted)] mt-0.5">
                    Controlled model lifecycle promotion
                  </div>
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-[var(--border-subtle)] bg-navy-900 text-white p-6 sm:p-8 space-y-4">
              <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full text-xs font-semibold bg-tealbrand-600/20 text-teal-300 border border-tealbrand-600/40">
                <Database className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Multi-Tenant Security & RLS</span>
              </div>
              <h3 className="text-xl font-bold text-white">
                Row-Level Isolation & Fail-Closed Consent
              </h3>
              <p className="text-sm text-slate-300 leading-relaxed">
                Tenant queries enforce organization-scoped database isolation and server-verified
                RBAC. Caregiver delegations and patient portals fail closed immediately upon consent
                revocation.
              </p>
              <div className="flex flex-wrap gap-2 pt-2 text-xs">
                <span className="px-3 py-1 rounded-full bg-white/10 border border-white/15 text-slate-200">
                  PostgreSQL RLS
                </span>
                <span className="px-3 py-1 rounded-full bg-white/10 border border-white/15 text-slate-200">
                  Signed JWT Sessions
                </span>
                <span className="px-3 py-1 rounded-full bg-white/10 border border-white/15 text-slate-200">
                  Immutable Audit Logs
                </span>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] py-8">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-[var(--text-muted)]">
          <div className="flex items-center gap-2 font-medium text-[var(--text-primary)]">
            <HeartPulse className="w-4 h-4 text-tealbrand-600" aria-hidden="true" />
            <span>MediVora AI Clinical SaaS Platform</span>
          </div>
          <p className="text-center sm:text-right">
            SYNTHETIC DEMONSTRATION ONLY • All patient records, beds, metrics, and billing views
            are simulated. Not intended for real clinical diagnosis or payment processing.
          </p>
        </div>
      </footer>
    </div>
  );
};

export default LandingPage;
