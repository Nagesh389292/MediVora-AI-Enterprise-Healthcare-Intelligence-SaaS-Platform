import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, Brain, ChevronRight, Lock, Play, RefreshCw } from 'lucide-react';
import { predictiveIntelligenceApi } from '../../services/api';
import { PatientPredictiveSummaryResponse } from '../../types';

interface Props {
  patientId: string;
}

const RISK_STYLE: Record<string, string> = {
  CRITICAL: 'bg-rose-100 text-rose-800 border-rose-300',
  HIGH: 'bg-amber-100 text-amber-800 border-amber-300',
  MODERATE: 'bg-sky-100 text-sky-800 border-sky-300',
  LOW: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  UNASSESSED_INSUFFICIENT_DATA: 'bg-slate-200 text-slate-700 border-slate-300',
};

export const PatientRiskInsightCard: React.FC<Props> = ({ patientId }) => {
  const [summary, setSummary] = useState<PatientPredictiveSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [endpoint, setEndpoint] = useState<'30D_UNPLANNED_READMISSION' | '30D_SEVERE_DETERIORATION'>('30D_UNPLANNED_READMISSION');
  const [err, setErr] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const data = await predictiveIntelligenceApi.getPatientSummary(patientId);
      setSummary(data);
    } catch {
      // Non-clinical roles (e.g. LAB_TECH / PATIENT) or unseeded patients fail gracefully
      setSummary(null);
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  const handleRunScore = async () => {
    const targetEnc = summary?.recent_encounters?.[0];
    if (!targetEnc) return;
    setRunning(true);
    setErr(null);
    try {
      await predictiveIntelligenceApi.runPrediction({
        patient_id: patientId,
        encounter_id: targetEnc.encounter_id,
        target_endpoint: endpoint,
        trigger_sentinel_alert: true,
      });
      await loadSummary();
    } catch (e: any) {
      setErr(e?.response?.data?.detail || 'Unable to compute governed prediction for this patient.');
    } finally {
      setRunning(false);
    }
  };

  if (loading) {
    return (
      <div className="mt-4 p-4 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-500 flex items-center gap-2">
        <RefreshCw className="w-3.5 h-3.5 animate-spin text-indigo-600" />
        Loading governed Phase 5 risk insights...
      </div>
    );
  }

  if (!summary) return null;

  const latestPred = summary.predictions?.[0] || null;
  const openGaps = summary.care_gaps?.gaps || [];

  return (
    <div
      data-testid="patient-chart-risk-card"
      className="mt-4 p-4 rounded-xl bg-gradient-to-br from-indigo-50/70 via-white to-slate-50 border border-indigo-200/80 space-y-3"
    >
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center shrink-0">
            <Brain className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h4 className="text-xs font-bold text-slate-900">
                Predictive Care Risk &amp; SHAP Breakdown (Advisory Only)
              </h4>
              <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200">
                <Lock className="w-2.5 h-2.5" /> Encrypted Custody
              </span>
            </div>
            <p className="text-[11px] text-slate-500">
              Synthea-validated models (SYNTHETIC_WORKFLOW_VALIDATION_ONLY) • {openGaps.length} proactive care gaps detected
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={endpoint}
            onChange={(e) => setEndpoint(e.target.value as any)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium"
          >
            <option value="30D_UNPLANNED_READMISSION">30D Readmission</option>
            <option value="30D_SEVERE_DETERIORATION">30D Deterioration</option>
          </select>
          <button
            onClick={handleRunScore}
            disabled={running || summary.recent_encounters.length === 0}
            className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-[11px] font-semibold transition"
          >
            <Play className="w-3 h-3" />
            {running ? 'Scoring...' : 'Run Score'}
          </button>
          <Link
            to="/predictive-intelligence"
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-[11px] font-semibold text-indigo-700"
          >
            Console <ChevronRight className="w-3 h-3" />
          </Link>
        </div>
      </div>

      {err && (
        <div className="p-2 rounded-lg bg-rose-50 border border-rose-200 text-[11px] text-rose-800 flex items-center gap-1.5">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          <span>{err}</span>
        </div>
      )}

      {latestPred ? (
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3 pt-1">
          <div className="md:col-span-4 bg-white p-3 rounded-xl border border-slate-200 space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-semibold text-slate-500 uppercase">
                {latestPred.prediction_endpoint.replace('30D_', '30D ')}
              </span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                  RISK_STYLE[latestPred.risk_tier || ''] || 'bg-slate-100 text-slate-700'
                }`}
              >
                {latestPred.risk_tier || latestPred.status}
              </span>
            </div>
            <div className="text-xl font-extrabold text-slate-900">
              {latestPred.calibrated_probability !== null
                ? `${(latestPred.calibrated_probability * 100).toFixed(1)}%`
                : 'Abstained'}
            </div>
            <p className="text-[10px] text-slate-500">
              Completeness: {(latestPred.feature_completeness_score * 100).toFixed(0)}% • Reviews: {latestPred.reviews.length}
            </p>
          </div>

          <div className="md:col-span-8 bg-white p-3 rounded-xl border border-slate-200 space-y-1.5">
            <div className="text-[10px] font-bold text-slate-600 uppercase">Top SHAP Risk Drivers</div>
            {latestPred.top_shap_factors.length === 0 ? (
              <p className="text-[11px] text-amber-800">
                {latestPred.error_message || 'No SHAP factors emitted (uncertainty/insufficient data abstention).'}
              </p>
            ) : (
              <div className="space-y-1">
                {latestPred.top_shap_factors.slice(0, 4).map((f) => {
                  const mag = Math.min(100, Math.round(Math.abs(f.shap_contribution) * 140));
                  const inc = f.shap_contribution >= 0;
                  return (
                    <div key={f.feature_name} className="flex items-center gap-2 text-[11px]">
                      <span className="w-40 truncate font-mono text-slate-700">{f.feature_name}</span>
                      <div className="flex-1 h-2 bg-slate-100 rounded-full overflow-hidden">
                        <div
                          className={`h-full rounded-full ${inc ? 'bg-rose-500' : 'bg-emerald-500'}`}
                          style={{ width: `${Math.max(8, mag)}%` }}
                        />
                      </div>
                      <span className={`w-14 text-right font-semibold ${inc ? 'text-rose-700' : 'text-emerald-700'}`}>
                        {inc ? '+' : ''}
                        {f.shap_contribution.toFixed(3)}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="text-[11px] text-slate-600 bg-white/80 p-3 rounded-xl border border-slate-200">
          No governed Phase 5 risk score logged yet for this patient. Click <strong>Run Score</strong> to compute an
          advisory prediction with SHAP attribution.
        </div>
      )}
    </div>
  );
};
