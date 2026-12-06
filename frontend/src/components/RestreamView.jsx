import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Copy,
  Edit3,
  Globe,
  Play,
  Plus,
  RefreshCw,
  RotateCw,
  Save,
  Square,
  Trash2,
  Tv,
  X,
} from 'lucide-react';
import { api, copyToClipboard } from '../api/client.js';
import StatusLed from './StatusLed.jsx';

const EMPTY_STREAM = {
  name: '',
  group_title: 'IP Streams',
  tvg_logo: '',
  enabled: true,
  input_protocol: 'http',
  input_url: '',
  backup_input_url: '',
  rtsp_transport: 'tcp',
  srt_latency_ms: 200,
  srt_passphrase: '',
  output_http_ts: true,
  output_hls: true,
  output_udp_enabled: false,
  output_udp_url: '',
  output_srt_enabled: false,
  output_srt_url: '',
  include_in_m3u: true,
  on_demand: false,
  start_now: true,
  restart_now: true,
};

function formatBitrate(kbps) {
  const n = Number(kbps || 0);
  if (n >= 1000) return `${(n / 1000).toFixed(2)} Mbps`;
  return `${Math.round(n)} kbps`;
}

export default function RestreamView({ onPreviewStream, onNotify }) {
  const [streams, setStreams] = useState([]);
  const [ffmpegInstalled, setFfmpegInstalled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState(EMPTY_STREAM);
  const [saving, setSaving] = useState(false);

  const loadStreams = async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await api.listRestreams();
      setFfmpegInstalled(Boolean(res.ffmpeg_installed));
      setStreams(res.streams || []);
    } catch (err) {
      if (!silent) onNotify?.(err.message || 'Error cargando entradas IP', 'error');
    } finally {
      if (!silent) setLoading(false);
    }
  };

  useEffect(() => {
    loadStreams(false);
    const t = setInterval(() => loadStreams(true), 4000);
    return () => clearInterval(t);
  }, []);

  const openCreate = () => {
    setEditingId(null);
    setForm({ ...EMPTY_STREAM });
    setModalOpen(true);
  };

  const openEdit = (st) => {
    setEditingId(st.id);
    setForm({ ...EMPTY_STREAM, ...st, restart_now: true });
    setModalOpen(true);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        ...form,
        srt_latency_ms: Number(form.srt_latency_ms || 200),
      };
      if (editingId) {
        await api.updateRestream(editingId, payload);
        onNotify?.(`Entrada IP '${payload.name}' actualizada.`);
      } else {
        await api.createRestream(payload);
        onNotify?.(`Entrada IP '${payload.name}' creada.`);
      }
      setModalOpen(false);
      await loadStreams(false);
    } catch (err) {
      onNotify?.(err.message || 'Error guardando entrada IP', 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (st) => {
    if (!window.confirm(`¿Eliminar la entrada IP "${st.name}"?`)) return;
    try {
      await api.deleteRestream(st.id);
      onNotify?.(`Entrada IP '${st.name}' eliminada.`);
      await loadStreams(false);
    } catch (err) {
      onNotify?.(err.message, 'error');
    }
  };

  const handleAction = async (st, action) => {
    try {
      await api.restreamAction(st.id, action);
      onNotify?.(`Stream '${st.name}': ${action}`);
      await loadStreams(false);
    } catch (err) {
      onNotify?.(err.message, 'error');
    }
  };

  const copyUrl = async (url, label) => {
    const ok = await copyToClipboard(url);
    onNotify?.(ok ? `${label} copiada al portapapeles.` : 'No se pudo copiar.', ok ? 'success' : 'error');
  };

  const handlePreview = (st) => {
    const proxyUrl = st.output_hls
      ? `/api/restreams/hls/${st.id}/index.m3u8`
      : `/api/restreams/play/${st.id}`;
    onPreviewStream?.({
      name: st.name,
      sid: st.id,
      adapter_num: 'IP',
      delivery_system: st.input_protocol.toUpperCase(),
      bitrate_kbps: st.bitrate_kbps,
      http_url: st.hls_url || st.play_url,
      proxy_url: proxyUrl,
      udp_url: st.output_udp_enabled ? st.output_udp_url : '',
      signal: {},
    });
  };

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
        <div className="flex items-center gap-2.5">
          <Globe className="h-4 w-4 text-cyan-400" />
          <div>
            <h2 className="text-sm font-bold text-white">Entradas IP / Restream + Salidas SRT y HLS</h2>
            <p className="text-xs text-slate-400">
              Captura flujos <strong className="text-slate-200">HTTP, UDP/RTP, HLS, RTSP y SRT</strong> (sin tarjeta DVB) y distribuye sin recodificar (<code className="text-emerald-300">-c copy</code>) en HTTP-TS, HLS (<code className="text-sky-300">.m3u8</code>), UDP y SRT.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={() => loadStreams(false)} className="noc-btn-secondary">
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
          <button onClick={openCreate} className="noc-btn-primary">
            <Plus className="h-3.5 w-3.5" /> Nueva Entrada IP
          </button>
        </div>
      </div>

      {!ffmpegInstalled && (
        <div className="flex items-center gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
          <span>
            <code>ffmpeg</code> no detectado en el servidor. Instálelo con{' '}
            <code className="text-white">sudo apt install -y ffmpeg</code> (o re-ejecute{' '}
            <code className="text-white">sudo ./install.sh</code>) para activar Restream, SRT y HLS.
          </span>
        </div>
      )}

      {/* Streams Table */}
      <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#111827]">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#1f2a3d] bg-[#0e1420] font-mono text-[10px] uppercase text-slate-400">
                <th className="px-3 py-2.5">Estado</th>
                <th className="px-3 py-2.5">Canal / Grupo</th>
                <th className="px-3 py-2.5">Entrada IP</th>
                <th className="px-3 py-2.5">Salidas Activas</th>
                <th className="px-3 py-2.5 text-right">Bitrate</th>
                <th className="px-3 py-2.5 text-right">Acciones</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1a2436]">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-400">
                    Cargando entradas IP...
                  </td>
                </tr>
              ) : streams.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center">
                    <Tv className="mx-auto mb-2 h-7 w-7 text-slate-600" />
                    <p className="text-sm font-medium text-slate-300">
                      Sin entradas IP configuradas todavía
                    </p>
                    <p className="mt-1 text-xs text-slate-500">
                      Cree una entrada HTTP, UDP, HLS, RTSP o SRT para restreaming y salida HLS/SRT sin transcodificación.
                    </p>
                  </td>
                </tr>
              ) : (
                streams.map((st) => (
                  <tr key={st.id} className="hover:bg-[#162033]/70">
                    <td className="whitespace-nowrap px-3 py-2.5">
                      <StatusLed status={st.status} />
                      {st.last_error && (
                        <div className="mt-0.5 max-w-[160px] truncate font-mono text-[9px] text-rose-400" title={st.last_error}>
                          {st.last_error}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-1.5 font-semibold text-white">
                        <span>{st.name}</span>
                        {st.on_demand && (
                          <span className="rounded bg-indigo-500/20 px-1.5 py-0.5 font-mono text-[9px] text-indigo-300">
                            ON-DEMAND
                          </span>
                        )}
                      </div>
                      <div className="font-mono text-[10px] text-slate-500">
                        {st.group_title} • /{st.slug}
                      </div>
                    </td>
                    <td className="max-w-xs px-3 py-2.5 font-mono text-[11px]">
                      <div className="flex items-center gap-1.5">
                        <span className="rounded border border-cyan-500/30 bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-bold uppercase text-cyan-300">
                          {st.input_protocol}
                        </span>
                        <span className="truncate text-slate-300" title={st.input_url}>
                          {st.input_url}
                        </span>
                      </div>
                      {st.backup_input_url && (
                        <div className="mt-0.5 truncate text-[10px] text-amber-300/80" title={st.backup_input_url}>
                          Backup: {st.backup_input_url}
                        </div>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[10px]">
                      <div className="flex flex-wrap gap-1">
                        {st.output_http_ts && (
                          <span className="rounded bg-blue-500/15 px-1.5 py-0.5 text-blue-300">HTTP-TS</span>
                        )}
                        {st.output_hls && (
                          <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-emerald-300">HLS .m3u8</span>
                        )}
                        {st.output_udp_enabled && (
                          <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 text-cyan-300">UDP</span>
                        )}
                        {st.output_srt_enabled && (
                          <span className="rounded bg-purple-500/15 px-1.5 py-0.5 text-purple-300">SRT</span>
                        )}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono tabular-nums">
                      <div className="font-semibold text-emerald-300">{formatBitrate(st.bitrate_kbps)}</div>
                      {st.restarts > 0 && (
                        <div className="text-[10px] text-amber-400">{st.restarts} rec.</div>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right">
                      <div className="inline-flex items-center gap-1">
                        {st.play_url && (
                          <button
                            onClick={() => copyUrl(st.play_url, 'URL HTTP-TS')}
                            title={st.play_url}
                            className="rounded border border-[#24324a] bg-[#0e1420] px-2 py-1 font-mono text-[10px] text-slate-300 hover:border-blue-500/50 hover:text-blue-300"
                          >
                            <Copy className="mr-1 inline h-3 w-3" /> TS
                          </button>
                        )}
                        {st.hls_url && (
                          <button
                            onClick={() => copyUrl(st.hls_url, 'URL HLS .m3u8')}
                            title={st.hls_url}
                            className="rounded border border-[#24324a] bg-[#0e1420] px-2 py-1 font-mono text-[10px] text-emerald-300 hover:border-emerald-500/50"
                          >
                            <Copy className="mr-1 inline h-3 w-3" /> HLS
                          </button>
                        )}
                        {(st.output_hls || st.output_http_ts) && (
                          <button
                            onClick={() => handlePreview(st)}
                            title="Previsualizar en reproductor web"
                            className="rounded border border-emerald-500/30 bg-emerald-500/10 p-1.5 text-emerald-300 hover:bg-emerald-500/25"
                          >
                            <Play className="h-3.5 w-3.5" />
                          </button>
                        )}
                        <button
                          onClick={() => handleAction(st, st.status === 'OFFLINE' ? 'start' : 'restart')}
                          title={st.status === 'OFFLINE' ? 'Iniciar' : 'Reiniciar'}
                          className="rounded border border-amber-500/30 bg-amber-500/10 p-1.5 text-amber-300 hover:bg-amber-500/25"
                        >
                          <RotateCw className="h-3.5 w-3.5" />
                        </button>
                        {st.status !== 'OFFLINE' && (
                          <button
                            onClick={() => handleAction(st, 'stop')}
                            title="Detener"
                            className="rounded border border-rose-500/30 bg-rose-500/10 p-1.5 text-rose-300 hover:bg-rose-500/25"
                          >
                            <Square className="h-3.5 w-3.5" />
                          </button>
                        )}
                        <button
                          onClick={() => openEdit(st)}
                          title="Editar"
                          className="rounded border border-blue-500/30 bg-blue-500/10 p-1.5 text-blue-300 hover:bg-blue-500/25"
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => handleDelete(st)}
                          title="Eliminar"
                          className="rounded border border-slate-700 bg-slate-800/70 p-1.5 text-slate-400 hover:border-rose-500/40 hover:text-rose-300"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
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

      {/* Add/Edit Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
          <form
            onSubmit={handleSave}
            className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
              <h3 className="text-sm font-bold text-white">
                {editingId ? 'Editar Entrada IP / Restream' : 'Nueva Entrada IP / SRT / HLS'}
              </h3>
              <button type="button" onClick={() => setModalOpen(false)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto p-5 text-xs">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-[11px] text-slate-400">Nombre del Canal</label>
                  <input
                    type="text"
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="Feed SRT Ciudad A / Cámara IP"
                    className="noc-input"
                    required
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Grupo M3U</label>
                  <input
                    type="text"
                    value={form.group_title}
                    onChange={(e) => setForm({ ...form, group_title: e.target.value })}
                    className="noc-input"
                  />
                </div>
              </div>

              {/* Input Section */}
              <div className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
                <h4 className="font-mono text-[11px] font-bold uppercase text-cyan-400">
                  1. Fuente de Entrada IP
                </h4>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">Protocolo</label>
                    <select
                      value={form.input_protocol}
                      onChange={(e) => setForm({ ...form, input_protocol: e.target.value })}
                      className="noc-select"
                    >
                      <option value="http">HTTP MPEG-TS</option>
                      <option value="hls">HLS (.m3u8)</option>
                      <option value="udp">UDP / RTP</option>
                      <option value="srt">SRT (Caller/Listener)</option>
                      <option value="rtsp">RTSP (Cámara IP)</option>
                    </select>
                  </div>
                  <div className="sm:col-span-3">
                    <label className="mb-1 block text-[11px] text-slate-400">URL Principal</label>
                    <input
                      type="text"
                      value={form.input_url}
                      onChange={(e) => setForm({ ...form, input_url: e.target.value })}
                      placeholder={
                        form.input_protocol === 'srt'
                          ? 'srt://host:9000?mode=caller'
                          : form.input_protocol === 'rtsp'
                          ? 'rtsp://user:pass@192.168.1.20:554/stream1'
                          : form.input_protocol === 'udp'
                          ? 'udp://@239.100.0.1:10001'
                          : 'http://servidor:8000/stream.ts'
                      }
                      className="noc-input font-mono"
                      required
                    />
                  </div>
                </div>

                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">
                    URL de Respaldo / Failover (opcional)
                  </label>
                  <input
                    type="text"
                    value={form.backup_input_url}
                    onChange={(e) => setForm({ ...form, backup_input_url: e.target.value })}
                    placeholder="http://backup:8000/canal.ts"
                    className="noc-input font-mono"
                  />
                </div>

                {form.input_protocol === 'srt' && (
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">Latencia SRT (ms)</label>
                      <input
                        type="number"
                        min={20}
                        max={5000}
                        value={form.srt_latency_ms}
                        onChange={(e) => setForm({ ...form, srt_latency_ms: e.target.value })}
                        className="noc-input font-mono"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">Passphrase AES (opcional)</label>
                      <input
                        type="password"
                        value={form.srt_passphrase}
                        onChange={(e) => setForm({ ...form, srt_passphrase: e.target.value })}
                        className="noc-input font-mono"
                      />
                    </div>
                  </div>
                )}

                {form.input_protocol === 'rtsp' && (
                  <div className="max-w-xs">
                    <label className="mb-1 block text-[11px] text-slate-400">Transporte RTSP</label>
                    <select
                      value={form.rtsp_transport}
                      onChange={(e) => setForm({ ...form, rtsp_transport: e.target.value })}
                      className="noc-select"
                    >
                      <option value="tcp">TCP (recomendado)</option>
                      <option value="udp">UDP</option>
                    </select>
                  </div>
                )}
              </div>

              {/* Outputs Section */}
              <div className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
                <h4 className="font-mono text-[11px] font-bold uppercase text-emerald-400">
                  2. Salidas Sin Transcodificación (-c copy)
                </h4>

                <div className="flex flex-wrap gap-5 text-slate-200">
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={form.output_http_ts}
                      onChange={(e) => setForm({ ...form, output_http_ts: e.target.checked })}
                    />
                    HTTP MPEG-TS (/api/restreams/play)
                  </label>
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={form.output_hls}
                      onChange={(e) => setForm({ ...form, output_hls: e.target.checked })}
                    />
                    HLS (.m3u8) para OTT / Smart TV
                  </label>
                </div>

                <div className="space-y-2 border-t border-[#1a2436] pt-2.5">
                  <label className="flex items-center gap-2 text-slate-300">
                    <input
                      type="checkbox"
                      checked={form.output_udp_enabled}
                      onChange={(e) => setForm({ ...form, output_udp_enabled: e.target.checked })}
                    />
                    Push UDP / Multicast
                  </label>
                  {form.output_udp_enabled && (
                    <input
                      type="text"
                      value={form.output_udp_url}
                      onChange={(e) => setForm({ ...form, output_udp_url: e.target.value })}
                      placeholder="udp://239.200.0.1:10001?pkt_size=1316"
                      className="noc-input font-mono"
                    />
                  )}
                </div>

                <div className="space-y-2 border-t border-[#1a2436] pt-2.5">
                  <label className="flex items-center gap-2 text-slate-300">
                    <input
                      type="checkbox"
                      checked={form.output_srt_enabled}
                      onChange={(e) => setForm({ ...form, output_srt_enabled: e.target.checked })}
                    />
                    Salida SRT (Caller / Listener)
                  </label>
                  {form.output_srt_enabled && (
                    <input
                      type="text"
                      value={form.output_srt_url}
                      onChange={(e) => setForm({ ...form, output_srt_url: e.target.value })}
                      placeholder="srt://0.0.0.0:9001?mode=listener&latency=200000"
                      className="noc-input font-mono"
                    />
                  )}
                </div>
              </div>

              <div className="flex flex-wrap gap-5 text-slate-300">
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={form.include_in_m3u}
                    onChange={(e) => setForm({ ...form, include_in_m3u: e.target.checked })}
                  />
                  Incluir en Playlist M3U Maestra
                </label>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={form.on_demand}
                    onChange={(e) => setForm({ ...form, on_demand: e.target.checked })}
                  />
                  Arranque bajo demanda (On-Demand)
                </label>
              </div>
            </div>

            <div className="flex justify-end gap-2 border-t border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
              <button type="button" onClick={() => setModalOpen(false)} className="noc-btn-secondary">
                Cancelar
              </button>
              <button type="submit" disabled={saving} className="noc-btn-primary">
                <Save className="h-3.5 w-3.5" />
                {saving ? 'Guardando...' : 'Guardar y Aplicar'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
