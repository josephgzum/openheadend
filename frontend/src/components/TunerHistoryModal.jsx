import React, { useEffect, useState } from 'react';
import { BarChart3, RefreshCw, X } from 'lucide-react';
import { api } from '../api/client.js';

function SeriesChart({ title, unit, points, field, stroke, minFloor = 0 }) {
  const width = 680;
  const height = 130;
  const padL = 42;
  const padR = 12;
  const padT = 10;
  const padB = 22;

  const valid = points
    .map((p, idx) => ({
      idx,
      ts: p.timestamp,
      val: p[field] !== null && p[field] !== undefined ? Number(p[field]) : null,
    }))
    .filter((d) => d.val !== null && Number.isFinite(d.val));

  if (valid.length < 2) {
    return (
      <div className="rounded-lg border border-[#1f2a3d] bg-[#0b101b] p-4">
        <div className="mb-1 font-mono text-xs font-semibold text-slate-300">{title}</div>
        <p className="py-6 text-center font-mono text-[11px] text-slate-500">
          Recopilando muestras cada 30 segundos... (se requieren al menos 2 muestras)
        </p>
      </div>
    );
  }

  const values = valid.map((d) => d.val);
  const minVal = Math.min(minFloor, ...values);
  const maxVal = Math.max(...values, minVal + 1);
  const avgVal = values.reduce((a, b) => a + b, 0) / values.length;
  const lastVal = values[values.length - 1];

  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const span = maxVal - minVal || 1;

  const coords = valid.map((d, i) => {
    const x = padL + (i / (valid.length - 1)) * plotW;
    const y = padT + plotH * (1 - (d.val - minVal) / span);
    return [x, y];
  });

  const linePath = coords
    .map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`)
    .join(' ');
  const areaPath = `${linePath} L${(padL + plotW).toFixed(1)},${padT + plotH} L${padL},${padT + plotH} Z`;

  const formatTime = (iso) => {
    try {
      return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    } catch {
      return '';
    }
  };

  return (
    <div className="rounded-lg border border-[#1f2a3d] bg-[#0b101b] p-3.5">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px]">
        <span className="font-bold text-slate-200">{title}</span>
        <div className="flex gap-3 text-[10px] text-slate-400">
          <span>
            Actual: <strong className="text-white">{lastVal.toFixed(1)} {unit}</strong>
          </span>
          <span>
            Prom: <strong className="text-slate-200">{avgVal.toFixed(1)} {unit}</strong>
          </span>
          <span>
            Min/Max: <strong className="text-slate-200">{Math.min(...values).toFixed(1)} / {Math.max(...values).toFixed(1)}</strong>
          </span>
        </div>
      </div>

      <svg viewBox={`0 0 ${width} ${height}`} className="h-32 w-full">
        {/* Horizontal gridlines */}
        {[0, 0.5, 1].map((frac) => {
          const y = padT + plotH * frac;
          const lblVal = maxVal - frac * span;
          return (
            <g key={frac}>
              <line x1={padL} y1={y} x2={padL + plotW} y2={y} stroke="#1f2a3d" strokeDasharray="3 3" />
              <text x={padL - 6} y={y + 3} textAnchor="end" fontSize="9" fill="#64748b" fontFamily="monospace">
                {lblVal.toFixed(0)}
              </text>
            </g>
          );
        })}

        <path d={areaPath} fill={stroke} fillOpacity="0.16" />
        <path d={linePath} fill="none" stroke={stroke} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />

        {/* Start / Middle / End timestamps */}
        {[0, Math.floor(valid.length / 2), valid.length - 1].map((idx, pos) => {
          const x = padL + (pos === 0 ? 0 : pos === 1 ? plotW / 2 : plotW);
          const anchor = pos === 0 ? 'start' : pos === 1 ? 'middle' : 'end';
          return (
            <text key={pos} x={x} y={height - 4} textAnchor={anchor} fontSize="9" fill="#64748b" fontFamily="monospace">
              {formatTime(valid[idx].ts)}
            </text>
          );
        })}
      </svg>
    </div>
  );
}

export default function TunerHistoryModal({ multiplex, onClose }) {
  const [hours, setHours] = useState(6);
  const [history, setHistory] = useState(null);
  const [loading, setLoading] = useState(true);

  const loadHistory = async (h = hours) => {
    if (!multiplex) return;
    setLoading(true);
    try {
      const res = await api.getMultiplexHistory(multiplex.id, h);
      setHistory(res);
    } catch {
      setHistory({ points: [] });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadHistory(hours);
  }, [multiplex?.id, hours]);

  if (!multiplex) return null;

  const points = history?.points || [];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
          <div className="flex items-center gap-2.5">
            <BarChart3 className="h-4 w-4 text-emerald-400" />
            <div>
              <h3 className="text-sm font-bold text-white">
                Historial RF y Bitrate — {multiplex.name}
              </h3>
              <p className="font-mono text-[10px] text-slate-400">
                {multiplex.instance_name} • adapter{multiplex.card} ({multiplex.delivery_system} {multiplex.freq})
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <div className="flex rounded-md border border-[#24324a] bg-[#0b101b] p-0.5 font-mono text-[10px]">
              {[1, 6, 24].map((h) => (
                <button
                  key={h}
                  onClick={() => setHours(h)}
                  className={`rounded px-2.5 py-1 font-semibold ${
                    hours === h ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                  }`}
                >
                  {h}h
                </button>
              ))}
            </div>
            <button onClick={() => loadHistory(hours)} className="noc-btn-secondary py-1 text-[11px]">
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
            <button onClick={onClose} className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white">
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          <SeriesChart
            title="Calidad de Señal C/N"
            unit="dB"
            points={points}
            field="cnr_db"
            stroke="#10b981"
          />
          <SeriesChart
            title="Bitrate Total del Múltiplex"
            unit="Mbps"
            points={points}
            field="bitrate_mbps"
            stroke="#38bdf8"
          />
          <SeriesChart
            title="Errores Continuity Counter (CC)"
            unit="err"
            points={points}
            field="cc_errors"
            stroke="#f59e0b"
          />
        </div>
      </div>
    </div>
  );
}
