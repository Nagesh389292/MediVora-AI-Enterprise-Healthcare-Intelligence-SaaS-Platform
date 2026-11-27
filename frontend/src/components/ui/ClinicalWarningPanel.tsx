import React from 'react';
import { AlertTriangle, Info, ShieldAlert } from 'lucide-react';
import clsx from 'clsx';

export type WarningVariant = 'warning' | 'critical' | 'info' | 'teal';

export interface ClinicalWarningPanelProps {
  title: string;
  description?: string;
  badge?: string;
  variant?: WarningVariant;
  actions?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}

const PANEL_CLASSES: Record<WarningVariant, string> = {
  warning:
    'bg-[var(--status-warning-bg)] border-amber-500/30 text-[var(--text-primary)]',
  critical:
    'bg-[var(--status-critical-bg)] border-rose-500/35 text-[var(--text-primary)]',
  info:
    'bg-[var(--status-info-bg)] border-blue-500/25 text-[var(--text-primary)]',
  teal:
    'bg-tealbrand-50/70 dark:bg-tealbrand-600/10 border-tealbrand-600/25 text-[var(--text-primary)]',
};

const ICON_CONTAINER_CLASSES: Record<WarningVariant, string> = {
  warning: 'bg-amber-600 text-white',
  critical: 'bg-rose-600 text-white',
  info: 'bg-blue-600 text-white',
  teal: 'bg-tealbrand-600 text-white',
};

const BADGE_CLASSES: Record<WarningVariant, string> = {
  warning: 'bg-amber-500/15 text-[var(--status-warning)] border-amber-500/30',
  critical: 'bg-rose-500/15 text-[var(--status-critical)] border-rose-500/30',
  info: 'bg-blue-500/15 text-[var(--status-info)] border-blue-500/30',
  teal: 'bg-tealbrand-600/15 text-tealbrand-700 dark:text-teal-300 border-tealbrand-600/30',
};

export const ClinicalWarningPanel: React.FC<ClinicalWarningPanelProps> = ({
  title,
  description,
  badge,
  variant = 'warning',
  actions,
  children,
  className,
}) => {
  const Icon =
    variant === 'critical' ? ShieldAlert : variant === 'warning' ? AlertTriangle : Info;

  return (
    <section
      role={variant === 'critical' ? 'alert' : 'region'}
      aria-label={title}
      className={clsx(
        'rounded-xl border p-4 sm:p-5 transition-colors',
        PANEL_CLASSES[variant],
        className
      )}
    >
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex items-start gap-3.5 min-w-0">
          <div
            className={clsx(
              'w-9 h-9 rounded-lg flex items-center justify-center shrink-0 mt-0.5',
              ICON_CONTAINER_CLASSES[variant]
            )}
            aria-hidden="true"
          >
            <Icon className="w-4.5 h-4.5" />
          </div>

          <div className="space-y-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-primary)]">
                {title}
              </h2>
              {badge && (
                <span
                  className={clsx(
                    'px-2 py-0.5 rounded-full text-[11px] font-semibold border',
                    BADGE_CLASSES[variant]
                  )}
                >
                  {badge}
                </span>
              )}
            </div>
            {description && (
              <p className="text-sm text-[var(--text-secondary)] leading-relaxed">{description}</p>
            )}
            {children}
          </div>
        </div>

        {actions && <div className="flex flex-wrap items-center gap-2.5 shrink-0">{actions}</div>}
      </div>
    </section>
  );
};
