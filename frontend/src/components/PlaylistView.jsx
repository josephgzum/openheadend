import React, { useEffect, useState } from 'react';
import { Copy, Download, ListMusic, RefreshCw } from 'lucide-react';
import { api, copyToClipboard } from '../api/client.js';

export default function PlaylistView({ telemetry, onNotify }) {
  const [mode, setMode] = useState('http');
  const [onlyOnline, setOnlyOnline] = useState(false);
  const [m3uText, setM3uText] = useState('');
  const [loading, setLoading] = useState(true);

  const serverIp = telemetry?.system?.server_ip || window.location.hostname;
  const port = window.location.port || '8000';
  const masterUrl = `${window.location.protocol}//${serverIp}:${port}/api/playlist/master.m3u?mode=${mode}&online=${onlyOnline}`;

  const loadPlaylist = async () => {
    setLoading(true);
    try {
      const text = await api.getMasterPlaylist(mode, onlyOnline);
      setM3uText(typeof text === 'string' ? text : String(text));
    } catch (err) {
      onNotify?.(err.message || 'Error generando playlist M3U', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadPlaylist();
  }, [mode, onlyOnline]);

  const handleCopyUrl = async () => {
    const ok = await copyToClipboard(masterUrl);
    onNotify?.(
      ok ? 'URL de Playlist M3U Maestra copiada al portapapeles.' : 'No se pudo copiar la URL.',
      ok ? 'success' : 'error'
    );
  };

  const handleCopyContent = async () => {
    const ok = await copyToClipboard(m3uText);
    onNotify?.(
      ok ? 'Contenido #EXTM3U copiado al portapapeles.' : 'No se pudo copiar el contenido.',
      ok ? 'success' : 'error'
    );
  };

  const handleDownload = () => {
    const blob = new Blob([m3uText], { type: 'audio/x-mpegurl;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `openheadend_master_${mode}.m3u`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const channelCount = (m3uText.match(/#EXTINF:/g) || []).length;

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-[#1f2a3d] bg-[#111827] p-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1f2a3d] pb-3">
          <div className="flex items-center gap-2">
            <ListMusic className="h-4 w-4 text-emerald-400" />
            <div>
              <h2 className="text-sm font-bold text-white">Exportación Maestra IPTV (Playlist M3U)</h2>
              <p className="text-xs text-slate-400">
                Consolida dinámicamente todos los canales activos de todos los tuners MuMuDVB para importar en{' '}
                <strong className="text-slate-200">XUI</strong>, <strong className="text-slate-200">Xtream UI</strong>,{' '}
                <strong className="text-slate-200">Flussonic</strong> o <strong className="text-slate-200">VLC</strong>.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button onClick={loadPlaylist} className="noc-btn-secondary">
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Actualizar
            </button>
            <button onClick={handleDownload} className="noc-btn-primary">
              <Download className="h-3.5 w-3.5" /> Descargar .m3u
            </button>
          </div>
        </div>

        {/* URL & Options */}
        <div className="mt-4 space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex rounded-md border border-[#24324a] bg-[#0b101b] p-0.5 text-xs">
              <button
                onClick={() => setMode('http')}
                className={`rounded px-3 py-1 font-mono text-[11px] font-semibold ${
                  mode === 'http' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                HTTP Unicast
              </button>
              <button
                onClick={() => setMode('udp')}
                className={`rounded px-3 py-1 font-mono text-[11px] font-semibold ${
                  mode === 'udp' ? 'bg-cyan-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                UDP / Multicast
              </button>
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={onlyOnline}
                onChange={(e) => setOnlyOnline(e.target.checked)}
              />
              Incluir solo canales ON AIR
            </label>

            <span className="ml-auto font-mono text-xs text-emerald-400">
              {channelCount} canales en la lista
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2 rounded-md border border-[#24324a] bg-[#070a10] px-3 py-2">
            <code className="flex-1 truncate font-mono text-xs text-sky-300">{masterUrl}</code>
            <button onClick={handleCopyUrl} className="noc-btn-secondary text-[11px]">
              <Copy className="h-3.5 w-3.5" /> Copiar URL Directa
            </button>
          </div>
        </div>
      </div>

      {/* M3U Preview */}
      <div className="rounded-lg border border-[#1f2a3d] bg-[#111827] p-4">
        <div className="mb-2 flex items-center justify-between">
          <span className="font-mono text-xs font-semibold text-slate-300">
            Vista Previa #EXTM3U
          </span>
          <button onClick={handleCopyContent} className="noc-btn-secondary text-[11px]">
            <Copy className="h-3.5 w-3.5" /> Copiar Texto
          </button>
        </div>
        <pre className="max-h-[460px] overflow-auto rounded-md border border-[#1f2a3d] bg-[#070a10] p-3 font-mono text-[11px] leading-relaxed text-slate-300">
          {m3uText || '#EXTM3U\n# Sin canales activos todavía.'}
        </pre>
      </div>
    </div>
  );
}
