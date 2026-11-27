import React, { useState } from 'react';
import { Modal } from '../common/Modal';
import { encounterApi } from '../../services/api';
import { FileText, AlertCircle } from 'lucide-react';

interface NewEncounterModalProps {
  isOpen: boolean;
  onClose: () => void;
  patientId: string;
  patientName: string;
  onSuccess?: () => void;
}

export const NewEncounterModal: React.FC<NewEncounterModalProps> = ({
  isOpen,
  onClose,
  patientId,
  patientName,
  onSuccess,
}) => {
  const [encounterType, setEncounterType] = useState('OUTPATIENT');
  const [chiefComplaint, setChiefComplaint] = useState('');
  const [subjective, setSubjective] = useState('');
  const [objective, setObjective] = useState('');
  const [assessment, setAssessment] = useState('');
  const [plan, setPlan] = useState('');
  const [diagnosisCode, setDiagnosisCode] = useState('I10');
  const [diagnosisDesc, setDiagnosisDesc] = useState('Essential (primary) hypertension');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);
    setError(null);

    try {
      await encounterApi.createEncounter({
        patient_id: patientId,
        encounter_type: encounterType,
        chief_complaint: chiefComplaint || 'Routine medical evaluation',
        initial_notes: {
          subjective: subjective || 'Patient presents for evaluation.',
          objective: objective || 'Physical exam unremarkable; vitals stable.',
          assessment: assessment || diagnosisDesc,
          plan: plan || 'Continue current therapy; follow-up in 4 weeks.',
        },
        diagnoses: [
          {
            code: diagnosisCode,
            description: diagnosisDesc,
            clinical_status: 'ACTIVE',
          },
        ],
      });

      if (onSuccess) onSuccess();
      onClose();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to create clinical encounter.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Start Clinical Consultation Encounter"
      subtitle={`Patient: ${patientName} • Structured SOAP Clinical Documentation`}
      maxWidth="2xl"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {error && (
          <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
            <span>{error}</span>
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Encounter Type
            </label>
            <select
              value={encounterType}
              onChange={(e) => setEncounterType(e.target.value)}
              className="w-full text-xs px-3 py-2 bg-slate-50 border border-slate-200 rounded-xl focus:bg-white focus:border-purple-500 focus:ring-2 focus:ring-purple-100 outline-none"
            >
              <option value="OUTPATIENT">Outpatient Consultation</option>
              <option value="INPATIENT">Inpatient Rounding</option>
              <option value="EMERGENCY">Emergency Triage</option>
              <option value="TELEHEALTH">Telehealth Follow-up</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Chief Complaint
            </label>
            <input
              type="text"
              value={chiefComplaint}
              onChange={(e) => setChiefComplaint(e.target.value)}
              placeholder="e.g. Recurrent retrosternal chest pain on exertion"
              required
              className="w-full text-xs px-3 py-2 bg-slate-50 border border-slate-200 rounded-xl focus:bg-white focus:border-purple-500 focus:ring-2 focus:ring-purple-100 outline-none"
            />
          </div>
        </div>

        {/* SOAP Notes Section */}
        <div className="border border-purple-100 rounded-2xl p-4 bg-purple-50/20 space-y-3">
          <div className="flex items-center gap-2 text-xs font-bold text-purple-900 border-b border-purple-100 pb-2">
            <FileText className="w-4 h-4 text-purple-600" />
            <span>Structured SOAP Notes</span>
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-slate-700 mb-1">
              <span className="text-purple-700 font-bold">S — Subjective:</span> History of Present Illness & Patient Statements
            </label>
            <textarea
              rows={2}
              value={subjective}
              onChange={(e) => setSubjective(e.target.value)}
              placeholder="Patient reports onset of exertional dyspnea 2 weeks ago, no orthopnea..."
              className="w-full text-xs px-3 py-2 bg-white border border-slate-200 rounded-xl focus:border-purple-500 focus:ring-2 focus:ring-purple-100 outline-none"
            />
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-slate-700 mb-1">
              <span className="text-purple-700 font-bold">O — Objective:</span> Physical Examination & Measured Vitals
            </label>
            <textarea
              rows={2}
              value={objective}
              onChange={(e) => setObjective(e.target.value)}
              placeholder="BP 138/86 mmHg, HR 78 bpm regular. Chest clear to auscultation bilaterally..."
              className="w-full text-xs px-3 py-2 bg-white border border-slate-200 rounded-xl focus:border-purple-500 focus:ring-2 focus:ring-purple-100 outline-none"
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                <span className="text-purple-700 font-bold">A — Assessment:</span> Clinical Impression
              </label>
              <textarea
                rows={2}
                value={assessment}
                onChange={(e) => setAssessment(e.target.value)}
                placeholder="Stage 1 Essential Hypertension; stable."
                className="w-full text-xs px-3 py-2 bg-white border border-slate-200 rounded-xl focus:border-purple-500 focus:ring-2 focus:ring-purple-100 outline-none"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                <span className="text-purple-700 font-bold">P — Plan:</span> Treatment & Next Steps
              </label>
              <textarea
                rows={2}
                value={plan}
                onChange={(e) => setPlan(e.target.value)}
                placeholder="Initiate low sodium diet; order fasting lipid panel; follow up in 30 days."
                className="w-full text-xs px-3 py-2 bg-white border border-slate-200 rounded-xl focus:border-purple-500 focus:ring-2 focus:ring-purple-100 outline-none"
              />
            </div>
          </div>
        </div>

        {/* Primary Diagnosis */}
        <div className="grid grid-cols-3 gap-3">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">ICD-10 Code</label>
            <input
              type="text"
              value={diagnosisCode}
              onChange={(e) => setDiagnosisCode(e.target.value)}
              className="w-full text-xs px-3 py-2 bg-slate-50 border border-slate-200 rounded-xl focus:bg-white focus:border-purple-500 outline-none"
            />
          </div>
          <div className="col-span-2">
            <label className="block text-xs font-semibold text-slate-700 mb-1">Diagnosis Description</label>
            <input
              type="text"
              value={diagnosisDesc}
              onChange={(e) => setDiagnosisDesc(e.target.value)}
              className="w-full text-xs px-3 py-2 bg-slate-50 border border-slate-200 rounded-xl focus:bg-white focus:border-purple-500 outline-none"
            />
          </div>
        </div>

        {/* Action Buttons */}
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
            className="px-5 py-2 text-xs font-semibold text-white bg-purple-700 hover:bg-purple-800 disabled:opacity-50 rounded-xl shadow-sm transition-colors flex items-center gap-2"
          >
            {isSubmitting ? 'Creating Encounter...' : 'Sign & Open Encounter'}
          </button>
        </div>
      </form>
    </Modal>
  );
};

