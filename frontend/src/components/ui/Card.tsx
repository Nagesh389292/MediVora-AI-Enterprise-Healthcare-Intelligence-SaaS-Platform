import React from 'react';
import clsx from 'clsx';

export type CardPadding = 'none' | 'sm' | 'md' | 'lg';

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  padding?: CardPadding;
  interactive?: boolean;
}

const PADDING_CLASSES: Record<CardPadding, string> = {
  none: 'p-0',
  sm: 'p-4',
  md: 'p-5 sm:p-6',
  lg: 'p-6 sm:p-8',
};

export const Card: React.FC<CardProps> = ({
  padding = 'md',
  interactive = false,
  className,
  children,
  ...props
}) => {
  return (
    <div
      className={clsx(
        'rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-card)]',
        PADDING_CLASSES[padding],
        interactive &&
          'transition-all duration-150 hover:border-[var(--border-strong)] hover:shadow-card-hover',
        className
      )}
      {...props}
    >
      {children}
    </div>
  );
};
