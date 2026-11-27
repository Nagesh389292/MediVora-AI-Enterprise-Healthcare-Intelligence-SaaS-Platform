import React, { useState } from 'react';
import { CheckCircle2, Palette, Save } from 'lucide-react';

export const TenantBrandingPage: React.FC = () => {
  const [brandName, setBrandName] = useState<string>('Mercy General Clinical AI');
  const [primaryColor, setPrimaryColor] = useState<string>('#0D9488');
  const [supportEmail, setSupportEmail] = useState<string>('support@mercygeneral.org');
  const [saved, setSaved] = useState<boolean>(false);

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    setSaved(true);
  };

  return (
    <div className="p-6 space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-bold text-slate-900 dark:text-white">Tenant Branding</h1>
        <p className="text-sm text-slate-500">
          Customize your hospital workspace appearance, primary accent, and patient portal header.
        </p>
      </div>

      {saved && (
        <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-700 dark:text-emerald-300 text-sm flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>Branding preferences saved for synthetic demonstration preview.</span>
        </div>
      )}

      <form
        onSubmit={handleSave}
        className="rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 space-y-5"
      >
        <div>
          <label className="block text-xs font-medium text-slate-500 mb-1.5">
            Workspace Display Name
          </label>
          <input
            type="text"
            value={brandName}
            onChange={(e) => {
              setBrandName(e.target.value);
              setSaved(false);
            }}
            className="w-full px-3.5 py-2.5 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-300 dark:border-slate-700 text-sm text-slate-900 dark:text-white"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-500 mb-1.5">
              Primary Accent Color
            </label>
            <div className="flex items-center gap-3">
              <input
                type="color"
                value={primaryColor}
                onChange={(e) => {
                  setPrimaryColor(e.target.value);
                  setSaved(false);
                }}
                className="w-10 h-10 rounded border border-slate-300 dark:border-slate-700 cursor-pointer"
              />
              <span className="text-sm font-mono text-slate-700 dark:text-slate-300">
                {primaryColor}
              </span>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-500 mb-1.5">
              Patient Support Email
            </label>
            <input
              type="email"
              value={supportEmail}
              onChange={(e) => {
                setSupportEmail(e.target.value);
                setSaved(false);
              }}
              className="w-full px-3.5 py-2.5 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-300 dark:border-slate-700 text-sm text-slate-900 dark:text-white"
            />
          </div>
        </div>

        <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-500 uppercase">
            <Palette className="w-3.5 h-3.5" />
            Live Header Preview
          </div>
          <div
            className="px-4 py-3 rounded-lg text-white font-semibold text-sm flex items-center justify-between"
            style={{ backgroundColor: primaryColor }}
          >
            <span>{brandName}</span>
            <span className="text-xs opacity-85">{supportEmail}</span>
          </div>
        </div>

        <button
          type="submit"
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-sm font-semibold transition-colors"
        >
          <Save className="w-4 h-4" />
          Save Branding
        </button>
      </form>
    </div>
  );
};

export default TenantBrandingPage;
