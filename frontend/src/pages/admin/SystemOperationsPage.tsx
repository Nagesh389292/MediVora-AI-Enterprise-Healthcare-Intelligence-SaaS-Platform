import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Cpu,
  Database,
  ExternalLink,
  Gauge,
  Layers,
  Lock,
  RefreshCw,
  Server,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { observabilityApi, OperationalTelemetrySnapshot } from '../../services/api';

const GRAFANA_DASHBOARDS = [
  {
    uid: 'medivora-system-overview',
    file: 'infrastructure/observability/grafana/dashboards/system-overview.json',
    title: 'System Overview & Infrastructure Health',
    description: 'API request rate, p95/p99 latency gauges, 4xx/5xx error rates, PostgreSQL pool, and Redis memory.',
    panels: 8,
  },
  {
    uid: 'medivora-interoperability',
    file: 'infrastructure/observability/grafana/dashboards/interoperability.json',
    title: 'HL7 v2 & FHIR R4 Interoperability',
    description: 'HL7/FHIR throughput, ACK latency histogram, DLQ backlog count, and integration endpoint health table.',
    panels: 7,
  },
  {
    uid: 'medivora-mlops-governance',
    file: 'infrastructure/observability/grafana/dashboards/mlops-governance.json',
    title: 'MLOps Inference & Clinical Governance',
    description: 'ML inference latency, cache hit rate, abstention gate rate, PSI drift alerts, and active champions.',
    panels: 7,
  },
];

export const SystemOperationsPage: React.FC = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';

  const [snapshot, setSnapshot] = useState<OperationalTelemetrySnapshot | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [grafanaBaseUrl, setGrafanaBaseUrl] = useState<string>(
    import.meta.env.VITE_GRAFANA_URL || 'http://localhost:3001'
  );

  const loadTelemetry = useCallback(async () => {
    if (!isAdmin) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await observabilityApi.getOperationalTelemetry();
      setSnapshot(data);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || err?.message || 'Failed to load operational telemetry.');
    } finally {
      setLoading(false);
    }
  }, [isAdmin]);

  useEffect(() => {
    loadTelemetry();
  }, [loadTelemetry]);

  if (!isAdmin) {
    return (
      <div
        data-testid="admin-operations-access-denied"
        className="max-w-xl mx-auto mt-12 bg-white dark:bg-slate-900 p-8 rounded-2xl border border-rose-200 dark:border-rose-800 shadow-sm text-center space-y-4"
      >
        <div className="w-12 h-12 rounded-2xl bg-rose-100 dark:bg-rose-950 text-rose-700 dark:text-rose-300 flex items-center justify-center mx-auto">
          <ShieldAlert className="w-6 h-6" />
        </div>
        <h1 className="text-lg font-bold text-slate-900 dark:text-slate-100">
          403 — Administrator Access Required
        </h1>
        <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
          Operational Telemetry &amp; System Health exposes infrastructure internals (API latency, database pool
          saturation, worker queues, and DLQ telemetry) and is restricted strictly to the <code>ADMIN</code> role.
          Current session role: <code>{user?.role || 'UNKNOWN'}</code>.
        </p>
        <Link
          to="/dashboard"
          className="inline-flex items-center justify-center px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold transition"
        >
          Return to Clinical Dashboard
        </Link>
      </div>
    );
  }

  const normalizedGrafanaUrl = grafanaBaseUrl.replace(/\/+$/, '');
  const isHealthy = snapshot?.api_status === 'ready' || snapshot?.api_status === 'healthy';
  const hasWorkersTelemetry = Array.isArray(snapshot?.active_workers);
  const activeWorkersCount = hasWorkersTelemetry
    ? snapshot.active_workers.filter((w) => w.status === 'ACTIVE').length
    : null;
  const dlqBacklogCount =
    snapshot?.hl7_fhir_dlq_backlog !== null && snapshot?.hl7_fhir_dlq_backlog !== undefined
      ? snapshot.hl7_fhir_dlq_backlog
      : null;

  return (
    <div data-testid="admin-operations-console" className="space-y-6">
      {/* Admin Operations Header — Midnight Navy */}
      <div className="bg-[#0F172A] rounded-xl p-6 text-white shadow-sm border border-slate-800">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-teal-500/20 text-teal-200 border border-teal-400/30">
                <Server className="w-3.5 h-3.5" /> Phase 6G System Operations Console
              </span>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/20 text-emerald-200 border border-emerald-400/30">
                <Lock className="w-3.5 h-3.5" /> ADMIN Role Exclusive
              </span>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-amber-500/20 text-amber-200 border border-amber-400/30">
                <ShieldCheck className="w-3.5 h-3.5" /> SYNTHETIC_WORKFLOW_VALIDATION_ONLY
              </span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight">Operational Telemetry &amp; System Health</h1>
            <p className="text-xs text-slate-300 max-w-3xl leading-relaxed">
              Live infrastructure readiness, PostgreSQL connection pool utilization, background worker status, HL7
              v2/FHIR DLQ backlog monitoring, and Grafana observability dashboards.
            </p>
          </div>
          <button
            type="button"
            onClick={loadTelemetry}
            aria-label="Refresh Operational Telemetry"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-white/10 hover:bg-white/20 text-xs font-semibold border border-white/20 transition self-start"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh System Telemetry
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/60 border border-rose-200 dark:border-rose-800 text-xs text-rose-800 dark:text-rose-200 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Primary Operational KPI Strip — Clearly distinguishes Unavailable telemetry from numeric 0 */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 tabular-nums">
        <div
          data-testid="kpi-api-health"
          className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs space-y-2"
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase">
              API Latency (p95)
            </span>
            <Gauge className="w-4 h-4 text-blue-600 dark:text-blue-400" />
          </div>
          <p className="text-2xl font-bold text-slate-900 dark:text-slate-100">
            {snapshot?.api_latency_p95_ms !== null && snapshot?.api_latency_p95_ms !== undefined
              ? `${snapshot.api_latency_p95_ms} ms`
              : 'Unavailable'}
          </p>
          <p className="text-[11px] text-slate-600 dark:text-slate-300 flex items-center gap-1.5">
            <span
              className={`w-2 h-2 rounded-full ${isHealthy ? 'bg-emerald-500' : 'bg-amber-500'}`}
            />
            Readiness: <strong className="uppercase">{snapshot?.api_status || (loading ? 'loading' : 'unavailable')}</strong>
          </p>
        </div>

        <div
          data-testid="kpi-db-pool"
          className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs space-y-2"
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase">
              Database Pool Utilization
            </span>
            <Database className="w-4 h-4 text-teal-600 dark:text-teal-400" />
          </div>
          <p className="text-2xl font-bold text-slate-900 dark:text-slate-100">
            {snapshot?.db_pool_utilization_pct !== null && snapshot?.db_pool_utilization_pct !== undefined
              ? `${snapshot.db_pool_utilization_pct}%`
              : 'Unavailable'}
          </p>
          <p className="text-[11px] text-slate-600 dark:text-slate-300">
            In Use:{' '}
            <strong>
              {snapshot?.db_pool_in_use !== null && snapshot?.db_pool_in_use !== undefined
                ? snapshot.db_pool_in_use
                : 'N/A'}
            </strong>{' '}
            / {snapshot?.db_pool_capacity ?? 'N/A'} • DB:{' '}
            <strong className="uppercase">{snapshot?.database_status || (loading ? 'checking' : 'unavailable')}</strong>
          </p>
        </div>

        <div
          data-testid="kpi-active-workers"
          className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs space-y-2"
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase">
              Active Workers &amp; Cache
            </span>
            <Cpu className="w-4 h-4 text-teal-600 dark:text-teal-400" />
          </div>
          <p className="text-2xl font-bold text-slate-900 dark:text-slate-100">
            {activeWorkersCount !== null ? activeWorkersCount : 'Unavailable'}
            {hasWorkersTelemetry && (
              <span className="text-xs font-normal text-slate-500 dark:text-slate-400 ml-1">
                / {snapshot.active_workers.length} online
              </span>
            )}
          </p>
          <p className="text-[11px] text-slate-600 dark:text-slate-300">
            Redis: <strong>{snapshot?.redis_status || 'unavailable'}</strong> • ML Registry:{' '}
            <strong>{snapshot?.ml_registry_status || 'unavailable'}</strong>
          </p>
        </div>

        <div
          data-testid="kpi-dlq-backlog"
          className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs space-y-2"
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase">
              HL7 / FHIR DLQ Backlog
            </span>
            <Layers className="w-4 h-4 text-rose-600 dark:text-rose-400" />
          </div>
          <p
            className={`text-2xl font-bold ${
              dlqBacklogCount === null
                ? 'text-slate-500 dark:text-slate-400'
                : dlqBacklogCount > 0
                ? 'text-rose-700 dark:text-rose-400'
                : 'text-emerald-700 dark:text-emerald-400'
            }`}
          >
            {dlqBacklogCount !== null ? dlqBacklogCount : 'Unavailable'}
          </p>
          <p className="text-[11px] text-slate-600 dark:text-slate-300">
            Failed:{' '}
            <strong>
              {snapshot?.hl7_fhir_failed_events !== null && snapshot?.hl7_fhir_failed_events !== undefined
                ? snapshot.hl7_fhir_failed_events
                : 'N/A'}
            </strong>{' '}
            • Replayed:{' '}
            <strong>
              {snapshot?.hl7_fhir_replayed_events !== null && snapshot?.hl7_fhir_replayed_events !== undefined
                ? snapshot.hl7_fhir_replayed_events
                : 'N/A'}
            </strong>{' '}
            • Endpoints:{' '}
            <strong>
              {snapshot ? `${snapshot.healthy_endpoints ?? 'N/A'}/${snapshot.total_endpoints ?? 'N/A'}` : 'N/A'}
            </strong>
          </p>
        </div>
      </div>

      {/* Workers & MLOps Telemetry Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-6 bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs space-y-3">
          <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Activity className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            Background Worker &amp; Pipeline Health
          </h2>
          <div className="space-y-2">
            {(snapshot?.active_workers || []).map((w) => (
              <div
                key={w.name}
                className="p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/70 dark:bg-slate-800/60 flex items-center justify-between gap-3 text-xs"
              >
                <div>
                  <p className="font-bold text-slate-900 dark:text-slate-100">{w.name}</p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">Cadence: {w.cadence}</p>
                </div>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold border ${
                    w.status === 'ACTIVE'
                      ? 'bg-emerald-100 text-emerald-800 border-emerald-200'
                      : 'bg-amber-100 text-amber-800 border-amber-200'
                  }`}
                >
                  {w.status}
                </span>
              </div>
            ))}
          </div>
          <p className="text-[10px] text-slate-400 tabular-nums">
            Telemetry Source: <code>{snapshot?.telemetry_source || 'UNAVAILABLE'}</code> • Collected:{' '}
            {snapshot?.collected_at ? snapshot.collected_at.slice(0, 19).replace('T', ' ') : 'Unavailable'} UTC
          </p>
        </div>

        <div className="lg:col-span-6 bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs space-y-3">
          <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            MLOps Inference &amp; Drift Posture
          </h2>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs tabular-nums">
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">ML Latency p50 / p95</p>
              <p className="text-base font-bold text-slate-900 dark:text-slate-100 mt-0.5">
                {snapshot ? `${snapshot.ml_latency_p50_ms} / ${snapshot.ml_latency_p95_ms} ms` : 'Unavailable'}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Artifact Cache Hit</p>
              <p className="text-base font-bold text-emerald-700 dark:text-emerald-400 mt-0.5">
                {snapshot ? `${(snapshot.ml_cache_hit_rate * 100).toFixed(1)}%` : 'Unavailable'}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Abstention Rate</p>
              <p className="text-base font-bold text-amber-700 dark:text-amber-400 mt-0.5">
                {snapshot ? `${(snapshot.ml_abstention_rate * 100).toFixed(1)}%` : 'Unavailable'}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Champion / Approved</p>
              <p className="text-base font-bold text-blue-700 dark:text-blue-400 mt-0.5">
                {snapshot ? `${snapshot.champion_model_versions} / ${snapshot.approved_model_versions}` : 'Unavailable'}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Active Drift Alerts</p>
              <p className="text-base font-bold text-rose-700 dark:text-rose-400 mt-0.5">
                {snapshot?.drift_alert_count !== null && snapshot?.drift_alert_count !== undefined
                  ? snapshot.drift_alert_count
                  : 'Unavailable'}
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Grafana Operational Dashboards Quick-Links */}
      <div
        data-testid="grafana-dashboards-section"
        className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs space-y-4"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100">
              Grafana Operational Dashboards Quick-Links
            </h2>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Provisioned JSON models under <code>infrastructure/observability/grafana/dashboards/</code>
            </p>
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor="grafana-base-url" className="text-[11px] font-semibold text-slate-600 dark:text-slate-300">
              Grafana URL:
            </label>
            <input
              id="grafana-base-url"
              type="url"
              value={grafanaBaseUrl}
              onChange={(e) => setGrafanaBaseUrl(e.target.value)}
              className="rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1 text-xs font-mono bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100 w-56"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {GRAFANA_DASHBOARDS.map((dash) => (
            <div
              key={dash.uid}
              className="p-4 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-800/50 flex flex-col justify-between space-y-3"
            >
              <div className="space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-slate-900 dark:text-slate-100">{dash.title}</span>
                  <span className="px-2 py-0.5 rounded bg-blue-50 dark:bg-blue-950 text-blue-700 dark:text-blue-300 text-[10px] font-bold tabular-nums">
                    {dash.panels} panels
                  </span>
                </div>
                <p className="text-[11px] text-slate-600 dark:text-slate-300 leading-relaxed">{dash.description}</p>
                <p className="text-[10px] font-mono text-slate-400 truncate">UID: {dash.uid}</p>
              </div>
              <a
                href={`${normalizedGrafanaUrl}/d/${dash.uid}`}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 dark:bg-teal-600 dark:hover:bg-teal-700 text-white text-xs font-semibold transition"
              >
                Open {dash.title}
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
