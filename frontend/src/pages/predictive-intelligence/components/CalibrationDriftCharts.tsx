import React, { useMemo } from 'react';
import { Activity, AlertTriangle, ShieldAlert } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { GovernedModelVersion, MLDriftMetricItem } from '../../../types';

interface CalibrationDriftChartsProps {
  driftRows: MLDriftMetricItem[];
  versions: GovernedModelVersion[];
}

export const CalibrationDriftCharts: React.FC<CalibrationDriftChartsProps> = ({
  driftRows,
  versions,
}) => {
  const versionLabelById = useMemo(() => {
    const map: Record<string, string> = {};
    versions.forEach((v) => {
      map[v.id] = `${v.model_name || v.target_endpoint} (${v.version})`;
    });
    return map;
  }, [versions]);

  const latestDrift = driftRows[0] || null;

  const psiTrendData = useMemo(() => {
    return [...driftRows]
      .reverse()
      .slice(-14)
      .map((d, idx) => ({
        label: d.computed_at ? d.computed_at.slice(5, 16).replace('T', ' ') : `Run #${idx + 1}`,
        predPsi: Number((d.population_stability_index ?? 0).toFixed(4)),
        maxFeatPsi: Number((d.max_feature_psi ?? 0).toFixed(4)),
      }));
  }, [driftRows]);

  const featurePsiData = useMemo(() => {
    const details = latestDrift?.feature_drift_details || {};
    return Object.entries(details)
      .map(([fname, val]) => ({
        feature: fname.replace(/_/g, ' '),
        psi: Number(Number(val ?? 0).toFixed(4)),
      }))
      .sort((a, b) => b.psi - a.psi)
      .slice(0, 10);
  }, [latestDrift]);

  const calibrationCurveData = useMemo(() => {
    const bins = latestDrift?.calibration_bins || [];
    return bins
      .map((b, idx) => {
        const predicted =
          b.mean_predicted ??
          b.predicted_prob ??
          (b.bin_lower !== undefined && b.bin_upper !== undefined
            ? (b.bin_lower + b.bin_upper) / 2
            : (idx + 0.5) / Math.max(bins.length, 1));
        const observed = b.observed_rate ?? b.observed_freq ?? 0;
        return {
          bin: b.bin_label || `Bin ${idx + 1}`,
          predicted: Number(Number(predicted).toFixed(3)),
          observed: Number(Number(observed).toFixed(3)),
          ideal: Number(Number(predicted).toFixed(3)),
          count: b.count ?? 0,
        };
      })
      .sort((a, b) => a.predicted - b.predicted);
  }, [latestDrift]);

  const decryptionErrors = latestDrift?.decryption_error_count ?? 0;

  return (
    <div
      data-testid="calibration-drift-charts"
      className="ui-surface p-5 rounded-xl space-y-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Activity className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            Live Calibration Reliability, PSI Drift &amp; Snapshot Integrity Telemetry
          </h3>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            {latestDrift
              ? `Latest Window (${versionLabelById[latestDrift.model_version_id] || latestDrift.model_version_id.slice(0, 8)}): ${latestDrift.drift_alert_level}`
              : 'Compute live drift on an APPROVED model version to populate PSI & calibration charts.'}
          </p>
        </div>
        {latestDrift?.alert_dispatched && (
          <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-rose-100 text-rose-800 border border-rose-300">
            Drift Alert Dispatched
          </span>
        )}
      </div>

      {/* Scalar KPI Row: ECE, Brier, O:E Ratio, Decryption Errors */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 tabular-nums">
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
          <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Expected Calibration Error (ECE)</p>
          <p className="text-lg font-bold text-blue-700 dark:text-blue-400 mt-0.5">
            {latestDrift?.expected_calibration_error !== null && latestDrift?.expected_calibration_error !== undefined
              ? latestDrift.expected_calibration_error.toFixed(4)
              : 'N/A'}
          </p>
        </div>
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
          <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Live Brier Score</p>
          <p className="text-lg font-bold text-emerald-700 dark:text-emerald-400 mt-0.5">
            {latestDrift?.brier_score !== null && latestDrift?.brier_score !== undefined
              ? latestDrift.brier_score.toFixed(4)
              : 'N/A'}
          </p>
        </div>
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
          <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Observed : Expected (O:E)</p>
          <p className="text-lg font-bold text-slate-900 dark:text-slate-100 mt-0.5">
            {latestDrift?.observed_to_expected_ratio !== null && latestDrift?.observed_to_expected_ratio !== undefined
              ? latestDrift.observed_to_expected_ratio.toFixed(3)
              : 'N/A'}
          </p>
        </div>
        <div
          className={`p-3 rounded-xl border ${
            decryptionErrors > 0
              ? 'bg-rose-50 dark:bg-rose-950/40 border-rose-300 dark:border-rose-800 text-rose-900 dark:text-rose-200'
              : 'bg-emerald-50/70 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800 text-emerald-900 dark:text-emerald-200'
          }`}
        >
          <p className="text-[10px] font-semibold uppercase flex items-center gap-1">
            {decryptionErrors > 0 ? <ShieldAlert className="w-3.5 h-3.5 text-rose-700" /> : null}
            Snapshot Decryption Errors
          </p>
          <p className="text-lg font-bold mt-0.5">{decryptionErrors}</p>
        </div>
      </div>

      {decryptionErrors > 0 && (
        <div className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-xs text-rose-900 dark:text-rose-200 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-rose-700 shrink-0" />
          <span>
            <strong>Snapshot Custody Alert:</strong> {decryptionErrors} encrypted feature snapshot(s) failed AES-256-GCM
            decryption during drift computation. Verify KMS keyring rotation or AAD integrity.
          </span>
        </div>
      )}

      {/* Charts Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* 1. PSI Trend Chart */}
        <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/40 dark:bg-slate-800/40 space-y-2">
          <h4 className="text-xs font-bold text-slate-800 dark:text-slate-100">PSI Drift Trend (Prediction &amp; Max Feature)</h4>
          <div className="h-56 w-full">
            {psiTrendData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={psiTrendData} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="label" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 10 }} domain={[0, 'auto']} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 10 }} />
                  <ReferenceLine y={0.1} stroke="#d97706" strokeDasharray="3 3" label={{ value: 'Warn 0.10', fontSize: 9, fill: '#b45309' }} />
                  <ReferenceLine y={0.25} stroke="#e11d48" strokeDasharray="3 3" label={{ value: 'Crit 0.25', fontSize: 9, fill: '#be123c' }} />
                  <Line type="monotone" dataKey="predPsi" name="Prediction PSI" stroke="#2563EB" strokeWidth={2} dot={{ r: 3 }} />
                  <Line type="monotone" dataKey="maxFeatPsi" name="Max Feature PSI" stroke="#0d9488" strokeWidth={2} dot={{ r: 3 }} />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-[11px] text-slate-500 text-center px-4">
                No historical PSI drift runs recorded yet.
              </div>
            )}
          </div>
        </div>

        {/* 2. Per-Feature PSI Breakdown */}
        <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/40 dark:bg-slate-800/40 space-y-2">
          <h4 className="text-xs font-bold text-slate-800 dark:text-slate-100">Per-Feature PSI Breakdown (Latest)</h4>
          <div className="h-56 w-full">
            {featurePsiData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={featurePsiData} layout="vertical" margin={{ top: 4, right: 12, left: 10, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" tick={{ fontSize: 10 }} />
                  <YAxis type="category" dataKey="feature" width={115} tick={{ fontSize: 9 }} />
                  <Tooltip />
                  <ReferenceLine x={0.1} stroke="#d97706" strokeDasharray="3 3" />
                  <ReferenceLine x={0.25} stroke="#e11d48" strokeDasharray="3 3" />
                  <Bar dataKey="psi" name="Feature PSI" radius={[0, 4, 4, 0]}>
                    {featurePsiData.map((entry, idx) => (
                      <Cell
                        key={idx}
                        fill={entry.psi >= 0.25 ? '#e11d48' : entry.psi >= 0.1 ? '#d97706' : '#059669'}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-[11px] text-slate-500 text-center px-4">
                No per-feature PSI breakdown available for the latest drift snapshot.
              </div>
            )}
          </div>
        </div>

        {/* 3. Calibration Reliability Curve */}
        <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/40 dark:bg-slate-800/40 space-y-2">
          <h4 className="text-xs font-bold text-slate-800 dark:text-slate-100">Calibration Reliability Curve (Predicted vs Observed)</h4>
          <div className="h-56 w-full">
            {calibrationCurveData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={calibrationCurveData} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="predicted" type="number" domain={[0, 1]} tick={{ fontSize: 10 }} />
                  <YAxis domain={[0, 1]} tick={{ fontSize: 10 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 10 }} />
                  <Line type="linear" dataKey="ideal" name="Ideal Diagonal" stroke="#94a3b8" strokeDasharray="4 4" dot={false} />
                  <Line type="monotone" dataKey="observed" name="Observed Event Rate" stroke="#2563EB" strokeWidth={2.5} dot={{ r: 3.5 }} />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-[11px] text-slate-500 text-center px-4">
                Calibration reliability bins require ≥5 linked ground-truth outcomes in the drift window.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
