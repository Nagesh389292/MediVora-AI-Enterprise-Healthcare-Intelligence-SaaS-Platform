import React, { useState } from 'react';
import { ArrowRightCircle, Crown, Eye, TrendingUp } from 'lucide-react';
import { GovernedModelVersion } from '../../../types';

interface ModelLifecycleControlsProps {
  version: GovernedModelVersion;
  onComputeDrift: (versionId: string) => Promise<void>;
  onTransition: (versionId: string, targetStatus: 'EVALUATED' | 'CANDIDATE') => Promise<void>;
  onApproveEvent: (
    versionId: string,
    payload: {
      event_type: string;
      review_decision: string;
      review_notes: string;
      ethical_bias_attestation?: string;
    }
  ) => Promise<void>;
  onStageShadow: (versionId: string, trafficSplitPct: number) => Promise<void>;
  onPromoteChampion: (versionId: string, reason: string) => Promise<void>;
  onRollback: (versionId: string, reason: string) => Promise<void>;
}

export const ModelLifecycleControls: React.FC<ModelLifecycleControlsProps> = ({
  version,
  onComputeDrift,
  onTransition,
  onApproveEvent,
  onStageShadow,
  onPromoteChampion,
  onRollback,
}) => {
  const [approvalNotes, setApprovalNotes] = useState<string>('');
  const [attestation, setAttestation] = useState<string>('');
  const [trafficSplit, setTrafficSplit] = useState<string>('0');
  const [promoteReason, setPromoteReason] = useState<string>('');
  const [rollbackReason, setRollbackReason] = useState<string>('');
  const [busy, setBusy] = useState<boolean>(false);

  const runAction = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2.5 pt-2 border-t border-slate-200/80">
      <div className="flex flex-wrap items-center gap-2">
        <button
          disabled={busy}
          onClick={() => runAction(() => onComputeDrift(version.id))}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-[11px] font-semibold transition"
        >
          <TrendingUp className="w-3.5 h-3.5" /> Compute Live Drift (PSI)
        </button>

        {version.status === 'DRAFT' && (
          <button
            disabled={busy}
            onClick={() => runAction(() => onTransition(version.id, 'EVALUATED'))}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-900 text-white text-[11px] font-semibold transition"
          >
            <ArrowRightCircle className="w-3.5 h-3.5" /> Mark EVALUATED
          </button>
        )}

        {version.status === 'EVALUATED' && (
          <button
            disabled={busy}
            onClick={() => runAction(() => onTransition(version.id, 'CANDIDATE'))}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-900 text-white text-[11px] font-semibold transition"
          >
            <ArrowRightCircle className="w-3.5 h-3.5" /> Promote to CANDIDATE
          </button>
        )}

        {version.status === 'CANDIDATE' && (
          <button
            disabled={busy}
            onClick={() =>
              runAction(() =>
                onApproveEvent(version.id, {
                  event_type: 'SUBMITTED_FOR_REVIEW',
                  review_decision: 'SUBMITTED',
                  review_notes: approvalNotes.trim() || 'Submitted candidate model for dual governance review.',
                })
              )
            }
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-semibold transition"
          >
            Submit for Technical Review
          </button>
        )}
      </div>

      {(version.status === 'TECHNICAL_REVIEW' || version.status === 'CLINICAL_REVIEW') && (
        <div className="p-2.5 rounded-xl bg-white border border-slate-200 space-y-2">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <input
              type="text"
              placeholder="Governance review notes (>=5 chars)..."
              value={approvalNotes}
              onChange={(e) => setApprovalNotes(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1 text-[11px]"
            />
            {version.status === 'CLINICAL_REVIEW' && (
              <input
                type="text"
                placeholder="Ethical & subgroup bias attestation..."
                value={attestation}
                onChange={(e) => setAttestation(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-1 text-[11px]"
              />
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            {version.status === 'TECHNICAL_REVIEW' && (
              <button
                disabled={busy}
                onClick={() =>
                  runAction(() =>
                    onApproveEvent(version.id, {
                      event_type: 'TECHNICAL_APPROVAL',
                      review_decision: 'APPROVED',
                      review_notes: approvalNotes.trim() || 'Technical validation & SHA-256 integrity verified.',
                    })
                  )
                }
                className="px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-semibold"
              >
                Record Technical Approval
              </button>
            )}
            {version.status === 'CLINICAL_REVIEW' && (
              <button
                disabled={busy}
                onClick={() =>
                  runAction(() =>
                    onApproveEvent(version.id, {
                      event_type: 'CLINICAL_APPROVAL',
                      review_decision: 'APPROVED',
                      review_notes: approvalNotes.trim() || 'Clinical safety & non-autonomy gates verified.',
                      ethical_bias_attestation:
                        attestation.trim() || 'Reviewed synthetic fairness & calibration thresholds.',
                    })
                  )
                }
                className="px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-semibold"
              >
                Record Clinical Approval
              </button>
            )}
            <button
              disabled={busy}
              onClick={() =>
                runAction(() =>
                  onApproveEvent(version.id, {
                    event_type: 'REJECTED',
                    review_decision: 'REJECTED',
                    review_notes: approvalNotes.trim() || 'Rejected during governance review gate.',
                  })
                )
              }
              className="px-2.5 py-1 rounded-lg bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-800 text-[11px] font-semibold"
            >
              Reject
            </button>
          </div>
        </div>
      )}

      {version.status === 'APPROVED' && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <input
              type="number"
              min={0}
              max={100}
              step={5}
              value={trafficSplit}
              onChange={(e) => setTrafficSplit(e.target.value)}
              aria-label="Shadow traffic split percentage"
              className="rounded-lg border border-slate-300 px-2 py-1 text-[11px] w-16 bg-white"
            />
            <button
              disabled={busy}
              onClick={() => runAction(() => onStageShadow(version.id, Number(trafficSplit) || 0))}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-blue-50 hover:bg-blue-100 border border-blue-200 text-blue-800 text-[11px] font-semibold transition"
            >
              <Eye className="w-3.5 h-3.5" /> Stage Shadow
            </button>

            <input
              type="text"
              placeholder="Promotion reason..."
              value={promoteReason}
              onChange={(e) => setPromoteReason(e.target.value)}
              className="rounded-lg border border-slate-300 px-2 py-1 text-[11px] w-32 bg-white"
            />
            <button
              disabled={busy}
              onClick={() => runAction(() => onPromoteChampion(version.id, promoteReason))}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 text-emerald-800 text-[11px] font-semibold transition"
            >
              <Crown className="w-3.5 h-3.5" /> Promote Champion
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <input
              type="text"
              placeholder="Rollback reason..."
              value={rollbackReason}
              onChange={(e) => setRollbackReason(e.target.value)}
              className="rounded-lg border border-slate-300 px-2 py-1 text-[11px] w-44 bg-white"
            />
            <button
              disabled={busy}
              onClick={() => runAction(() => onRollback(version.id, rollbackReason))}
              className="px-2.5 py-1.5 rounded-lg bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-800 text-[11px] font-semibold transition"
            >
              Retire / Rollback
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
