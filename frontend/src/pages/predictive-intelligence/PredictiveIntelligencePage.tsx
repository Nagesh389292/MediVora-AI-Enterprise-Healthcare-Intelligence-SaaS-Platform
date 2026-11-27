import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Brain,
  CheckCircle2,
  ClipboardCheck,
  Database,
  FileCheck2,
  Lock,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { predictiveIntelligenceApi } from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import {
  EligibleEncounterItem,
  GovernedFeatureDef,
  GovernedModelVersion,
  GovernedPredictionLog,
  InferenceTelemetryResponse,
  MLDriftMetricItem,
  SentinelPredictiveOverview,
} from '../../types';
import { CalibrationDriftCharts } from './components/CalibrationDriftCharts';
import { InferenceTelemetryPanel } from './components/InferenceTelemetryPanel';
import { ModelLifecycleControls } from './components/ModelLifecycleControls';
import { ModelVersionComparisonPanel } from './components/ModelVersionComparisonPanel';

type TabKey = 'overview' | 'review' | 'performance' | 'sentinel' | 'governance';

const RISK_BADGES: Record<string, string> = {
  CRITICAL: 'bg-rose-100 text-rose-800 border-rose-300',
  HIGH: 'bg-amber-100 text-amber-800 border-amber-300',
  MODERATE: 'bg-sky-100 text-sky-800 border-sky-300',
  LOW: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  UNASSESSED_INSUFFICIENT_DATA: 'bg-slate-200 text-slate-700 border-slate-300',
};

const STATUS_BADGES: Record<string, string> = {
  APPROVED: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  CLINICAL_REVIEW: 'bg-blue-100 text-blue-800 border-blue-300',
  TECHNICAL_REVIEW: 'bg-amber-100 text-amber-800 border-amber-300',
  CANDIDATE: 'bg-sky-100 text-sky-800 border-sky-300',
  EVALUATED: 'bg-slate-100 text-slate-800 border-slate-300',
  RETIRED: 'bg-rose-100 text-rose-800 border-rose-300',
  DEPRECATED: 'bg-amber-100 text-amber-800 border-amber-300',
  VERIFIED: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  SUPERSEDED: 'bg-slate-200 text-slate-700 border-slate-300',
  UNVERIFIED: 'bg-amber-100 text-amber-800 border-amber-300',
  NORMAL: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  WARNING_MODERATE_DRIFT: 'bg-amber-100 text-amber-800 border-amber-300',
  CRITICAL_DRIFT_RETRAIN: 'bg-rose-100 text-rose-800 border-rose-300',
};

const DEPLOY_STAGE_BADGES: Record<string, string> = {
  CHAMPION: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  SHADOW: 'bg-blue-100 text-blue-800 border-blue-300',
  CANARY: 'bg-amber-100 text-amber-800 border-amber-300',
  NONE: 'bg-slate-100 text-slate-600 border-slate-300',
};

export const PredictiveIntelligencePage: React.FC = () => {
  const { user } = useAuth();
  const [activeTab, setActiveTab] = useState<TabKey>('overview');
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [timeoutOrCancelMsg, setTimeoutOrCancelMsg] = useState<string | null>(null);

  const [predictions, setPredictions] = useState<GovernedPredictionLog[]>([]);
  const [selectedPrediction, setSelectedPrediction] = useState<GovernedPredictionLog | null>(null);
  const [encounters, setEncounters] = useState<EligibleEncounterItem[]>([]);
  const [selectedEncIdx, setSelectedEncIdx] = useState<number>(0);
  const [selectedEndpoint, setSelectedEndpoint] = useState<string>('30D_UNPLANNED_READMISSION');
  const [selectedModelVersionId, setSelectedModelVersionId] = useState<string>('');
  const [simulateSparse, setSimulateSparse] = useState<boolean>(false);
  const [runningInference, setRunningInference] = useState<boolean>(false);
  const inferenceAbortRef = useRef<AbortController | null>(null);

  const [evalSummary, setEvalSummary] = useState<Record<string, any> | null>(null);
  const [versions, setVersions] = useState<GovernedModelVersion[]>([]);
  const [features, setFeatures] = useState<GovernedFeatureDef[]>([]);
  const [sentinel, setSentinel] = useState<SentinelPredictiveOverview | null>(null);
  const [evidenceRows, setEvidenceRows] = useState<Array<Record<string, any>>>([]);
  const [outcomeRows, setOutcomeRows] = useState<Array<Record<string, any>>>([]);
  const [driftRows, setDriftRows] = useState<MLDriftMetricItem[]>([]);
  const [telemetry, setTelemetry] = useState<InferenceTelemetryResponse | null>(null);

  // Review form state
  const [reviewDisposition, setReviewDisposition] = useState<string>('AGREED_MONITORING_INTENSIFIED');
  const [overrideRisk, setOverrideRisk] = useState<string>('NOT_APPLICABLE');
  const [clinicalNotes, setClinicalNotes] = useState<string>('');
  const [overrideRationale, setOverrideRationale] = useState<string>('');
  const [submittingReview, setSubmittingReview] = useState<boolean>(false);

  // Governance / Drift / Evidence interactive controls
  const [driftStatusById, setDriftStatusById] = useState<Record<string, string>>({});
  const [driftNotesById, setDriftNotesById] = useState<Record<string, string>>({});
  const [receiptByEvidenceId, setReceiptByEvidenceId] = useState<Record<string, string>>({});
  const [supersedeTargetByEvidenceId, setSupersedeTargetByEvidenceId] = useState<Record<string, string>>({});
  const [supersedeReasonByEvidenceId, setSupersedeReasonByEvidenceId] = useState<Record<string, string>>({});

  const canReviewPredictions = ['DOCTOR', 'CHIEF_MEDICAL_OFFICER', 'ATTENDING_PHYSICIAN'].includes(user?.role || '');

  const approvedVersionsForEndpoint = useMemo(() => {
    return versions.filter((v) => v.status === 'APPROVED' && v.target_endpoint === selectedEndpoint);
  }, [versions, selectedEndpoint]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [predsRes, encRes, evalRes, modelsRes, sentinelRes, evRes, outRes, driftRes, telemetryRes] =
        await Promise.all([
          predictiveIntelligenceApi.getPredictions({ limit: 40 }),
          predictiveIntelligenceApi.getEligibleEncounters(30),
          predictiveIntelligenceApi.getEvaluationSummary().catch(() => null),
          predictiveIntelligenceApi.getModels(),
          predictiveIntelligenceApi.getSentinelOverview(),
          predictiveIntelligenceApi.getEvidence(30),
          predictiveIntelligenceApi.getOutcomes(30),
          predictiveIntelligenceApi.getDriftMetrics(),
          predictiveIntelligenceApi.getInferenceTelemetry({ window_days: 30 }).catch(() => null),
        ]);
      setPredictions(predsRes);
      setSelectedPrediction((prev) => {
        if (predsRes.length === 0) return prev;
        if (!prev) return predsRes[0];
        return predsRes.find((p) => p.id === prev.id) || predsRes[0];
      });
      setEncounters(encRes);
      setEvalSummary(evalRes);
      setVersions(modelsRes.versions || []);
      setFeatures(modelsRes.feature_definitions || []);
      setSentinel(sentinelRes);
      setEvidenceRows(evRes);
      setOutcomeRows(outRes);
      setDriftRows(driftRes);
      setTelemetry(telemetryRes);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || err?.message || 'Failed to load Predictive Intelligence workspace.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
    return () => {
      inferenceAbortRef.current?.abort();
    };
  }, [loadAll]);

  const handleCancelInference = () => {
    if (inferenceAbortRef.current) {
      inferenceAbortRef.current.abort();
      inferenceAbortRef.current = null;
      setRunningInference(false);
      setTimeoutOrCancelMsg('Scoring request cancelled by clinician. No prediction score was fabricated.');
    }
  };

  const handleRunInference = async () => {
    const enc = encounters[selectedEncIdx];
    if (!enc) return;
    inferenceAbortRef.current?.abort();
    const controller = new AbortController();
    inferenceAbortRef.current = controller;

    setRunningInference(true);
    setActionMsg(null);
    setErrorMsg(null);
    setTimeoutOrCancelMsg(null);
    try {
      const res = await predictiveIntelligenceApi.runPrediction(
        {
          patient_id: enc.patient_id,
          encounter_id: enc.encounter_id,
          target_endpoint: selectedEndpoint,
          simulate_insufficient_data: simulateSparse,
          trigger_sentinel_alert: true,
          model_version_id: selectedModelVersionId || undefined,
        },
        controller.signal
      );
      setSelectedPrediction(res.prediction);
      const latencyNote =
        res.inference_latency_ms !== null && res.inference_latency_ms !== undefined
          ? ` [${res.inference_latency_ms}ms${res.cache_hit ? ', cache hit' : ''}]`
          : '';
      const shadowNote = res.shadow_count && res.shadow_count > 0 ? ` (+${res.shadow_count} shadow)` : '';
      setActionMsg(
        `Scored ${enc.patient_name} (${res.prediction.status}) -> ${
          res.prediction.calibrated_probability !== null
            ? `${(res.prediction.calibrated_probability * 100).toFixed(1)}% (${res.prediction.risk_tier})`
            : res.prediction.risk_tier
        }${latencyNote}${shadowNote}`
      );
      await loadAll();
    } catch (err: any) {
      if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError') {
        setTimeoutOrCancelMsg('Scoring request cancelled cleanly. No prediction score was fabricated.');
      } else if (err?.code === 'ECONNABORTED' || err?.response?.status === 408 || err?.response?.status === 504) {
        setTimeoutOrCancelMsg(
          'Scoring request timed out waiting for governed model inference. No score was fabricated.'
        );
      } else {
        setErrorMsg(err?.response?.data?.detail || 'Prediction execution blocked by governance guard.');
      }
    } finally {
      if (inferenceAbortRef.current === controller) {
        inferenceAbortRef.current = null;
      }
      setRunningInference(false);
    }
  };

  const handleSubmitReview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPrediction) return;
    setSubmittingReview(true);
    setErrorMsg(null);
    setActionMsg(null);
    try {
      await predictiveIntelligenceApi.submitReview(selectedPrediction.id, {
        disposition: reviewDisposition,
        override_risk: overrideRisk,
        clinical_notes: clinicalNotes || undefined,
        override_rationale: overrideRationale || undefined,
      });
      setActionMsg(
        `Clinical review recorded for prediction ${selectedPrediction.id.slice(0, 8)} (original score preserved).`
      );
      setClinicalNotes('');
      setOverrideRationale('');
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to record clinician review.');
    } finally {
      setSubmittingReview(false);
    }
  };

  const handleComputeDrift = async (versionId: string) => {
    setErrorMsg(null);
    setActionMsg(null);
    try {
      const res = await predictiveIntelligenceApi.computeDrift(versionId, 30);
      setActionMsg(`Computed PSI=${res.population_stability_index} (${res.drift_alert_level})`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to compute drift metric.');
    }
  };

  const handleReviewDrift = async (driftId: string) => {
    setErrorMsg(null);
    setActionMsg(null);
    const reviewStatus = driftStatusById[driftId] || 'REVIEWED_NORMAL';
    const reviewNotes = (driftNotesById[driftId] || '').trim() || 'Reviewed PSI & calibration metrics cleanly.';
    try {
      const res = await predictiveIntelligenceApi.reviewDrift(driftId, {
        review_status: reviewStatus,
        review_notes: reviewNotes,
      });
      setActionMsg(`Drift record ${driftId.slice(0, 8)} marked ${res.review_status}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to submit drift review.');
    }
  };

  const handleTransitionVersion = async (versionId: string, targetStatus: 'EVALUATED' | 'CANDIDATE') => {
    setErrorMsg(null);
    setActionMsg(null);
    try {
      const res = await predictiveIntelligenceApi.transitionModelVersion(versionId, { target_status: targetStatus });
      setActionMsg(`Model version ${res.version} transitioned to ${res.status}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Model lifecycle transition failed.');
    }
  };

  const handleApproveVersionEvent = async (
    versionId: string,
    payload: {
      event_type: string;
      review_decision: string;
      review_notes: string;
      ethical_bias_attestation?: string;
    }
  ) => {
    setErrorMsg(null);
    setActionMsg(null);
    try {
      const res = await predictiveIntelligenceApi.approveModelVersion(versionId, payload);
      setActionMsg(`Governance event ${res.event_type} recorded -> status ${res.new_status}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Governance approval action blocked by SoD or RBAC policy.');
    }
  };

  const handleStageShadow = async (versionId: string, trafficSplitPct: number) => {
    setErrorMsg(null);
    setActionMsg(null);
    try {
      const res = await predictiveIntelligenceApi.stageShadowVersion(versionId, {
        traffic_split_pct: trafficSplitPct,
      });
      setActionMsg(
        `Version ${res.version || versionId.slice(0, 8)} staged as SHADOW (${res.traffic_split_pct ?? trafficSplitPct}%).`
      );
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Shadow staging failed.');
    }
  };

  const handlePromoteChampion = async (versionId: string, reason: string) => {
    setErrorMsg(null);
    setActionMsg(null);
    if (reason.trim().length < 5) {
      setErrorMsg('Champion promotion reason (>= 5 chars) is required.');
      return;
    }
    try {
      const res = await predictiveIntelligenceApi.promoteChampionVersion(versionId, { reason: reason.trim() });
      setActionMsg(`Version ${res.version || versionId.slice(0, 8)} promoted to active CHAMPION.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Champion promotion failed.');
    }
  };

  const handleVerifyEvidence = async (evidenceId: string) => {
    setErrorMsg(null);
    setActionMsg(null);
    const receipt = (receiptByEvidenceId[evidenceId] || '').trim();
    if (receipt.length < 8) {
      setErrorMsg('External verification receipt ID must be at least 8 characters.');
      return;
    }
    try {
      const res = await predictiveIntelligenceApi.verifyEvidence(evidenceId, {
        external_receipt_id: receipt,
      });
      setActionMsg(`Evidence ${evidenceId.slice(0, 8)} verified -> ${res.verification_status}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail || 'Evidence verification blocked (requires REGISTRAR / CMO / QUALITY_DIRECTOR).'
      );
    }
  };

  const handleSupersedeEvidence = async (evidenceId: string) => {
    setErrorMsg(null);
    setActionMsg(null);
    const replacementId = (supersedeTargetByEvidenceId[evidenceId] || '').trim();
    const reason = (supersedeReasonByEvidenceId[evidenceId] || '').trim();
    if (!replacementId || reason.length < 5) {
      setErrorMsg('Replacement evidence ID and supersede reason (>= 5 chars) are required.');
      return;
    }
    try {
      const res = await predictiveIntelligenceApi.supersedeEvidence(evidenceId, {
        replacement_evidence_id: replacementId,
        reason,
      });
      setActionMsg(`Evidence ${evidenceId.slice(0, 8)} superseded -> ${res.verification_status}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail || 'Evidence supersession blocked (requires REGISTRAR / CMO / QUALITY_DIRECTOR).'
      );
    }
  };

  const handleRollbackVersion = async (versionId: string, reasonInput: string) => {
    setErrorMsg(null);
    setActionMsg(null);
    const reason = reasonInput.trim();
    if (reason.length < 5) {
      setErrorMsg('Rollback reason (>= 5 chars) is required before retiring an active model version.');
      return;
    }
    try {
      const res = await predictiveIntelligenceApi.rollbackModelVersion(versionId, { reason });
      setActionMsg(`Model version rolled back (${res.new_status}) -> ${res.fallback_mode}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Rollback failed or unauthorized.');
    }
  };

  const shapChartData = useMemo(() => {
    if (!selectedPrediction || !selectedPrediction.top_shap_factors) return [];
    return selectedPrediction.top_shap_factors.map((f) => ({
      feature: f.feature_name.replace(/_/g, ' '),
      shap: Number(f.shap_contribution.toFixed(4)),
      value: f.feature_value,
    }));
  }, [selectedPrediction]);

  const modelComparisonData = useMemo(() => {
    if (!evalSummary?.models) return [];
    const items: Array<Record<string, any>> = [];
    Object.entries(evalSummary.models).forEach(([endpoint, manifest]: [string, any]) => {
      const cmp = manifest.candidate_comparison || {};
      const entries: Array<[string, any]> = Array.isArray(cmp)
        ? cmp.map((c: any) => [String(c.candidate_name), { holdout_test: c }])
        : Object.entries(cmp);
      entries.forEach(([cname, vals]) => {
        const ht = vals?.holdout_test || vals || {};
        items.push({
          label: `${endpoint === '30D_UNPLANNED_READMISSION' ? 'Readm' : 'Deter'} • ${String(cname)
            .replace('_baseline', '')
            .replace('_benchmark', '')}`,
          auroc: ht.auroc ?? 0,
          brier: ht.brier_score ?? 0,
        });
      });
    });
    return items;
  }, [evalSummary]);

  const globalShapData = useMemo(() => {
    const imp = evalSummary?.models?.['30D_UNPLANNED_READMISSION']?.global_shap_importance || {};
    return Object.entries(imp)
      .slice(0, 8)
      .map(([name, val]) => ({
        feature: name.replace(/_/g, ' '),
        importance: Number(val),
      }));
  }, [evalSummary]);

  const tabs: Array<{ id: TabKey; label: string; icon: React.ReactNode }> = [
    { id: 'overview', label: 'Patient Risk Overview', icon: <Brain className="w-4 h-4" /> },
    { id: 'review', label: 'Clinical Review Queue', icon: <ClipboardCheck className="w-4 h-4" /> },
    { id: 'performance', label: 'Model Performance & SHAP', icon: <BarChart3 className="w-4 h-4" /> },
    { id: 'sentinel', label: 'Sentinel Intelligence', icon: <ShieldAlert className="w-4 h-4" /> },
    { id: 'governance', label: 'Governance, Evidence & Drift', icon: <ShieldCheck className="w-4 h-4" /> },
  ];

  return (
    <div className="space-y-6">
      {/* Header + Mandatory Synthetic Validation & Non-Autonomy Disclosure — Restrained Midnight Navy */}
      <div className="bg-[#0F172A] rounded-xl p-6 text-white shadow-sm border border-slate-800">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-teal-500/20 text-teal-200 border border-teal-400/30">
                <Sparkles className="w-3.5 h-3.5" /> Phase 6D Production MLOps &amp; Predictive Intelligence
              </span>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-amber-500/20 text-amber-200 border border-amber-400/30">
                <AlertTriangle className="w-3.5 h-3.5" /> Non-Autonomous Advisory Only
              </span>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-blue-500/20 text-blue-200 border border-blue-400/30">
                <Lock className="w-3.5 h-3.5" /> AES-256-GCM Snapshot Custody
              </span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight">
              Clinical Predictive Intelligence &amp; Model Governance Console
            </h1>
            <p className="text-xs text-slate-300 max-w-3xl leading-relaxed">
              Dual-approved risk stratification (30-Day Unplanned Readmission &amp; 30-Day Severe Deterioration) with
              bounded inference concurrency, shadow rollout telemetry, and live calibration monitoring.{' '}
              <strong>Validation Notice:</strong> Offline training &amp; calibration metrics reflect{' '}
              <code>SYNTHETIC_WORKFLOW_VALIDATION_ONLY</code> on Synthea synthetic cohorts and must not be
              represented as clinical efficacy evidence. Human clinician confirmation is mandatory.
            </p>
          </div>
          <button
            onClick={loadAll}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-white/10 hover:bg-white/20 text-xs font-semibold border border-white/20 transition self-start"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh Telemetry
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        <div className="ui-surface p-4 rounded-xl">
          <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 uppercase">Approved Models</p>
          <p className="text-2xl font-bold text-slate-900 dark:text-slate-100 mt-1 tabular-nums">
            {versions.filter((v) => v.status === 'APPROVED').length}
            <span className="text-xs font-normal text-slate-500 dark:text-slate-400 ml-1">/ {versions.length}</span>
          </p>
        </div>
        <div className="ui-surface p-4 rounded-xl">
          <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 uppercase">Logged Predictions</p>
          <p className="text-2xl font-bold text-slate-900 dark:text-slate-100 mt-1 tabular-nums">{sentinel?.total_predictions_scanned ?? predictions.length}</p>
        </div>
        <div className="ui-surface p-4 rounded-xl">
          <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 uppercase">High / Critical Risk</p>
          <p className="text-2xl font-bold text-rose-700 dark:text-rose-400 mt-1 tabular-nums">
            {(sentinel?.high_risk_count ?? 0) + (sentinel?.critical_risk_count ?? 0)}
          </p>
        </div>
        <div className="ui-surface p-4 rounded-xl">
          <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 uppercase">Pending Clinician Review</p>
          <p className="text-2xl font-bold text-amber-700 dark:text-amber-400 mt-1 tabular-nums">{sentinel?.unreviewed_high_critical_count ?? 0}</p>
        </div>
        <div className="ui-surface p-4 rounded-xl">
          <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 uppercase">Autonomous Actions</p>
          <p className="text-2xl font-bold text-emerald-700 dark:text-emerald-400 mt-1 tabular-nums">{sentinel?.autonomous_actions_executed ?? 0}</p>
        </div>
      </div>

      {/* Navigation Tabs */}
      <div role="tablist" aria-label="Predictive Intelligence Modules" className="flex flex-wrap gap-2 border-b border-slate-200 dark:border-slate-800 pb-2">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            role="tab"
            aria-selected={activeTab === tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition ${
              activeTab === tab.id
                ? 'bg-teal-600 text-white shadow-xs'
                : 'bg-white dark:bg-slate-900 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-800'
            }`}
          >
            {tab.icon}
            {tab.label}
          </button>
        ))}
      </div>

      {timeoutOrCancelMsg && (
        <div
          data-testid="inference-timeout-cancel-banner"
          className="p-3 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-800 text-xs text-amber-900 dark:text-amber-200 flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 shrink-0 text-amber-700 dark:text-amber-400" />
          <span>{timeoutOrCancelMsg}</span>
        </div>
      )}
      {errorMsg && (
        <div className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-xs text-rose-800 dark:text-rose-200 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}
      {actionMsg && (
        <div className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-xs text-emerald-800 dark:text-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{actionMsg}</span>
        </div>
      )}

      {/* MODULE 1: PATIENT RISK OVERVIEW & LIVE INFERENCE */}
      {activeTab === 'overview' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-5 space-y-4">
            <div className="ui-surface p-5 rounded-xl space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100">Run Governed Point-in-Time Risk Score</h2>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 border border-teal-200 dark:border-teal-800">
                  APPROVED Models Only
                </span>
              </div>
              <div className="space-y-3">
                <div>
                  <label htmlFor="pi-encounter-select" className="block text-[11px] font-semibold text-slate-600 dark:text-slate-300 mb-1">
                    Discharged Inpatient / Completed Encounter
                  </label>
                  <select
                    id="pi-encounter-select"
                    value={selectedEncIdx}
                    onChange={(e) => setSelectedEncIdx(Number(e.target.value))}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  >
                    {encounters.map((enc, idx) => (
                      <option key={enc.encounter_id} value={idx}>
                        {enc.patient_name} ({enc.mrn}) — {enc.encounter_type}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="pi-endpoint-select" className="block text-[11px] font-semibold text-slate-600 dark:text-slate-300 mb-1">
                    Target Risk Endpoint
                  </label>
                  <select
                    id="pi-endpoint-select"
                    value={selectedEndpoint}
                    onChange={(e) => {
                      setSelectedEndpoint(e.target.value);
                      setSelectedModelVersionId('');
                    }}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  >
                    <option value="30D_UNPLANNED_READMISSION">Model A — 30-Day Unplanned Readmission</option>
                    <option value="30D_SEVERE_DETERIORATION">Model B — 30-Day Severe Deterioration</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="pi-version-select" className="block text-[11px] font-semibold text-slate-600 dark:text-slate-300 mb-1">
                    Governed Version Target (Optional)
                  </label>
                  <select
                    id="pi-version-select"
                    value={selectedModelVersionId}
                    onChange={(e) => setSelectedModelVersionId(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  >
                    <option value="">Active Champion (Auto-Select)</option>
                    {approvedVersionsForEndpoint.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.version} — {v.deployment_stage || 'NONE'}
                      </option>
                    ))}
                  </select>
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300">
                  <input
                    type="checkbox"
                    checked={simulateSparse}
                    onChange={(e) => setSimulateSparse(e.target.checked)}
                    className="rounded border-slate-300 text-teal-600 focus:ring-teal-500"
                  />
                  Test safety gate: simulate sparse clinical data (INSUFFICIENT_DATA abstention)
                </label>
                <div className="flex gap-2">
                  <button
                    onClick={handleRunInference}
                    disabled={runningInference || encounters.length === 0}
                    className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 disabled:opacity-50 text-white text-xs font-semibold transition"
                  >
                    <Play className="w-3.5 h-3.5" />
                    {runningInference ? 'Executing Governed Pipeline...' : 'Compute Advisory Risk Score'}
                  </button>
                  {runningInference && (
                    <button
                      type="button"
                      onClick={handleCancelInference}
                      className="inline-flex items-center gap-1 px-3 py-2.5 rounded-lg bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-800 text-xs font-semibold transition"
                    >
                      <XCircle className="w-3.5 h-3.5" />
                      Cancel
                    </button>
                  )}
                </div>
              </div>
            </div>

            <div className="ui-surface p-5 rounded-xl space-y-3">
              <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">Recent Prediction Audit Stream</h3>
              <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
                {predictions.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => setSelectedPrediction(p)}
                    className={`w-full text-left p-3 rounded-xl border transition ${
                      selectedPrediction?.id === p.id
                        ? 'border-blue-600 bg-blue-50/60 dark:bg-blue-950/40'
                        : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/40'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-slate-900 dark:text-slate-100 truncate">{p.patient_name}</span>
                      <div className="flex items-center gap-1">
                        {p.deployment_role && (
                          <span
                            className={`px-1.5 py-0.5 rounded text-[9px] font-bold border ${
                              DEPLOY_STAGE_BADGES[p.deployment_role] || DEPLOY_STAGE_BADGES.NONE
                            }`}
                          >
                            {p.deployment_role}
                          </span>
                        )}
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                            RISK_BADGES[p.risk_tier || ''] || 'bg-slate-100 text-slate-700'
                          }`}
                        >
                          {p.risk_tier || p.status}
                        </span>
                      </div>
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400 mt-1 tabular-nums">
                      <span>{p.prediction_endpoint.replace('30D_', '30D ')}</span>
                      <span>
                        {p.calibrated_probability !== null
                          ? `${(p.calibrated_probability * 100).toFixed(1)}% prob`
                          : 'Abstained (No Score)'}
                        {p.inference_latency_ms !== null && p.inference_latency_ms !== undefined
                          ? ` • ${p.inference_latency_ms}ms`
                          : ''}
                      </span>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="lg:col-span-7">
            {selectedPrediction ? (
              <div className="ui-surface p-6 rounded-xl space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 dark:border-slate-800 pb-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <p className="text-[11px] font-semibold text-blue-600 dark:text-blue-400 uppercase">
                        {selectedPrediction.prediction_endpoint}
                      </p>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                          DEPLOY_STAGE_BADGES[selectedPrediction.deployment_role || 'CHAMPION'] ||
                          DEPLOY_STAGE_BADGES.NONE
                        }`}
                      >
                        {selectedPrediction.deployment_role || 'CHAMPION'}
                      </span>
                    </div>
                    <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100 mt-0.5">{selectedPrediction.patient_name}</h2>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
                      Index Cutoff: {selectedPrediction.prediction_index_timestamp?.slice(0, 19).replace('T', ' ')} UTC
                      {selectedPrediction.inference_latency_ms !== null &&
                      selectedPrediction.inference_latency_ms !== undefined
                        ? ` • Latency: ${selectedPrediction.inference_latency_ms}ms (${selectedPrediction.cache_hit ? 'Cache Hit' : 'Cold Load'})`
                        : ''}
                    </p>
                  </div>
                  <div className="text-right">
                    <span
                      className={`inline-block px-3 py-1 rounded-full text-xs font-bold border ${
                        RISK_BADGES[selectedPrediction.risk_tier || ''] || 'bg-slate-100 text-slate-700'
                      }`}
                    >
                      {selectedPrediction.risk_tier || selectedPrediction.status}
                    </span>
                    <p className="text-2xl font-extrabold text-slate-900 dark:text-slate-100 mt-1 tabular-nums">
                      {selectedPrediction.calibrated_probability !== null
                        ? `${(selectedPrediction.calibrated_probability * 100).toFixed(1)}%`
                        : 'Abstained'}
                    </p>
                    <p className="text-[10px] text-slate-500 dark:text-slate-400 tabular-nums">
                      Calibrated Probability (Raw:{' '}
                      {selectedPrediction.raw_score !== null
                        ? `${(selectedPrediction.raw_score * 100).toFixed(1)}%`
                        : 'NULL'}
                      )
                    </p>
                  </div>
                </div>

                {selectedPrediction.status === 'INSUFFICIENT_DATA' ? (
                  <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 space-y-1">
                    <p className="font-bold">Safety Abstention Triggered ({selectedPrediction.error_code})</p>
                    <p>{selectedPrediction.error_message}</p>
                    <p className="text-[11px] text-amber-800">
                      Completeness: {(selectedPrediction.feature_completeness_score * 100).toFixed(1)}% — MediVora
                      strictly refuses to fabricate confidence scores when required data thresholds are unmet.
                    </p>
                  </div>
                ) : selectedPrediction.status === 'FAILED' ? (
                  <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-900 space-y-1">
                    <p className="font-bold">Inference Guard Triggered ({selectedPrediction.error_code})</p>
                    <p>{selectedPrediction.error_message}</p>
                  </div>
                ) : (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wide">
                        Local SHAP Feature Attribution Drivers
                      </h3>
                      <span className="text-[11px] text-slate-500">
                        Completeness: {(selectedPrediction.feature_completeness_score * 100).toFixed(0)}% (
                        {selectedPrediction.status})
                      </span>
                    </div>
                    <div className="h-56 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={shapChartData} layout="vertical" margin={{ left: 20, right: 20 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                          <XAxis type="number" tick={{ fontSize: 11 }} />
                          <YAxis type="category" dataKey="feature" width={150} tick={{ fontSize: 11 }} />
                          <Tooltip />
                          <Bar dataKey="shap" radius={[4, 4, 4, 4]}>
                            {shapChartData.map((entry, index) => (
                              <Cell key={index} fill={entry.shap >= 0 ? '#e11d48' : '#059669'} />
                            ))}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[11px] bg-slate-50 dark:bg-slate-800/60 p-3.5 rounded-xl border border-slate-200 dark:border-slate-700">
                  <div>
                    <span className="font-semibold text-slate-600 dark:text-slate-300">Snapshot Crypto Envelope:</span>{' '}
                    <span className="text-slate-800 dark:text-slate-100">
                      AES-256-GCM ({selectedPrediction.feature_snapshot_key_id || 'kms'})
                    </span>
                  </div>
                  <div>
                    <span className="font-semibold text-slate-600 dark:text-slate-300">Canonical Digest:</span>{' '}
                    <code className="text-slate-700 dark:text-slate-200">{selectedPrediction.input_snapshot_digest.slice(0, 18)}...</code>
                  </div>
                  <div>
                    <span className="font-semibold text-slate-600 dark:text-slate-300">Model SHA-256:</span>{' '}
                    <code className="text-slate-700 dark:text-slate-200">{selectedPrediction.model_artifact_sha256.slice(0, 18)}...</code>
                  </div>
                  <div>
                    <span className="font-semibold text-slate-600 dark:text-slate-300">Clinician Reviews:</span>{' '}
                    <span className="text-slate-800 dark:text-slate-100 tabular-nums">{selectedPrediction.reviews.length} recorded</span>
                  </div>
                </div>
              </div>
            ) : (
              <div className="ui-surface p-8 rounded-xl text-center text-xs text-slate-500 dark:text-slate-400">
                Select or generate a prediction to inspect calibrated probability, SHAP attribution, and cryptographic
                audit trails.
              </div>
            )}
          </div>
        </div>
      )}

      {/* MODULE 2: CLINICAL REVIEW & HUMAN-IN-THE-LOOP WORKFLOW */}
      {activeTab === 'review' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-6 ui-surface p-5 rounded-xl space-y-3">
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100">Human-in-the-Loop Clinical Review Queue</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Original ML prediction logs are immutable. Clinician agreement, override, or dismissal is appended to
              <code> clinical_prediction_reviews</code>.
            </p>
            <div className="space-y-2 max-h-[460px] overflow-y-auto pr-1">
              {predictions.map((p) => (
                <div
                  key={p.id}
                  onClick={() => setSelectedPrediction(p)}
                  className={`p-3.5 rounded-xl border cursor-pointer transition ${
                    selectedPrediction?.id === p.id
                      ? 'border-blue-600 bg-blue-50/50 dark:bg-blue-950/40'
                      : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/40'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-900 dark:text-slate-100">{p.patient_name}</span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                        RISK_BADGES[p.risk_tier || ''] || 'bg-slate-100'
                      }`}
                    >
                      {p.risk_tier || p.status}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-600 dark:text-slate-300 mt-1 tabular-nums">
                    {p.prediction_endpoint} •{' '}
                    {p.calibrated_probability !== null ? `${(p.calibrated_probability * 100).toFixed(1)}%` : 'Unassessed'}
                  </p>
                  {p.reviews.length > 0 && (
                    <div className="mt-2 pt-2 border-t border-slate-200/70 dark:border-slate-700/70 space-y-1">
                      {p.reviews.map((rev) => (
                        <p key={rev.id} className="text-[11px] text-emerald-700 dark:text-emerald-400 font-medium">
                          Reviewed: {rev.disposition} (Override: {rev.override_risk})
                        </p>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="lg:col-span-6 ui-surface p-6 rounded-xl space-y-4">
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100">Record Clinician Disposition &amp; Override Rationale</h2>
            {!canReviewPredictions && (
              <div className="p-3 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-xs text-amber-800 dark:text-amber-200">
                Active license check: Submitting clinical dispositions requires role <code>DOCTOR</code>,{' '}
                <code>CHIEF_MEDICAL_OFFICER</code>, or <code>ATTENDING_PHYSICIAN</code>. Current role:{' '}
                <code>{user?.role || 'UNKNOWN'}</code>.
              </div>
            )}
            <form onSubmit={handleSubmitReview} className="space-y-4">
              <div>
                <label className="block text-[11px] font-semibold text-slate-600 dark:text-slate-300 mb-1">Selected Prediction</label>
                <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs text-slate-800 dark:text-slate-100">
                  {selectedPrediction
                    ? `${selectedPrediction.patient_name} — ${selectedPrediction.prediction_endpoint} (${selectedPrediction.risk_tier})`
                    : 'No prediction selected'}
                </div>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600 dark:text-slate-300 mb-1">Clinician Disposition</label>
                <select
                  value={reviewDisposition}
                  onChange={(e) => setReviewDisposition(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                >
                  <option value="AGREED_MONITORING_INTENSIFIED">AGREED — Monitoring Intensified</option>
                  <option value="AGREED_HIGH_RISK_INTERVENTION_PLANNED">AGREED — High-Risk Intervention Planned</option>
                  <option value="DISMISSED_FALSE_POSITIVE">DISMISSED — False Positive Alert</option>
                  <option value="DISMISSED_CLINICALLY_INAPPROPRIATE">DISMISSED — Clinically Inappropriate</option>
                  <option value="DEFERRED_FURTHER_ASSESSMENT_REQUIRED">DEFERRED — Further Assessment Required</option>
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600 dark:text-slate-300 mb-1">Clinician Risk Override</label>
                <select
                  value={overrideRisk}
                  onChange={(e) => setOverrideRisk(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                >
                  <option value="NOT_APPLICABLE">NOT_APPLICABLE (Agreed with Model)</option>
                  <option value="LOW">LOW (Downgrade)</option>
                  <option value="MODERATE">MODERATE</option>
                  <option value="HIGH">HIGH</option>
                  <option value="ACCEPTABLE_RESIDUAL_RISK">ACCEPTABLE_RESIDUAL_RISK</option>
                </select>
              </div>
              {reviewDisposition.startsWith('DISMISSED') && (
                <div>
                  <label className="block text-[11px] font-semibold text-rose-700 dark:text-rose-400 mb-1">
                    Mandatory Override Rationale (&ge; 10 characters)
                  </label>
                  <textarea
                    required
                    minLength={10}
                    rows={2}
                    value={overrideRationale}
                    onChange={(e) => setOverrideRationale(e.target.value)}
                    placeholder="Document clinical basis for dismissing predictive alert..."
                    className="w-full rounded-lg border border-rose-300 dark:border-rose-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 px-3 py-2 text-xs"
                  />
                </div>
              )}
              <div>
                <label className="block text-[11px] font-semibold text-slate-600 dark:text-slate-300 mb-1">Clinical Notes</label>
                <textarea
                  rows={2}
                  value={clinicalNotes}
                  onChange={(e) => setClinicalNotes(e.target.value)}
                  placeholder="Optional care-coordination plan or discharge outreach notes..."
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 px-3 py-2 text-xs"
                />
              </div>
              <button
                type="submit"
                disabled={submittingReview || !selectedPrediction || !canReviewPredictions}
                className="w-full py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 disabled:opacity-50 text-white text-xs font-semibold transition"
              >
                {submittingReview ? 'Submitting Review...' : 'Submit Immutable Clinician Review'}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* MODULE 3: MODEL PERFORMANCE, TELEMETRY & VERSION COMPARISON */}
      {activeTab === 'performance' && (
        <div className="space-y-6">
          <div className="p-4 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-800 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-amber-700 dark:text-amber-400 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold">Mandatory Evidence Disclaimer: SYNTHETIC_WORKFLOW_VALIDATION_ONLY</p>
              <p className="mt-0.5">
                Metrics below were evaluated on Synthea synthetic EHR cohorts (
                {evalSummary?.cohort_summary?.total_inpatient_discharges ?? 0} inpatient discharges across{' '}
                {evalSummary?.cohort_summary?.total_patients ?? 0} unique patient clusters with strict patient-grouped
                splitting and zero lookahead leakage). They validate pipeline correctness, calibration, and governance
                gates—they are NOT proof of real-world clinical efficacy.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {Object.entries(evalSummary?.models || {}).map(([ep, m]: [string, any]) => (
              <div key={ep} className="ui-surface p-5 rounded-xl space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">{ep}</h3>
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">
                    {m.base_algorithm} + {m.calibration_method}
                  </span>
                </div>
                <div className="grid grid-cols-4 gap-2 text-center bg-slate-50 dark:bg-slate-800/60 p-3 rounded-xl tabular-nums">
                  <div>
                    <p className="text-[10px] text-slate-500 dark:text-slate-400">AUROC</p>
                    <p className="text-base font-bold text-blue-700 dark:text-blue-400">{m.calibrated_champion_holdout?.auroc}</p>
                  </div>
                  <div>
                    <p className="text-[10px] text-slate-500 dark:text-slate-400">AUPRC</p>
                    <p className="text-base font-bold text-blue-700 dark:text-blue-400">{m.calibrated_champion_holdout?.auprc}</p>
                  </div>
                  <div>
                    <p className="text-[10px] text-slate-500 dark:text-slate-400">Brier</p>
                    <p className="text-base font-bold text-emerald-700 dark:text-emerald-400">
                      {m.calibrated_champion_holdout?.brier_score}
                    </p>
                  </div>
                  <div>
                    <p className="text-[10px] text-slate-500 dark:text-slate-400">ECE</p>
                    <p className="text-base font-bold text-emerald-700 dark:text-emerald-400">{m.calibrated_champion_holdout?.ece}</p>
                  </div>
                </div>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
                  Patient overlap between train/test: <strong>{m.split_counts?.patient_overlap ?? 0}</strong> • 30%
                  Missingness Sensitivity AUROC: <strong>{m.missing_data_sensitivity_30pct?.auroc}</strong>
                </p>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="ui-surface p-5 rounded-xl">
              <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 mb-3">Candidate Model Family Comparison (AUROC)</h3>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={modelComparisonData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="label" tick={{ fontSize: 10 }} angle={-15} textAnchor="end" height={55} />
                    <YAxis domain={[0, 1]} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="auroc" fill="#2563EB" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="ui-surface p-5 rounded-xl">
              <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 mb-3">Global SHAP Feature Importance (Readmission)</h3>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={globalShapData} layout="vertical" margin={{ left: 20 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis type="number" tick={{ fontSize: 11 }} />
                    <YAxis type="category" dataKey="feature" width={145} tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Bar dataKey="importance" fill="#0d9488" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* Phase 6D Telemetry & Live Version Comparison */}
          <InferenceTelemetryPanel telemetry={telemetry} />
          <ModelVersionComparisonPanel versions={versions} />
        </div>
      )}

      {/* MODULE 4: SENTINEL ADVISORY INTELLIGENCE */}
      {activeTab === 'sentinel' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="ui-surface p-5 rounded-xl space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100">Active Sentinel Predictive Safety Alerts</h2>
              <span className="px-2 py-0.5 rounded bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 text-[10px] font-bold tabular-nums">
                Autonomous Actions: {sentinel?.autonomous_actions_executed ?? 0}
              </span>
            </div>
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {(sentinel?.active_safety_alerts || []).length === 0 ? (
                <p className="text-xs text-slate-500">No high/critical predictive safety alerts triggered yet.</p>
              ) : (
                sentinel?.active_safety_alerts.map((a) => (
                  <div key={a.id} className="p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/70 dark:bg-slate-800/50 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-slate-900 dark:text-slate-100">{a.alert_category}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          a.severity === 'CRITICAL' ? 'bg-rose-100 text-rose-800' : 'bg-amber-100 text-amber-800'
                        }`}
                      >
                        {a.severity}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-600 dark:text-slate-300 tabular-nums">
                      Calibrated Probability:{' '}
                      <strong>{a.risk_score !== null ? `${(a.risk_score * 100).toFixed(1)}%` : 'N/A'}</strong> •
                      Requires human clinician sign-off
                    </p>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="ui-surface p-5 rounded-xl space-y-3">
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100">Recent Advisory Alert Notifications</h2>
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {(sentinel?.recent_notifications || []).length === 0 ? (
                <p className="text-xs text-slate-500">No predictive notifications emitted yet.</p>
              ) : (
                sentinel?.recent_notifications.map((n) => (
                  <div key={n.id} className="p-3 rounded-xl border border-slate-200 dark:border-slate-700 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] font-bold text-blue-700 dark:text-blue-400">{n.severity} ADVISORY</span>
                      <span className="text-[10px] text-slate-400 tabular-nums">{n.created_at?.slice(0, 19).replace('T', ' ')}</span>
                    </div>
                    <p className="text-xs text-slate-800 dark:text-slate-200">{n.message}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* MODULE 5: GOVERNANCE, EVIDENCE & DRIFT */}
      {activeTab === 'governance' && (
        <div className="space-y-6">
          <div className="ui-surface p-5 rounded-xl space-y-4">
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <FileCheck2 className="w-4 h-4 text-teal-600 dark:text-teal-400" />
              Governed Model Registry &amp; Dual-Approval Cryptographic Receipts
            </h2>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {versions.map((v) => (
                <div key={v.id} className="p-4 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800/40 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-bold text-slate-900 dark:text-slate-100">
                        {v.model_name || v.target_endpoint} ({v.version})
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        {v.target_endpoint}
                        {v.mlflow_run_id ? ` • MLflow: ${v.mlflow_run_id.slice(0, 10)}` : ''}
                      </p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                          DEPLOY_STAGE_BADGES[v.deployment_stage || 'NONE'] || DEPLOY_STAGE_BADGES.NONE
                        }`}
                      >
                        {v.deployment_stage || 'NONE'}
                        {v.traffic_split_pct ? ` (${v.traffic_split_pct}%)` : ''}
                      </span>
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold border ${
                          STATUS_BADGES[v.status] || 'bg-slate-100'
                        }`}
                      >
                        {v.status}
                      </span>
                    </div>
                  </div>
                  <p className="text-[11px] text-slate-600 dark:text-slate-300">
                    Artifact SHA-256: <code>{v.artifact_sha256.slice(0, 20)}...</code>
                  </p>
                  <div className="space-y-1.5">
                    {v.approvals.map((app) => (
                      <div key={app.id} className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-[11px]">
                        <div className="flex items-center justify-between font-semibold text-slate-800 dark:text-slate-100">
                          <span>
                            #{app.event_sequence} {app.event_type}
                          </span>
                          <span className="text-blue-700 dark:text-blue-400">{app.actor_role}</span>
                        </div>
                        <p className="text-slate-500 dark:text-slate-400 truncate">
                          Receipt: <code>{app.assertion_receipt.slice(0, 24)}...</code>
                        </p>
                      </div>
                    ))}
                  </div>
                  <ModelLifecycleControls
                    version={v}
                    onComputeDrift={handleComputeDrift}
                    onTransition={handleTransitionVersion}
                    onApproveEvent={handleApproveVersionEvent}
                    onStageShadow={handleStageShadow}
                    onPromoteChampion={handlePromoteChampion}
                    onRollback={handleRollbackVersion}
                  />
                </div>
              ))}
            </div>
          </div>

          {/* Phase 6D Calibration Reliability & PSI Charts */}
          <CalibrationDriftCharts driftRows={driftRows} versions={versions} />

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="ui-surface p-5 rounded-xl space-y-3">
              <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                <Activity className="w-4 h-4 text-teal-600 dark:text-teal-400" /> PSI &amp; Calibration Drift Monitor
              </h3>
              <div className="space-y-2 max-h-80 overflow-y-auto">
                {driftRows.map((d) => (
                  <div key={d.id} className="p-3 rounded-xl border border-slate-200 dark:border-slate-700 space-y-2 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-800 dark:text-slate-100 tabular-nums">
                        Pred PSI: {d.population_stability_index} | Max Feat PSI: {d.max_feature_psi ?? 0}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                          STATUS_BADGES[d.drift_alert_level] || 'bg-slate-100'
                        }`}
                      >
                        {d.drift_alert_level}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
                      ECE: <strong>{d.expected_calibration_error ?? 'N/A'}</strong> • Brier:{' '}
                      <strong>{d.brier_score ?? 'N/A'}</strong> • O:E:{' '}
                      <strong>{d.observed_to_expected_ratio ?? 'N/A'}</strong> • Decrypt Errors:{' '}
                      <strong>{d.decryption_error_count ?? 0}</strong>
                    </p>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
                      Review Status: <strong>{d.review_status}</strong> • Computed:{' '}
                      {d.computed_at?.slice(0, 19).replace('T', ' ')}
                    </p>
                    {d.review_status === 'PENDING_REVIEW' && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-200 dark:border-slate-700">
                        <select
                          value={driftStatusById[d.id] || 'REVIEWED_NORMAL'}
                          onChange={(e) => setDriftStatusById((prev) => ({ ...prev, [d.id]: e.target.value }))}
                          className="rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-[11px] bg-white dark:bg-slate-800"
                        >
                          <option value="REVIEWED_NORMAL">REVIEWED_NORMAL</option>
                          <option value="INVESTIGATION_TRIGGERED">INVESTIGATION_TRIGGERED</option>
                          <option value="RETRAINING_RECOMMENDED">RETRAINING_RECOMMENDED</option>
                          <option value="MODEL_DEPRECATION_REQUESTED">MODEL_DEPRECATION_REQUESTED</option>
                        </select>
                        <input
                          type="text"
                          placeholder="Review notes..."
                          value={driftNotesById[d.id] || ''}
                          onChange={(e) => setDriftNotesById((prev) => ({ ...prev, [d.id]: e.target.value }))}
                          className="flex-1 min-w-[110px] rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-[11px] bg-white dark:bg-slate-800"
                        />
                        <button
                          onClick={() => handleReviewDrift(d.id)}
                          className="px-2.5 py-1 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-[11px] font-semibold"
                        >
                          Submit Review
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>

            <div className="ui-surface p-5 rounded-xl space-y-3">
              <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                <Database className="w-4 h-4 text-blue-600 dark:text-blue-400" /> Verified Follow-up Evidence &amp; Outcomes
              </h3>
              <div className="space-y-2 max-h-80 overflow-y-auto text-xs">
                {evidenceRows.map((ev) => (
                  <div key={ev.id} className="p-3 rounded-xl border border-slate-200 dark:border-slate-700 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-800 dark:text-slate-100">{ev.evidence_source_type}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                          STATUS_BADGES[ev.verification_status] || 'bg-slate-100'
                        }`}
                      >
                        {ev.verification_status}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-600 dark:text-slate-300 tabular-nums">
                      {ev.target_endpoint} • {ev.coverage_days}d coverage • Receipt:{' '}
                      {ev.source_receipt_identifier || 'Pending'}
                    </p>
                    {ev.verification_status === 'UNVERIFIED' && (
                      <div className="flex items-center gap-1.5 pt-1">
                        <input
                          type="text"
                          placeholder="External receipt ID (>=8 chars)..."
                          value={receiptByEvidenceId[ev.id] || ''}
                          onChange={(e) =>
                            setReceiptByEvidenceId((prev) => ({ ...prev, [ev.id]: e.target.value }))
                          }
                          className="flex-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-[11px] bg-white dark:bg-slate-800"
                        />
                        <button
                          onClick={() => handleVerifyEvidence(ev.id)}
                          className="px-2.5 py-1 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-[11px] font-semibold"
                        >
                          Verify
                        </button>
                      </div>
                    )}
                    {ev.verification_status === 'VERIFIED' && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        <input
                          type="text"
                          placeholder="Replacement evidence ID..."
                          value={supersedeTargetByEvidenceId[ev.id] || ''}
                          onChange={(e) =>
                            setSupersedeTargetByEvidenceId((prev) => ({ ...prev, [ev.id]: e.target.value }))
                          }
                          className="rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-[11px] w-36 bg-white dark:bg-slate-800"
                        />
                        <input
                          type="text"
                          placeholder="Supersede reason..."
                          value={supersedeReasonByEvidenceId[ev.id] || ''}
                          onChange={(e) =>
                            setSupersedeReasonByEvidenceId((prev) => ({ ...prev, [ev.id]: e.target.value }))
                          }
                          className="flex-1 min-w-[100px] rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-[11px] bg-white dark:bg-slate-800"
                        />
                        <button
                          onClick={() => handleSupersedeEvidence(ev.id)}
                          className="px-2.5 py-1 rounded-lg bg-slate-700 hover:bg-slate-800 text-white text-[11px] font-semibold"
                        >
                          Supersede
                        </button>
                      </div>
                    )}
                  </div>
                ))}
                {outcomeRows.map((out) => (
                  <div key={out.id} className="p-3 rounded-xl border border-blue-200 dark:border-blue-800 bg-blue-50/40 dark:bg-blue-950/30 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-blue-900 dark:text-blue-200">Ground Truth: {out.outcome_state}</span>
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-white dark:bg-slate-900 border border-blue-200 dark:border-blue-800 text-blue-700 dark:text-blue-300">
                        {out.adjudication_status}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-600 dark:text-slate-300">
                      {out.target_endpoint} • Eligible for Training: {String(out.is_training_eligible)}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="ui-surface p-5 rounded-xl space-y-3">
            <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">
              Immutable Feature Catalog (feat-v1.0.0 — Zero Lookahead)
            </h3>
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-[11px]">
                <thead className="bg-slate-50 dark:bg-slate-800/70 text-slate-600 dark:text-slate-300 uppercase">
                  <tr>
                    <th className="px-3 py-2">Feature</th>
                    <th className="px-3 py-2">Group</th>
                    <th className="px-3 py-2">Source</th>
                    <th className="px-3 py-2">Lookahead</th>
                    <th className="px-3 py-2">Imputation</th>
                    <th className="px-3 py-2">Clinical Rationale</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {features.map((f) => (
                    <tr key={f.id}>
                      <td className="px-3 py-2 font-mono font-semibold text-slate-800 dark:text-slate-100">{f.feature_name}</td>
                      <td className="px-3 py-2">{f.feature_group}</td>
                      <td className="px-3 py-2 font-mono">
                        {f.source_table}.{f.source_column}
                      </td>
                      <td className="px-3 py-2 tabular-nums">{f.lookahead_restriction_hours}h</td>
                      <td className="px-3 py-2">{f.imputation_strategy}</td>
                      <td className="px-3 py-2 text-slate-600 dark:text-slate-300">{f.clinical_rationale}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
