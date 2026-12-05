import React, { useEffect, useState } from 'react';
import {
  Activity,
  ChevronDown,
  ChevronRight,
  Copy,
  Cpu,
  Film,
  RefreshCw,
  Volume2,
  X,
  AlertTriangle,
} from 'lucide-react';
import { api, copyToClipboard } from '../api/client.js';

function pidBadgeClass(type) {
  const t = String(type || '').toLowerCase();
  if (t.includes('video')) return 'border-sky-500/30 bg-sky-500/15 text-sky-300';
  if (t.includes('audio')) return 'border-emerald-500/30 bg-emerald-500/15 text-emerald-300';
  if (t === 'pmt' || t === 'pcr') return 'border-purple-500/30 bg-purple-500/15 text-purple-300';
  if (t.includes('sub') || t.includes('teletext')) return 'border-amber-500/30 bg-amber-500/15 text-amber-300';
  return 'border-slate-600/40 bg-slate-700/30 text-slate-300';
}

export default function StreamAnalyzeModal({ stream, onClose, onNotify }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [probing, setProbing] = useState(false);
  const [error, setError] = useState('');
  const [showRawJson, setShowRawJson] = useState(false);

  const loadAnalysis = async (runProbe = false) => {
    if (!stream) return;
    setError('');
    if (runProbe) {
      setProbing(true);
    } else {
      setLoading(true);
    }
    try {
      const res = await api.analyzeStream(stream.multiplex_id, stream.sid, runProbe);
      setData(res);
    } catch (err) {
      setError(err.message || 'No se pudo analizar el stream.');
    } finally {
      setLoading(false);
      setProbing(false);
    }
  };

  useEffect(() => {
    loadAnalysis(false);
  }, [stream?.multiplex_id, stream?.sid]);

  if (!stream) return null;

  const sig = data?.signal || stream.signal || {};
  const ch = data?.channel || {};
  const pids = data?.pids || [];
  const ffprobe = data?.ffprobe || null;

  const handleCopyRaw = async () => {
    const raw = JSON.stringify(data?.raw_signal_json ?? {}, null, 2);
    const ok = await copyToClipboard(raw);
    onNotify?.(ok ? 'JSON RF copiado al portapapeles.' : 'No se pudo copiar.', ok ? 'success' : 'error');
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
          <div className="flex items-center gap-2.5">
            <Activity className="h-4 w-4 text-cyan-400" />
            <div>
              <h3 className="text-sm font-bold text-white">
                Analizador de Stream — {stream.name}
              </h3>
              <p className="font-mono text-[10px] text-slate-400">
                SID {stream.sid} • adapter{stream.adapter_num} ({stream.delivery_system} {stream.freq}{' '}
                {stream.delivery_system?.startsWith('DVBS') ? 'MHz' : 'kHz'}) • {stream.instance_name}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => loadAnalysis(false)}
              disabled={loading || probing}
              className="noc-btn-secondary py-1 text-[11px]"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Actualizar
            </button>
            <button
              onClick={() => loadAnalysis(true)}
              disabled={loading || probing}
              className="noc-btn-primary py-1 text-[11px]"
              title="Inspecciona códecs, resolución y FPS usando ffprobe"
            >
              <Cpu className={`h-3.5 w-3.5 ${probing ? 'animate-spin' : ''}`} />
              {probing ? 'Analizando con ffprobe...' : 'Ejecutar ffprobe'}
            </button>
            <button
              onClick={onClose}
              className="rounded p-1 text-slate-400 transition hover:bg-slate-800 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-4 overflow-y-auto p-5 text-xs">
          {error && (
            <div className="flex items-center gap-2 rounded-md border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-rose-300">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* RF & Stream KPIs */}
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
            <div className="rounded-lg border border-[#1f2a3d] bg-[#0b101b] p-3">
              <div className="font-mono text-[10px] uppercase text-slate-500">Estado RF</div>
              <div
                className={`mt-1 font-mono text-sm font-bold ${
                  sig.has_lock ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {sig.has_lock ? 'LOCKED' : 'NO LOCK'}
              </div>
              <div className="font-mono text-[10px] text-slate-500">
                BER: {sig.ber ?? 0} • UNC: {sig.unc ?? 0}
              </div>
            </div>

            <div className="rounded-lg border border-[#1f2a3d] bg-[#0b101b] p-3">
              <div className="font-mono text-[10px] uppercase text-slate-500">Potencia (PWR)</div>
              <div className="mt-1 font-mono text-sm font-bold text-slate-100">
                {sig.signal_dbm != null ? `${Number(sig.signal_dbm).toFixed(1)} dBm` : `${sig.signal_percent ?? 0}%`}
              </div>
              <div className="font-mono text-[10px] text-slate-500">{sig.signal_percent ?? 0}% nivel</div>
            </div>

            <div className="rounded-lg border border-[#1f2a3d] bg-[#0b101b] p-3">
              <div className="font-mono text-[10px] uppercase text-slate-500">Calidad (C/N)</div>
              <div className="mt-1 font-mono text-sm font-bold text-emerald-300">
                {sig.cnr_db != null ? `${Number(sig.cnr_db).toFixed(1)} dB` : '--'}
              </div>
              <div className="font-mono text-[10px] text-slate-500">{sig.cnr_percent ?? 0}% calidad</div>
            </div>

            <div className="rounded-lg border border-[#1f2a3d] bg-[#0b101b] p-3">
              <div className="font-mono text-[10px] uppercase text-slate-500">Bitrate Canal</div>
              <div className="mt-1 font-mono text-sm font-bold text-sky-300">
                {ch.bitrate_kbps != null
                  ? ch.bitrate_kbps >= 1000
                    ? `${(ch.bitrate_kbps / 1000).toFixed(2)} Mbps`
                    : `${Math.round(ch.bitrate_kbps)} kbps`
                  : `${Math.round(stream.bitrate_kbps || 0)} kbps`}
              </div>
              <div className="font-mono text-[10px] text-slate-500">
                {ch.clients_count ?? stream.clients_count ?? 0} clientes HTTP
              </div>
            </div>

            <div className="rounded-lg border border-[#1f2a3d] bg-[#0b101b] p-3">
              <div className="font-mono text-[10px] uppercase text-slate-500">Errores CC / PIDs</div>
              <div
                className={`mt-1 font-mono text-sm font-bold ${
                  (ch.cc_errors ?? sig.ts_discontinuities ?? 0) > 0 ? 'text-amber-300' : 'text-slate-200'
                }`}
              >
                {ch.cc_errors ?? sig.ts_discontinuities ?? 0} CC
              </div>
              <div className="font-mono text-[10px] text-slate-500">{pids.length} PIDs activos</div>
            </div>
          </div>

          {/* PID Table */}
          <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#0d1320]">
            <div className="flex items-center justify-between border-b border-[#1f2a3d] bg-[#121a2b] px-4 py-2">
              <span className="font-mono text-[11px] font-bold uppercase text-slate-200">
                Tabla de PIDs MPEG-TS (MuMuDVB 2.1.0)
              </span>
              <span className="font-mono text-[10px] text-slate-400">
                {ch.scrambled ? 'Servicio Cifrado (CA)' : 'FTA (Libre)'}
              </span>
            </div>

            {loading ? (
              <div className="p-6 text-center text-slate-400">Consultando PIDs en vivo...</div>
            ) : pids.length === 0 ? (
              <div className="p-6 text-center text-slate-500">
                No se reportaron PIDs para este SID en este momento.
              </div>
            ) : (
              <table className="w-full text-left font-mono text-xs">
                <thead>
                  <tr className="border-b border-[#1a2436] text-[10px] uppercase text-slate-500">
                    <th className="px-4 py-2">PID (Dec)</th>
                    <th className="px-4 py-2">PID (Hex)</th>
                    <th className="px-4 py-2">Tipo de Stream</th>
                    <th className="px-4 py-2">Idioma</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#172033]">
                  {pids.map((p, idx) => (
                    <tr key={`${p.pid}-${p.type}-${idx}`} className="hover:bg-[#141d30]">
                      <td className="px-4 py-1.5 font-semibold text-white">{p.pid}</td>
                      <td className="px-4 py-1.5 text-slate-400">{p.hex}</td>
                      <td className="px-4 py-1.5">
                        <span
                          className={`inline-block rounded border px-2 py-0.5 text-[10px] font-semibold ${pidBadgeClass(
                            p.type
                          )}`}
                        >
                          {p.type}
                        </span>
                      </td>
                      <td className="px-4 py-1.5 uppercase text-slate-300">{p.language || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {/* ffprobe Deep Media Inspection */}
          {ffprobe && (
            <div className="rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-4">
              <div className="mb-3 flex items-center justify-between border-b border-[#1f2a3d] pb-2">
                <span className="font-mono text-[11px] font-bold uppercase text-emerald-400">
                  Inspección Profunda de Códecs (ffprobe)
                </span>
                {ffprobe.total_bitrate_kbps && (
                  <span className="font-mono text-[11px] text-slate-300">
                    Contenedor: {ffprobe.format_name} • {ffprobe.total_bitrate_kbps} kbps
                  </span>
                )}
              </div>

              {ffprobe.error ? (
                <div className="rounded border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                  {ffprobe.error}
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {/* Video */}
                  <div className="space-y-2 rounded border border-[#1a2436] bg-[#080c14] p-3">
                    <div className="flex items-center gap-1.5 font-mono text-[11px] font-semibold text-sky-300">
                      <Film className="h-3.5 w-3.5" /> Pistas de Video ({ffprobe.video?.length || 0})
                    </div>
                    {(ffprobe.video || []).map((v, i) => (
                      <div key={i} className="space-y-0.5 font-mono text-[11px] text-slate-300">
                        <div>
                          <strong className="text-white">{v.codec}</strong>{' '}
                          {v.profile && <span className="text-slate-400">({v.profile})</span>}
                        </div>
                        <div className="text-slate-400">
                          {v.resolution || 'N/A'} {v.fps ? `@ ${v.fps} fps` : ''}{' '}
                          {v.pix_fmt ? `• ${v.pix_fmt}` : ''} {v.aspect_ratio ? `• ${v.aspect_ratio}` : ''}
                        </div>
                      </div>
                    ))}
                  </div>

                  {/* Audio */}
                  <div className="space-y-2 rounded border border-[#1a2436] bg-[#080c14] p-3">
                    <div className="flex items-center gap-1.5 font-mono text-[11px] font-semibold text-emerald-300">
                      <Volume2 className="h-3.5 w-3.5" /> Pistas de Audio ({ffprobe.audio?.length || 0})
                    </div>
                    {(ffprobe.audio || []).map((a, i) => (
                      <div key={i} className="font-mono text-[11px] text-slate-300">
                        <strong className="text-white">{a.codec}</strong>{' '}
                        {a.language && <span className="uppercase text-cyan-300">[{a.language}]</span>}{' '}
                        <span className="text-slate-400">
                          • {a.channel_layout || `${a.channels || '?'}ch`}{' '}
                          {a.sample_rate ? `• ${a.sample_rate} Hz` : ''}{' '}
                          {a.bitrate_kbps ? `• ${a.bitrate_kbps} kbps` : ''}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Raw signal_power.json diagnostics */}
          <div className="rounded-lg border border-[#1f2a3d] bg-[#0d1320]">
            <div className="flex items-center justify-between px-4 py-2">
              <button
                type="button"
                onClick={() => setShowRawJson((v) => !v)}
                className="flex items-center gap-1.5 font-mono text-[11px] font-semibold text-slate-300 hover:text-white"
              >
                {showRawJson ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                Diagnóstico RF Crudo (/monitor/signal_power.json)
              </button>
              <button onClick={handleCopyRaw} className="noc-btn-secondary py-1 text-[10px]">
                <Copy className="h-3 w-3" /> Copiar JSON
              </button>
            </div>
            {showRawJson && (
              <pre className="max-h-52 overflow-auto border-t border-[#1f2a3d] bg-[#070a10] p-3 font-mono text-[11px] text-emerald-300">
                {JSON.stringify(data?.raw_signal_json ?? {}, null, 2)}
              </pre>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
