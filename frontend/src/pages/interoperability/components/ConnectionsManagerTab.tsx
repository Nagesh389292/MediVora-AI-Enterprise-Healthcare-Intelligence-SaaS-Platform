import React, { useState } from 'react';
import { Globe, Plus, Power, RefreshCw, ShieldCheck } from 'lucide-react';
import { IntegrationEndpointCreatePayload, IntegrationEndpointItem } from '../../../types';

interface ConnectionsManagerTabProps {
  endpoints: IntegrationEndpointItem[];
  onCreateEndpoint: (payload: IntegrationEndpointCreatePayload) => Promise<void>;
  onToggleEndpoint: (endpoint: IntegrationEndpointItem) => Promise<void>;
  onUpdateHealth: (endpointId: string, healthStatus: string) => Promise<void>;
}

const SYSTEM_TYPE_BADGES: Record<string, string> = {
  FHIR_R4: 'bg-blue-100 text-blue-800 border-blue-200',
  HL7_V2: 'bg-teal-100 text-teal-800 border-teal-200',
  ABDM_GATEWAY: 'bg-amber-100 text-amber-800 border-amber-200',
};

const HEALTH_BADGES: Record<string, string> = {
  HEALTHY: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  SIMULATED_LOCAL: 'bg-sky-100 text-sky-800 border-sky-200',
  DEGRADED: 'bg-amber-100 text-amber-800 border-amber-200',
  OFFLINE: 'bg-rose-100 text-rose-800 border-rose-200',
};

export const ConnectionsManagerTab: React.FC<ConnectionsManagerTabProps> = ({
  endpoints,
  onCreateEndpoint,
  onToggleEndpoint,
  onUpdateHealth,
}) => {
  const [name, setName] = useState('');
  const [systemType, setSystemType] = useState<'FHIR_R4' | 'HL7_V2' | 'ABDM_GATEWAY'>('FHIR_R4');
  const [baseUrl, setBaseUrl] = useState('http://localhost:8000/api/v1/fhir');
  const [authType, setAuthType] = useState('SMART_OIDC');
  const [scopesText, setScopesText] = useState('patient/*.read,system/Bundle.write');
  const [submitting, setSubmitting] = useState(false);

  const handleSystemTypeChange = (nextType: 'FHIR_R4' | 'HL7_V2' | 'ABDM_GATEWAY') => {
    setSystemType(nextType);
    if (nextType === 'FHIR_R4') {
      setBaseUrl('http://localhost:8000/api/v1/fhir');
      setScopesText('patient/*.read,system/Bundle.write');
    } else if (nextType === 'HL7_V2') {
      setBaseUrl('mllp://127.0.0.1:2575/simulated-adt');
      setScopesText('hl7v2/ADT.ingest,hl7v2/ORU.ingest');
    } else {
      setBaseUrl('http://127.0.0.1:8000/api/v1/interoperability/abdm/simulated');
      setScopesText('abdm/hip.simulated,abdm/consent.simulated');
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !baseUrl.trim()) return;
    setSubmitting(true);
    try {
      await onCreateEndpoint({
        name: name.trim(),
        system_type: systemType,
        base_url: baseUrl.trim(),
        auth_type: authType,
        smart_scopes: scopesText
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        is_active: true,
        health_status: 'SIMULATED_LOCAL',
        metadata_json: {
          synthetic_only: true,
          validation_scope: 'SYNTHETIC_WORKFLOW_VALIDATION_ONLY',
        },
      });
      setName('');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div data-testid="interop-connections-tab" className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <div className="lg:col-span-5 ui-surface p-5 rounded-xl space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Plus className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            Register Simulated Integration Endpoint
          </h2>
          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800 border border-amber-200">
            Local / Synthetic Only
          </span>
        </div>
        <p className="text-[11px] text-slate-500">
          Endpoints default strictly to local/synthetic addresses for workflow validation. No external hospital EHR or
          live ABDM gateway connections are established.
        </p>

        <form onSubmit={handleSubmit} className="space-y-3">
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">Endpoint Name</label>
            <input
              type="text"
              required
              minLength={3}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g., Local Synthea FHIR Sandbox"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs bg-white"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-slate-600 mb-1">Protocol / System Type</label>
              <select
                value={systemType}
                onChange={(e) => handleSystemTypeChange(e.target.value as 'FHIR_R4' | 'HL7_V2' | 'ABDM_GATEWAY')}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs bg-white"
              >
                <option value="FHIR_R4">FHIR_R4</option>
                <option value="HL7_V2">HL7_V2</option>
                <option value="ABDM_GATEWAY">ABDM_GATEWAY (Simulated)</option>
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600 mb-1">Auth Mechanism</label>
              <select
                value={authType}
                onChange={(e) => setAuthType(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs bg-white"
              >
                <option value="SMART_OIDC">SMART_OIDC</option>
                <option value="MTLS_LOCAL">MTLS_LOCAL</option>
                <option value="HMAC_LOCAL">HMAC_LOCAL</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">Local Base URL</label>
            <input
              type="text"
              required
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs font-mono bg-white"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              SMART on FHIR / Scopes (comma-separated)
            </label>
            <input
              type="text"
              value={scopesText}
              onChange={(e) => setScopesText(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs font-mono bg-white"
            />
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="w-full py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 disabled:opacity-50 text-white text-xs font-semibold transition"
          >
            {submitting ? 'Registering Endpoint...' : 'Register Local Endpoint'}
          </button>
        </form>
      </div>

      <div className="lg:col-span-7 ui-surface p-5 rounded-xl space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Globe className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            Configured Interoperability Endpoints ({endpoints.length})
          </h2>
          <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" /> Tenant-Isolated Registry
          </span>
        </div>

        {endpoints.length === 0 ? (
          <div className="p-6 rounded-xl bg-slate-50 border border-slate-200 text-center text-xs text-slate-500">
            No integration endpoints registered yet. Create a simulated local endpoint on the left to begin.
          </div>
        ) : (
          <div className="space-y-3 max-h-[520px] overflow-y-auto pr-1">
            {endpoints.map((ep) => (
              <div
                key={ep.id}
                data-testid={`endpoint-card-${ep.id}`}
                className="p-4 rounded-xl border border-slate-200 bg-slate-50/50 space-y-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-bold text-slate-900">{ep.name}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                          SYSTEM_TYPE_BADGES[ep.system_type] || 'bg-slate-100 text-slate-700'
                        }`}
                      >
                        {ep.system_type}
                      </span>
                    </div>
                    <p className="text-[11px] font-mono text-slate-500 mt-0.5">{ep.base_url}</p>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                        HEALTH_BADGES[ep.health_status] || HEALTH_BADGES.SIMULATED_LOCAL
                      }`}
                    >
                      {ep.health_status}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                        ep.is_active
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : 'bg-slate-200 text-slate-600 border-slate-300'
                      }`}
                    >
                      {ep.is_active ? 'ACTIVE' : 'DISABLED'}
                    </span>
                  </div>
                </div>

                {ep.smart_scopes && ep.smart_scopes.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {ep.smart_scopes.map((scope) => (
                      <span
                        key={scope}
                        className="px-2 py-0.5 rounded bg-white border border-slate-200 text-[10px] font-mono text-slate-600"
                      >
                        {scope}
                      </span>
                    ))}
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-200/80">
                  <span className="text-[10px] text-slate-500">
                    Auth: <strong>{ep.auth_type}</strong>
                    {ep.last_heartbeat_at
                      ? ` • Heartbeat: ${ep.last_heartbeat_at.slice(0, 19).replace('T', ' ')}`
                      : ''}
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        onUpdateHealth(ep.id, ep.health_status === 'HEALTHY' ? 'SIMULATED_LOCAL' : 'HEALTHY')
                      }
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white hover:bg-slate-100 border border-slate-300 text-[11px] font-semibold text-slate-700"
                    >
                      <RefreshCw className="w-3 h-3" />
                      {ep.health_status === 'HEALTHY' ? 'Mark Simulated' : 'Mark Healthy'}
                    </button>
                    <button
                      type="button"
                      onClick={() => onToggleEndpoint(ep)}
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-semibold ${
                        ep.is_active
                          ? 'bg-rose-50 hover:bg-rose-100 border-rose-200 text-rose-800'
                          : 'bg-emerald-50 hover:bg-emerald-100 border-emerald-200 text-emerald-800'
                      }`}
                    >
                      <Power className="w-3 h-3" />
                      {ep.is_active ? 'Disable' : 'Enable'}
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
