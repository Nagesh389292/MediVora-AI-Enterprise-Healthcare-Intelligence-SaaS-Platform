import React, { useState } from 'react';
import { Modal } from '../common/Modal';
import { labApi } from '../../services/api';
import { LabOrder, LabResult } from '../../types';
import { AlertCircle } from 'lucide-react';

interface EnterLabResultsModalProps {
  isOpen: boolean;
  onClose: () => void;
  order: LabOrder | null;
  onSuccess?: () => void;
}

export const EnterLabResultsModal: React.FC<EnterLabResultsModalProps> = ({
  isOpen,
  onClose,
  order,
  onSuccess,
}) => {
  const [results, setResults] = useState<{ [testName: string]: string }>(() => {
    if (!order) return {};
    const init: { [testName: string]: string } = {};
    order.results.forEach((r) => {
      init[r.test_name] = r.result_value || '';
    });
    return init;
  });

  const [orderStatus, setOrderStatus] = useState('COMPLETED');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!order) return null;

  const handleValueChange = (testName: string, val: string) => {
    setResults((prev) => ({ ...prev, [testName]: val }));
  };

  const checkValueStatus = (valStr: string, refLow?: number, refHigh?: number) => {
    if (!valStr || isNaN(Number(valStr)) || refLow === undefined || refHigh === undefined) {
      return { isAbnormal: false, isCritical: false, label: 'Normal' };
    }
    const val = Number(valStr);
    const criticalMargin = (refHigh - refLow) * 0.4;
    const isCritical = val < refLow - criticalMargin || val > refHigh + criticalMargin;
    const isAbnormal = val < refLow || val > refHigh;

    return {
      isAbnormal,
      isCritical,
      label: isCritical ? 'CRITICAL ALERT' : isAbnormal ? 'ABNORMAL' : 'NORMAL',
    };
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);
    setError(null);

    try {
      const payload: LabResult[] = order.results.map((r) => ({
        test_name: r.test_name,
        category: r.category || 'Biochemistry',
        result_value: results[r.test_name] || '0',
        unit: r.unit,
        ref_low: r.ref_low,
        ref_high: r.ref_high,
      }));

      await labApi.submitResults(order.id, payload, orderStatus);
      if (onSuccess) onSuccess();
      onClose();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to submit laboratory results.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Enter Verified Laboratory Results"
      subtitle={`Order #${order.id.slice(0, 8)} • Priority: ${order.priority} • Specimen: ${order.specimen_type}`}
      maxWidth="xl"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {error && (
          <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
            <span>{error}</span>
          </div>
        )}

        <div className="space-y-3">
          {order.results.map((item) => {
            const currentVal = results[item.test_name] ?? item.result_value ?? '';
            const status = checkValueStatus(currentVal, item.ref_low, item.ref_high);

            return (
              <div
                key={item.test_name}
                className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/50 space-y-2"
              >
                <div className="flex items-center justify-between">
                  <div>
                    <h4 className="text-xs font-bold text-slate-800">{item.test_name}</h4>
                    <p className="text-[11px] text-slate-500">
                      Standard Reference: {item.ref_low ?? '—'} – {item.ref_high ?? '—'}{' '}
                      {item.unit || ''}
                    </p>
                  </div>
                  {currentVal && (
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider ${
                        status.isCritical
                          ? 'bg-rose-100 text-rose-700 animate-pulse'
                          : status.isAbnormal
                          ? 'bg-amber-100 text-amber-700'
                          : 'bg-emerald-100 text-emerald-700'
                      }`}
                    >
                      {status.label}
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-3">
                  <input
                    type="text"
                    required
                    value={currentVal}
                    onChange={(e) => handleValueChange(item.test_name, e.target.value)}
                    placeholder={`Enter value (e.g. ${item.ref_low ?? 100})`}
                    className="flex-1 text-xs px-3 py-2 bg-white border border-slate-200 rounded-xl focus:border-purple-500 focus:ring-2 focus:ring-purple-100 outline-none"
                  />
                  <span className="text-xs font-semibold text-slate-600 w-16">
                    {item.unit || ''}
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        <div className="flex items-center justify-between pt-2">
          <div className="flex items-center gap-2">
            <label className="text-xs font-medium text-slate-600">Order Final Status:</label>
            <select
              value={orderStatus}
              onChange={(e) => setOrderStatus(e.target.value)}
              className="text-xs px-2.5 py-1 bg-slate-100 border border-slate-200 rounded-lg outline-none"
            >
              <option value="COMPLETED">COMPLETED (Sign-off & Publish)</option>
              <option value="IN_PROGRESS">IN_PROGRESS (Preliminary)</option>
            </select>
          </div>

          <div className="flex items-center gap-3">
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
              {isSubmitting ? 'Verifying & Saving...' : 'Verify & Publish Results'}
            </button>
          </div>
        </div>
      </form>
    </Modal>
  );
};

