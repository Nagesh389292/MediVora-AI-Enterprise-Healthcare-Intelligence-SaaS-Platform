import React, { useState } from 'react';
import { Modal } from '../common/Modal';
import { apiClient } from '../../services/api';
import { AllergyStatus } from '../../types';
import { ShieldAlert, AlertCircle, Plus, Trash2 } from 'lucide-react';

interface AllergyReconciliationModalProps {
  isOpen: boolean;
  onClose: () => void;
  patientId: string;
  patientName: string;
  currentStatus: AllergyStatus;
  onSuccess?: () => void;
}

export const AllergyReconciliationModal: React.FC<AllergyReconciliationModalProps> = ({
  isOpen,
  onClose,
  patientId,
  patientName,
  currentStatus,
  onSuccess,
}) => {
  const [selectedStatus, setSelectedStatus] = useState<AllergyStatus>(
    currentStatus === 'NOT_RECORDED' ? 'NO_KNOWN_ALLERGIES' : currentStatus
  );
  const [allergens, setAllergens] = useState<
    { allergen: string; allergy_type: string; severity: string; reaction: string }[]
  >([{ allergen: '', allergy_type: 'DRUG', severity: 'MODERATE', reaction: '' }]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleAddAllergen = () => {
    setAllergens([
      ...allergens,
      { allergen: '', allergy_type: 'DRUG', severity: 'MODERATE', reaction: '' },
    ]);
  };

  const handleRemoveAllergen = (idx: number) => {
    setAllergens(allergens.filter((_, i) => i !== idx));
  };

  const handleAllergenChange = (idx: number, field: string, value: string) => {
    const updated = [...allergens];
    (updated[idx] as any)[field] = value;
    setAllergens(updated);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);
    setError(null);

    try {
      // 1. Update patient allergy status
      await apiClient.put(`/patients/${patientId}`, {
        allergy_status: selectedStatus,
      });

      // 2. If KNOWN_ALLERGY, record the allergens
      if (selectedStatus === 'KNOWN_ALLERGY') {
        for (const item of allergens) {
          if (item.allergen.trim()) {
            await apiClient.post(`/patients/${patientId}/allergies`, item);
          }
        }
      }

      if (onSuccess) onSuccess();
      onClose();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to reconcile allergy status.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Clinical Allergy Status Reconciliation"
      subtitle={`Patient: ${patientName} • Mandatory Clinical Safety Gate`}
      maxWidth="lg"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {error && (
          <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
            <span>{error}</span>
          </div>
        )}

        <div className="p-3 rounded-xl bg-amber-50/70 border border-amber-200 text-amber-900 text-xs flex items-start gap-2.5">
          <ShieldAlert className="w-5 h-5 shrink-0 text-amber-600 mt-0.5" />
          <div className="space-y-1">
            <p className="font-semibold">Patient Safety Requirement:</p>
            <p className="text-[11px] text-amber-800 leading-relaxed">
              Clinical safety guidelines prohibit assuming non-recorded statuses equate to absence of allergies.
              Please verify patient history and designate an explicit reconciled status.
            </p>
          </div>
        </div>

        {/* 4 Explicit Options */}
        <div className="space-y-2">
          <label className="block text-xs font-semibold text-slate-700">
            Reconciled Allergy Status
          </label>
          <div className="grid grid-cols-1 gap-2">
            {[
              {
                id: 'NO_KNOWN_ALLERGIES',
                title: 'No Known Drug Allergies (NKDA)',
                desc: 'Patient has been explicitly screened and confirms no hypersensitivities.',
              },
              {
                id: 'KNOWN_ALLERGY',
                title: 'Known Allergy Documented',
                desc: 'Patient has confirmed drug, food, or environmental hypersensitivities.',
              },
              {
                id: 'UNKNOWN',
                title: 'Unable to Verify / Unknown',
                desc: 'Screening could not be completed (e.g. altered mental status).',
              },
            ].map((opt) => (
              <label
                key={opt.id}
                onClick={() => setSelectedStatus(opt.id as AllergyStatus)}
                className={`flex items-start gap-3 p-3 rounded-xl border cursor-pointer transition-all ${
                  selectedStatus === opt.id
                    ? 'border-purple-600 bg-purple-50/50 shadow-xs'
                    : 'border-slate-200 bg-white hover:bg-slate-50'
                }`}
              >
                <input
                  type="radio"
                  name="allergyStatus"
                  value={opt.id}
                  checked={selectedStatus === opt.id}
                  onChange={() => setSelectedStatus(opt.id as AllergyStatus)}
                  className="mt-0.5 text-purple-600 focus:ring-purple-500"
                />
                <div>
                  <p className="text-xs font-bold text-slate-800">{opt.title}</p>
                  <p className="text-[11px] text-slate-500">{opt.desc}</p>
                </div>
              </label>
            ))}
          </div>
        </div>

        {/* Document Allergen Items if KNOWN_ALLERGY selected */}
        {selectedStatus === 'KNOWN_ALLERGY' && (
          <div className="p-3 border border-purple-100 bg-purple-50/20 rounded-xl space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-purple-900">Document Specific Allergens</span>
              <button
                type="button"
                onClick={handleAddAllergen}
                className="text-[11px] font-semibold text-purple-700 hover:text-purple-800 flex items-center gap-1"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Add Allergen</span>
              </button>
            </div>

            {allergens.map((item, idx) => (
              <div
                key={idx}
                className="p-3 bg-white rounded-xl border border-slate-200 space-y-2 relative"
              >
                {allergens.length > 1 && (
                  <button
                    type="button"
                    onClick={() => handleRemoveAllergen(idx)}
                    className="absolute top-2 right-2 text-slate-400 hover:text-rose-600"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[10px] font-semibold text-slate-600">
                      Allergen / Substance
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. Amoxicillin, Penicillin"
                      value={item.allergen}
                      onChange={(e) => handleAllergenChange(idx, 'allergen', e.target.value)}
                      className="w-full text-xs px-2.5 py-1.5 bg-slate-50 border border-slate-200 rounded-lg outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-[10px] font-semibold text-slate-600">
                      Severity
                    </label>
                    <select
                      value={item.severity}
                      onChange={(e) => handleAllergenChange(idx, 'severity', e.target.value)}
                      className="w-full text-xs px-2.5 py-1.5 bg-slate-50 border border-slate-200 rounded-lg outline-none"
                    >
                      <option value="MILD">MILD</option>
                      <option value="MODERATE">MODERATE</option>
                      <option value="SEVERE">SEVERE (Anaphylaxis Risk)</option>
                    </select>
                  </div>
                </div>
                <div>
                  <label className="block text-[10px] font-semibold text-slate-600">
                    Observed Clinical Reaction
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Urticaria, facial angioedema, bronchospasm"
                    value={item.reaction}
                    onChange={(e) => handleAllergenChange(idx, 'reaction', e.target.value)}
                    className="w-full text-xs px-2.5 py-1.5 bg-slate-50 border border-slate-200 rounded-lg outline-none"
                  />
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Buttons */}
        <div className="flex items-center justify-end gap-3 pt-3 border-t border-slate-100">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-xl transition-colors"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSubmitting}
            className="px-5 py-2 text-xs font-semibold text-white bg-purple-700 hover:bg-purple-800 disabled:opacity-50 rounded-xl shadow-sm transition-colors"
          >
            {isSubmitting ? 'Recording Attestation...' : 'Confirm & Save Reconciled Status'}
          </button>
        </div>
      </form>
    </Modal>
  );
};

