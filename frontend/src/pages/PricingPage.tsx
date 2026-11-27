import React from 'react';
import { Link } from 'react-router-dom';
import { AlertCircle, ArrowLeft, ArrowRight, Check, HeartPulse } from 'lucide-react';

interface PricingTier {
  id: string;
  name: string;
  price: string;
  period: string;
  description: string;
  highlighted?: boolean;
  features: string[];
  ctaLabel: string;
  ctaTo: string;
}

const PRICING_TIERS: PricingTier[] = [
  {
    id: 'starter',
    name: 'Starter',
    price: '$49',
    period: '/mo',
    description: 'For small clinics and pilot clinical AI teams.',
    features: [
      'Up to 10 clinical staff seats',
      '500 active patient records',
      '10,000 AI triage & summary calls/mo',
      'Standard Care Companion portal',
      'Email support',
    ],
    ctaLabel: 'Select Starter',
    ctaTo: '/register?plan=starter',
  },
  {
    id: 'professional',
    name: 'Professional',
    price: '$199',
    period: '/mo',
    description: 'For growing hospitals requiring predictive intelligence & FHIR.',
    highlighted: true,
    features: [
      'Up to 100 clinical staff seats',
      '10,000 active patient records',
      '100,000 AI calls/mo + Predictive Intelligence',
      'FHIR R4 Interoperability Control Plane',
      'Custom tenant branding & priority support',
    ],
    ctaLabel: 'Select Professional',
    ctaTo: '/register?plan=professional',
  },
  {
    id: 'enterprise',
    name: 'Enterprise',
    price: 'Contact Us',
    period: '',
    description: 'For multi-hospital networks with custom governance & SLAs.',
    features: [
      'Unlimited clinical staff & patient records',
      'Dedicated AI model governance & capacity studio',
      'Custom SSO / SAML & BAA compliance',
      '99.99% uptime SLA & 24/7 command support',
      'Dedicated solutions architect',
    ],
    ctaLabel: 'Contact Sales',
    ctaTo: '/register?plan=enterprise',
  },
];

export const PricingPage: React.FC = () => {
  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] flex flex-col">
      {/* Header */}
      <header className="border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/95 backdrop-blur-md sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <Link
            to="/"
            className="inline-flex items-center gap-2 text-[var(--text-secondary)] hover:text-[var(--text-primary)] text-sm font-medium transition-colors"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            <span>Back to Home</span>
          </Link>

          <div className="flex items-center gap-2">
            <HeartPulse className="w-5 h-5 text-tealbrand-600" aria-hidden="true" />
            <span className="font-semibold text-[var(--text-primary)]">MediVora AI Pricing</span>
          </div>

          <Link
            to="/register"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-tealbrand-600 hover:bg-tealbrand-700 text-white text-sm font-medium transition-colors shadow-xs"
          >
            Register Tenant
          </Link>
        </div>
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-12 sm:py-16 space-y-10">
        {/* Disclaimer Banner */}
        <div className="max-w-3xl mx-auto rounded-xl bg-[var(--status-warning-bg)] border border-amber-500/30 p-4 flex items-start gap-3 text-sm text-[var(--text-primary)]">
          <AlertCircle className="w-5 h-5 text-[var(--status-warning)] shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <span className="font-semibold">Demonstration Pricing Disclaimer:</span>{' '}
            <span className="text-[var(--text-secondary)]">
              All plans, quotas, and prices shown on this page are for{' '}
              <span className="underline">synthetic demonstration purposes only</span>. No real
              payments or subscriptions are processed.
            </span>
          </div>
        </div>

        {/* Title */}
        <div className="text-center max-w-2xl mx-auto space-y-3">
          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight text-navy-900 dark:text-white">
            Transparent SaaS Plans for Every Care Organization
          </h1>
          <p className="text-[var(--text-secondary)] text-sm sm:text-base">
            Provision an isolated multi-tenant MediVora AI workspace in minutes and scale as your
            clinical operations grow.
          </p>
        </div>

        {/* Stripe-Inspired 3-Tier Subscription Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 items-stretch">
          {PRICING_TIERS.map((tier) => (
            <div
              key={tier.id}
              className={`rounded-xl p-6 sm:p-8 flex flex-col justify-between border bg-[var(--bg-surface)] transition-all ${
                tier.highlighted
                  ? 'border-2 border-tealbrand-600 shadow-lg ring-1 ring-tealbrand-600/15'
                  : 'border-[var(--border-subtle)] shadow-[var(--shadow-card)]'
              }`}
            >
              <div className="space-y-5">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-lg font-semibold text-[var(--text-primary)]">{tier.name}</h2>
                  {tier.highlighted && (
                    <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-tealbrand-50 text-tealbrand-700 border border-tealbrand-600/25 dark:bg-tealbrand-600/15 dark:text-teal-300">
                      Most Popular
                    </span>
                  )}
                </div>

                <div className="flex items-baseline gap-1">
                  <span className="text-4xl font-bold tracking-tight text-[var(--text-primary)] tabular-nums">
                    {tier.price}
                  </span>
                  {tier.period && (
                    <span className="text-[var(--text-muted)] text-sm">{tier.period}</span>
                  )}
                </div>

                <p className="text-sm text-[var(--text-secondary)]">{tier.description}</p>

                <ul className="space-y-3 pt-4 border-t border-[var(--border-subtle)]">
                  {tier.features.map((feat) => (
                    <li
                      key={feat}
                      className="flex items-start gap-2.5 text-sm text-[var(--text-secondary)]"
                    >
                      <Check
                        className="w-4 h-4 text-tealbrand-600 shrink-0 mt-0.5"
                        aria-hidden="true"
                      />
                      <span>{feat}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <Link
                to={tier.ctaTo}
                className={`mt-8 w-full min-h-[44px] inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-lg font-semibold text-sm transition-colors ${
                  tier.highlighted
                    ? 'bg-tealbrand-600 hover:bg-tealbrand-700 text-white shadow-xs'
                    : 'bg-navy-900 hover:bg-navy-800 text-white dark:bg-[var(--bg-subtle)] dark:hover:bg-[var(--border-strong)] dark:text-[var(--text-primary)]'
                }`}
              >
                {tier.ctaLabel}
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Link>
            </div>
          ))}
        </div>
      </main>
    </div>
  );
};

export default PricingPage;
