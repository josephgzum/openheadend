import React from 'react';

function barColor(percent) {
  if (percent >= 70) return 'bg-emerald-500';
  if (percent >= 40) return 'bg-amber-400';
  return 'bg-rose-500';
}

export default function SignalBar({ signal }) {
  const s = signal || {};
  const sigPct = Math.max(0, Math.min(100, Number(s.signal_percent || 0)));
  const cnrPct = Math.max(0, Math.min(100, Number(s.cnr_percent || 0)));
  const dbmText =
    s.signal_dbm !== null && s.signal_dbm !== undefined ? `${Number(s.signal_dbm).toFixed(1)} dBm` : `${sigPct}%`;
  const cnrText =
    s.cnr_db !== null && s.cnr_db !== undefined
      ? `${Number(s.cnr_db).toFixed(1)} dB (${cnrPct}%)`
      : `${cnrPct}%`;

  return (
    <div className="min-w-[160px] space-y-1">
      {/* Power dBm */}
      <div className="flex items-center justify-between gap-2 text-[10px] font-mono tabular-nums">
        <span className="text-slate-400">PWR</span>
        <span className="text-slate-200">{dbmText}</span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
        <div
          className={`h-full transition-all duration-500 ${barColor(sigPct)}`}
          style={{ width: `${sigPct}%` }}
        />
      </div>

      {/* Quality C/N */}
      <div className="flex items-center justify-between gap-2 pt-0.5 text-[10px] font-mono tabular-nums">
        <span className="text-slate-400">C/N</span>
        <span className={cnrPct >= 60 ? 'text-emerald-300' : cnrPct >= 35 ? 'text-amber-300' : 'text-rose-300'}>
          {cnrText}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
        <div
          className={`h-full transition-all duration-500 ${barColor(cnrPct)}`}
          style={{ width: `${cnrPct}%` }}
        />
      </div>
    </div>
  );
}
