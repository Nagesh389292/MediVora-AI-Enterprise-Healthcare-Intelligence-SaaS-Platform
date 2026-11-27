import React, { useState } from 'react';
import { AlertTriangle, BookOpen, CheckCircle2, Search, ShieldAlert } from 'lucide-react';
import { AbdmAssessmentResponse, TerminologyMappingItem } from '../../../types';

interface TerminologyAbdmTabProps {
  mappings: TerminologyMappingItem[];
  abdmAssessment: AbdmAssessmentResponse | null;
  onFilterTerminology: (targetSystem?: string, status?: string) => Promise<void>;
  onLookupTerminology: (payload: {
    source_system: string;
    source_code: string;
    source_display: string;
    target_system: string;
  }) => Promise<TerminologyMappingItem | Record<string, any> | null>;
}

const MAP_STATUS_BADGES: Record<string, string> = {
  MAPPED: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  UNMAPPED: 'bg-rose-100 text-rose-800 border-rose-200',
  AMBIGUOUS: 'bg-amber-100 text-amber-800 border-amber-200',
};

export const TerminologyAbdmTab: React.FC<TerminologyAbdmTabProps> = ({
  mappings,
  abdmAssessment,
  onFilterTerminology,
  onLookupTerminology,
}) => {
  const [targetFilter, setTargetFilter] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('');

  const [sourceSystem, setSourceSystem] = useState<string>('LOCAL_LAB');
  const [sourceCode, setSourceCode] = useState<string>('GLU-BLD');
  const [sourceDisplay, setSourceDisplay] = useState<string>('Blood Glucose');
  const [targetSystem, setTargetSystem] = useState<string>('LOINC');
  const [lookupResult, setLookupResult] = useState<Record<string, any> | null>(null);
  const [lookingUp, setLookingUp] = useState<boolean>(false);

  const handleFilterChange = async (nextTarget: string, nextStatus: string) => {
    setTargetFilter(nextTarget);
    setStatusFilter(nextStatus);
    await onFilterTerminology(nextTarget || undefined, nextStatus || undefined);
  };

  const handleLookup = async (e: React.FormEvent) => {
    e.preventDefault();
    setLookingUp(true);
    try {
      const res = await onLookupTerminology({
        source_system: sourceSystem,
        source_code: sourceCode,
        source_display: sourceDisplay,
        target_system: targetSystem,
      });
      if (res) setLookupResult(res);
    } finally {
      setLookingUp(false);
    }
  };

  return (
    <div data-testid="interop-terminology-tab" className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Interactive Terminology Lookup */}
        <div className="lg:col-span-5 ui-surface p-5 rounded-xl space-y-3">
          <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Search className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            Licensed Terminology Crosswalk Lookup
          </h2>
          <p className="text-[11px] text-slate-500">
            Resolves local codes to LOINC / SNOMED CT / ICD-10 / ABDM SNOMED while preserving original source codes,
            provenance, license notices, and explicit <code>UNMAPPED</code> / <code>AMBIGUOUS</code> flags.
          </p>

          <form onSubmit={handleLookup} className="space-y-3">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-[11px] font-semibold text-slate-600 mb-1">Source System</label>
                <input
                  type="text"
                  required
                  value={sourceSystem}
                  onChange={(e) => setSourceSystem(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white"
                />
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600 mb-1">Target Standard</label>
                <select
                  value={targetSystem}
                  onChange={(e) => setTargetSystem(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white"
                >
                  <option value="LOINC">LOINC</option>
                  <option value="SNOMED_CT">SNOMED_CT</option>
                  <option value="ICD_10">ICD_10</option>
                  <option value="ABDM_SNOMED">ABDM_SNOMED</option>
                </select>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-[11px] font-semibold text-slate-600 mb-1">Source Code</label>
                <input
                  type="text"
                  required
                  value={sourceCode}
                  onChange={(e) => setSourceCode(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-mono bg-white"
                />
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600 mb-1">Source Display</label>
                <input
                  type="text"
                  required
                  value={sourceDisplay}
                  onChange={(e) => setSourceDisplay(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={lookingUp}
              className="w-full py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 disabled:opacity-50 text-white text-xs font-semibold transition"
            >
              {lookingUp ? 'Resolving Crosswalk...' : 'Lookup Terminology Crosswalk'}
            </button>
          </form>

          {lookupResult && (
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-bold text-slate-900">
                  {lookupResult.target_code || 'NO_TARGET_CODE'} — {lookupResult.target_display || 'Unmapped'}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                    MAP_STATUS_BADGES[lookupResult.mapping_status] || 'bg-slate-100'
                  }`}
                >
                  {lookupResult.mapping_status}
                </span>
              </div>
              <p className="text-[11px] text-slate-600">
                Provenance: {lookupResult.provenance_source} • License: {lookupResult.license_notice}
              </p>
            </div>
          )}
        </div>

        {/* ABDM Readiness Gap Assessment */}
        <div
          data-testid="abdm-assessment-card"
          className="lg:col-span-7 bg-white p-5 rounded-2xl border border-slate-200 shadow-xs space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-amber-600" />
              ABDM / ABHA Readiness Gap Assessment (Synthetic Sandbox)
            </h2>
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300">
              {abdmAssessment?.abdm_live_connected ? 'CONNECTED' : 'NOT_ABHA_LIVE_CONNECTED (SYNTHETIC ONLY)'}
            </span>
          </div>

          <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-[11px] text-amber-900 flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
            <span>
              {abdmAssessment?.synthetic_boundary_notice ||
                'SYNTHETIC_WORKFLOW_VALIDATION_ONLY: Local simulated ABDM assessment only. No live ABHA M1/M2/M3 or NHA Health Information Exchange connection.'}
            </span>
          </div>

          <div className="grid grid-cols-3 gap-3 tabular-nums">
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Readiness Score</p>
              <p className="text-lg font-bold text-blue-700 dark:text-blue-400 mt-0.5">
                {abdmAssessment?.readiness_score_pct ?? 0}%
              </p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">FHIR R4 Alignment</p>
              <p className="text-lg font-bold text-emerald-700 dark:text-emerald-400 mt-0.5">
                {abdmAssessment?.fhir_r4_compliance_pct ?? 0}%
              </p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase">Consent Manager</p>
              <p className="text-sm font-bold text-slate-800 dark:text-slate-100 mt-1">
                {abdmAssessment?.consent_manager_ready ? 'Local Ledger Ready' : 'Sandbox Gap'}
              </p>
            </div>
          </div>

          {(abdmAssessment?.gaps || []).length > 0 && (
            <div className="space-y-1.5 max-h-40 overflow-y-auto">
              {(abdmAssessment?.gaps || []).map((g, idx) => (
                <div key={g.gap_id || idx} className="p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-[11px]">
                  <span className="font-bold text-slate-800">{g.area}</span>
                  {g.severity ? <span className="ml-1.5 text-amber-700 font-semibold">({g.severity})</span> : null}
                  <p className="text-slate-600 mt-0.5">{g.recommendation}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Terminology Crosswalk Table */}
      <div className="ui-surface p-5 rounded-xl space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <BookOpen className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            Terminology Crosswalk Registry ({mappings.length})
          </h3>
          <div className="flex items-center gap-2">
            <select
              value={targetFilter}
              onChange={(e) => handleFilterChange(e.target.value, statusFilter)}
              aria-label="Filter terminology target system"
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="">All Standards</option>
              <option value="LOINC">LOINC</option>
              <option value="SNOMED_CT">SNOMED_CT</option>
              <option value="ICD_10">ICD_10</option>
              <option value="ABDM_SNOMED">ABDM_SNOMED</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => handleFilterChange(targetFilter, e.target.value)}
              aria-label="Filter terminology mapping status"
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="">All Statuses</option>
              <option value="MAPPED">MAPPED</option>
              <option value="UNMAPPED">UNMAPPED</option>
              <option value="AMBIGUOUS">AMBIGUOUS</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-[11px]">
            <thead className="bg-slate-50 text-slate-600 uppercase">
              <tr>
                <th className="px-3 py-2">Source System &amp; Code</th>
                <th className="px-3 py-2">Target Standard &amp; Code</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Provenance</th>
                <th className="px-3 py-2">License Notice</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {mappings.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-3 py-6 text-center text-slate-500">
                    No terminology mappings found for the active filter.
                  </td>
                </tr>
              ) : (
                mappings.map((m) => (
                  <tr key={m.id}>
                    <td className="px-3 py-2">
                      <span className="font-mono font-semibold text-slate-800">
                        {m.source_system}:{m.source_code || '—'}
                      </span>
                      <div className="text-slate-500">{m.source_display || '—'}</div>
                    </td>
                    <td className="px-3 py-2">
                      <span className="font-mono font-semibold text-blue-700 dark:text-blue-400">
                        {m.target_system}:{m.target_code || 'UNMAPPED'}
                      </span>
                      <div className="text-slate-600 dark:text-slate-300">{m.target_display || 'Requires human mapping review'}</div>
                    </td>
                    <td className="px-3 py-2">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                          MAP_STATUS_BADGES[m.mapping_status] || 'bg-slate-100'
                        }`}
                      >
                        {m.mapping_status === 'MAPPED' && <CheckCircle2 className="w-3 h-3" />}
                        {m.mapping_status}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-slate-600">{m.provenance_source}</td>
                    <td className="px-3 py-2 text-slate-500">{m.license_notice}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
