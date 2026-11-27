import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, RotateCcw, Send } from 'lucide-react';
import { Hl7IngestResponse, IntegrationEndpointItem, InteroperabilityEventItem } from '../../../types';

interface Hl7IngestDlqTabProps {
  endpoints: IntegrationEndpointItem[];
  events: InteroperabilityEventItem[];
  onIngestHl7: (rawMessage: string, endpointId?: string) => Promise<Hl7IngestResponse | null>;
  onFilterEvents: (status?: string, protocol?: string) => Promise<void>;
  onReplayEvent: (eventId: string, rawPayloadOverride?: string, reason?: string) => Promise<void>;
}

const SAMPLE_MESSAGES: Record<string, string> = {
  'ADT^A01': [
    'MSH|^~\\&|MEDIVORA_SIM|APOLLO_LAB|MEDIVORA_CORE|HOSP|20261126120000||ADT^A01|MSG-ADT-A01-001|P|2.5',
    'EVN|A01|20261126120000',
    'PID|1||SYN-MRN-1001^^^MEDIVORA^MR||SHARMA^PRIYA||19880514|F|||12 MG ROAD^^BENGALURU^KA^560001',
    'PV1|1|I|ICU^BED-04^01||||DR001^SHARMA^ARJUN',
  ].join('\r'),
  'ADT^A03': [
    'MSH|^~\\&|MEDIVORA_SIM|APOLLO_WARD|MEDIVORA_CORE|HOSP|20261126143000||ADT^A03|MSG-ADT-A03-002|P|2.5',
    'EVN|A03|20261126143000',
    'PID|1||SYN-MRN-1001^^^MEDIVORA^MR||SHARMA^PRIYA||19880514|F',
    'PV1|1|I|WARD-A^BED-12^01||||DR001^SHARMA^ARJUN',
  ].join('\r'),
  'ORU^R01': [
    'MSH|^~\\&|MEDIVORA_LAB|APOLLO_DIAG|MEDIVORA_CORE|HOSP|20261126150000||ORU^R01|MSG-ORU-R01-003|P|2.5',
    'PID|1||SYN-MRN-1001^^^MEDIVORA^MR||SHARMA^PRIYA||19880514|F',
    'OBR|1|ORD-901|FIL-901|2339-0^Glucose [Mass/volume] in Blood^LN|||20261126145500',
    'OBX|1|NM|2339-0^Glucose [Mass/volume] in Blood^LN||142|mg/dL|70-110|H|||F',
  ].join('\r'),
  MALFORMED: 'INVALID_HL7_NO_MSH_HEADER|BROKEN_SEGMENT',
};

const EVENT_STATUS_BADGES: Record<string, string> = {
  PROCESSED: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  DUPLICATE_SKIPPED: 'bg-sky-100 text-sky-800 border-sky-200',
  REPLAYED: 'bg-blue-100 text-blue-800 border-blue-200',
  FAILED: 'bg-amber-100 text-amber-800 border-amber-200',
  DEAD_LETTER: 'bg-rose-100 text-rose-800 border-rose-200',
};

const ACK_BADGES: Record<string, string> = {
  AA: 'bg-emerald-100 text-emerald-800',
  AE: 'bg-amber-100 text-amber-800',
  AR: 'bg-rose-100 text-rose-800',
};

export const Hl7IngestDlqTab: React.FC<Hl7IngestDlqTabProps> = ({
  endpoints,
  events,
  onIngestHl7,
  onFilterEvents,
  onReplayEvent,
}) => {
  const [rawMessage, setRawMessage] = useState<string>(SAMPLE_MESSAGES['ADT^A01']);
  const [selectedEndpointId, setSelectedEndpointId] = useState<string>('');
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [lastIngestResult, setLastIngestResult] = useState<Hl7IngestResponse | null>(null);

  const [statusFilter, setStatusFilter] = useState<string>('');
  const [protocolFilter, setProtocolFilter] = useState<string>('');
  const [selectedEvent, setSelectedEvent] = useState<InteroperabilityEventItem | null>(null);
  const [replayReason, setReplayReason] = useState<string>('Corrected segment validation and audited replay');
  const [replayPayloadOverride, setReplayPayloadOverride] = useState<string>('');
  const [replayingId, setReplayingId] = useState<string | null>(null);

  const hl7Endpoints = endpoints.filter((e) => e.system_type === 'HL7_V2');

  const handleLoadSample = (key: string) => {
    const suffix = String(Math.floor(1000 + Math.random() * 9000));
    if (key === 'MALFORMED') {
      setRawMessage(SAMPLE_MESSAGES[key]);
      return;
    }
    setRawMessage(SAMPLE_MESSAGES[key].replace(/00[123]/, suffix));
  };

  const handleIngest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rawMessage.trim()) return;
    setSubmitting(true);
    try {
      const res = await onIngestHl7(rawMessage, selectedEndpointId || undefined);
      if (res) setLastIngestResult(res);
    } finally {
      setSubmitting(false);
    }
  };

  const handleApplyFilter = async (nextStatus: string, nextProtocol: string) => {
    setStatusFilter(nextStatus);
    setProtocolFilter(nextProtocol);
    await onFilterEvents(nextStatus || undefined, nextProtocol || undefined);
  };

  const handleReplay = async (evt: InteroperabilityEventItem) => {
    setReplayingId(evt.id);
    try {
      await onReplayEvent(
        evt.id,
        replayPayloadOverride.trim() ? replayPayloadOverride : undefined,
        replayReason.trim() || undefined
      );
      setReplayPayloadOverride('');
    } finally {
      setReplayingId(null);
    }
  };

  return (
    <div data-testid="interop-hl7-tab" className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      {/* HL7 v2 Ingest Console */}
      <div className="lg:col-span-5 space-y-4">
        <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-xs space-y-3">
          <h2 className="text-sm font-bold text-slate-900">HL7 v2 / ADT &amp; ORU Ingest Simulator</h2>
          <p className="text-[11px] text-slate-500">
            Idempotent MSH-10 deduplication, structural validation, and MLLP ACK/NACK generation (<code>AA</code> /{' '}
            <code>AE</code> / <code>AR</code>). Malformed messages route cleanly to Failed/DLQ.
          </p>

          <div className="flex flex-wrap gap-1.5">
            {(['ADT^A01', 'ADT^A03', 'ORU^R01', 'MALFORMED'] as const).map((sampleKey) => (
              <button
                key={sampleKey}
                type="button"
                onClick={() => handleLoadSample(sampleKey)}
                className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border ${
                  sampleKey === 'MALFORMED'
                    ? 'bg-rose-50 hover:bg-rose-100 border-rose-200 text-rose-800'
                    : 'bg-slate-50 hover:bg-slate-100 border-slate-200 text-slate-700'
                }`}
              >
                Load {sampleKey}
              </button>
            ))}
          </div>

          <form onSubmit={handleIngest} className="space-y-3">
            {hl7Endpoints.length > 0 && (
              <div>
                <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                  Source HL7 Endpoint (Optional)
                </label>
                <select
                  value={selectedEndpointId}
                  onChange={(e) => setSelectedEndpointId(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs bg-white"
                >
                  <option value="">Default Simulated HL7 Feed</option>
                  {hl7Endpoints.map((ep) => (
                    <option key={ep.id} value={ep.id}>
                      {ep.name} ({ep.health_status})
                    </option>
                  ))}
                </select>
              </div>
            )}

            <textarea
              rows={7}
              value={rawMessage}
              onChange={(e) => setRawMessage(e.target.value)}
              aria-label="Raw HL7 v2 message"
              className="w-full rounded-xl border border-slate-300 p-3 text-[11px] font-mono bg-slate-50"
            />
            <button
              type="submit"
              disabled={submitting}
              className="w-full inline-flex items-center justify-center gap-2 py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 disabled:opacity-50 text-white text-xs font-semibold transition"
            >
              <Send className="w-3.5 h-3.5" />
              {submitting ? 'Ingesting HL7 v2 Message...' : 'Ingest HL7 v2 Message'}
            </button>
          </form>
        </div>

        {lastIngestResult && (
          <div
            data-testid="hl7-ack-inspector"
            className="bg-white p-5 rounded-2xl border border-slate-200 shadow-xs space-y-2.5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold text-slate-900">ACK / NACK Response Inspector</h3>
              <div className="flex items-center gap-1.5">
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                    ACK_BADGES[lastIngestResult.ack_code] || 'bg-slate-100 text-slate-700'
                  }`}
                >
                  ACK: {lastIngestResult.ack_code}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                    EVENT_STATUS_BADGES[lastIngestResult.status] || 'bg-slate-100'
                  }`}
                >
                  {lastIngestResult.status}
                </span>
              </div>
            </div>
            <p className="text-[11px] text-slate-600">
              Type: <strong>{lastIngestResult.message_type}</strong> • MSH-10:{' '}
              <code>{lastIngestResult.external_message_id || 'N/A'}</code>
            </p>
            <pre className="p-2.5 rounded-lg bg-slate-900 text-emerald-200 text-[10px] font-mono overflow-x-auto">
              {lastIngestResult.ack_payload}
            </pre>
            {lastIngestResult.validation_errors?.length > 0 && (
              <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-[11px] text-rose-800 space-y-1">
                <p className="font-bold">Validation Errors:</p>
                {lastIngestResult.validation_errors.map((ve, i) => (
                  <p key={i}>• {typeof ve === 'string' ? ve : JSON.stringify(ve)}</p>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Event Ledger & DLQ Replay */}
      <div className="lg:col-span-7 bg-white p-5 rounded-2xl border border-slate-200 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-slate-900">Message Ledger &amp; Dead-Letter Replay</h2>
          <div className="flex items-center gap-2">
            <select
              value={statusFilter}
              onChange={(e) => handleApplyFilter(e.target.value, protocolFilter)}
              aria-label="Filter events by status"
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="">All Statuses</option>
              <option value="PROCESSED">PROCESSED</option>
              <option value="DUPLICATE_SKIPPED">DUPLICATE_SKIPPED</option>
              <option value="FAILED">FAILED</option>
              <option value="DEAD_LETTER">DEAD_LETTER</option>
              <option value="REPLAYED">REPLAYED</option>
            </select>
            <select
              value={protocolFilter}
              onChange={(e) => handleApplyFilter(statusFilter, e.target.value)}
              aria-label="Filter events by protocol"
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="">All Protocols</option>
              <option value="HL7_V2">HL7_V2</option>
              <option value="FHIR_BUNDLE">FHIR_BUNDLE</option>
            </select>
          </div>
        </div>

        <div className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
          {events.length === 0 ? (
            <p className="text-xs text-slate-500 py-6 text-center">No interoperability message events recorded yet.</p>
          ) : (
            events.map((evt) => (
              <div
                key={evt.id}
                onClick={() => setSelectedEvent(evt)}
                className={`p-3 rounded-xl border cursor-pointer transition space-y-1.5 ${
                  selectedEvent?.id === evt.id
                    ? 'border-teal-600 bg-teal-50/40 dark:bg-teal-950/30'
                    : 'border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800/40'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-bold text-slate-900">{evt.message_type}</span>
                    <span className="text-[10px] font-mono text-slate-500">{evt.protocol}</span>
                    {evt.external_message_id && (
                      <span className="text-[10px] font-mono bg-slate-100 px-1.5 py-0.5 rounded text-slate-600">
                        {evt.external_message_id}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${ACK_BADGES[evt.ack_code] || 'bg-slate-100'}`}>
                      {evt.ack_code}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                        EVENT_STATUS_BADGES[evt.status] || 'bg-slate-100'
                      }`}
                    >
                      {evt.status}
                    </span>
                  </div>
                </div>
                <div className="flex items-center justify-between text-[11px] text-slate-500">
                  <span>
                    Retries: {evt.retry_count} • SHA-256: <code>{evt.payload_sha256.slice(0, 12)}...</code>
                  </span>
                  {(evt.status === 'FAILED' || evt.status === 'DEAD_LETTER') && (
                    <button
                      type="button"
                      disabled={replayingId === evt.id}
                      onClick={(e) => {
                        e.stopPropagation();
                        handleReplay(evt);
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-[10px] font-semibold"
                    >
                      <RotateCcw className="w-3 h-3" />
                      {replayingId === evt.id ? 'Replaying...' : 'Audited Replay'}
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>

        {selectedEvent && (
          <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2.5 text-xs">
            <div className="flex items-center justify-between">
              <h4 className="font-bold text-slate-900">
                Event Investigation: {selectedEvent.message_type} ({selectedEvent.id.slice(0, 8)})
              </h4>
              {selectedEvent.status === 'PROCESSED' ? (
                <span className="inline-flex items-center gap-1 text-[11px] text-emerald-700 font-semibold">
                  <CheckCircle2 className="w-3.5 h-3.5" /> Verified
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 text-[11px] text-amber-700 font-semibold">
                  <AlertTriangle className="w-3.5 h-3.5" /> {selectedEvent.status}
                </span>
              )}
            </div>

            {selectedEvent.error_message && (
              <p className="text-[11px] text-rose-700">{selectedEvent.error_message}</p>
            )}
            {selectedEvent.validation_errors?.length > 0 && (
              <div className="p-2 rounded bg-rose-50 border border-rose-200 text-[11px] text-rose-800">
                {selectedEvent.validation_errors.map((ve, idx) => (
                  <p key={idx}>• {typeof ve === 'string' ? ve : JSON.stringify(ve)}</p>
                ))}
              </div>
            )}

            {(selectedEvent.status === 'FAILED' || selectedEvent.status === 'DEAD_LETTER') && (
              <div className="space-y-2 pt-2 border-t border-slate-200">
                <input
                  type="text"
                  value={replayReason}
                  onChange={(e) => setReplayReason(e.target.value)}
                  placeholder="Audit justification for DLQ replay..."
                  className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-[11px] bg-white"
                />
                <textarea
                  rows={3}
                  value={replayPayloadOverride}
                  onChange={(e) => setReplayPayloadOverride(e.target.value)}
                  placeholder="Optional corrected raw HL7/JSON payload override for replay..."
                  className="w-full rounded-lg border border-slate-300 p-2 text-[11px] font-mono bg-white"
                />
                <button
                  type="button"
                  disabled={replayingId === selectedEvent.id}
                  onClick={() => handleReplay(selectedEvent)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-[11px] font-semibold"
                >
                  <RotateCcw className="w-3.5 h-3.5" /> Execute Audited DLQ Replay
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
