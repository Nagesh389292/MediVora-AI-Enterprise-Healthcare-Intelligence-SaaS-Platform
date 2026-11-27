import React, { useMemo, useState } from 'react';
import { AlertTriangle, Download, FileCode2, Search, Upload } from 'lucide-react';
import { fhirApi } from '../../../services/api';
import { FhirBundle, FhirCapabilityStatement, FhirOperationOutcome } from '../../../types';

interface FhirExplorerTabProps {
  capability: FhirCapabilityStatement | null;
}

const DEFAULT_R4_RESOURCES = [
  'Patient',
  'Encounter',
  'Observation',
  'Condition',
  'MedicationRequest',
  'AllergyIntolerance',
  'DiagnosticReport',
  'ServiceRequest',
  'Appointment',
  'Procedure',
  'DocumentReference',
  'CarePlan',
  'Consent',
  'Organization',
  'Practitioner',
];

const SAMPLE_TRANSACTION_BUNDLE = JSON.stringify(
  {
    resourceType: 'Bundle',
    type: 'transaction',
    identifier: {
      system: 'urn:medivora:synthetic:bundle',
      value: `bundle-${Date.now()}`,
    },
    entry: [
      {
        fullUrl: 'urn:uuid:synthetic-patient-1',
        resource: {
          resourceType: 'Patient',
          identifier: [{ system: 'urn:medivora:mrn', value: 'SYN-MRN-6E01' }],
          name: [{ family: 'Rao', given: ['Ananya'] }],
          gender: 'female',
          birthDate: '1982-04-19',
        },
        request: { method: 'POST', url: 'Patient' },
      },
    ],
  },
  null,
  2
);

export const FhirExplorerTab: React.FC<FhirExplorerTabProps> = ({ capability }) => {
  const availableResources = useMemo(() => {
    const capTypes =
      capability?.rest?.[0]?.resource?.map((r) => r.type).filter(Boolean) || [];
    return capTypes.length > 0 ? capTypes : DEFAULT_R4_RESOURCES;
  }, [capability]);

  const [resourceType, setResourceType] = useState<string>('Patient');
  const [patientFilter, setPatientFilter] = useState<string>('');
  const [count, setCount] = useState<number>(20);
  const [offset, setOffset] = useState<number>(0);
  const [searchBundle, setSearchBundle] = useState<FhirBundle | null>(null);
  const [selectedJson, setSelectedJson] = useState<string>('');
  const [searching, setSearching] = useState<boolean>(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  const [bundleInput, setBundleInput] = useState<string>(SAMPLE_TRANSACTION_BUNDLE);
  const [importing, setImporting] = useState<boolean>(false);
  const [importResult, setImportResult] = useState<Record<string, any> | null>(null);
  const [operationOutcome, setOperationOutcome] = useState<FhirOperationOutcome | null>(null);
  const [showCapabilityJson, setShowCapabilityJson] = useState<boolean>(false);

  const handleSearch = async (nextOffset = offset) => {
    setSearching(true);
    setSearchError(null);
    try {
      const res = await fhirApi.searchResource(resourceType, {
        _count: count,
        _offset: nextOffset,
        patient: patientFilter.trim() || undefined,
      });
      setSearchBundle(res);
      setOffset(nextOffset);
      setSelectedJson(JSON.stringify(res, null, 2));
    } catch (err: any) {
      setSearchError(
        err?.response?.data?.issue?.[0]?.diagnostics ||
          err?.response?.data?.detail ||
          err?.message ||
          'FHIR resource search failed.'
      );
    } finally {
      setSearching(false);
    }
  };

  const handleExportPatientEverything = async (patientId: string) => {
    setSearching(true);
    setSearchError(null);
    try {
      const bundle = await fhirApi.getPatientEverything(patientId);
      setSearchBundle(bundle);
      setSelectedJson(JSON.stringify(bundle, null, 2));
    } catch (err: any) {
      setSearchError(err?.response?.data?.detail || 'Failed to export Patient/$everything bundle.');
    } finally {
      setSearching(false);
    }
  };

  const handleDownloadBundle = () => {
    if (!selectedJson) return;
    const blob = new Blob([selectedJson], { type: 'application/fhir+json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `medivora-fhir-${resourceType.toLowerCase()}-bundle.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleSubmitBundle = async () => {
    setImporting(true);
    setImportResult(null);
    setOperationOutcome(null);
    try {
      const parsed = JSON.parse(bundleInput);
      const res = await fhirApi.submitBundle(parsed);
      if (res?.resourceType === 'OperationOutcome') {
        setOperationOutcome(res as FhirOperationOutcome);
      } else {
        setImportResult(res);
      }
    } catch (err: any) {
      const data = err?.response?.data;
      if (data?.resourceType === 'OperationOutcome') {
        setOperationOutcome(data as FhirOperationOutcome);
      } else {
        setOperationOutcome({
          resourceType: 'OperationOutcome',
          issue: [
            {
              severity: 'error',
              code: 'invalid',
              diagnostics: data?.detail || err?.message || 'Invalid JSON or FHIR Bundle transaction.',
            },
          ],
        });
      }
    } finally {
      setImporting(false);
    }
  };

  return (
    <div data-testid="interop-fhir-tab" className="space-y-6">
      {/* CapabilityStatement Summary */}
      <div className="ui-surface p-5 rounded-xl space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <FileCode2 className="w-4 h-4 text-blue-600 dark:text-blue-400" />
              FHIR R4 CapabilityStatement (/api/v1/fhir/metadata)
            </h2>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
              FHIR Version: <strong>{capability?.fhirVersion || '4.0.1'}</strong> • Status:{' '}
              <strong>{capability?.status || 'active'}</strong> • Supported Resources:{' '}
              <strong>{availableResources.length}</strong>
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowCapabilityJson((prev) => !prev)}
            className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-[11px] font-semibold text-slate-700 dark:text-slate-200"
          >
            {showCapabilityJson ? 'Hide CapabilityStatement JSON' : 'Inspect CapabilityStatement JSON'}
          </button>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {availableResources.map((resType) => (
            <button
              key={resType}
              type="button"
              onClick={() => setResourceType(resType)}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition ${
                resourceType === resType
                  ? 'bg-teal-600 text-white border-teal-600'
                  : 'bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700'
              }`}
            >
              {resType}
            </button>
          ))}
        </div>

        {showCapabilityJson && capability && (
          <pre className="p-3 rounded-xl bg-slate-900 text-slate-100 text-[11px] font-mono max-h-60 overflow-auto">
            {JSON.stringify(capability, null, 2)}
          </pre>
        )}
      </div>

      {/* Resource Browser & Bundle Import */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 ui-surface p-5 rounded-xl space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">FHIR R4 Resource Browser &amp; Bundle Export</h3>
            {selectedJson && (
              <button
                type="button"
                onClick={handleDownloadBundle}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-semibold"
              >
                <Download className="w-3.5 h-3.5" /> Export Bundle JSON
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
            <select
              value={resourceType}
              onChange={(e) => setResourceType(e.target.value)}
              aria-label="FHIR Resource Type"
              className="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
            >
              {availableResources.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <input
              type="text"
              placeholder="Filter patient ID (optional)..."
              value={patientFilter}
              onChange={(e) => setPatientFilter(e.target.value)}
              className="sm:col-span-2 rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
            />
            <button
              type="button"
              disabled={searching}
              onClick={() => handleSearch(0)}
              className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-xs font-semibold"
            >
              <Search className="w-3.5 h-3.5" />
              {searching ? 'Querying...' : 'Search R4'}
            </button>
          </div>

          {searchError && (
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{searchError}</span>
            </div>
          )}

          {searchBundle && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between text-[11px] text-slate-600">
                <span>
                  Bundle Type: <strong>{searchBundle.type}</strong> • Entries:{' '}
                  <strong>{searchBundle.entry?.length ?? 0}</strong> (Total: {searchBundle.total ?? searchBundle.entry?.length ?? 0})
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={offset === 0 || searching}
                    onClick={() => handleSearch(Math.max(0, offset - count))}
                    className="px-2 py-1 rounded border border-slate-300 disabled:opacity-40"
                  >
                    Prev
                  </button>
                  <button
                    type="button"
                    disabled={(searchBundle.entry?.length ?? 0) < count || searching}
                    onClick={() => handleSearch(offset + count)}
                    className="px-2 py-1 rounded border border-slate-300 disabled:opacity-40"
                  >
                    Next
                  </button>
                  <select
                    value={count}
                    onChange={(e) => setCount(Number(e.target.value))}
                    aria-label="Page size"
                    className="rounded border border-slate-300 px-1.5 py-1 bg-white"
                  >
                    <option value={10}>10</option>
                    <option value={20}>20</option>
                    <option value={50}>50</option>
                  </select>
                </div>
              </div>

              {resourceType === 'Patient' && (searchBundle.entry || []).length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {(searchBundle.entry || []).slice(0, 5).map((ent, idx) => {
                    const pid = ent.resource?.id;
                    if (!pid) return null;
                    return (
                      <button
                        key={pid || idx}
                        type="button"
                        onClick={() => handleExportPatientEverything(String(pid))}
                        className="px-2.5 py-1 rounded-lg bg-teal-50 dark:bg-teal-950/60 hover:bg-teal-100 border border-teal-200 dark:border-teal-800 text-teal-800 dark:text-teal-300 text-[10px] font-semibold"
                      >
                        $everything ({String(pid).slice(0, 8)})
                      </button>
                    );
                  })}
                </div>
              )}

              <pre
                data-testid="fhir-bundle-json-preview"
                className="p-3 rounded-xl bg-slate-900 text-emerald-200 text-[11px] font-mono max-h-80 overflow-auto"
              >
                {selectedJson}
              </pre>
            </div>
          )}
        </div>

        {/* Bundle Transaction / Batch Import */}
        <div className="lg:col-span-5 ui-surface p-5 rounded-xl space-y-3">
          <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Upload className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            FHIR Bundle Transaction / Batch Import
          </h3>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            Submit an R4 <code>Bundle</code> (<code>transaction</code> or <code>batch</code>). Server validates schemas
            and returns entry results or an R4 <code>OperationOutcome</code>.
          </p>
          <textarea
            rows={12}
            value={bundleInput}
            onChange={(e) => setBundleInput(e.target.value)}
            aria-label="FHIR Bundle JSON Input"
            className="w-full rounded-lg border border-slate-300 dark:border-slate-700 p-3 text-[11px] font-mono bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-slate-100"
          />
          <button
            type="button"
            disabled={importing}
            onClick={handleSubmitBundle}
            className="w-full py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 disabled:opacity-50 text-white text-xs font-semibold transition"
          >
            {importing ? 'Submitting FHIR Bundle...' : 'POST /fhir/Bundle'}
          </button>

          {operationOutcome && (
            <div
              data-testid="fhir-operation-outcome"
              className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-900 space-y-1"
            >
              <p className="font-bold">OperationOutcome</p>
              {(operationOutcome.issue || []).map((iss, idx) => (
                <p key={idx} className="text-[11px]">
                  [{iss.severity} / {iss.code}] {iss.diagnostics || 'Validation issue'}
                </p>
              ))}
            </div>
          )}

          {importResult && (
            <div
              data-testid="fhir-bundle-import-result"
              className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-900 space-y-1"
            >
              <p className="font-bold">Bundle Processed ({importResult.type || 'transaction-response'})</p>
              <pre className="text-[10px] font-mono max-h-40 overflow-auto bg-white p-2 rounded border border-emerald-200">
                {JSON.stringify(importResult, null, 2)}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
