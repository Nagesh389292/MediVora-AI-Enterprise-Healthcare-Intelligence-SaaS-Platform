import React, { useMemo, useState } from 'react';
import { GitCompare, ShieldCheck } from 'lucide-react';
import { GovernedModelVersion } from '../../../types';

interface ModelVersionComparisonPanelProps {
  versions: GovernedModelVersion[];
}

const STAGE_BADGE: Record<string, string> = {
  CHAMPION: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  SHADOW: 'bg-blue-100 text-blue-800 border-blue-300',
  CANARY: 'bg-amber-100 text-amber-800 border-amber-300',
  NONE: 'bg-slate-100 text-slate-700 border-slate-300',
};

const extractMetric = (metrics: Record<string, any> | undefined, key: string): string => {
  if (!metrics) return '—';
  const direct = metrics[key] ?? metrics?.holdout_test?.[key] ?? metrics?.calibrated_champion_holdout?.[key];
  if (typeof direct === 'number') return direct.toFixed(4);
  if (typeof direct === 'string') return direct;
  return '—';
};

export const ModelVersionComparisonPanel: React.FC<ModelVersionComparisonPanelProps> = ({ versions }) => {
  const [leftId, setLeftId] = useState<string>('');
  const [rightId, setRightId] = useState<string>('');

  const effectiveLeft = useMemo(() => {
    return versions.find((v) => v.id === leftId) || versions[0] || null;
  }, [versions, leftId]);

  const effectiveRight = useMemo(() => {
    return versions.find((v) => v.id === rightId) || versions[1] || versions[0] || null;
  }, [versions, rightId]);

  return (
    <div
      data-testid="model-version-comparison-panel"
      className="ui-surface p-5 rounded-xl space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <GitCompare className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            Live Governed Model Version Comparison &amp; Lineage
          </h3>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            Side-by-side comparison of registered MLModelVersion artifacts, deployment stages, and synthetic holdout
            metrics (<code>SYNTHETIC_WORKFLOW_VALIDATION_ONLY</code>).
          </p>
        </div>
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800 tabular-nums">
          <ShieldCheck className="w-3.5 h-3.5" /> {versions.length} Registered Version(s)
        </span>
      </div>

      {versions.length === 0 ? (
        <p className="text-xs text-slate-500">No governed model versions registered yet.</p>
      ) : (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-[10px] font-semibold text-slate-500 uppercase mb-1">
                Baseline / Champion Version (A)
              </label>
              <select
                value={effectiveLeft?.id || ''}
                onChange={(e) => setLeftId(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs bg-white"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.model_name || v.target_endpoint} — {v.version} [{v.status} / {v.deployment_stage || 'NONE'}]
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-semibold text-slate-500 uppercase mb-1">
                Candidate / Shadow Version (B)
              </label>
              <select
                value={effectiveRight?.id || ''}
                onChange={(e) => setRightId(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs bg-white"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.model_name || v.target_endpoint} — {v.version} [{v.status} / {v.deployment_stage || 'NONE'}]
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-xs border border-slate-200 rounded-xl overflow-hidden">
              <thead className="bg-slate-50 text-slate-600 text-[11px] uppercase">
                <tr>
                  <th className="px-3 py-2">Dimension</th>
                  <th className="px-3 py-2">Version A ({effectiveLeft?.version})</th>
                  <th className="px-3 py-2">Version B ({effectiveRight?.version})</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-[11px]">
                <tr>
                  <td className="px-3 py-2 font-semibold text-slate-700">Endpoint</td>
                  <td className="px-3 py-2">{effectiveLeft?.target_endpoint}</td>
                  <td className="px-3 py-2">{effectiveRight?.target_endpoint}</td>
                </tr>
                <tr>
                  <td className="px-3 py-2 font-semibold text-slate-700">Governance Status / Stage</td>
                  <td className="px-3 py-2">
                    <span className="font-semibold">{effectiveLeft?.status}</span>{' '}
                    <span
                      className={`ml-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                        STAGE_BADGE[effectiveLeft?.deployment_stage || 'NONE'] || STAGE_BADGE.NONE
                      }`}
                    >
                      {effectiveLeft?.deployment_stage || 'NONE'} ({effectiveLeft?.traffic_split_pct ?? 0}%)
                    </span>
                  </td>
                  <td className="px-3 py-2">
                    <span className="font-semibold">{effectiveRight?.status}</span>{' '}
                    <span
                      className={`ml-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                        STAGE_BADGE[effectiveRight?.deployment_stage || 'NONE'] || STAGE_BADGE.NONE
                      }`}
                    >
                      {effectiveRight?.deployment_stage || 'NONE'} ({effectiveRight?.traffic_split_pct ?? 0}%)
                    </span>
                  </td>
                </tr>
                <tr>
                  <td className="px-3 py-2 font-semibold text-slate-700">AUROC / AUPRC</td>
                  <td className="px-3 py-2 font-mono">
                    {extractMetric(effectiveLeft?.evaluation_metrics, 'auroc')} /{' '}
                    {extractMetric(effectiveLeft?.evaluation_metrics, 'auprc')}
                  </td>
                  <td className="px-3 py-2 font-mono">
                    {extractMetric(effectiveRight?.evaluation_metrics, 'auroc')} /{' '}
                    {extractMetric(effectiveRight?.evaluation_metrics, 'auprc')}
                  </td>
                </tr>
                <tr>
                  <td className="px-3 py-2 font-semibold text-slate-700">Brier / ECE</td>
                  <td className="px-3 py-2 font-mono">
                    {extractMetric(effectiveLeft?.evaluation_metrics, 'brier_score')} /{' '}
                    {extractMetric(effectiveLeft?.evaluation_metrics, 'ece')}
                  </td>
                  <td className="px-3 py-2 font-mono">
                    {extractMetric(effectiveRight?.evaluation_metrics, 'brier_score')} /{' '}
                    {extractMetric(effectiveRight?.evaluation_metrics, 'ece')}
                  </td>
                </tr>
                <tr>
                  <td className="px-3 py-2 font-semibold text-slate-700">Feature Set / Approvals</td>
                  <td className="px-3 py-2">
                    {effectiveLeft?.feature_set_version} ({effectiveLeft?.approvals?.length ?? 0} receipts)
                  </td>
                  <td className="px-3 py-2">
                    {effectiveRight?.feature_set_version} ({effectiveRight?.approvals?.length ?? 0} receipts)
                  </td>
                </tr>
                <tr>
                  <td className="px-3 py-2 font-semibold text-slate-700">Artifact SHA-256 / MLflow Run</td>
                  <td className="px-3 py-2 font-mono">
                    {effectiveLeft?.artifact_sha256.slice(0, 14)}... • {effectiveLeft?.mlflow_run_id || 'local-registry'}
                  </td>
                  <td className="px-3 py-2 font-mono">
                    {effectiveRight?.artifact_sha256.slice(0, 14)}... • {effectiveRight?.mlflow_run_id || 'local-registry'}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
};
