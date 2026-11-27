import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  BookmarkCheck,
  CheckCircle2,
  Download,
  Filter,
  RefreshCw,
  Save,
  Sliders,
  Trash2,
  TrendingUp,
  UserPlus,
} from 'lucide-react';
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { predictiveIntelligenceApi } from '../../services/api';
import {
  CapacityForecastResponse,
  WorkforceCapacityResponse,
  WorkforceCapacityScenarioItem,
} from '../../types';
const Clinical3DTelemetryStage = React.lazy(() =>
  import('../../components/dashboard/Clinical3DTelemetryStage').then((m) => ({
    default: m.Clinical3DTelemetryStage,
  }))
);

const ACTION_BADGE: Record<string, string> = {
  IN_HOUSE_HIRING: 'bg-rose-50 text-rose-700 border-rose-200',
  CROSS_SKILL_INTERNAL: 'bg-amber-50 text-amber-700 border-amber-200',
  BALANCED_BENCH_OK: 'bg-emerald-50 text-emerald-700 border-emerald-200',
};

export const WorkforceCapacityStudioPage: React.FC = () => {
  const [data, setData] = useState<WorkforceCapacityResponse | null>(null);
  const [wingCap, setWingCap] = useState<CapacityForecastResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [demandGrowthPct, setDemandGrowthPct] = useState<number>(4);
  const [bestCaseUpsidePct, setBestCaseUpsidePct] = useState<number>(14);
  const [practiceFilter, setPracticeFilter] = useState<string>('ALL');

  const [scenarios, setScenarios] = useState<WorkforceCapacityScenarioItem[]>([]);
  const [scenarioName, setScenarioName] = useState<string>('');
  const [scenarioNotes, setScenarioNotes] = useState<string>('');
  const [savingScenario, setSavingScenario] = useState<boolean>(false);
  const [scenarioMsg, setScenarioMsg] = useState<string | null>(null);

  const loadScenarios = async () => {
    try {
      const list = await predictiveIntelligenceApi.listWorkforceScenarios();
      setScenarios(list);
    } catch {
      // Optional list load should not block primary capacity studio analytics
    }
  };

  useEffect(() => {
    loadScenarios();
  }, []);

  const handleSaveScenario = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!scenarioName.trim()) return;
    setSavingScenario(true);
    setScenarioMsg(null);
    setError(null);
    try {
      await predictiveIntelligenceApi.saveWorkforceScenario({
        scenario_name: scenarioName.trim(),
        practice_area: practiceFilter,
        demand_growth_pct: demandGrowthPct,
        best_case_upside_pct: bestCaseUpsidePct,
        notes: scenarioNotes.trim() || undefined,
      });
      setScenarioName('');
      setScenarioNotes('');
      setScenarioMsg('Scenario persisted to PostgreSQL with audit trail.');
      await loadScenarios();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to save workforce scenario.');
    } finally {
      setSavingScenario(false);
    }
  };

  const handleLoadScenario = (item: WorkforceCapacityScenarioItem) => {
    setDemandGrowthPct(item.demand_growth_pct);
    setBestCaseUpsidePct(item.best_case_upside_pct);
    setPracticeFilter(item.practice_area || 'ALL');
    setScenarioMsg(`Loaded scenario "${item.scenario_name}".`);
  };

  const handleArchiveScenario = async (scenarioId: string) => {
    setScenarioMsg(null);
    try {
      await predictiveIntelligenceApi.archiveWorkforceScenario(scenarioId);
      setScenarios((prev) => prev.filter((s) => s.id !== scenarioId));
      setScenarioMsg('Scenario archived cleanly.');
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Unable to archive scenario.');
    }
  };

  const loadForecast = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [wf, cap] = await Promise.all([
        predictiveIntelligenceApi.getWorkforceCapacity({
          demand_growth_pct: demandGrowthPct,
          best_case_upside_pct: bestCaseUpsidePct,
          practice: practiceFilter === 'ALL' ? undefined : practiceFilter,
        }),
        predictiveIntelligenceApi.getCapacityForecast(),
      ]);
      setData(wf);
      setWingCap(cap);
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to compute capacity planning forecast.');
    } finally {
      setLoading(false);
    }
  }, [demandGrowthPct, bestCaseUpsidePct, practiceFilter]);

  useEffect(() => {
    loadForecast();
  }, [loadForecast]);

  const exportCsv = () => {
    if (!data) return;
    const headers = [
      'Practice Area',
      'Role',
      'Supply FTE',
      'Demand FTE',
      'Bench Buffer FTE',
      'Net FTE Gap',
      'Utilization %',
      'Recommended Action',
    ];
    const rows = data.practice_roles.map((r) => [
      `"${r.practice_area}"`,
      `"${r.role_name}"`,
      r.supply_fte,
      r.demand_fte,
      r.bench_buffer_fte,
      r.net_fte_gap,
      r.utilization_pct,
      r.recommended_action,
    ]);
    const csv = [headers.join(','), ...rows.map((row) => row.join(','))].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'medivora_workforce_capacity_plan.csv';
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div data-testid="workforce-capacity-studio" className="space-y-6">
      {/* Crisp Editorial Header */}
      <div className="ui-surface rounded-xl p-6 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200/80 dark:border-blue-800">
              Workforce Strategy &amp; Operations BI
            </span>
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 border border-teal-200/80 dark:border-teal-800">
              3-Quarter Rolling Runway (Q+1 / Q+2 + Q+3 Best-Case)
            </span>
          </div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100 tracking-tight">
            Hospital &amp; Clinical Workforce Capacity Planning
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 max-w-3xl leading-relaxed">
            Reconciles raw encounter &amp; operational streams, dampens anomalous demand swings before executive review,
            models role- and practice-level supply vs demand, and flags in-house hiring or internal cross-skilling.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 self-start lg:self-auto">
          <button
            type="button"
            onClick={exportCsv}
            disabled={!data}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-200 transition"
          >
            <Download className="w-3.5 h-3.5" />
            Export Plan CSV
          </button>
          <button
            type="button"
            onClick={loadForecast}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-xs font-semibold shadow-xs transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Recalculate Models
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-xs text-rose-800 dark:text-rose-200 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        <div className="ui-surface rounded-xl p-4">
          <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Records Profiled</span>
          <div className="text-2xl font-bold text-slate-900 dark:text-slate-100 tabular-nums mt-1">
            {data?.data_preparation.records_profiled.toLocaleString() ?? '—'}
          </div>
          <span className="text-[10px] text-emerald-700 dark:text-emerald-400 font-semibold tabular-nums">
            {data?.data_preparation.sources_combined.length ?? 5} source tables reconciled
          </span>
        </div>
        <div className="ui-surface rounded-xl p-4">
          <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Outliers Corrected (IQR)</span>
          <div className="text-2xl font-bold text-amber-700 dark:text-amber-400 tabular-nums mt-1">
            {data?.data_preparation.anomalies_corrected ?? 0}
          </div>
          <span className="text-[10px] text-slate-400 tabular-nums">
            Fence &le; {data?.data_preparation.outlier_upper_fence ?? 0} units/qtr
          </span>
        </div>
        <div className="ui-surface rounded-xl p-4">
          <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Q+2 Supply Gap</span>
          <div
            className={`text-2xl font-bold tabular-nums mt-1 ${
              (data?.rolling_quarters[1]?.net_gap_units ?? 0) < 0 ? 'text-rose-600 dark:text-rose-400' : 'text-emerald-700 dark:text-emerald-400'
            }`}
          >
            {data?.rolling_quarters[1]?.net_gap_units ?? 0}
          </div>
          <span className="text-[10px] text-slate-400 tabular-nums">
            Conf: {data?.rolling_quarters[1]?.confidence_pct ?? 81}%
          </span>
        </div>
        <div className="ui-surface rounded-xl p-4">
          <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">In-House Hiring Signals</span>
          <div className="text-2xl font-bold text-blue-700 dark:text-blue-400 tabular-nums mt-1">
            {data?.practice_roles.filter((r) => r.recommended_action === 'IN_HOUSE_HIRING').length ?? 0}
          </div>
          <span className="text-[10px] text-slate-400">Roles flagged ahead of locums</span>
        </div>
        <div className="ui-surface rounded-xl p-4">
          <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Backtest Accuracy (MAPE)</span>
          <div className="text-2xl font-bold text-slate-900 dark:text-slate-100 tabular-nums mt-1">
            {data?.forecast_accuracy.mean_abs_pct_error_mape ?? 0}%
          </div>
          <span className="text-[10px] text-slate-400 tabular-nums">
            Bias: {data?.forecast_accuracy.mean_forecast_bias_pct ?? 0}%
          </span>
        </div>
      </div>

      {/* Interactive Scenario & Practice Slicer Controls */}
      <div className="ui-surface rounded-xl p-5 grid grid-cols-1 md:grid-cols-3 gap-5 items-center">
        <div>
          <div className="flex items-center justify-between text-xs mb-1.5">
            <span className="font-bold text-slate-700 dark:text-slate-200 flex items-center gap-1.5">
              <Sliders className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
              Demand Growth Sensitivity
            </span>
            <span className="font-mono font-bold text-blue-700 dark:text-blue-400 tabular-nums">{demandGrowthPct >= 0 ? `+${demandGrowthPct}%` : `${demandGrowthPct}%`}</span>
          </div>
          <input
            type="range"
            min={-15}
            max={30}
            value={demandGrowthPct}
            onChange={(e) => setDemandGrowthPct(Number(e.target.value))}
            className="w-full accent-blue-600"
          />
        </div>

        <div>
          <div className="flex items-center justify-between text-xs mb-1.5">
            <span className="font-bold text-slate-700 dark:text-slate-200 flex items-center gap-1.5">
              <TrendingUp className="w-3.5 h-3.5 text-teal-600 dark:text-teal-400" />
              Q+3 Best-Case Upside
            </span>
            <span className="font-mono font-bold text-teal-700 dark:text-teal-400 tabular-nums">+{bestCaseUpsidePct}%</span>
          </div>
          <input
            type="range"
            min={0}
            max={35}
            value={bestCaseUpsidePct}
            onChange={(e) => setBestCaseUpsidePct(Number(e.target.value))}
            className="w-full accent-teal-600"
          />
        </div>

        <div>
          <label className="text-xs font-bold text-slate-700 dark:text-slate-200 flex items-center gap-1.5 mb-1.5">
            <Filter className="w-3.5 h-3.5 text-slate-500" />
            Practice / Service Line Slice
          </label>
          <select
            value={practiceFilter}
            onChange={(e) => setPracticeFilter(e.target.value)}
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-800 font-medium text-slate-800 dark:text-slate-100"
          >
            <option value="ALL">All Hospital Practices &amp; Roles</option>
            <option value="Critical Care">Critical Care &amp; ICU</option>
            <option value="Emergency">Emergency &amp; Acute Triage</option>
            <option value="Cardiology">Cardiology &amp; Transitional Care</option>
            <option value="Hospital Medicine">Inpatient Hospital Medicine</option>
            <option value="Diagnostics">Diagnostics &amp; Lab Operations</option>
            <option value="Pharmacy">Clinical Pharmacy</option>
          </select>
        </div>
      </div>

      {/* Phase 6A Persisted Capacity Planning Scenarios */}
      <div className="ui-surface rounded-xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <BookmarkCheck className="w-4 h-4 text-teal-600 dark:text-teal-400" />
              Persisted Workforce Planning Scenarios
            </h2>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Save audited planning assumptions (growth %, Q+3 upside, practice slice) and reload snapshots across reviews.
            </p>
          </div>
          {scenarioMsg && (
            <span className="text-[11px] font-semibold text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 px-2.5 py-1 rounded-full">
              {scenarioMsg}
            </span>
          )}
        </div>

        <form onSubmit={handleSaveScenario} className="grid grid-cols-1 md:grid-cols-12 gap-3 items-center">
          <input
            type="text"
            value={scenarioName}
            onChange={(e) => setScenarioName(e.target.value)}
            placeholder="Scenario name (e.g., Q1 Cardiology +8% Surge)"
            minLength={3}
            maxLength={120}
            required
            className="md:col-span-4 rounded-lg border border-slate-200 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100"
          />
          <input
            type="text"
            value={scenarioNotes}
            onChange={(e) => setScenarioNotes(e.target.value)}
            placeholder="Assumptions / executive note (optional)"
            maxLength={500}
            className="md:col-span-5 rounded-lg border border-slate-200 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100"
          />
          <button
            type="submit"
            disabled={savingScenario || !scenarioName.trim()}
            className="md:col-span-3 inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 dark:bg-teal-600 dark:hover:bg-teal-700 disabled:opacity-50 text-white text-xs font-semibold transition"
          >
            <Save className="w-3.5 h-3.5" />
            {savingScenario ? 'Saving...' : 'Save Scenario Snapshot'}
          </button>
        </form>

        {scenarios.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-1">
            {scenarios.slice(0, 6).map((sc) => (
              <div
                key={sc.id}
                className="rounded-xl border border-slate-200/80 dark:border-slate-700 bg-slate-50/70 dark:bg-slate-800/50 p-3 flex flex-col justify-between gap-2"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="text-xs font-bold text-slate-900 dark:text-slate-100">{sc.scenario_name}</div>
                    <div className="text-[10px] text-slate-500 dark:text-slate-400 mt-0.5 tabular-nums">
                      {sc.practice_area} &middot; Growth {sc.demand_growth_pct >= 0 ? `+${sc.demand_growth_pct}%` : `${sc.demand_growth_pct}%`} &middot; Q+3 +{sc.best_case_upside_pct}%
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleArchiveScenario(sc.id)}
                    title="Archive scenario"
                    aria-label="Archive scenario"
                    className="p-1 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/50 transition"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
                {sc.notes && <p className="text-[11px] text-slate-600 dark:text-slate-300 line-clamp-2">{sc.notes}</p>}
                <div className="flex items-center justify-between pt-1">
                  <span className="text-[10px] font-semibold text-blue-700 dark:text-blue-400 tabular-nums">
                    Hire signals: {sc.forecast_snapshot?.hiring_signals ?? 0}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleLoadScenario(sc)}
                    className="text-[11px] font-bold text-teal-600 dark:text-teal-400 hover:text-teal-800 dark:hover:text-teal-300"
                  >
                    Apply Parameters
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Main Grid: Rolling 3-Horizon Chart + 3D Hospital Wing Stage */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 ui-surface rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                <BarChart3 className="w-4 h-4 text-blue-600 dark:text-blue-400" />
                Rolling 3-Quarter Supply vs Demand Runway
              </h2>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Two high-likelihood operational quarters (Q+1, Q+2) + Q+3 Best-Case Hiring Scenario
              </p>
            </div>
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data?.rolling_quarters || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="horizon" tick={{ fontSize: 11, fill: '#64748B' }} />
                <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="projected_supply_units" name="Committed Supply" fill="#0D9488" radius={[6, 6, 0, 0]} />
                <Bar dataKey="projected_demand_units" name="Baseline Demand" fill="#2563EB" radius={[6, 6, 0, 0]} />
                <Line
                  type="monotone"
                  dataKey="best_case_demand_units"
                  name="Best-Case Upside"
                  stroke="#B45309"
                  strokeWidth={2.5}
                  dot={{ r: 4 }}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="lg:col-span-5">
          <React.Suspense fallback={<div className="ui-surface rounded-xl p-5 h-64 animate-pulse" />}>
            <Clinical3DTelemetryStage departments={wingCap?.department_forecasts || []} />
          </React.Suspense>
        </div>
      </div>

      {/* Role & Practice Supply-Demand Matrix (Hiring vs Cross-Skilling Recommendations) */}
      <div className="ui-surface rounded-xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <UserPlus className="w-4 h-4 text-teal-600 dark:text-teal-400" />
              Role &amp; Practice Supply-Demand Matrix — Hiring &amp; Cross-Skilling Decisions
            </h2>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Identifies structural growth gaps where in-house hiring or internal float cross-skilling beats temporary backfill
            </p>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-xs">
            <thead className="bg-slate-50/80 dark:bg-slate-800/70 text-slate-500 dark:text-slate-400 uppercase text-[10px] font-semibold">
              <tr>
                <th className="py-2.5 px-4">Clinical Practice</th>
                <th className="py-2.5 px-4">Role Slice</th>
                <th className="py-2.5 px-4">Supply FTE</th>
                <th className="py-2.5 px-4">Modeled Demand</th>
                <th className="py-2.5 px-4">Bench Buffer</th>
                <th className="py-2.5 px-4">Utilization</th>
                <th className="py-2.5 px-4">Strategy Signal</th>
                <th className="py-2.5 px-4">Analyst Guidance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {(data?.practice_roles || []).map((row) => (
                <tr key={row.practice_area} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40 transition-colors">
                  <td className="py-3 px-4 font-bold text-slate-900 dark:text-slate-100">{row.practice_area}</td>
                  <td className="py-3 px-4 text-slate-600 dark:text-slate-300">{row.role_name}</td>
                  <td className="py-3 px-4 tabular-nums font-semibold">{row.supply_fte}</td>
                  <td className="py-3 px-4 tabular-nums font-semibold">{row.demand_fte}</td>
                  <td className="py-3 px-4 tabular-nums text-slate-600 dark:text-slate-300">{row.bench_buffer_fte}</td>
                  <td className="py-3 px-4 tabular-nums font-bold">{row.utilization_pct}%</td>
                  <td className="py-3 px-4">
                    <span
                      className={`inline-block px-2.5 py-0.5 rounded-full text-[10px] font-bold border ${
                        ACTION_BADGE[row.recommended_action] || 'bg-slate-100 text-slate-700'
                      }`}
                    >
                      {row.recommended_action.replace(/_/g, ' ')}
                    </span>
                  </td>
                  <td className="py-3 px-4 text-[11px] text-slate-500 dark:text-slate-400 max-w-xs">{row.action_rationale}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Bottom Row: Data Cleansing Reconciliation + Forecast Accuracy vs Actuals */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="ui-surface rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
              Raw vs Reconciled Demand Series (Data Cleansing)
            </h3>
            <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
              IQR Winsorization
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">{data?.data_preparation.assumption_notes}</p>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data?.historical_reconciliation || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="period_label" tick={{ fontSize: 10, fill: '#64748B' }} />
                <YAxis tick={{ fontSize: 10, fill: '#64748B' }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Area
                  type="monotone"
                  dataKey="reconciled_demand"
                  name="Reconciled Clean Signal"
                  fill="#DBEAFE"
                  stroke="#2563EB"
                  strokeWidth={2}
                />
                <Line
                  type="monotone"
                  dataKey="raw_demand"
                  name="Raw Uncleaned Demand"
                  stroke="#94A3B8"
                  strokeDasharray="4 4"
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="ui-surface rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <Activity className="w-4 h-4 text-blue-600 dark:text-blue-400" />
              Forecast Accuracy vs Actuals Tracking
            </h3>
            <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 tabular-nums">
              MAPE {data?.forecast_accuracy.mean_abs_pct_error_mape ?? 0}%
            </span>
          </div>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.forecast_accuracy.cycles || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="cycle" tick={{ fontSize: 10, fill: '#64748B' }} />
                <YAxis tick={{ fontSize: 10, fill: '#64748B' }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="actual_demand" name="Actual Volume" fill="#0D9488" radius={[4, 4, 0, 0]} />
                <Bar dataKey="forecast_demand" name="Forecast Volume" fill="#2563EB" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
};
