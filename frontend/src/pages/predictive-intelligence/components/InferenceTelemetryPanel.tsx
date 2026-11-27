import React from 'react';
import { Cpu, Gauge, Layers, Zap } from 'lucide-react';
import { InferenceTelemetryResponse } from '../../../types';

interface InferenceTelemetryPanelProps {
  telemetry: InferenceTelemetryResponse | null;
}

export const InferenceTelemetryPanel: React.FC<InferenceTelemetryPanelProps> = ({ telemetry }) => {
  return (
    <div
      data-testid="inference-telemetry-panel"
      className="ui-surface p-5 rounded-xl space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Gauge className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            Inference Serving Telemetry &amp; Champion vs Shadow Rollout Parity
          </h3>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            Bounded concurrency &amp; timeout-guarded scoring performance ({telemetry?.window_days ?? 30}d window •{' '}
            <code>{telemetry?.validation_scope || 'SYNTHETIC_WORKFLOW_VALIDATION_ONLY'}</code>).
          </p>
        </div>
        <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 border border-slate-200 dark:border-slate-700 tabular-nums">
          Total Logs: {telemetry?.total_predictions ?? 0}
        </span>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 tabular-nums">
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
          <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase flex items-center gap-1">
            <Zap className="w-3 h-3 text-blue-600 dark:text-blue-400" /> Latency p50 / p95
          </p>
          <p className="text-base font-bold text-slate-900 dark:text-slate-100 mt-0.5">
            {telemetry ? `${telemetry.latency_p50_ms}ms / ${telemetry.latency_p95_ms}ms` : 'Unavailable'}
          </p>
        </div>
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
          <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase flex items-center gap-1">
            <Cpu className="w-3 h-3 text-emerald-600 dark:text-emerald-400" /> Model Cache Hit Rate
          </p>
          <p className="text-base font-bold text-emerald-700 dark:text-emerald-400 mt-0.5">
            {telemetry ? `${(telemetry.cache_hit_rate * 100).toFixed(1)}%` : 'Unavailable'}
          </p>
        </div>
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
          <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Abstention Rate</p>
          <p className="text-base font-bold text-amber-700 dark:text-amber-400 mt-0.5">
            {telemetry ? `${(telemetry.abstention_rate * 100).toFixed(1)}%` : 'Unavailable'}
          </p>
        </div>
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
          <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase flex items-center gap-1">
            <Layers className="w-3 h-3 text-teal-600 dark:text-teal-400" /> Champion / Shadow Runs
          </p>
          <p className="text-base font-bold text-slate-900 dark:text-slate-100 mt-0.5">
            {telemetry ? `${telemetry.champion_predictions} / ${telemetry.shadow_predictions}` : 'Unavailable'}
          </p>
        </div>
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
          <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Shadow Tier Disagreement</p>
          <p className="text-base font-bold text-blue-700 dark:text-blue-400 mt-0.5">
            {telemetry ? `${(telemetry.shadow_disagreement_rate * 100).toFixed(1)}%` : 'Unavailable'}
          </p>
        </div>
      </div>

      {telemetry && telemetry.recent_shadow_comparisons.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-[11px] border border-slate-200 dark:border-slate-700 rounded-xl overflow-hidden">
            <thead className="bg-slate-50 dark:bg-slate-800/70 text-slate-600 dark:text-slate-300 uppercase">
              <tr>
                <th className="px-3 py-2">Endpoint</th>
                <th className="px-3 py-2">Champion</th>
                <th className="px-3 py-2">Shadow</th>
                <th className="px-3 py-2">Prob Delta</th>
                <th className="px-3 py-2">Parity Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800 tabular-nums">
              {telemetry.recent_shadow_comparisons.slice(0, 6).map((c) => (
                <tr key={c.shadow_prediction_id}>
                  <td className="px-3 py-2 font-medium text-slate-800 dark:text-slate-100">{c.target_endpoint}</td>
                  <td className="px-3 py-2">
                    {c.champion_version}: {c.champion_prob !== null ? `${(c.champion_prob * 100).toFixed(1)}%` : 'N/A'} (
                    {c.champion_tier || 'N/A'})
                  </td>
                  <td className="px-3 py-2">
                    {c.shadow_version}: {c.shadow_prob !== null ? `${(c.shadow_prob * 100).toFixed(1)}%` : 'N/A'} (
                    {c.shadow_tier || 'N/A'})
                  </td>
                  <td className="px-3 py-2 font-mono">
                    {c.abs_prob_delta !== null ? `${(c.abs_prob_delta * 100).toFixed(2)}%` : '—'}
                  </td>
                  <td className="px-3 py-2">
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                        c.tier_disagreement ? 'bg-amber-100 text-amber-800' : 'bg-emerald-100 text-emerald-800'
                      }`}
                    >
                      {c.tier_disagreement ? 'TIER_DIVERGENCE' : 'ALIGNED'}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-[11px] text-slate-500 dark:text-slate-400">
          No paired SHADOW evaluations recorded in this window yet. Stage an APPROVED version as SHADOW to compare
          predictions silently without emitting clinical alerts.
        </p>
      )}
    </div>
  );
};
