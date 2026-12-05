import React from 'react';

const STATUS_META = {
  ON_AIR: {
    label: 'LOCK / ON AIR',
    dot: 'bg-emerald-400 led-green',
    badge: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30',
  },
  TUNING: {
    label: 'TUNING',
    dot: 'bg-amber-400 led-amber animate-pulse',
    badge: 'bg-amber-500/10 text-amber-300 border-amber-500/30',
  },
  ERROR: {
    label: 'ERROR',
    dot: 'bg-rose-500 led-red',
    badge: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
  },
  OFFLINE: {
    label: 'OFFLINE',
    dot: 'bg-slate-500',
    badge: 'bg-slate-700/30 text-slate-400 border-slate-600/40',
  },
  active: {
    label: 'ACTIVE',
    dot: 'bg-emerald-400 led-green',
    badge: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30',
  },
  activating: {
    label: 'STARTING',
    dot: 'bg-amber-400 led-amber animate-pulse',
    badge: 'bg-amber-500/10 text-amber-300 border-amber-500/30',
  },
  failed: {
    label: 'FAILED',
    dot: 'bg-rose-500 led-red',
    badge: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
  },
  inactive: {
    label: 'STOPPED',
    dot: 'bg-slate-500',
    badge: 'bg-slate-700/30 text-slate-400 border-slate-600/40',
  },
};

export default function StatusLed({ status = 'OFFLINE', compact = false }) {
  const meta = STATUS_META[status] || STATUS_META.OFFLINE;

  if (compact) {
    return (
      <span className="inline-flex items-center gap-1.5" title={meta.label}>
        <span className={`h-2.5 w-2.5 rounded-full ${meta.dot}`} />
        <span className="font-mono text-[11px] font-semibold tracking-wide text-slate-200">
          {meta.label}
        </span>
      </span>
    );
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[10px] font-semibold tracking-wider ${meta.badge}`}
    >
      <span className={`h-2 w-2 rounded-full ${meta.dot}`} />
      {meta.label}
    </span>
  );
}
