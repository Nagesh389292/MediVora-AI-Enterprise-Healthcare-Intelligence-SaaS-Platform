import React from 'react';
import clsx from 'clsx';

export type BadgeVariant = 'neutral' | 'success' | 'warning' | 'critical' | 'info' | 'teal';
export type BadgeSize = 'sm' | 'md';

export interface BadgeProps {
  children: React.ReactNode;
  variant?: BadgeVariant;
  size?: BadgeSize;
  dot?: boolean;
  className?: string;
}

const VARIANT_CLASSES: Record<BadgeVariant, string> = {
  neutral:
    'bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-[var(--border-subtle)]',
  success:
    'bg-[var(--status-success-bg)] text-[var(--status-success)] border-emerald-500/25',
  warning:
    'bg-[var(--status-warning-bg)] text-[var(--status-warning)] border-amber-500/30',
  critical:
    'bg-[var(--status-critical-bg)] text-[var(--status-critical)] border-rose-500/30',
  info:
    'bg-[var(--status-info-bg)] text-[var(--status-info)] border-blue-500/25',
  teal:
    'bg-tealbrand-50 text-tealbrand-700 border-tealbrand-600/25 dark:bg-tealbrand-600/15 dark:text-teal-300',
};

const DOT_CLASSES: Record<BadgeVariant, string> = {
  neutral: 'bg-[var(--text-muted)]',
  success: 'bg-emerald-500',
  warning: 'bg-amber-500',
  critical: 'bg-rose-500',
  info: 'bg-blue-500',
  teal: 'bg-tealbrand-600',
};

const SIZE_CLASSES: Record<BadgeSize, string> = {
  sm: 'px-2 py-0.5 text-[11px]',
  md: 'px-2.5 py-1 text-xs',
};

export const Badge: React.FC<BadgeProps> = ({
  children,
  variant = 'neutral',
  size = 'sm',
  dot = false,
  className,
}) => {
  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1.5 rounded-full border font-medium leading-none whitespace-nowrap',
        VARIANT_CLASSES[variant],
        SIZE_CLASSES[size],
        className
      )}
    >
      {dot && (
        <span className={clsx('w-1.5 h-1.5 rounded-full shrink-0', DOT_CLASSES[variant])} aria-hidden="true" />
      )}
      <span>{children}</span>
    </span>
  );
};
