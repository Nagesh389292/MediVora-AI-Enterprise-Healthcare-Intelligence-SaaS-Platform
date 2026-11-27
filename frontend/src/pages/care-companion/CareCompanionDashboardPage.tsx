import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CheckCircle2,
  AlertTriangle,
  Globe2,
  ShieldAlert,
  ArrowRight,
  RefreshCw,
  PlusCircle,
  ShieldCheck,
  UserCheck,
  FileCheck2,
} from 'lucide-react';
import { careCompanionApi } from '../../services/api';
import { GovernanceDashboardData } from '../../types';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';

export const CareCompanionDashboardPage: React.FC = () => {
  const { user } = useAuth();
  const [data, setData] = useState<GovernanceDashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const fetchDashboardData = async () => {
    try {
      setError(null);
      const res = await careCompanionApi.getGovernanceDashboard();
      setData(res);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load governance dashboard metrics.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    fetchDashboardData();
  }, []);

  const handleRefresh = () => {
    setRefreshing(true);
    fetchDashboardData();
  };

  const counts = data?.counts || {
    draft_instructions: 0,
    pending_approvals: 0,
    active_instructions: 0,
    superseded_instructions: 0,
    rejected_instructions: 0,
    pending_translations: 0,
    failed_notifications: 0,
    open_escalations: 0,
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      {/* Top Header & Context */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-slate-200 dark:border-slate-800 pb-5">
        <div>
          <div className="flex items-center gap-2">
            <span className="p-1.5 rounded-lg bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 border border-teal-200 dark:border-teal-800">
              <ShieldCheck className="w-5 h-5" />
            </span>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
              Care Companion Governance Console
            </h1>
          </div>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Clinical instruction lifecycle, dual-clinician segregation, translation certification, and emergency oversight.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={handleRefresh}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-700 transition-colors shadow-2xs disabled:opacity-60"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            Refresh Telemetry
          </button>
          <Link
            to="/care-companion/instructions"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold rounded-lg bg-teal-600 text-white hover:bg-teal-700 transition-colors shadow-xs"
          >
            <PlusCircle className="w-3.5 h-3.5" />
            Draft New Instruction
          </Link>
        </div>
      </div>

      {/* Error Banner */}
      {error && (
        <div className="rounded-xl border border-rose-200 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 p-4 text-sm text-rose-800 dark:text-rose-200 flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" />
          <div className="flex-1">
            <h4 className="font-semibold text-rose-900 dark:text-rose-100">Governance Telemetry Alert</h4>
            <p className="mt-0.5 text-xs text-rose-700 dark:text-rose-300">{error}</p>
          </div>
        </div>
      )}

      {/* Governance Metrics KPI Grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {/* Pending Clinical Approvals */}
        <Link
          to="/care-companion/approvals"
          className="group p-5 rounded-xl border border-amber-200 dark:border-amber-800 bg-amber-50/40 dark:bg-amber-950/20 shadow-2xs hover:shadow-sm transition-all"
        >
          <div className="flex items-center justify-between text-amber-700 dark:text-amber-300">
            <span className="text-xs font-semibold tracking-wider uppercase">Pending Approval</span>
            <FileCheck2 className="w-4 h-4 text-amber-600 dark:text-amber-400 group-hover:scale-110 transition-transform" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-amber-900 dark:text-amber-100 tabular-nums">
              {loading ? '-' : counts.pending_approvals}
            </span>
            <span className="text-xs text-amber-700 dark:text-amber-300 font-medium">Awaiting Clinician</span>
          </div>
          <p className="mt-1 text-2xs text-amber-700/80 dark:text-amber-300/80">Requires independent peer review</p>
        </Link>

        {/* Translation Review Queue */}
        <Link
          to="/care-companion/translations"
          className="group p-5 rounded-xl border border-blue-200 dark:border-blue-800 bg-blue-50/40 dark:bg-blue-950/20 shadow-2xs hover:shadow-sm transition-all"
        >
          <div className="flex items-center justify-between text-blue-700 dark:text-blue-300">
            <span className="text-xs font-semibold tracking-wider uppercase">Translation Review</span>
            <Globe2 className="w-4 h-4 text-blue-600 dark:text-blue-400 group-hover:scale-110 transition-transform" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-blue-900 dark:text-blue-100 tabular-nums">
              {loading ? '-' : counts.pending_translations}
            </span>
            <span className="text-xs text-blue-700 dark:text-blue-300 font-medium">Certified Audits</span>
          </div>
          <p className="mt-1 text-2xs text-blue-700/80 dark:text-blue-300/80">Human certified language verification</p>
        </Link>

        {/* Active Published Instructions */}
        <Link
          to="/care-companion/instructions?status=ACTIVE"
          className="group p-5 rounded-xl border border-emerald-200 dark:border-emerald-800 bg-emerald-50/40 dark:bg-emerald-950/20 shadow-2xs hover:shadow-sm transition-all"
        >
          <div className="flex items-center justify-between text-emerald-700 dark:text-emerald-300">
            <span className="text-xs font-semibold tracking-wider uppercase">Active Instructions</span>
            <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 group-hover:scale-110 transition-transform" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-emerald-900 dark:text-emerald-100 tabular-nums">
              {loading ? '-' : counts.active_instructions}
            </span>
            <span className="text-xs text-emerald-700 dark:text-emerald-300 font-medium">Published</span>
          </div>
          <p className="mt-1 text-2xs text-emerald-700/80 dark:text-emerald-300/80">Active series version in production</p>
        </Link>

        {/* Open Care Escalations */}
        <div className="p-5 rounded-xl border border-rose-200 dark:border-rose-800 bg-rose-50/40 dark:bg-rose-950/20 shadow-2xs">
          <div className="flex items-center justify-between text-rose-700 dark:text-rose-300">
            <span className="text-xs font-semibold tracking-wider uppercase">Care Escalations</span>
            <ShieldAlert className="w-4 h-4 text-rose-600 dark:text-rose-400" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-rose-900 dark:text-rose-100 tabular-nums">
              {loading ? '-' : counts.open_escalations}
            </span>
            <span className="text-xs text-rose-700 dark:text-rose-300 font-medium">Urgent Triage</span>
          </div>
          <p className="mt-1 text-2xs text-rose-700/80 dark:text-rose-300/80">Patient teach-back or recovery flags</p>
        </div>
      </div>

      {/* Secondary Metrics Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-slate-50/80 dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-3 text-xs text-slate-600 dark:text-slate-300 tabular-nums">
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-slate-400"></span>
          <span>Draft Instructions: <strong>{counts.draft_instructions}</strong></span>
        </div>
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-slate-400"></span>
          <span>Superseded History: <strong>{counts.superseded_instructions}</strong></span>
        </div>
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-rose-400"></span>
          <span>Rejected Drafts: <strong>{counts.rejected_instructions}</strong></span>
        </div>
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-amber-400"></span>
          <span>Failed Outbox Alerts: <strong>{counts.failed_notifications}</strong></span>
        </div>
      </div>

      {/* Action Queues Section */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left Column: Instructions Awaiting Peer Approval */}
        <div className="ui-surface rounded-xl overflow-hidden flex flex-col">
          <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between bg-slate-50/40 dark:bg-slate-800/40">
            <div className="flex items-center gap-2">
              <UserCheck className="w-4 h-4 text-teal-600 dark:text-teal-400" />
              <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Instructions Awaiting Clinical Approval
              </h2>
            </div>
            <Link
              to="/care-companion/approvals"
              className="text-xs font-medium text-teal-600 dark:text-teal-400 hover:text-teal-700 inline-flex items-center gap-1"
            >
              View Queue <ArrowRight className="w-3 h-3" />
            </Link>
          </div>

          <div className="divide-y divide-slate-200 dark:divide-slate-800 flex-1">
            {loading ? (
              <div className="p-8 text-center text-xs text-slate-400">Loading pending instructions...</div>
            ) : !data?.pending_approvals?.length ? (
              <div className="p-8 text-center">
                <CheckCircle2 className="w-8 h-8 text-emerald-500 mx-auto mb-2 opacity-80" />
                <p className="text-xs font-medium text-slate-700 dark:text-slate-200">Approval Queue Clear</p>
                <p className="text-2xs text-slate-400 mt-0.5">No instructions currently awaiting peer review.</p>
              </div>
            ) : (
              data.pending_approvals.map((inst) => {
                const isAuthor = user?.id === inst.author_user_id;
                return (
                  <div key={inst.id} className="p-4 hover:bg-slate-50/60 dark:hover:bg-slate-800/40 transition-colors flex items-start justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-xs text-slate-900 dark:text-slate-100">
                          {inst.title || 'Untitled Care Instruction'}
                        </span>
                        <Badge variant={inst.status === 'ACTIVE' ? 'success' : 'warning'}>
                          v{inst.version_number} • {inst.status}
                        </Badge>
                      </div>
                      <p className="text-xs text-slate-500 dark:text-slate-400 line-clamp-1">
                        {inst.clinical_summary_plain || inst.condition_summary_plain || 'No clinical summary provided'}
                      </p>
                      <div className="flex items-center gap-3 text-2xs text-slate-400 tabular-nums">
                        <span>Patient ID: {inst.patient_id.slice(0, 10)}...</span>
                        <span>•</span>
                        <span>Series: {inst.instruction_series_id.slice(0, 8)}...</span>
                        {isAuthor && (
                          <span className="text-amber-700 dark:text-amber-300 font-semibold bg-amber-50 dark:bg-amber-950/50 px-1.5 py-0.5 rounded border border-amber-200 dark:border-amber-800">
                            Author (Dual-Clinician Rule Applies)
                          </span>
                        )}
                      </div>
                    </div>
                    <Link
                      to={`/care-companion/approvals?id=${inst.id}`}
                      className="px-2.5 py-1.5 text-xs font-medium rounded-lg border border-teal-200 dark:border-teal-800 bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 hover:bg-teal-100 dark:hover:bg-teal-900/60 transition-colors shrink-0"
                    >
                      Review
                    </Link>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Right Column: Certified Translations Awaiting Approval */}
        <div className="ui-surface rounded-xl overflow-hidden flex flex-col">
          <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between bg-slate-50/40 dark:bg-slate-800/40">
            <div className="flex items-center gap-2">
              <Globe2 className="w-4 h-4 text-blue-600 dark:text-blue-400" />
              <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Translation Governance Review Queue
              </h2>
            </div>
            <Link
              to="/care-companion/translations"
              className="text-xs font-medium text-blue-600 dark:text-blue-400 hover:text-blue-700 inline-flex items-center gap-1"
            >
              View Queue <ArrowRight className="w-3 h-3" />
            </Link>
          </div>

          <div className="divide-y divide-slate-200 dark:divide-slate-800 flex-1">
            {loading ? (
              <div className="p-8 text-center text-xs text-slate-400">Loading translation queue...</div>
            ) : !data?.pending_translations?.length ? (
              <div className="p-8 text-center">
                <Globe2 className="w-8 h-8 text-blue-400 mx-auto mb-2 opacity-80" />
                <p className="text-xs font-medium text-slate-700 dark:text-slate-200">All Translations Certified</p>
                <p className="text-2xs text-slate-400 mt-0.5">No multilingual drafts currently pending peer sign-off.</p>
              </div>
            ) : (
              data.pending_translations.map((tr) => (
                <div key={tr.id} className="p-4 hover:bg-slate-50/60 dark:hover:bg-slate-800/40 transition-colors flex items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-xs text-slate-900 dark:text-slate-100">{tr.translated_title}</span>
                      <Badge variant="info">
                        Target: {tr.target_language.toUpperCase()}
                      </Badge>
                      <Badge variant="warning">{tr.review_status}</Badge>
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400 line-clamp-1">
                      {tr.translated_summary || 'Certified clinical translation draft'}
                    </p>
                    <div className="flex items-center gap-3 text-2xs text-slate-400 tabular-nums">
                      <span>Source ID: {(tr.patient_instruction_id || tr.instruction_id || '').slice(0, 10)}...</span>
                      <span>•</span>
                      <span>Authored: {new Date(tr.created_at).toLocaleDateString()}</span>
                    </div>
                  </div>
                  <Link
                    to={`/care-companion/translations?id=${tr.id}`}
                    className="px-2.5 py-1.5 text-xs font-medium rounded-lg border border-blue-200 dark:border-blue-800 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 hover:bg-blue-100 dark:hover:bg-blue-900/60 transition-colors shrink-0"
                  >
                    Audit
                  </Link>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Emergency Oversight Notice & Quick Configuration Footer */}
      <div className="bg-[#0F172A] border border-slate-800 text-white rounded-xl p-5 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-rose-400 font-semibold text-xs uppercase tracking-wider">
            <ShieldAlert className="w-4 h-4" />
            Active Emergency Oversight Protocol
          </div>
          <p className="text-xs text-slate-300 max-w-2xl">
            Emergency guidance is configured per hospital jurisdiction and never hardcodes arbitrary hotline numbers.
            If profile configurations fail, a number-free immediate medical care directive is displayed directly to patients.
          </p>
        </div>
        <Link
          to="/care-companion/emergency-profile"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-slate-800 border border-slate-700 text-xs font-medium text-slate-200 hover:bg-slate-700 hover:text-white transition-colors shrink-0"
        >
          Manage Emergency Profile <ArrowRight className="w-3.5 h-3.5" />
        </Link>
      </div>
    </div>
  );
};
