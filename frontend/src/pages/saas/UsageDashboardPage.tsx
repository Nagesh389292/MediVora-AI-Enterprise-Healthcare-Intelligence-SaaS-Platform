import React from 'react';
import { Activity, Cpu, Database, Users } from 'lucide-react';

interface UsageMetric {
  label: string;
  used: number;
  limit: number;
  unit: string;
  icon: React.ComponentType<{ className?: string }>;
}

const USAGE_METRICS: UsageMetric[] = [
  { label: 'Clinical Staff Seats', used: 64, limit: 100, unit: 'seats', icon: Users },
  { label: 'Active Patient Records', used: 4280, limit: 10000, unit: 'patients', icon: Activity },
  { label: 'AI Triage & Summary Calls', used: 41200, limit: 100000, unit: 'calls/mo', icon: Cpu },
  { label: 'FHIR R4 Storage', used: 18.4, limit: 50, unit: 'GB', icon: Database },
];

export const UsageDashboardPage: React.FC = () => {
  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900 dark:text-white">
          Tenant Usage & Quotas
        </h1>
        <p className="text-sm text-slate-500">
          Real-time synthetic resource consumption across your MediVora AI workspace.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {USAGE_METRICS.map((metric) => {
          const Icon = metric.icon;
          const pct = Math.min(100, Math.round((metric.used / metric.limit) * 100));
          return (
            <div
              key={metric.label}
              className="p-6 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 space-y-4"
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-lg bg-teal-50 dark:bg-teal-950/60 border border-teal-200 dark:border-teal-800 text-teal-600 dark:text-teal-300 flex items-center justify-center">
                    <Icon className="w-5 h-5" />
                  </div>
                  <div>
                    <div className="text-sm font-semibold text-slate-900 dark:text-white">
                      {metric.label}
                    </div>
                    <div className="text-xs text-slate-500 tabular-nums">
                      {metric.used.toLocaleString()} / {metric.limit.toLocaleString()} {metric.unit}
                    </div>
                  </div>
                </div>
                <span className="text-sm font-bold text-teal-700 dark:text-teal-400 tabular-nums">
                  {pct}%
                </span>
              </div>

              <div className="w-full h-2.5 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-teal-600 to-blue-600 transition-all"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

export default UsageDashboardPage;
