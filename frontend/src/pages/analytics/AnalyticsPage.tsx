import React from 'react';
import { Sparkles, Brain, ShieldAlert, Cpu } from 'lucide-react';

export const AnalyticsPage: React.FC = () => {
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <div className="flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-teal-600 dark:text-teal-400" />
            <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100 tracking-tight">
              Healthcare AI & Clinical Intelligence (Phase 3 Roadmap)
            </h1>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Predictive disease trajectory, mortality risk stratification, and automated SOAP documentation
          </p>
        </div>
      </div>

      {/* Overview Card — Midnight Navy */}
      <div className="bg-[#0F172A] border border-slate-800 p-8 rounded-xl text-white shadow-sm relative overflow-hidden">
        <div className="relative z-10 max-w-2xl space-y-3">
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-teal-500/20 text-teal-200 border border-teal-400/30">
            Phase 3 Advanced Development
          </span>
          <h2 className="text-2xl font-bold tracking-tight">
            Evidence-Based Clinical Decision Support (CDSP)
          </h2>
          <p className="text-xs text-slate-300 leading-relaxed">
            In accordance with the MediVora AI architectural charter, machine learning models will be trained
            exclusively on reconciled, verified healthcare datasets. The underlying pipeline has established
            3-pass deterministic idempotency, zero foreign-key violations, and 3,413 curated laboratory results.
          </p>
        </div>
      </div>

      {/* Model Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        <div className="ui-surface p-6 rounded-xl space-y-3">
          <div className="w-10 h-10 rounded-lg bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-400 flex items-center justify-center font-bold">
            <Brain className="w-5 h-5" />
          </div>
          <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">Cardiovascular Risk Predictor</h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
            Multivariate XGBoost model utilizing longitudinal SBP/DBP trajectories, fasting lipid panels, and smoking history to predict 10-year ASCVD risk.
          </p>
          <span className="inline-block px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
            Ready for Training
          </span>
        </div>

        <div className="ui-surface p-6 rounded-xl space-y-3">
          <div className="w-10 h-10 rounded-lg bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-400 flex items-center justify-center font-bold">
            <ShieldAlert className="w-5 h-5" />
          </div>
          <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">Sepsis & Acute Triage Engine</h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
            qSOFA score automation triggered on extreme pyrexia (&gt;42°C), hypoxemia (&lt;90% SpO2), and acute tachycardia in monitored inpatient wards.
          </p>
          <span className="inline-block px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
            Rule-Based Active
          </span>
        </div>

        <div className="ui-surface p-6 rounded-xl space-y-3">
          <div className="w-10 h-10 rounded-lg bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-400 flex items-center justify-center font-bold">
            <Cpu className="w-5 h-5" />
          </div>
          <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">EHR Narrative Summarizer</h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
            Clinical transformer that compiles longitudinal encounters, active medications, and lab trends into a 1-page pre-consultation briefing.
          </p>
          <span className="inline-block px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
            Architecture Ready
          </span>
        </div>
      </div>
    </div>
  );
};
