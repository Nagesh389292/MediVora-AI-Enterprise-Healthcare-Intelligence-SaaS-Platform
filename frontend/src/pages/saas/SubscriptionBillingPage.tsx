import React, { useState } from 'react';
import { AlertCircle, CheckCircle2, CreditCard, Download, Sparkles } from 'lucide-react';

interface InvoiceItem {
  id: string;
  date: string;
  amount: string;
  status: 'Paid' | 'Demo';
  plan: string;
}

const DEMO_INVOICES: InvoiceItem[] = [
  { id: 'INV-2026-11', date: '2026-11-01', amount: '$199.00', status: 'Demo', plan: 'Professional' },
  { id: 'INV-2026-10', date: '2026-10-01', amount: '$199.00', status: 'Demo', plan: 'Professional' },
  { id: 'INV-2026-09', date: '2026-09-01', amount: '$49.00', status: 'Paid', plan: 'Starter' },
];

export const SubscriptionBillingPage: React.FC = () => {
  const [currentPlan, setCurrentPlan] = useState<string>('professional');
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  const handlePlanSwitch = (plan: string) => {
    setCurrentPlan(plan);
    setSavedNotice(`Demonstration plan switched to ${plan.toUpperCase()} (no real charge).`);
  };

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900 dark:text-white">
          Subscription & Billing
        </h1>
        <p className="text-sm text-slate-500">
          Manage your tenant subscription tier and review demonstration invoices.
        </p>
      </div>

      <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-4 flex items-center gap-3 text-amber-800 dark:text-amber-200 text-sm">
        <AlertCircle className="w-5 h-5 text-amber-500 shrink-0" />
        <span>
          <strong>SYNTHETIC DEMONSTRATION:</strong> No real payment methods or live billing
          transactions are processed.
        </span>
      </div>

      {savedNotice && (
        <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/30 p-4 flex items-center gap-3 text-emerald-700 dark:text-emerald-300 text-sm">
          <CheckCircle2 className="w-5 h-5 shrink-0" />
          <span>{savedNotice}</span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <Sparkles className="w-5 h-5 text-teal-600 dark:text-teal-400" />
              <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
                Active Plan: <span className="capitalize">{currentPlan}</span>
              </h2>
            </div>
            <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300">
              Active (Demo)
            </span>
          </div>

          <p className="text-sm text-slate-500">
            Switch between demonstration tiers below to preview quota and feature allocations.
          </p>

          <div className="flex flex-wrap gap-3 pt-2">
            {(['starter', 'professional', 'enterprise'] as const).map((tier) => (
              <button
                key={tier}
                type="button"
                onClick={() => handlePlanSwitch(tier)}
                className={`px-4 py-2 rounded-lg text-sm font-medium capitalize border transition-colors ${
                  currentPlan === tier
                    ? 'bg-teal-600 border-teal-600 text-white'
                    : 'bg-slate-50 dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:border-teal-500'
                }`}
              >
                {tier}
              </button>
            ))}
          </div>
        </div>

        <div className="rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 space-y-3">
          <div className="flex items-center gap-2 text-slate-900 dark:text-white font-semibold">
            <CreditCard className="w-5 h-5 text-slate-400" />
            <span>Payment Method</span>
          </div>
          <p className="text-sm text-slate-500">Demo Card ending in •••• 4242</p>
          <p className="text-xs text-slate-400">Next synthetic renewal: Dec 1, 2026</p>
        </div>
      </div>

      {/* Invoices */}
      <div className="rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-200 dark:border-slate-800 font-semibold text-slate-900 dark:text-white">
          Invoice History
        </div>
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 dark:bg-slate-800/60 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-6 py-3">Invoice</th>
              <th className="px-6 py-3">Date</th>
              <th className="px-6 py-3">Plan</th>
              <th className="px-6 py-3">Amount</th>
              <th className="px-6 py-3">Status</th>
              <th className="px-6 py-3 text-right">Receipt</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
            {DEMO_INVOICES.map((inv) => (
              <tr key={inv.id}>
                <td className="px-6 py-3.5 font-medium text-slate-900 dark:text-white">{inv.id}</td>
                <td className="px-6 py-3.5 text-slate-500">{inv.date}</td>
                <td className="px-6 py-3.5 text-slate-700 dark:text-slate-300">{inv.plan}</td>
                <td className="px-6 py-3.5 text-slate-900 dark:text-white font-medium tabular-nums">
                  {inv.amount}
                </td>
                <td className="px-6 py-3.5">
                  <span className="px-2 py-0.5 rounded-full text-xs bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    {inv.status}
                  </span>
                </td>
                <td className="px-6 py-3.5 text-right">
                  <button
                    type="button"
                    className="inline-flex items-center gap-1 text-xs text-teal-600 dark:text-teal-400 hover:text-teal-500 font-medium"
                  >
                    <Download className="w-3.5 h-3.5" />
                    PDF
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default SubscriptionBillingPage;
