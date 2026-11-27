import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  CheckCircle2,
  ClipboardCheck,
  CreditCard,
  HeartPulse,
  Loader2,
  UserCheck,
} from 'lucide-react';

interface SaasPlan {
  id: string;
  name: string;
  price_monthly: number;
  max_users: number;
  max_patients: number;
}

interface RegisterResponse {
  tenant_id: string;
  organization_name: string;
  slug: string;
  plan_id: string;
  status: string;
}

const FALLBACK_PLANS: SaasPlan[] = [
  { id: 'starter', name: 'Starter', price_monthly: 49, max_users: 10, max_patients: 500 },
  {
    id: 'professional',
    name: 'Professional',
    price_monthly: 199,
    max_users: 100,
    max_patients: 10000,
  },
  { id: 'enterprise', name: 'Enterprise', price_monthly: 0, max_users: 9999, max_patients: 999999 },
];

const SLUG_REGEX = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export const OnboardingWizardPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const initialPlan = searchParams.get('plan') ?? 'professional';

  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [plans, setPlans] = useState<SaasPlan[]>(FALLBACK_PLANS);
  const [loadingPlans, setLoadingPlans] = useState<boolean>(true);

  const [organizationName, setOrganizationName] = useState<string>('');
  const [slug, setSlug] = useState<string>('');
  const [adminName, setAdminName] = useState<string>('');
  const [adminEmail, setAdminEmail] = useState<string>('');
  const [selectedPlan, setSelectedPlan] = useState<string>(initialPlan);

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RegisterResponse | null>(null);

  useEffect(() => {
    let active = true;
    const fetchPlans = async () => {
      try {
        const res = await fetch('/api/v1/saas/plans');
        if (res.ok) {
          const data: unknown = await res.json();
          if (active && Array.isArray(data) && data.length > 0) {
            setPlans(data as SaasPlan[]);
          }
        }
      } catch {
        // Use fallback plans in synthetic demo mode
      } finally {
        if (active) setLoadingPlans(false);
      }
    };
    void fetchPlans();
    return () => {
      active = false;
    };
  }, []);

  const handleOrgNameChange = (value: string) => {
    setOrganizationName(value);
    const generatedSlug = value
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-|-$/g, '');
    setSlug(generatedSlug);
    if (fieldErrors.organizationName || fieldErrors.slug) {
      setFieldErrors((prev) => ({ ...prev, organizationName: '', slug: '' }));
    }
  };

  const validateStep1 = (): boolean => {
    const errs: Record<string, string> = {};
    if (!organizationName.trim()) {
      errs.organizationName = 'Organization name is required.';
    }
    if (!slug.trim()) {
      errs.slug = 'Workspace slug is required.';
    } else if (!SLUG_REGEX.test(slug.trim())) {
      errs.slug = 'Use lowercase letters, numbers, and hyphens only.';
    }
    setFieldErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const validateStep2 = (): boolean => {
    const errs: Record<string, string> = {};
    if (!adminName.trim()) {
      errs.adminName = 'Administrator full name is required.';
    }
    if (!adminEmail.trim()) {
      errs.adminEmail = 'Administrator email is required.';
    } else if (!EMAIL_REGEX.test(adminEmail.trim())) {
      errs.adminEmail = 'Enter a valid email address.';
    }
    setFieldErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || result) return;
    if (!validateStep1() || !validateStep2()) return;

    setSubmitting(true);
    setError(null);

    try {
      const res = await fetch('/api/v1/saas/tenants/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          organization_name: organizationName.trim(),
          slug: slug.trim(),
          admin_email: adminEmail.trim(),
          admin_name: adminName.trim(),
          plan_id: selectedPlan,
        }),
      });

      if (!res.ok) {
        const errBody = await res.text();
        throw new Error(errBody || `Registration failed (${res.status})`);
      }

      const data = (await res.json()) as RegisterResponse;
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to complete tenant registration.');
    } finally {
      setSubmitting(false);
    }
  };

  const activePlanObj = plans.find((p) => p.id === selectedPlan) || plans[0];

  const wizardSteps = [
    { num: 1, label: 'Organization', icon: Building2 },
    { num: 2, label: 'Administrator', icon: UserCheck },
    { num: 3, label: 'Plan', icon: CreditCard },
    { num: 4, label: 'Review', icon: ClipboardCheck },
  ];

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] flex flex-col">
      <header className="border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 sm:px-6 h-16 flex items-center justify-between">
        <Link
          to="/"
          className="inline-flex items-center gap-2 text-sm font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
        >
          <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          <span>Back to Home</span>
        </Link>
        <div className="flex items-center gap-2">
          <HeartPulse className="w-4.5 h-4.5 text-tealbrand-600" aria-hidden="true" />
          <span className="text-sm font-semibold text-[var(--text-primary)] hidden sm:inline">
            MediVora Onboarding
          </span>
        </div>
        <span className="text-[11px] font-semibold px-2.5 py-1 rounded-full bg-[var(--status-warning-bg)] text-[var(--status-warning)] border border-amber-500/30">
          SYNTHETIC DEMO
        </span>
      </header>

      <main className="flex-1 max-w-2xl w-full mx-auto px-4 py-10 sm:py-12 space-y-8">
        <div className="text-center space-y-2">
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-navy-900 dark:text-white">
            Hospital Tenant Onboarding Wizard
          </h1>
          <p className="text-sm text-[var(--text-secondary)]">
            Provision your isolated MediVora AI clinical workspace in 4 guided steps.
          </p>
        </div>

        {/* 4-Step Progress Stepper */}
        <nav aria-label="Onboarding steps" className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
          {wizardSteps.map((item) => {
            const Icon = item.icon;
            const completed = Boolean(result) || step > item.num;
            const current = !result && step === item.num;
            return (
              <div
                key={item.num}
                aria-current={current ? 'step' : undefined}
                className={`flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg border text-xs font-medium transition-colors ${
                  current
                    ? 'bg-tealbrand-600 text-white border-tealbrand-600 font-semibold'
                    : completed
                      ? 'bg-tealbrand-50 dark:bg-tealbrand-600/15 border-tealbrand-600/30 text-tealbrand-700 dark:text-teal-300'
                      : 'bg-[var(--bg-surface)] border-[var(--border-subtle)] text-[var(--text-muted)]'
                }`}
              >
                <Icon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>
                  {item.num}. {item.label}
                </span>
              </div>
            );
          })}
        </nav>

        {error && (
          <div
            role="alert"
            className="p-4 rounded-xl bg-[var(--status-critical-bg)] border border-rose-500/30 text-[var(--status-critical)] text-sm"
          >
            {error}
          </div>
        )}

        {/* Provisioned Success Confirmation */}
        {result ? (
          <div className="rounded-xl bg-[var(--bg-surface)] border border-emerald-500/40 p-8 text-center space-y-5 shadow-[var(--shadow-card)]">
            <CheckCircle2 className="w-12 h-12 text-emerald-600 mx-auto" aria-hidden="true" />
            <div className="space-y-1">
              <h2 className="text-2xl font-bold text-[var(--text-primary)]">
                Tenant Workspace Provisioned
              </h2>
              <p className="text-sm text-[var(--text-secondary)]">
                Your synthetic demonstration workspace is active and isolated.
              </p>
            </div>
            <div className="rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-subtle)] p-4 text-left text-xs space-y-2 text-[var(--text-secondary)]">
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Tenant ID:</span>
                <span className="font-mono font-semibold text-[var(--text-primary)]">
                  {result.tenant_id}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Organization:</span>
                <span className="font-semibold text-[var(--text-primary)]">
                  {result.organization_name}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Slug:</span>
                <span className="font-mono text-[var(--text-primary)]">{result.slug}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Status:</span>
                <span className="font-semibold text-emerald-600 uppercase">{result.status}</span>
              </div>
            </div>
            <div className="pt-2">
              <Link
                to="/login"
                className="min-h-[44px] inline-flex items-center gap-2 px-6 py-2.5 rounded-lg bg-tealbrand-600 hover:bg-tealbrand-700 text-white text-sm font-semibold transition-colors"
              >
                Proceed to Sign In
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Link>
            </div>
          </div>
        ) : (
          <div className="rounded-xl bg-[var(--bg-surface)] border border-[var(--border-subtle)] p-6 sm:p-8 shadow-[var(--shadow-card)]">
            {/* Step 1: Organization */}
            {step === 1 && (
              <div className="space-y-5">
                <div>
                  <h2 className="text-lg font-semibold text-[var(--text-primary)]">
                    1. Organization Details
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    Define the hospital or clinic identity for your isolated workspace.
                  </p>
                </div>

                <div className="space-y-4">
                  <div className="space-y-1.5">
                    <label
                      htmlFor="onboard-org-name"
                      className="block text-xs font-semibold text-[var(--text-primary)]"
                    >
                      Hospital / Clinic Name <span className="text-rose-500">*</span>
                    </label>
                    <input
                      id="onboard-org-name"
                      type="text"
                      required
                      value={organizationName}
                      onChange={(e) => handleOrgNameChange(e.target.value)}
                      placeholder="e.g. Mercy General Hospital"
                      className="w-full h-10 px-3.5 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-primary)] text-sm focus:outline-none focus:border-tealbrand-600 focus:ring-2 focus:ring-tealbrand-600/20"
                    />
                    {fieldErrors.organizationName && (
                      <p role="alert" className="text-xs text-[var(--status-critical)]">
                        {fieldErrors.organizationName}
                      </p>
                    )}
                  </div>

                  <div className="space-y-1.5">
                    <label
                      htmlFor="onboard-slug"
                      className="block text-xs font-semibold text-[var(--text-primary)]"
                    >
                      Workspace Slug <span className="text-rose-500">*</span>
                    </label>
                    <input
                      id="onboard-slug"
                      type="text"
                      required
                      value={slug}
                      onChange={(e) => {
                        setSlug(e.target.value);
                        setFieldErrors((prev) => ({ ...prev, slug: '' }));
                      }}
                      placeholder="mercy-general"
                      className="w-full h-10 px-3.5 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-primary)] text-sm font-mono focus:outline-none focus:border-tealbrand-600 focus:ring-2 focus:ring-tealbrand-600/20"
                    />
                    {fieldErrors.slug ? (
                      <p role="alert" className="text-xs text-[var(--status-critical)]">
                        {fieldErrors.slug}
                      </p>
                    ) : (
                      <p className="text-xs text-[var(--text-muted)]">
                        Lowercase URL identifier used for multi-tenant routing.
                      </p>
                    )}
                  </div>
                </div>

                <div className="flex justify-end pt-2">
                  <button
                    type="button"
                    disabled={!organizationName.trim() || !slug.trim()}
                    onClick={() => {
                      if (validateStep1()) setStep(2);
                    }}
                    className="min-h-[44px] inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-tealbrand-600 hover:bg-tealbrand-700 disabled:opacity-50 text-white text-sm font-semibold transition-colors"
                  >
                    Continue
                    <ArrowRight className="w-4 h-4" aria-hidden="true" />
                  </button>
                </div>
              </div>
            )}

            {/* Step 2: Administrator */}
            {step === 2 && (
              <div className="space-y-5">
                <div>
                  <h2 className="text-lg font-semibold text-[var(--text-primary)]">
                    2. Primary Administrator
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    Step 2 — Assign the initial clinical or IT administrator account for{' '}
                    <strong>{organizationName}</strong>.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="space-y-1.5">
                    <label
                      htmlFor="onboard-admin-name"
                      className="block text-xs font-semibold text-[var(--text-primary)]"
                    >
                      Admin Full Name <span className="text-rose-500">*</span>
                    </label>
                    <input
                      id="onboard-admin-name"
                      type="text"
                      required
                      value={adminName}
                      onChange={(e) => {
                        setAdminName(e.target.value);
                        setFieldErrors((prev) => ({ ...prev, adminName: '' }));
                      }}
                      placeholder="Dr. Elena Vance"
                      className="w-full h-10 px-3.5 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-primary)] text-sm focus:outline-none focus:border-tealbrand-600 focus:ring-2 focus:ring-tealbrand-600/20"
                    />
                    {fieldErrors.adminName && (
                      <p role="alert" className="text-xs text-[var(--status-critical)]">
                        {fieldErrors.adminName}
                      </p>
                    )}
                  </div>

                  <div className="space-y-1.5">
                    <label
                      htmlFor="onboard-admin-email"
                      className="block text-xs font-semibold text-[var(--text-primary)]"
                    >
                      Admin Email <span className="text-rose-500">*</span>
                    </label>
                    <input
                      id="onboard-admin-email"
                      type="email"
                      required
                      value={adminEmail}
                      onChange={(e) => {
                        setAdminEmail(e.target.value);
                        setFieldErrors((prev) => ({ ...prev, adminEmail: '' }));
                      }}
                      placeholder="admin@mercygeneral.org"
                      className="w-full h-10 px-3.5 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-primary)] text-sm focus:outline-none focus:border-tealbrand-600 focus:ring-2 focus:ring-tealbrand-600/20"
                    />
                    {fieldErrors.adminEmail && (
                      <p role="alert" className="text-xs text-[var(--status-critical)]">
                        {fieldErrors.adminEmail}
                      </p>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between pt-2">
                  <button
                    type="button"
                    onClick={() => setStep(1)}
                    className="min-h-[44px] px-4 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] text-[var(--text-primary)] text-sm font-medium"
                  >
                    Back
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (validateStep2()) setStep(3);
                    }}
                    className="min-h-[44px] inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-tealbrand-600 hover:bg-tealbrand-700 text-white text-sm font-semibold transition-colors"
                  >
                    Continue
                    <ArrowRight className="w-4 h-4" aria-hidden="true" />
                  </button>
                </div>
              </div>
            )}

            {/* Step 3: Plan */}
            {step === 3 && (
              <div className="space-y-5">
                <div>
                  <h2 className="text-lg font-semibold text-[var(--text-primary)]">
                    3. Select Demonstration Plan
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    Synthetic quota tier for this sandbox tenant {loadingPlans ? '(Loading...)' : ''}.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  {plans.map((plan) => (
                    <button
                      key={plan.id}
                      type="button"
                      onClick={() => setSelectedPlan(plan.id)}
                      className={`p-4 rounded-xl border text-left transition-all ${
                        selectedPlan === plan.id
                          ? 'bg-tealbrand-50 dark:bg-tealbrand-600/15 border-tealbrand-600 ring-1 ring-tealbrand-600/20'
                          : 'bg-[var(--bg-canvas)] border-[var(--border-subtle)] hover:border-[var(--border-strong)]'
                      }`}
                    >
                      <div className="font-semibold text-sm text-[var(--text-primary)]">
                        {plan.name}
                      </div>
                      <div className="text-base font-bold text-tealbrand-600 dark:text-teal-400 mt-1 tabular-nums">
                        {plan.price_monthly > 0 ? `$${plan.price_monthly}/mo` : 'Custom'}
                      </div>
                      <div className="text-[11px] text-[var(--text-muted)] mt-2 tabular-nums">
                        {plan.max_users} seats · {plan.max_patients.toLocaleString()} patients
                      </div>
                    </button>
                  ))}
                </div>

                <div className="flex items-center justify-between pt-2">
                  <button
                    type="button"
                    onClick={() => setStep(2)}
                    className="min-h-[44px] px-4 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] text-[var(--text-primary)] text-sm font-medium"
                  >
                    Back
                  </button>
                  <button
                    type="button"
                    onClick={() => setStep(4)}
                    className="min-h-[44px] inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-tealbrand-600 hover:bg-tealbrand-700 text-white text-sm font-semibold transition-colors"
                  >
                    Review & Confirm
                    <ArrowRight className="w-4 h-4" aria-hidden="true" />
                  </button>
                </div>
              </div>
            )}

            {/* Step 4: Review & Provision */}
            {step === 4 && (
              <form onSubmit={handleSubmit} className="space-y-5">
                <div>
                  <h2 className="text-lg font-semibold text-[var(--text-primary)]">
                    4. Review & Provision Tenant
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    Verify organization details before provisioning the isolated database scope.
                  </p>
                </div>

                <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-2.5 text-sm">
                  <div className="flex justify-between gap-4">
                    <span className="text-[var(--text-muted)]">Organization</span>
                    <span className="font-semibold text-[var(--text-primary)]">
                      {organizationName}
                    </span>
                  </div>
                  <div className="flex justify-between gap-4">
                    <span className="text-[var(--text-muted)]">Workspace Slug</span>
                    <span className="font-mono text-xs text-[var(--text-primary)]">{slug}</span>
                  </div>
                  <div className="flex justify-between gap-4">
                    <span className="text-[var(--text-muted)]">Administrator</span>
                    <span className="text-[var(--text-primary)]">
                      {adminName} ({adminEmail})
                    </span>
                  </div>
                  <div className="flex justify-between gap-4">
                    <span className="text-[var(--text-muted)]">Selected Plan</span>
                    <span className="font-semibold text-tealbrand-600 dark:text-teal-400">
                      {activePlanObj?.name || selectedPlan}
                    </span>
                  </div>
                </div>

                <div className="flex items-center justify-between pt-2">
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => setStep(3)}
                    className="min-h-[44px] px-4 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] disabled:opacity-50 text-[var(--text-primary)] text-sm font-medium"
                  >
                    Back
                  </button>
                  <button
                    type="submit"
                    disabled={submitting || Boolean(result)}
                    className="min-h-[44px] inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-tealbrand-600 hover:bg-tealbrand-700 disabled:opacity-50 disabled:cursor-not-allowed text-white text-sm font-semibold transition-colors"
                  >
                    {submitting ? (
                      <>
                        <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                        <span>Provisioning...</span>
                      </>
                    ) : (
                      <>
                        <span>Complete Registration</span>
                        <ArrowRight className="w-4 h-4" aria-hidden="true" />
                      </>
                    )}
                  </button>
                </div>
              </form>
            )}
          </div>
        )}
      </main>
    </div>
  );
};

export default OnboardingWizardPage;
