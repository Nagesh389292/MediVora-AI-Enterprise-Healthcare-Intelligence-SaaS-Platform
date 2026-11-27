import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, Box, Heart, Layers, RotateCcw, Sparkles } from 'lucide-react';
import { DepartmentCapacityForecastItem } from '../../types';

interface Props {
  departments?: DepartmentCapacityForecastItem[];
}

interface OrganSystem {
  id: string;
  name: string;
  stabilityPct: number;
  accentHex: string;
  bgTint: string;
  biomarker: string;
  status: string;
  zOffset: number;
}

const ORGAN_SYSTEMS: OrganSystem[] = [
  {
    id: 'lungs',
    name: 'Lungs & SpO₂',
    stabilityPct: 92,
    accentHex: '#EF4444',
    bgTint: 'bg-rose-50 text-rose-600',
    biomarker: 'Mean SpO₂ 97.4% • RR 16/min',
    status: 'Nominal Ventilation',
    zOffset: 38,
  },
  {
    id: 'heart',
    name: 'Cardiovascular',
    stabilityPct: 89,
    accentHex: '#2563EB',
    bgTint: 'bg-blue-50 text-blue-600',
    biomarker: 'Mean SBP 128 mmHg • HR 74 bpm',
    status: '3 Telemetry Watches',
    zOffset: 54,
  },
  {
    id: 'liver',
    name: 'Hepatic / Metabolic',
    stabilityPct: 95,
    accentHex: '#65A30D',
    bgTint: 'bg-lime-50 text-lime-700',
    biomarker: 'AST/ALT Normal • Bilirubin 0.8',
    status: 'Optimal Clearance',
    zOffset: 24,
  },
  {
    id: 'stomach',
    name: 'GI & Electrolytes',
    stabilityPct: 88,
    accentHex: '#F59E0B',
    bgTint: 'bg-amber-50 text-amber-600',
    biomarker: 'Glucose 108 mg/dL • K⁺ 4.1 mEq/L',
    status: 'BMP Balanced',
    zOffset: 16,
  },
  {
    id: 'brain',
    name: 'Neurological GCS',
    stabilityPct: 83,
    accentHex: '#0D9488',
    bgTint: 'bg-teal-50 text-teal-600',
    biomarker: 'GCS 15/15 • 2 Delirium Watch',
    status: 'Active Rounds',
    zOffset: 62,
  },
];

export const Clinical3DTelemetryStage: React.FC<Props> = React.memo(({ departments = [] }) => {
  const [mode, setMode] = useState<'anatomy' | 'hospital3d'>('anatomy');
  const [selectedOrgan, setSelectedOrgan] = useState<OrganSystem>(ORGAN_SYSTEMS[1]);
  const [tilt, setTilt] = useState<{ rx: number; ry: number }>({ rx: 14, ry: -18 });
  const rafRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
      }
    };
  }, []);

  const handlePointerMove = useCallback((e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const nx = (e.clientX - rect.left) / rect.width - 0.5;
    const ny = (e.clientY - rect.top) / rect.height - 0.5;
    if (rafRef.current !== null) return;
    rafRef.current = requestAnimationFrame(() => {
      rafRef.current = null;
      setTilt({
        rx: Math.round(14 - ny * 18),
        ry: Math.round(nx * 28),
      });
    });
  }, []);

  const resetTilt = useCallback(() => setTilt({ rx: 14, ry: -18 }), []);

  const wingLayers = useMemo(() => departments.length > 0
    ? departments.slice(0, 4).map((d, i) => ({
        id: d.department_id,
        name: d.department_name,
        code: d.department_code,
        occ: d.current_occupancy_pct,
        proj48h: d.projected_48h_pct,
        avail: d.available_beds,
        z: 18 + i * 24,
      }))
    : [
        { id: 'icu', name: 'ICU & Critical Care', code: 'MICU', occ: 84, proj48h: 91, avail: 5, z: 18 },
        { id: 'ed', name: 'Emergency Trauma Bay', code: 'ED', occ: 79, proj48h: 88, avail: 8, z: 42 },
        { id: 'card', name: 'Cardiology Telemetry', code: 'CARD', occ: 72, proj48h: 77, avail: 12, z: 66 },
        { id: 'surg', name: 'Surgical & PACU', code: 'SICU', occ: 68, proj48h: 73, avail: 14, z: 90 },
      ], [departments]);

  return (
    <div className="clinical-card rounded-2xl p-5 flex flex-col justify-between h-full">
      {/* Header Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-slate-100">
        <div>
          <div className="flex items-center gap-2">
            <span className="w-7 h-7 rounded-lg bg-blue-50 text-blue-600 flex items-center justify-center">
              <Box className="w-4 h-4" />
            </span>
            <h3 className="text-sm font-bold text-slate-900">
              {mode === 'anatomy' ? 'Body Systems & 3D Telemetry Twin' : '3D Isometric Wing Occupancy Twin'}
            </h3>
          </div>
          <p className="text-[11px] text-slate-500 mt-0.5">
            Move cursor across 3D viewport to inspect spatial layers • Live physiological &amp; capacity readout
          </p>
        </div>

        <div className="flex items-center gap-1.5 bg-slate-100/80 p-1 rounded-xl">
          <button
            type="button"
            onClick={() => setMode('anatomy')}
            className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-all ${
              mode === 'anatomy' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            Body 3D
          </button>
          <button
            type="button"
            onClick={() => setMode('hospital3d')}
            className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-all ${
              mode === 'hospital3d' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            Wings 3D
          </button>
          <button
            type="button"
            onClick={resetTilt}
            title="Reset 3D angle"
            className="p-1 rounded-lg text-slate-500 hover:bg-white hover:text-slate-800 transition-colors"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {mode === 'anatomy' ? (
        <div className="grid grid-cols-1 md:grid-cols-12 gap-5 pt-4 items-center">
          {/* Left: Organ Stability Progress Bars (Doclinic Image 2 style) */}
          <div className="md:col-span-6 space-y-3">
            {ORGAN_SYSTEMS.map((org) => {
              const active = selectedOrgan.id === org.id;
              return (
                <button
                  key={org.id}
                  type="button"
                  onClick={() => setSelectedOrgan(org)}
                  className={`w-full text-left p-2.5 rounded-xl border transition-all ${
                    active
                      ? 'bg-slate-50 border-blue-200 shadow-xs'
                      : 'bg-white border-transparent hover:bg-slate-50/70'
                  }`}
                >
                  <div className="flex items-center justify-between text-xs mb-1.5">
                    <div className="flex items-center gap-2">
                      <span className={`w-6 h-6 rounded-full flex items-center justify-center text-[11px] font-bold ${org.bgTint}`}>
                        <Activity className="w-3.5 h-3.5" />
                      </span>
                      <span className="font-semibold text-slate-800">{org.name}</span>
                    </div>
                    <span className="font-bold text-slate-900 tabular-nums">{org.stabilityPct}%</span>
                  </div>
                  <div className="h-1.5 w-full bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className="h-full rounded-full transition-all duration-700"
                      style={{ width: `${org.stabilityPct}%`, backgroundColor: org.accentHex }}
                    />
                  </div>
                </button>
              );
            })}
          </div>

          {/* Right: Interactive 3D Anatomical Layer Viewport + Composition Ring */}
          <div
            onMouseMove={handlePointerMove}
            onMouseLeave={resetTilt}
            className="md:col-span-6 stage-3d-viewport bg-slate-50/70 rounded-2xl border border-slate-100 p-4 flex flex-col items-center justify-between min-h-[270px] cursor-grab active:cursor-grabbing"
          >
            <div className="w-full flex items-center justify-between text-[11px]">
              <span className="font-bold text-slate-800">Body Composition 3D</span>
              <span className="text-slate-400 font-mono">
                {tilt.rx}° / {tilt.ry}°
              </span>
            </div>

            <div
              className="stage-3d-preserve relative w-44 h-44 flex items-center justify-center my-2"
              style={{ transform: `rotateX(${tilt.rx}deg) rotateY(${tilt.ry}deg)` }}
            >
              {/* Spatial Floor Shadow */}
              <div
                className="absolute w-32 h-32 rounded-full bg-blue-500/10 blur-md"
                style={{ transform: 'translateZ(-24px) rotateX(68deg)' }}
              />
              {/* Outer 3D Composition Ring */}
              <svg
                viewBox="0 0 120 120"
                className="w-36 h-36 drop-shadow-sm"
                style={{ transform: 'translateZ(10px)' }}
              >
                <circle cx="60" cy="60" r="48" fill="#FFFFFF" stroke="#E2E8F0" strokeWidth="6" />
                <circle
                  cx="60"
                  cy="60"
                  r="48"
                  fill="none"
                  stroke="#65A30D"
                  strokeWidth="6"
                  strokeDasharray="135 302"
                  strokeLinecap="round"
                />
                <circle
                  cx="60"
                  cy="60"
                  r="48"
                  fill="none"
                  stroke="#F59E0B"
                  strokeWidth="6"
                  strokeDasharray="55 302"
                  strokeDashoffset="-142"
                  strokeLinecap="round"
                />
                <circle
                  cx="60"
                  cy="60"
                  r="48"
                  fill="none"
                  stroke="#38BDF8"
                  strokeWidth="6"
                  strokeDasharray="72 302"
                  strokeDashoffset="-204"
                  strokeLinecap="round"
                />
              </svg>

              {/* Floating 3D Organ Beacon Layer */}
              <div
                className="animate-float-3d absolute flex flex-col items-center justify-center text-center bg-white/95 rounded-full w-24 h-24 border border-slate-100 shadow-md"
                style={{ transform: `translateZ(${selectedOrgan.zOffset}px)` }}
              >
                <Heart className="w-5 h-5 mb-0.5" style={{ color: selectedOrgan.accentHex }} />
                <span className="text-[10px] font-semibold text-slate-400">Stability</span>
                <span className="text-base font-extrabold text-slate-900 tabular-nums">
                  {selectedOrgan.stabilityPct}%
                </span>
              </div>
            </div>

            <div className="w-full bg-white rounded-xl border border-slate-200/80 p-2.5 text-[11px] flex items-center justify-between gap-2">
              <div>
                <div className="font-bold text-slate-800">{selectedOrgan.name}</div>
                <div className="text-slate-500">{selectedOrgan.biomarker}</div>
              </div>
              <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 font-semibold text-[10px] shrink-0">
                {selectedOrgan.status}
              </span>
            </div>
          </div>
        </div>
      ) : (
        /* Mode B: 3D Isometric Stacked Hospital Floor Slabs */
        <div
          onMouseMove={handlePointerMove}
          onMouseLeave={resetTilt}
          className="mt-4 stage-3d-viewport bg-slate-50/70 rounded-2xl border border-slate-100 p-5 flex flex-col justify-between min-h-[280px]"
        >
          <div className="flex items-center justify-between text-xs mb-3">
            <span className="font-bold text-slate-800 flex items-center gap-1.5">
              <Layers className="w-4 h-4 text-blue-600" /> Stacked Clinical Wing Census (48h Surge Projection)
            </span>
            <span className="text-[11px] text-slate-500 font-mono">
              Pitch {tilt.rx}° • Yaw {tilt.ry}°
            </span>
          </div>

          <div
            className="stage-3d-preserve flex flex-col gap-3 py-2"
            style={{ transform: `rotateX(${tilt.rx}deg) rotateY(${tilt.ry * 0.65}deg)` }}
          >
            {wingLayers.map((wing) => {
              const high = wing.proj48h >= 88;
              return (
                <div
                  key={wing.id}
                  className="layer-3d-slab bg-white rounded-xl border border-slate-200 px-4 py-2.5 shadow-sm hover:-translate-y-0.5 flex items-center justify-between gap-4"
                  style={{ transform: `translateZ(${wing.z * 0.45}px)` }}
                >
                  <div className="flex items-center gap-2.5">
                    <span
                      className={`w-2.5 h-2.5 rounded-full ${
                        high ? 'bg-rose-500 animate-pulse-soft' : 'bg-emerald-500'
                      }`}
                    />
                    <div>
                      <div className="text-xs font-bold text-slate-900">{wing.name}</div>
                      <div className="text-[10px] text-slate-500">
                        Wing {wing.code} • {wing.avail} beds available
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-4 text-xs tabular-nums">
                    <div className="text-right">
                      <div className="text-[10px] text-slate-400">Live</div>
                      <div className="font-bold text-slate-800">{wing.occ}%</div>
                    </div>
                    <div className="w-24 h-2 rounded-full bg-slate-100 overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all duration-700 ${
                          high ? 'bg-rose-500' : 'bg-blue-600'
                        }`}
                        style={{ width: `${Math.min(wing.proj48h, 100)}%` }}
                      />
                    </div>
                    <div className="text-right min-w-[44px]">
                      <div className="text-[10px] text-slate-400">48h Proj</div>
                      <div className={`font-bold ${high ? 'text-rose-600' : 'text-blue-700'}`}>
                        {wing.proj48h}%
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="text-[10px] text-slate-400 flex items-center justify-between pt-2">
            <span>Synced with live Sentinel beds &amp; ELOS projections</span>
            <span className="flex items-center gap-1 text-blue-600 font-semibold">
              <Sparkles className="w-3 h-3" /> Interactive 3D Perspective Active
            </span>
          </div>
        </div>
      )}
    </div>
  );
});
