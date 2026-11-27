import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  FileCode2,
  Globe,
  Lock,
  Network,
  RefreshCw,
  Server,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { fhirApi, interoperabilityApi } from '../../services/api';
import {
  AbdmAssessmentResponse,
  FhirCapabilityStatement,
  Hl7IngestResponse,
  IntegrationEndpointCreatePayload,
  IntegrationEndpointItem,
  InteroperabilityEventItem,
  InteroperabilitySummary,
  TerminologyMappingItem,
} from '../../types';
import { ConnectionsManagerTab } from './components/ConnectionsManagerTab';
import { FhirExplorerTab } from './components/FhirExplorerTab';
import { Hl7IngestDlqTab } from './components/Hl7IngestDlqTab';
import { TerminologyAbdmTab } from './components/TerminologyAbdmTab';

type InteropTabKey = 'overview' | 'connections' | 'fhir' | 'hl7' | 'terminology';

const ALLOWED_INTEROP_ROLES = ['ADMIN', 'DOCTOR', 'NURSE'];

export const InteroperabilityPage: React.FC = () => {
  const { user } = useAuth();
  const hasAccess = !user?.role || ALLOWED_INTEROP_ROLES.includes(user.role);

  const [activeTab, setActiveTab] = useState<InteropTabKey>('overview');
  const [loading, setLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const [summary, setSummary] = useState<InteroperabilitySummary | null>(null);
  const [endpoints, setEndpoints] = useState<IntegrationEndpointItem[]>([]);
  const [events, setEvents] = useState<InteroperabilityEventItem[]>([]);
  const [mappings, setMappings] = useState<TerminologyMappingItem[]>([]);
  const [capability, setCapability] = useState<FhirCapabilityStatement | null>(null);
  const [abdmAssessment, setAbdmAssessment] = useState<AbdmAssessmentResponse | null>(null);

  const loadAll = useCallback(async () => {
    if (!hasAccess) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const [sumRes, epRes, evtRes, termRes, capRes, abdmRes] = await Promise.all([
        interoperabilityApi.getSummary().catch(() => null),
        interoperabilityApi.getEndpoints().catch(() => []),
        interoperabilityApi.getEvents({ limit: 50 }).catch(() => []),
        interoperabilityApi.getTerminology().catch(() => []),
        fhirApi.getMetadata().catch(() => null),
        interoperabilityApi.getAbdmAssessment().catch(() => null),
      ]);
      setSummary(sumRes);
      setEndpoints(epRes);
      setEvents(evtRes);
      setMappings(termRes);
      setCapability(capRes);
      setAbdmAssessment(abdmRes);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || err?.message || 'Failed to load Interoperability Control Plane.');
    } finally {
      setLoading(false);
    }
  }, [hasAccess]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleCreateEndpoint = async (payload: IntegrationEndpointCreatePayload) => {
    setErrorMsg(null);
    setActionMsg(null);
    try {
      const created = await interoperabilityApi.createEndpoint(payload);
      setActionMsg(`Registered local endpoint '${created.name}' (${created.system_type}).`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to register integration endpoint.');
    }
  };

  const handleToggleEndpoint = async (endpoint: IntegrationEndpointItem) => {
    setErrorMsg(null);
    setActionMsg(null);
    try {
      const updated = await interoperabilityApi.updateEndpoint(endpoint.id, {
        is_active: !endpoint.is_active,
      });
      setActionMsg(`Endpoint '${updated.name}' is now ${updated.is_active ? 'ACTIVE' : 'DISABLED'}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to update endpoint status.');
    }
  };

  const handleUpdateHealth = async (endpointId: string, healthStatus: string) => {
    setErrorMsg(null);
    setActionMsg(null);
    try {
      const updated = await interoperabilityApi.updateEndpoint(endpointId, {
        health_status: healthStatus,
      });
      setActionMsg(`Endpoint '${updated.name}' health set to ${updated.health_status}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to update endpoint health status.');
    }
  };

  const handleIngestHl7 = async (
    rawMessage: string,
    endpointId?: string
  ): Promise<Hl7IngestResponse | null> => {
    setErrorMsg(null);
    setActionMsg(null);
    try {
      const res = await interoperabilityApi.ingestHl7({
        raw_message: rawMessage,
        endpoint_id: endpointId,
      });
      setActionMsg(`HL7 ${res.message_type} -> ACK ${res.ack_code} (${res.status})`);
      await loadAll();
      return res;
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'HL7 v2 ingestion failed.');
      return null;
    }
  };

  const handleFilterEvents = async (status?: string, protocol?: string) => {
    setErrorMsg(null);
    try {
      const filtered = await interoperabilityApi.getEvents({ status, protocol, limit: 50 });
      setEvents(filtered);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to filter interoperability events.');
    }
  };

  const handleReplayEvent = async (
    eventId: string,
    rawPayloadOverride?: string,
    reason?: string
  ) => {
    setErrorMsg(null);
    setActionMsg(null);
    try {
      const res = await interoperabilityApi.replayEvent(eventId, {
        raw_payload_override: rawPayloadOverride,
        reason,
      });
      setActionMsg(`Audited replay executed for event ${eventId.slice(0, 8)} -> ${res.status || 'REPLAYED'}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Event replay failed.');
    }
  };

  const handleFilterTerminology = async (targetSystem?: string, status?: string) => {
    setErrorMsg(null);
    try {
      const rows = await interoperabilityApi.getTerminology({
        target_system: targetSystem,
        status,
      });
      setMappings(rows);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to filter terminology mappings.');
    }
  };

  const handleLookupTerminology = async (payload: {
    source_system: string;
    source_code: string;
    source_display: string;
    target_system: string;
  }) => {
    setErrorMsg(null);
    try {
      const res = await interoperabilityApi.lookupTerminology(payload);
      await loadAll();
      return res;
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Terminology crosswalk lookup failed.');
      return null;
    }
  };

  if (!hasAccess) {
    return (
      <div
        data-testid="interoperability-access-denied"
        className="max-w-xl mx-auto mt-12 bg-white p-8 rounded-2xl border border-rose-200 shadow-sm text-center space-y-3"
      >
        <div className="w-12 h-12 rounded-2xl bg-rose-100 text-rose-700 flex items-center justify-center mx-auto">
          <ShieldAlert className="w-6 h-6" />
        </div>
        <h2 className="text-base font-bold text-slate-900">Access Restricted</h2>
        <p className="text-xs text-slate-600 leading-relaxed">
          FHIR R4 &amp; Healthcare Interoperability Control Plane is limited to authorized administrative and clinical
          staff roles (<code>ADMIN</code>, <code>DOCTOR</code>, <code>NURSE</code>). Current role:{' '}
          <code>{user?.role || 'UNKNOWN'}</code>.
        </p>
      </div>
    );
  }

  const tabs: Array<{ id: InteropTabKey; label: string; icon: React.ReactNode }> = [
    { id: 'overview', label: 'Overview & Health KPIs', icon: <Activity className="w-4 h-4" /> },
    { id: 'connections', label: 'Connections Manager', icon: <Globe className="w-4 h-4" /> },
    { id: 'fhir', label: 'FHIR R4 Explorer & Bundle', icon: <FileCode2 className="w-4 h-4" /> },
    { id: 'hl7', label: 'HL7 v2 / ADT & DLQ Replay', icon: <Server className="w-4 h-4" /> },
    { id: 'terminology', label: 'Terminology & ABDM Readiness', icon: <BookOpen className="w-4 h-4" /> },
  ];

  return (
    <div data-testid="interoperability-console" className="space-y-6">
      {/* Header + Mandatory Synthetic & Local Simulated Boundary Notice — Midnight Navy */}
      <div className="bg-[#0F172A] rounded-xl p-6 text-white shadow-sm border border-slate-800">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-teal-500/20 text-teal-200 border border-teal-400/30">
                <Network className="w-3.5 h-3.5" /> Phase 6E FHIR R4 &amp; HL7 v2 Interoperability
              </span>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-amber-500/20 text-amber-200 border border-amber-400/30">
                <AlertTriangle className="w-3.5 h-3.5" /> Local Simulated Exchange Only — No External Hospital / Live ABDM Connection
              </span>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/20 text-emerald-200 border border-emerald-400/30">
                <Lock className="w-3.5 h-3.5" /> Tenant-Isolated &amp; Audited
              </span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight">
              FHIR R4 &amp; Clinical Interoperability Control Plane
            </h1>
            <p className="text-xs text-slate-300 max-w-3xl leading-relaxed">
              Standards-aligned HL7 FHIR R4 resource server, idempotent HL7 v2 MLLP/ADT ingestion with DLQ replay, and
              LOINC / SNOMED CT / ICD-10 terminology crosswalks. <strong>Boundary Notice:</strong>{' '}
              <code>SYNTHETIC_WORKFLOW_VALIDATION_ONLY</code> —{' '}
              {summary?.synthetic_boundary_notice ||
                'Local Simulated Exchange Only — No External Hospital / Live ABDM Connection.'}
            </p>
          </div>
          <button
            type="button"
            onClick={loadAll}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-white/10 hover:bg-white/20 text-xs font-semibold border border-white/20 transition self-start"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh Exchange Telemetry
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4 tabular-nums">
        <div className="ui-surface p-4 rounded-xl">
          <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 uppercase">Healthy Endpoints</p>
          <p className="text-2xl font-bold text-slate-900 dark:text-slate-100 mt-1">
            {summary?.healthy_endpoints ?? endpoints.filter((e) => e.is_active).length}
            <span className="text-xs font-normal text-slate-500 dark:text-slate-400 ml-1">
              / {summary?.total_endpoints ?? endpoints.length}
            </span>
          </p>
        </div>
        <div className="ui-surface p-4 rounded-xl">
          <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 uppercase">Processed Messages</p>
          <p className="text-2xl font-bold text-emerald-700 dark:text-emerald-400 mt-1">{summary?.processed_events ?? 0}</p>
        </div>
        <div className="ui-surface p-4 rounded-xl">
          <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 uppercase">Duplicates Skipped</p>
          <p className="text-2xl font-bold text-blue-700 dark:text-blue-400 mt-1">{summary?.duplicate_skipped ?? 0}</p>
        </div>
        <div className="ui-surface p-4 rounded-xl">
          <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 uppercase">Failed / Dead-Letter</p>
          <p className="text-2xl font-bold text-rose-700 dark:text-rose-400 mt-1">
            {(summary?.failed_events ?? 0) + (summary?.dead_letter_events ?? 0)}
          </p>
        </div>
        <div className="ui-surface p-4 rounded-xl">
          <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 uppercase">Mapped Terminology</p>
          <p className="text-2xl font-bold text-teal-700 dark:text-teal-400 mt-1">
            {summary?.mapped_terminology_count ?? 0}
            <span className="text-xs font-normal text-slate-500 dark:text-slate-400 ml-1">
              ({summary?.unmapped_terminology_count ?? 0} unmapped)
            </span>
          </p>
        </div>
      </div>

      {/* Navigation Tabs */}
      <div role="tablist" aria-label="Interoperability Control Plane Modules" className="flex flex-wrap gap-2 border-b border-slate-200 dark:border-slate-800 pb-2">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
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

      {/* TAB 1: OVERVIEW & HEALTH KPIs */}
      {activeTab === 'overview' && (
        <div data-testid="interop-overview-tab" className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-6 ui-surface p-5 rounded-xl space-y-4">
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-teal-600 dark:text-teal-400" />
              Exchange Health, Throughput &amp; Audit Posture
            </h2>
            <div className="grid grid-cols-2 gap-3 text-xs tabular-nums">
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
                <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Audited Replays</p>
                <p className="text-lg font-bold text-blue-700 dark:text-blue-400 mt-0.5">{summary?.replayed_events ?? 0}</p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
                <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">FHIR R4 Resources</p>
                <p className="text-lg font-bold text-slate-900 dark:text-slate-100 mt-0.5">
                  {capability?.rest?.[0]?.resource?.length ?? 15}
                </p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
                <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Unmapped Terms Flagged</p>
                <p className="text-lg font-bold text-amber-700 dark:text-amber-400 mt-0.5">
                  {summary?.unmapped_terminology_count ?? 0}
                </p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
                <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">ABDM Sandbox Score</p>
                <p className="text-lg font-bold text-teal-700 dark:text-teal-400 mt-0.5">
                  {abdmAssessment?.readiness_score_pct ?? 0}%
                </p>
              </div>
            </div>
            <div className="p-3.5 rounded-xl bg-teal-50/70 dark:bg-teal-950/40 border border-teal-200 dark:border-teal-800 text-xs text-teal-900 dark:text-teal-200 space-y-1">
              <p className="font-bold">Authoritative Table Governance</p>
              <p className="text-[11px] leading-relaxed">
                FHIR R4 resources map dynamically over MediVora&apos;s PostgreSQL clinical tables with tenant
                isolation, version ETag tracking (<code>fhir_resource_versions</code>), SHA-256 payload deduplication,
                and immutable audit logging.
              </p>
            </div>
          </div>

          <div className="lg:col-span-6 ui-surface p-5 rounded-xl space-y-3">
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100">Recent Interoperability Audit Events</h2>
            <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
              {events.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No exchange messages ingested yet. Use the HL7 v2 or FHIR R4 Explorer tabs to validate workflows.
                </p>
              ) : (
                events.slice(0, 8).map((evt) => (
                  <div
                    key={evt.id}
                    className="p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-800/50 flex items-center justify-between gap-2 text-xs"
                  >
                    <div>
                      <p className="font-bold text-slate-900 dark:text-slate-100">
                        {evt.protocol} • {evt.message_type}
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 font-mono">
                        {evt.external_message_id || evt.payload_sha256.slice(0, 14)}
                      </p>
                    </div>
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200">
                      {evt.status} ({evt.ack_code})
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: CONNECTIONS MANAGER */}
      {activeTab === 'connections' && (
        <ConnectionsManagerTab
          endpoints={endpoints}
          onCreateEndpoint={handleCreateEndpoint}
          onToggleEndpoint={handleToggleEndpoint}
          onUpdateHealth={handleUpdateHealth}
        />
      )}

      {/* TAB 3: FHIR R4 EXPLORER & BUNDLE IMPORT/EXPORT */}
      {activeTab === 'fhir' && <FhirExplorerTab capability={capability} />}

      {/* TAB 4: HL7 V2 / ADT INGEST & DLQ REPLAY */}
      {activeTab === 'hl7' && (
        <Hl7IngestDlqTab
          endpoints={endpoints}
          events={events}
          onIngestHl7={handleIngestHl7}
          onFilterEvents={handleFilterEvents}
          onReplayEvent={handleReplayEvent}
        />
      )}

      {/* TAB 5: TERMINOLOGY CROSSWALK & ABDM READINESS */}
      {activeTab === 'terminology' && (
        <TerminologyAbdmTab
          mappings={mappings}
          abdmAssessment={abdmAssessment}
          onFilterTerminology={handleFilterTerminology}
          onLookupTerminology={handleLookupTerminology}
        />
      )}
    </div>
  );
};
