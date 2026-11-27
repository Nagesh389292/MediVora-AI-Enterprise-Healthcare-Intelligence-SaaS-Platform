import React from 'react';

interface Props {
  title?: string;
  subtitle?: string;
  percentage: number;
  accentColor?: string;
}

/**
 * 60-tick segmented circular progress ring inspired by clean clinical telemetry panels.
 */
export const SegmentedProgressGauge: React.FC<Props> = ({
  title = 'Monthly Progress',
  subtitle = 'Cohort & operational readiness target achieved',
  percentage,
  accentColor = '#65A30D',
}) => {
  const clamped = Math.max(0, Math.min(100, Math.round(percentage)));
  const totalTicks = 56;
  const activeTicks = Math.round((clamped / 100) * totalTicks);
  const startAngle = -215;
  const sweepAngle = 250;

  return (
    <div className="clinical-card rounded-2xl p-5 flex flex-col items-center justify-between h-full">
      <div className="w-full flex items-center justify-between">
        <h3 className="text-sm font-bold text-slate-900">{title}</h3>
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-lime-50 text-lime-700 border border-lime-200/80">
          On Target
        </span>
      </div>

      <div className="relative w-44 h-36 flex items-center justify-center my-2">
        <svg viewBox="0 0 200 160" className="w-full h-full overflow-visible">
          {Array.from({ length: totalTicks }).map((_, idx) => {
            const angle = startAngle + (idx / (totalTicks - 1)) * sweepAngle;
            const rad = (angle * Math.PI) / 180;
            const rInner = 64;
            const rOuter = 78;
            const x1 = 100 + rInner * Math.cos(rad);
            const y1 = 92 + rInner * Math.sin(rad);
            const x2 = 100 + rOuter * Math.cos(rad);
            const y2 = 92 + rOuter * Math.sin(rad);
            const filled = idx < activeTicks;
            return (
              <line
                key={idx}
                x1={x1}
                y1={y1}
                x2={x2}
                y2={y2}
                stroke={filled ? accentColor : '#E2E8F0'}
                strokeWidth="2.4"
                strokeLinecap="round"
                className="transition-colors duration-300"
              />
            );
          })}
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center pt-4">
          <span className="text-3xl font-bold text-slate-900 tabular-nums">{clamped}%</span>
          <span className="text-[10px] font-medium text-slate-400">Readiness Index</span>
        </div>
      </div>

      <p className="text-[11px] text-slate-500 text-center leading-relaxed">{subtitle}</p>
    </div>
  );
};
