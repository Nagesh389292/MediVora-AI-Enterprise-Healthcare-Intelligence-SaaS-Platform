import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Brain,
  CheckCircle2,
  ClipboardList,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
} from 'lucide-react';
import { predictiveIntelligenceApi } from '../../services/api';
import {
  CapacityForecastResponse,
  CareGapItem,
  CareGapSummaryResponse,
  SentinelPredictiveOverview,
} from '../../types';

export const SentinelPredictiveCareGapTab: React.FC = () => {
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [sentinelOv, setSentinelOv] = useState<SentinelPredictiveOverview | null>(null);
  const [careGaps, setCareGaps] = useState<CareGapSummaryResponse | null>(null);
  const [capacity, setCapacity] = useState<CapacityForecastResponse | null>(null);
  const [actingGapId, setActingGapId] = useState<string | null>(null);
  const [noteByGap, setNoteByGap] = useState<Record<string, string>>({});

  const loadTabData = async () => {
    setLoading(true);
    setErr(null);
    try {
      const [ov, cg, cap] = await Promise.all([
        predictiveIntelligenceApi.getSentinelOverview(),
        predictiveIntelligenceApi.getCareGaps({ limit: 30 }),
        predictiveIntelligenceApi.getCapacityForecast(),
      ]);
      setSentinelOv(ov);
      setCareGaps(cg);
      setCapacity(cap);
    } catch (e: any) {
      setErr(e?.response?.data?.detail || 'Failed to load Predictive Risk, Care Gaps, and Capacity Forecast.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTabData();
  }, []);

  const handleGapAction = async (gap: CareGapItem, action: 'ACKNOWLEDGE' | 'RESOLVE' | 'ESCALATE') => {
    setActingGapId(gap.gap_id);
    setErr(null);
    setBanner(null);
    const notes =
      (noteByGap[gap.gap_id] || '').trim() ||
      `Nurse Navigator ${action.toLowerCase()} action documented in Sentinel Tab 7.`;
    try {
      const res = await predictiveIntelligenceApi.actOnCareGap(gap.gap_id, {
        patient_id: gap.patient_id,
        gap_category: gap.gap_category,
        action,
        resolution_notes: notes,
      });
      setBanner(`Care gap ${gap.gap_id.slice(0, 8)} updated -> ${res.status}`);
      await loadTabData();
    } catch (e: any) {
      setErr(e?.response?.data?.detail || 'Failed to execute care-gap navigator action.');
    } finally {
      setActingGapId(null);
    }
  };

  if (loading) {
    return (
      <div className="bg-white p-8 rounded-2xl border border-slate-200 text-xs text-slate-500 flex items-center gap-2">
        <RefreshCw className="w-4 h-4 animate-spin text-purple-600" />
        Loading Phase 5 Predictive Risk, Care Gaps &amp; Capacity Forecast...
      </div>
    );
  }

  return (
    <div data-testid="sentinel-tab-7-panel" className="space-y-6">
      {err && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{err}</span>
        </div>
      )}
      {banner && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{banner}</span>
        </div>
      )}

      {/* Top Unified Summary Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-xs">
          <div className="text-[11px] font-semibold text-slate-500 uppercase">High/Critical Predictions</div>
          <div className="text-2xl font-bold text-rose-700 mt-1">
            {(sentinelOv?.high_risk_count ?? 0) + (sentinelOv?.critical_risk_count ?? 0)}
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">
            {sentinelOv?.unreviewed_high_critical_count ?? 0} pending clinician sign-off
          </div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-xs">
          <div className="text-[11px] font-semibold text-slate-500 uppercase">Open Care Gaps</div>
          <div className="text-2xl font-bold text-amber-700 mt-1">{careGaps?.total_gaps ?? 0}</div>
          <div className="text-[10px] text-slate-400 mt-0.5">
            {careGaps?.critical_count ?? 0} critical continuity gaps
          </div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-xs">
          <div className="text-[11px] font-semibold text-slate-500 uppercase">Departments in 48h Surge</div>
          <div className="text-2xl font-bold text-indigo-700 mt-1">{capacity?.departments_at_surge_risk ?? 0}</div>
          <div className="text-[10px] text-slate-400 mt-0.5">
            Facility current: {capacity?.facility_current_occupancy_pct ?? 0}%
          </div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-xs">
          <div className="text-[11px] font-semibold text-slate-500 uppercase">LOS Bottleneck Alerts</div>
          <div className="text-2xl font-bold text-slate-900 mt-1">{capacity?.flagged_discharge_bottlenecks ?? 0}</div>
          <div className="text-[10px] text-slate-400 mt-0.5">ELOS vs ALOS &gt; +12h variance</div>
        </div>
      </div>

      {/* Care-Gap Priority Navigator Queue + Predictive Safety Advisories */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 bg-white p-5 rounded-2xl border border-slate-200 shadow-xs space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <ClipboardList className="w-4 h-4 text-amber-600" />
              Nurse Navigator Proactive Care-Gap Queue (Non-Autonomous)
            </h3>
            <button
              onClick={loadTabData}
              className="text-xs font-semibold text-purple-700 hover:underline flex items-center gap-1"
            >
              <RefreshCw className="w-3 h-3" /> Refresh
            </button>
          </div>
          <div className="space-y-2.5 max-h-[420px] overflow-y-auto pr-1">
            {(careGaps?.gaps || []).length === 0 ? (
              <p className="text-xs text-slate-500">Zero open continuity care gaps detected across active charts.</p>
            ) : (
              careGaps?.gaps.map((g) => (
                <div key={g.gap_id} className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="text-xs font-bold text-slate-900">{g.patient_name}</span>
                      <span className="text-[10px] text-slate-500 ml-1.5">({g.mrn})</span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <span className="px-2 py-0.5 rounded bg-white border border-slate-200 text-[10px] font-semibold text-slate-700">
                        {g.navigator_status}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          g.severity === 'CRITICAL'
                            ? 'bg-rose-100 text-rose-800'
                            : g.severity === 'HIGH'
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-sky-100 text-sky-800'
                        }`}
                      >
                        {g.severity}
                      </span>
                    </div>
                  </div>
                  <div className="text-xs font-semibold text-slate-800">{g.title}</div>
                  <p className="text-[11px] text-slate-600">{g.detail}</p>
                  <div className="flex flex-col sm:flex-row gap-2 pt-1">
                    <input
                      type="text"
                      placeholder="Outreach / resolution note..."
                      value={noteByGap[g.gap_id] || ''}
                      onChange={(e) => setNoteByGap((prev) => ({ ...prev, [g.gap_id]: e.target.value }))}
                      className="flex-1 rounded-lg border border-slate-300 px-2.5 py-1 text-[11px] bg-white"
                    />
                    <div className="flex items-center gap-1.5">
                      <button
                        onClick={() => handleGapAction(g, 'ACKNOWLEDGE')}
                        disabled={actingGapId === g.gap_id}
                        className="px-2.5 py-1 rounded-lg bg-slate-200 hover:bg-slate-300 text-slate-800 text-[11px] font-semibold"
                      >
                        Ack
                      </button>
                      <button
                        onClick={() => handleGapAction(g, 'ESCALATE')}
                        disabled={actingGapId === g.gap_id}
                        className="px-2.5 py-1 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-semibold"
                      >
                        Escalate
                      </button>
                      <button
                        onClick={() => handleGapAction(g, 'RESOLVE')}
                        disabled={actingGapId === g.gap_id}
                        className="px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-semibold"
                      >
                        Resolve
                      </button>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="lg:col-span-5 bg-white p-5 rounded-2xl border border-slate-200 shadow-xs space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Brain className="w-4 h-4 text-indigo-600" />
              High-Risk Predictive Work Queue
            </h3>
            <Link to="/predictive-intelligence" className="text-xs font-semibold text-indigo-700 hover:underline">
              Open Full Console &rarr;
            </Link>
          </div>
          <div className="space-y-2 max-h-[420px] overflow-y-auto">
            {(sentinelOv?.active_safety_alerts || []).length === 0 ? (
              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-600">
                No active HIGH/CRITICAL predictive alerts awaiting bedside action.
              </div>
            ) : (
              sentinelOv?.active_safety_alerts.map((a) => (
                <div key={a.id} className="p-3 rounded-xl border border-slate-200 bg-slate-50 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-900">{a.alert_category}</span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                        a.severity === 'CRITICAL' ? 'bg-rose-100 text-rose-800' : 'bg-amber-100 text-amber-800'
                      }`}
                    >
                      {a.severity}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-600">
                    Probability: <strong>{a.risk_score !== null ? `${(a.risk_score * 100).toFixed(1)}%` : 'N/A'}</strong> •
                    Advisory Only (Requires clinician confirmation)
                  </p>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* 24h / 48h / 7d Capacity Matrix & ELOS vs ALOS Discharge Bottlenecks */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-xs space-y-3">
          <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <TrendingUp className="w-4 h-4 text-purple-600" />
            Departmental Bed Occupancy Forecast (24h / 48h / 7d)
          </h3>
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-[11px]">
              <thead className="bg-slate-50 text-slate-600 uppercase">
                <tr>
                  <th className="px-3 py-2">Department</th>
                  <th className="px-3 py-2">Now</th>
                  <th className="px-3 py-2">24h</th>
                  <th className="px-3 py-2">48h</th>
                  <th className="px-3 py-2">7d</th>
                  <th className="px-3 py-2">Surge Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(capacity?.department_forecasts || []).map((df) => (
                  <tr key={df.department_id}>
                    <td className="px-3 py-2 font-semibold text-slate-800">{df.department_name}</td>
                    <td className="px-3 py-2">{df.current_occupancy_pct}%</td>
                    <td className="px-3 py-2 font-semibold">{df.projected_24h_pct}%</td>
                    <td className="px-3 py-2 font-semibold">{df.projected_48h_pct}%</td>
                    <td className="px-3 py-2">{df.projected_7d_pct}%</td>
                    <td className="px-3 py-2">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          df.surge_risk_level === 'CRITICAL_SURGE'
                            ? 'bg-rose-100 text-rose-800'
                            : df.surge_risk_level === 'WARNING_ELEVATED'
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-emerald-100 text-emerald-800'
                        }`}
                      >
                        {df.surge_risk_level}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-xs space-y-3">
          <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <Activity className="w-4 h-4 text-rose-600" />
            ELOS vs ALOS Discharge Bottleneck Predictor
          </h3>
          <div className="overflow-x-auto max-h-72 overflow-y-auto">
            <table className="min-w-full text-left text-[11px]">
              <thead className="bg-slate-50 text-slate-600 uppercase">
                <tr>
                  <th className="px-3 py-2">Patient</th>
                  <th className="px-3 py-2">ALOS (h)</th>
                  <th className="px-3 py-2">ELOS (h)</th>
                  <th className="px-3 py-2">Variance</th>
                  <th className="px-3 py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(capacity?.los_bottlenecks || []).slice(0, 10).map((b) => (
                  <tr key={b.encounter_id}>
                    <td className="px-3 py-2 font-semibold text-slate-800">{b.patient_name}</td>
                    <td className="px-3 py-2">{b.actual_los_hours}h</td>
                    <td className="px-3 py-2">{b.expected_los_hours}h</td>
                    <td className={`px-3 py-2 font-bold ${b.los_variance_hours > 12 ? 'text-rose-700' : 'text-slate-600'}`}>
                      {b.los_variance_hours >= 0 ? `+${b.los_variance_hours}h` : `${b.los_variance_hours}h`}
                    </td>
                    <td className="px-3 py-2">
                      {b.bottleneck_flagged ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-rose-100 text-rose-800 text-[10px] font-bold">
                          <ShieldAlert className="w-3 h-3" /> DELAY RISK
                        </span>
                      ) : (
                        <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-bold">
                          ON TRACK
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};
