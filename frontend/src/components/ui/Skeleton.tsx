import React from 'react';
import clsx from 'clsx';

export interface SkeletonProps {
  className?: string;
}

export const Skeleton: React.FC<SkeletonProps> = ({ className }) => {
  return (
    <div
      aria-hidden="true"
      className={clsx(
        'animate-pulse rounded-lg bg-[var(--bg-subtle)]',
        className
      )}
    />
  );
};

export const SkeletonCard: React.FC<{ lines?: number; className?: string }> = ({
  lines = 3,
  className,
}) => {
  return (
    <div
      aria-hidden="true"
      className={clsx(
        'rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3',
        className
      )}
    >
      <Skeleton className="h-4 w-1/3" />
      <Skeleton className="h-7 w-1/2" />
      {Array.from({ length: Math.max(0, lines - 2) }).map((_, idx) => (
        <Skeleton key={idx} className="h-3.5 w-full" />
      ))}
    </div>
  );
};
