import React, { useMemo, useState } from 'react';
import {
  Activity,
  BarChart3,
  Copy,
  Play,
  RefreshCw,
  Search,
  Lock,
  Radio,
  AlertCircle,
  Filter,
  ShieldCheck,
} from 'lucide-react';
import TopStatsBar from './TopStatsBar.jsx';
import StatusLed from './StatusLed.jsx';
import SignalBar from './SignalBar.jsx';
import Sparkline from './Sparkline.jsx';
import { api, copyToClipboard } from '../api/client.js';

function formatBitrate(kbps) {
  const n = Number(kbps || 0);
  if (n >= 1000) return `${(n / 1000).toFixed(2)} Mbps`;
  return `${Math.round(n)} kbps`;
}

function formatFreq(freq, standard) {
  const isSat = standard === 'DVBS' || standard === 'DVBS2';
  return isSat ? `${freq} MHz` : `${freq} kHz`;
}

export default function DashboardView({
  telemetry,
  onPreviewStream,
  onAnalyzeStream,
  onShowHistory,
  onNotify,
  onNavigate,
}) {
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [adapterFilter, setAdapterFilter] = useState('ALL');
  const [restartingMux, setRestartingMux] = useState(null);
  const [restartingAll, setRestartingAll] = useState(false);

  const streams = telemetry?.streams || [];
  const multiplexes = telemetry?.multiplexes || [];
  const watchdog = telemetry?.watchdog || null;

  const adaptersInUse = useMemo(() => {
    const nums = new Set(streams.map((s) => s.adapter_num));
    return Array.from(nums).sort((a, b) => a - b);
  }, [streams]);

  const filteredStreams = useMemo(() => {
    const q = search.trim().toLowerCase();
    return streams.filter((s) => {
      if (statusFilter !== 'ALL' && s.status !== statusFilter) return false;
      if (adapterFilter !== 'ALL' && String(s.adapter_num) !== adapterFilter) return false;
      if (!q) return true;
      return (
        String(s.name || '').toLowerCase().includes(q) ||
        String(s.sid).includes(q) ||
        String(s.multiplex_name || '').toLowerCase().includes(q) ||
        `adapter${s.adapter_num}`.includes(q) ||
        String(s.delivery_system || '').toLowerCase().includes(q)
      );
    });
  }, [streams, search, statusFilter, adapterFilter]);

  const copyUrl = async (url, label) => {
    if (!url) {
      onNotify?.(`No hay ${label} configurada para este canal`, 'warn');
      return;
    }
    const ok = await copyToClipboard(url);
    onNotify?.(
      ok ? `${label} copiada: ${url}` : `No se pudo copiar ${label}`,
      ok ? 'success' : 'error'
    );
  };

  const handleRestartTuner = async (stream) => {
    setRestartingMux(stream.multiplex_id);
    try {
      await api.multiplexServiceAction(stream.multiplex_id, 'restart');
      onNotify?.(`Reiniciando servicio mumudvb@${stream.instance_name}...`);
    } catch (err) {
      onNotify?.(err.message || 'Error al reiniciar tuner', 'error');
    } finally {
      setRestartingMux(null);
    }
  };

  const handleRestartAll = async () => {
    setRestartingAll(true);
    try {
      const res = await api.restartAllMultiplexes();
      onNotify?.(res.message || 'Tuners reiniciados.', res.ok ? 'success' : 'warn');
    } catch (err) {
      onNotify?.(err.message || 'Error reiniciando tuners', 'error');
    } finally {
      setRestartingAll(false);
    }
  };

  return (
    <div className="space-y-4">
      <TopStatsBar telemetry={telemetry} />

      {/* Compact Tuner Sparkline Strip (click any tuner for 24h RF/Bitrate charts) */}
      {multiplexes.length > 0 && (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {multiplexes.map((mux) => {
            const cnr = mux.signal?.cnr_db;
            const locked = Boolean(mux.signal?.has_lock);
            return (
              <button
                key={mux.id}
                type="button"
                onClick={() => onShowHistory?.(mux)}
                title="Ver historial gráfico 24h de C/N, Bitrate y CC"
                className="flex items-center justify-between gap-2 rounded-lg border border-[#1f2a3d] bg-[#111827] px-3 py-2 text-left transition hover:border-blue-500/40 hover:bg-[#151e30]"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span
                      className={`h-2 w-2 rounded-full ${
                        locked ? 'bg-emerald-400 led-green' : 'bg-rose-500'
                      }`}
                    />
                    <span className="truncate font-mono text-[11px] font-bold text-slate-200">
                      {mux.instance_name}
                    </span>
                    <span className="font-mono text-[10px] text-slate-500">
                      {mux.delivery_system}
                    </span>
                  </div>
                  <div className="mt-1 flex items-center gap-2 font-mono text-[10px] tabular-nums">
                    <span className="text-emerald-300">
                      {cnr != null ? `${Number(cnr).toFixed(1)} dB` : '-- dB'}
                    </span>
                    <span className="text-sky-300">
                      {((mux.total_bitrate_kbps || 0) / 1000).toFixed(1)} Mbps
                    </span>
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <Sparkline
                    values={mux.sparkline_cnr || []}
                    width={72}
                    height={22}
                    stroke={locked ? '#10b981' : '#ef4444'}
                    minFixed={0}
                    maxFixed={32}
                  />
                  <BarChart3 className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative w-64">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Buscar canal, SID, múltiplex..."
              className="noc-input py-1 pl-8 text-xs"
            />
          </div>

          <div className="flex items-center gap-1 rounded-md border border-[#24324a] bg-[#0b101b] p-0.5 text-[11px]">
            {['ALL', 'ON_AIR', 'TUNING', 'ERROR', 'OFFLINE'].map((st) => (
              <button
                key={st}
                onClick={() => setStatusFilter(st)}
                className={`rounded px-2 py-1 font-mono text-[10px] font-semibold transition ${
                  statusFilter === st
                    ? 'bg-blue-600 text-white'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {st === 'ALL' ? 'TODOS' : st.replace('_', ' ')}
              </button>
            ))}
          </div>

          {adaptersInUse.length > 0 && (
            <div className="flex items-center gap-1.5">
              <Filter className="h-3.5 w-3.5 text-slate-500" />
              <select
                value={adapterFilter}
                onChange={(e) => setAdapterFilter(e.target.value)}
                className="noc-select w-auto py-1 text-xs"
              >
                <option value="ALL">Todos los adaptadores</option>
                {adaptersInUse.map((n) => (
                  <option key={n} value={String(n)}>
                    adapter{n}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2.5 font-mono text-[11px] text-slate-400">
          {watchdog && (
            <span
              title={
                watchdog.recent_events?.[0]
                  ? `Última recuperación: ${watchdog.recent_events[0].instance_name} — ${watchdog.recent_events[0].reason}`
                  : `Auto-recuperación activa tras ${watchdog.stall_seconds}s en 0 kbps`
              }
              className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 text-[10px] font-semibold text-emerald-300"
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              Watchdog {watchdog.enabled ? 'ON' : 'OFF'}
              {watchdog.restarts_total > 0 && (
                <span className="ml-1 rounded bg-emerald-500/20 px-1 text-emerald-200">
                  {watchdog.restarts_total} rec.
                </span>
              )}
            </span>
          )}
          {multiplexes.length > 0 && (
            <button
              onClick={handleRestartAll}
              disabled={restartingAll}
              className="noc-btn-secondary py-1 text-[11px]"
              title="Reiniciar todos los servicios mumudvb@tuner activos"
            >
              <RefreshCw className={`h-3 w-3 ${restartingAll ? 'animate-spin' : ''}`} />
              Reiniciar Todos
            </button>
          )}
          <span>
            Mostrando <strong className="text-slate-100">{filteredStreams.length}</strong> de{' '}
            {streams.length} streams
          </span>
        </div>
      </div>

      {/* Master Streams Table (Astra Cesbo Dense Style) */}
      <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#111827] shadow">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#1f2a3d] bg-[#0e1420] font-mono text-[10px] uppercase tracking-wider text-slate-400">
                <th className="px-3 py-2.5">Estado</th>
                <th className="px-3 py-2.5">Canal / SID</th>
                <th className="px-3 py-2.5">Adaptador / Frecuencia</th>
                <th className="px-3 py-2.5">Señal en Vivo (dBm / C/N)</th>
                <th className="px-3 py-2.5 text-right">Bitrate</th>
                <th className="px-3 py-2.5 text-right">CC Err</th>
                <th className="px-3 py-2.5 text-right">Acciones Rápidas</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1a2436]">
              {filteredStreams.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-6 py-12 text-center">
                    <div className="mx-auto flex max-w-md flex-col items-center">
                      <Radio className="mb-2 h-8 w-8 text-slate-600" />
                      <p className="text-sm font-medium text-slate-300">
                        {multiplexes.length === 0
                          ? 'No hay múltiplex ni streams configurados todavía'
                          : 'Ningún stream coincide con el filtro actual'}
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        {multiplexes.length === 0
                          ? 'Escanee frecuencias con dvbv5-scan o cree un múltiplex MuMuDVB para comenzar a transmitir.'
                          : 'Limpie el buscador o revise el estado de sus servicios mumudvb@tuner.'}
                      </p>
                      {multiplexes.length === 0 && (
                        <div className="mt-4 flex gap-2">
                          <button
                            onClick={() => onNavigate('scanner')}
                            className="noc-btn-primary"
                          >
                            Abrir Escáner dvbv5
                          </button>
                          <button
                            onClick={() => onNavigate('multiplexes')}
                            className="noc-btn-secondary"
                          >
                            Configurar Múltiplex
                          </button>
                        </div>
                      )}
                    </div>
                  </td>
                </tr>
              ) : (
                filteredStreams.map((stream) => (
                  <tr
                    key={stream.id}
                    className="transition hover:bg-[#162033]/80"
                  >
                    <td className="whitespace-nowrap px-3 py-2.5">
                      <StatusLed status={stream.status} />
                    </td>

                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-2">
                        {stream.tvg_logo && (
                          <img
                            src={stream.tvg_logo}
                            alt=""
                            className="h-6 w-6 shrink-0 rounded border border-slate-700 bg-slate-900 object-contain p-0.5"
                            onError={(e) => {
                              e.currentTarget.style.display = 'none';
                            }}
                          />
                        )}
                        <div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-semibold text-slate-100">{stream.name}</span>
                            {stream.scrambled && (
                              <span
                                title="Canal cifrado (CA)"
                                className="inline-flex items-center gap-0.5 rounded bg-amber-500/15 px-1 py-0.5 font-mono text-[9px] text-amber-300"
                              >
                                <Lock className="h-2.5 w-2.5" /> CA
                              </span>
                            )}
                            {stream.failover_enabled && (stream.backup_url || (stream.backup_urls && stream.backup_urls.length > 0)) && (
                              <span
                                title={`Respaldos (${stream.backup_urls?.length || 1}): ${(stream.backup_urls || [stream.backup_url]).join(' → ')}`}
                                className={`rounded px-1.5 py-0.5 font-mono text-[9px] font-semibold uppercase ${
                                  stream.active_source && stream.active_source !== 'primary'
                                    ? 'bg-amber-500/20 text-amber-300'
                                    : 'bg-cyan-500/15 text-cyan-300'
                                }`}
                              >
                                {stream.active_source && stream.active_source !== 'primary'
                                  ? `EN ${stream.active_source.replace('_', ' #')}`
                                  : `FAILOVER (${stream.backup_urls?.length || 1})`}
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 flex items-center gap-2 font-mono text-[10px] text-slate-400">
                            <span>SID: {stream.sid}</span>
                            {stream.lcn != null && <span>• LCN {stream.lcn}</span>}
                            <span>• {stream.group_title || stream.multiplex_name}</span>
                          </div>
                        </div>
                      </div>
                    </td>

                    <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px]">
                      <div className="flex items-center gap-1.5">
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-sky-300">
                          adapter{stream.adapter_num}
                        </span>
                        <span className="rounded border border-blue-500/30 bg-blue-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-blue-300">
                          {stream.delivery_system}
                        </span>
                      </div>
                      <div className="mt-0.5 text-[10px] text-slate-400">
                        {formatFreq(stream.freq, stream.delivery_system)} • fe{stream.frontend_num}
                      </div>
                    </td>

                    <td className="px-3 py-2.5">
                      <SignalBar signal={stream.signal} />
                    </td>

                    <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono tabular-nums">
                      <div className="font-semibold text-emerald-300">
                        {formatBitrate(stream.bitrate_kbps)}
                      </div>
                      <div className="text-[10px] text-slate-500">
                        {stream.clients_count || 0} clientes
                      </div>
                    </td>

                    <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono tabular-nums">
                      <span
                        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                          stream.cc_errors > 10
                            ? 'bg-rose-500/20 text-rose-300'
                            : stream.cc_errors > 0
                            ? 'bg-amber-500/15 text-amber-300'
                            : 'text-slate-400'
                        }`}
                      >
                        {stream.cc_errors > 0 && <AlertCircle className="h-3 w-3" />}
                        {stream.cc_errors}
                      </span>
                    </td>

                    <td className="whitespace-nowrap px-3 py-2.5 text-right">
                      <div className="inline-flex items-center justify-end gap-1">
                        {stream.unicast_enabled !== false && stream.http_url && (
                          <button
                            onClick={() => copyUrl(stream.http_url, 'URL HTTP')}
                            title={stream.http_url}
                            className="rounded border border-[#24324a] bg-[#0e1420] px-2 py-1 font-mono text-[10px] text-slate-300 transition hover:border-blue-500/50 hover:text-blue-300"
                          >
                            <Copy className="mr-1 inline h-3 w-3" />
                            HTTP
                          </button>
                        )}
                        {stream.multicast_enabled && stream.udp_url && (
                          <button
                            onClick={() => copyUrl(stream.udp_url, 'URL UDP')}
                            title={stream.udp_url}
                            className="rounded border border-[#24324a] bg-[#0e1420] px-2 py-1 font-mono text-[10px] text-cyan-300 transition hover:border-cyan-500/50 hover:text-cyan-200"
                          >
                            <Copy className="mr-1 inline h-3 w-3" />
                            UDP
                          </button>
                        )}
                        {stream.unicast_enabled !== false && stream.http_url && (
                          <button
                            onClick={() => onPreviewStream(stream)}
                            title="Previsualizar en reproductor MPEG-TS"
                            className="rounded border border-emerald-500/30 bg-emerald-500/10 p-1.5 text-emerald-300 transition hover:bg-emerald-500/25"
                          >
                            <Play className="h-3.5 w-3.5" />
                          </button>
                        )}
                        {stream.unicast_enabled !== false && stream.http_url && (
                          <button
                            onClick={() => onAnalyzeStream?.(stream)}
                            title="Analizador de Stream y PIDs (estilo Astra)"
                            className="rounded border border-cyan-500/30 bg-cyan-500/10 p-1.5 text-cyan-300 transition hover:bg-cyan-500/25"
                          >
                            <Activity className="h-3.5 w-3.5" />
                          </button>
                        )}
                        <button
                          onClick={() => handleRestartTuner(stream)}
                          title={`Reiniciar mumudvb@${stream.instance_name}`}
                          disabled={restartingMux === stream.multiplex_id}
                          className="rounded border border-amber-500/30 bg-amber-500/10 p-1.5 text-amber-300 transition hover:bg-amber-500/25 disabled:opacity-40"
                        >
                          <RefreshCw
                            className={`h-3.5 w-3.5 ${
                              restartingMux === stream.multiplex_id ? 'animate-spin' : ''
                            }`}
                          />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
