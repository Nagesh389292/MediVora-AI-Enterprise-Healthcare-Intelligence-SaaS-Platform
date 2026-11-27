import React from 'react';
import clsx from 'clsx';
import { Card } from './Card';

export type MetricAccent = 'teal' | 'blue' | 'navy' | 'success' | 'warning' | 'critical';

export interface MetricCardProps {
  label: string;
  value: string | number;
  subtitle?: string;
  delta?: string;
  trend?: 'up' | 'down' | 'neutral';
  icon?: React.ReactNode;
  accent?: MetricAccent;
  className?: string;
  'data-testid'?: string;
}

const ICON_TONE: Record<MetricAccent, string> = {
  teal: 'bg-tealbrand-50 text-tealbrand-700 dark:bg-tealbrand-600/15 dark:text-teal-300',
  blue: 'bg-intel-50 text-intel-700 dark:bg-intel-600/15 dark:text-blue-300',
  navy: 'bg-[var(--bg-subtle)] text-[var(--text-primary)]',
  success: 'bg-[var(--status-success-bg)] text-[var(--status-success)]',
  warning: 'bg-[var(--status-warning-bg)] text-[var(--status-warning)]',
  critical: 'bg-[var(--status-critical-bg)] text-[var(--status-critical)]',
};

const DELTA_TONE: Record<'up' | 'down' | 'neutral', string> = {
  up: 'text-[var(--status-success)]',
  down: 'text-[var(--status-critical)]',
  neutral: 'text-[var(--text-muted)]',
};

export const MetricCard: React.FC<MetricCardProps> = ({
  label,
  value,
  subtitle,
  delta,
  trend = 'neutral',
  icon,
  accent = 'teal',
  className,
  'data-testid': testId,
}) => {
  return (
    <Card padding="md" className={clsx('flex items-start justify-between gap-4', className)} data-testid={testId}>
      <div className="min-w-0 space-y-1">
        <p className="text-xs font-medium text-[var(--text-secondary)] truncate">{label}</p>
        <p className="text-2xl font-semibold tracking-tight text-[var(--text-primary)] tabular-nums">
          {value}
        </p>
        {(delta || subtitle) && (
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            {delta && (
              <span className={clsx('font-medium tabular-nums', DELTA_TONE[trend])}>{delta}</span>
            )}
            {subtitle && <span className="text-[var(--text-muted)]">{subtitle}</span>}
          </div>
        )}
      </div>

      {icon && (
        <div
          className={clsx(
            'w-10 h-10 rounded-lg flex items-center justify-center shrink-0 border border-[var(--border-subtle)]/60',
            ICON_TONE[accent]
          )}
          aria-hidden="true"
        >
          {icon}
        </div>
      )}
    </Card>
  );
};
