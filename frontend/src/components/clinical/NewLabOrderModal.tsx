import React, { useState, useEffect } from 'react';
import { Modal } from '../common/Modal';
import { labApi, patientApi, encounterApi } from '../../services/api';
import { LabCatalogItem, Patient } from '../../types';
import { AlertCircle, CheckCircle2 } from 'lucide-react';

interface NewLabOrderModalProps {
  isOpen: boolean;
  onClose: () => void;
  patientId?: string;
  encounterId?: string;
  patientName?: string;
  onSuccess?: () => void;
}

export const NewLabOrderModal: React.FC<NewLabOrderModalProps> = ({
  isOpen,
  onClose,
  patientId,
  encounterId,
  patientName,
  onSuccess,
}) => {
  const [catalog, setCatalog] = useState<LabCatalogItem[]>([]);
  const [selectedTests, setSelectedTests] = useState<LabCatalogItem[]>([]);
  const [patients, setPatients] = useState<Patient[]>([]);
  const [selectedPatientId, setSelectedPatientId] = useState<string>(patientId && patientId !== 'demo-patient-id' ? patientId : '');
  const [specimenType, setSpecimenType] = useState('Venous Blood');
  const [priority, setPriority] = useState<'ROUTINE' | 'URGENT' | 'STAT'>('ROUTINE');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (isOpen) {
      labApi
        .getCatalog()
        .then((items) => {
          setCatalog(items);
          if (items.length > 0) {
            setSelectedTests((prev) => (prev.length === 0 ? [items[0]] : prev));
          }
        })
        .catch((err) => console.error('Failed to load lab catalog', err));

      if (!patientId || patientId === 'demo-patient-id') {
        patientApi
          .getPatients({ page: 1, page_size: 20 })
          .then((res) => {
            setPatients(res.items);
            if (res.items.length > 0) {
              setSelectedPatientId((prev) => prev || res.items[0].id);
            }
          })
          .catch((err) => console.error('Failed to load patients for lab order', err));
      } else {
        setSelectedPatientId(patientId);
      }
    }
  }, [isOpen, patientId]);

  const handleToggleTest = (item: LabCatalogItem) => {
    if (selectedTests.some((t) => t.test_code === item.test_code)) {
      setSelectedTests(selectedTests.filter((t) => t.test_code !== item.test_code));
    } else {
      setSelectedTests([...selectedTests, item]);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetPatientId = selectedPatientId || patientId;
    if (!targetPatientId || targetPatientId === 'demo-patient-id') {
      setError('Please select a valid patient to order diagnostics.');
      return;
    }

    if (selectedTests.length === 0) {
      setError('Please select at least one laboratory test to order.');
      return;
    }

    setIsSubmitting(true);
    setError(null);

    try {
      // Resolve valid encounter ID for this patient to ensure foreign key validity
      let targetEncounterId = encounterId;
      if (!targetEncounterId || targetEncounterId === 'demo-encounter-id') {
        const encs = await encounterApi.getPatientEncounters(targetPatientId);
        if (encs.length > 0) {
          targetEncounterId = encs[0].id;
        } else {
          // Initialize outpatient encounter for diagnostics
          const newEnc = await encounterApi.createEncounter({
            patient_id: targetPatientId,
            encounter_type: 'OUTPATIENT',
            chief_complaint: 'Diagnostic laboratory evaluation',
          });
          targetEncounterId = newEnc.id;
        }
      }

      await labApi.createOrder({
        patient_id: targetPatientId,
        encounter_id: targetEncounterId,
        specimen_type: specimenType,
        priority: priority,
        tests: selectedTests.map((t) => ({
          test_name: t.test_name,
          category: t.category,
          unit: t.unit,
          ref_low: t.ref_low,
          ref_high: t.ref_high,
        })),
      });

      if (onSuccess) onSuccess();
      onClose();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to submit laboratory order.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const currentDisplayName = patientName || (patients.find((p) => p.id === selectedPatientId)?.first_name ? `${patients.find((p) => p.id === selectedPatientId)?.first_name} ${patients.find((p) => p.id === selectedPatientId)?.last_name}` : 'Patient');

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Create Clinical Laboratory Order"
      subtitle={`Ordering diagnostics for ${currentDisplayName}`}
      maxWidth="xl"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {error && (
          <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
            <span>{error}</span>
          </div>
        )}

        {(!patientId || patientId === 'demo-patient-id') && (
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Select Patient
            </label>
            <select
              value={selectedPatientId}
              onChange={(e) => setSelectedPatientId(e.target.value)}
              className="w-full text-xs px-3 py-2 bg-slate-50 border border-slate-200 rounded-xl focus:bg-white focus:border-purple-500 outline-none"
            >
              {patients.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.first_name} {p.last_name} ({p.mrn})
                </option>
              ))}
            </select>
          </div>
        )}

        <div className="grid grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Specimen Type
            </label>
            <select
              value={specimenType}
              onChange={(e) => setSpecimenType(e.target.value)}
              className="w-full text-xs px-3 py-2 bg-slate-50 border border-slate-200 rounded-xl focus:bg-white focus:border-purple-500 outline-none"
            >
              <option value="Venous Blood">Venous Blood</option>
              <option value="Capillary Blood">Capillary Blood</option>
              <option value="Midstream Urine">Midstream Urine</option>
              <option value="Serum">Serum</option>
              <option value="Plasma">Plasma</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Clinical Priority
            </label>
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value as any)}
              className="w-full text-xs px-3 py-2 bg-slate-50 border border-slate-200 rounded-xl focus:bg-white focus:border-purple-500 outline-none"
            >
              <option value="ROUTINE">Routine (Standard Turnaround)</option>
              <option value="URGENT">Urgent (Within 4 Hours)</option>
              <option value="STAT">STAT / Critical (Immediate)</option>
            </select>
          </div>
        </div>

        {/* Catalog Selector */}
        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-2">
            Select Tests from Laboratory Catalog ({selectedTests.length} selected)
          </label>
          <div className="border border-slate-200 rounded-xl divide-y divide-slate-100 max-h-56 overflow-y-auto">
            {catalog.map((item) => {
              const isSelected = selectedTests.some((t) => t.test_code === item.test_code);
              return (
                <div
                  key={item.test_code}
                  onClick={() => handleToggleTest(item)}
                  className={`flex items-center justify-between p-3 cursor-pointer transition-colors ${
                    isSelected ? 'bg-purple-50/70 text-purple-900 font-medium' : 'hover:bg-slate-50 text-slate-700'
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <div
                      className={`w-5 h-5 rounded-md flex items-center justify-center border text-xs ${
                        isSelected
                          ? 'bg-purple-600 border-purple-600 text-white'
                          : 'border-slate-300 bg-white'
                      }`}
                    >
                      {isSelected && <CheckCircle2 className="w-3.5 h-3.5" />}
                    </div>
                    <div>
                      <p className="text-xs font-medium">{item.test_name}</p>
                      <p className="text-[10px] text-slate-400">
                        {item.category} • LOINC: {item.test_code} • Range:{' '}
                        {item.ref_low ?? '—'} - {item.ref_high ?? '—'} {item.unit || ''}
                      </p>
                    </div>
                  </div>
                  <span className="text-[10px] font-semibold text-slate-500 bg-white border border-slate-200 px-2 py-0.5 rounded-full">
                    {item.specimen}
                  </span>
                </div>
              );
            })}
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
            disabled={isSubmitting || selectedTests.length === 0}
            className="px-5 py-2 text-xs font-semibold text-white bg-purple-700 hover:bg-purple-800 disabled:opacity-50 rounded-xl shadow-sm transition-colors flex items-center gap-2"
          >
            {isSubmitting ? 'Transmitting Order...' : `Send Order (${selectedTests.length} Tests)`}
          </button>
        </div>
      </form>
    </Modal>
  );
};
