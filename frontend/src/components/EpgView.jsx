import React, { useEffect, useMemo, useState } from 'react';
import { CalendarDays, Copy, Download, RefreshCw, Search } from 'lucide-react';
import { api, copyToClipboard } from '../api/client.js';

function formatLocalTime(iso) {
  try {
    return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

function formatLocalDate(iso) {
  try {
    return new Date(iso).toLocaleDateString([], { day: '2-digit', month: '2-digit' });
  } catch {
    return '';
  }
}

export default function EpgView({ telemetry, onNotify }) {
  const [programs, setPrograms] = useState([]);
  const [loading, setLoading] = useState(true);
  const [harvesting, setHarvesting] = useState(false);
  const [search, setSearch] = useState('');
  const [note, setNote] = useState('');

  const serverIp = telemetry?.system?.server_ip || window.location.hostname;
  const port = window.location.port || '8000';
  const xmltvUrl = `${window.location.protocol}//${serverIp}:${port}/api/epg/guide.xml`;

  const loadPrograms = async () => {
    setLoading(true);
    try {
      const res = await api.listEpgPrograms(300);
      setPrograms(res.programs || []);
    } catch (err) {
      onNotify?.(err.message || 'Error cargando guía EPG', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadPrograms();
  }, []);

  const handleRefreshEpg = async () => {
    setHarvesting(true);
    setNote('');
    try {
      const res = await api.refreshEpg(4.5);
      if (res.note) setNote(res.note);
      onNotify?.(
        `EPG actualizado: ${res.events_extracted} eventos extraídos de ${res.multiplexes_scanned} múltiplex.`,
        res.events_extracted > 0 ? 'success' : 'warn'
      );
      await loadPrograms();
    } catch (err) {
      onNotify?.(err.message || 'Error extrayendo EPG', 'error');
    } finally {
      setHarvesting(false);
    }
  };

  const handleCopyUrl = async () => {
    const ok = await copyToClipboard(xmltvUrl);
    onNotify?.(ok ? 'URL XMLTV copiada al portapapeles.' : 'No se pudo copiar.', ok ? 'success' : 'error');
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return programs;
    return programs.filter(
      (p) =>
        String(p.channel_name || '').toLowerCase().includes(q) ||
        String(p.title || '').toLowerCase().includes(q) ||
        String(p.description || '').toLowerCase().includes(q)
    );
  }, [programs, search]);

  const nowMs = Date.now();

  return (
    <div className="space-y-4">
      {/* Header & XMLTV URL */}
      <div className="rounded-lg border border-[#1f2a3d] bg-[#111827] p-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1f2a3d] pb-3">
          <div className="flex items-center gap-2.5">
            <CalendarDays className="h-4 w-4 text-sky-400" />
            <div>
              <h2 className="text-sm font-bold text-white">Guía de Programación EPG (DVB EIT → XMLTV)</h2>
              <p className="text-xs text-slate-400">
                Extrae tablas EIT (PID <code className="text-sky-300">0x0012</code>) del flujo MPEG-TS y genera XMLTV sincronizado con los{' '}
                <code className="text-emerald-300">tvg-id</code> de tu playlist M3U para XUI / Xtream UI / Jellyfin.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button onClick={handleRefreshEpg} disabled={harvesting} className="noc-btn-primary">
              <RefreshCw className={`h-3.5 w-3.5 ${harvesting ? 'animate-spin' : ''}`} />
              {harvesting ? 'Leyendo PID 0x0012...' : 'Extraer EPG Ahora'}
            </button>
            <a
              href="/api/epg/guide.xml"
              download="openheadend_epg.xml"
              className="noc-btn-secondary"
            >
              <Download className="h-3.5 w-3.5" /> Descargar XML
            </a>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-md border border-[#24324a] bg-[#070a10] px-3 py-2">
          <span className="font-mono text-[11px] text-slate-400">XMLTV URL:</span>
          <code className="flex-1 truncate font-mono text-xs text-sky-300">{xmltvUrl}</code>
          <button onClick={handleCopyUrl} className="noc-btn-secondary py-1 text-[11px]">
            <Copy className="h-3.5 w-3.5" /> Copiar URL
          </button>
        </div>

        {note && (
          <div className="mt-3 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
            {note}
          </div>
        )}
      </div>

      {/* Programs Table */}
      <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#111827]">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1f2a3d] bg-[#0e1420] px-4 py-2.5">
          <div className="relative w-72">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Buscar canal, programa o sinopsis..."
              className="noc-input py-1 pl-8 text-xs"
            />
          </div>
          <span className="font-mono text-[11px] text-slate-400">
            {filtered.length} programas en guía
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#1f2a3d] bg-[#0c1220] font-mono text-[10px] uppercase text-slate-500">
                <th className="px-3 py-2">Canal</th>
                <th className="px-3 py-2">Horario (Local)</th>
                <th className="px-3 py-2">Programa / Sinopsis</th>
                <th className="px-3 py-2 text-right">Idioma</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1a2436]">
              {loading ? (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center text-slate-400">
                    Cargando guía EPG...
                  </td>
                </tr>
              ) : filtered.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-10 text-center text-slate-500">
                    No hay eventos EPG almacenados todavía. Active <code className="text-slate-300">sort_eit=1</code> en sus múltiplex y pulse <strong>Extraer EPG Ahora</strong>.
                  </td>
                </tr>
              ) : (
                filtered.map((p) => {
                  const startMs = Date.parse(p.start_utc);
                  const stopMs = Date.parse(p.stop_utc);
                  const liveNow = startMs <= nowMs && nowMs <= stopMs;
                  return (
                    <tr key={p.id} className="hover:bg-[#162033]/60">
                      <td className="whitespace-nowrap px-3 py-2">
                        <div className="font-semibold text-slate-200">{p.channel_name}</div>
                        <div className="font-mono text-[10px] text-slate-500">{p.tvg_id}</div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 font-mono text-[11px]">
                        <div className="flex items-center gap-1.5 text-slate-200">
                          {liveNow && (
                            <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-[9px] font-bold text-emerald-300">
                              AHORA
                            </span>
                          )}
                          <span>
                            {formatLocalTime(p.start_utc)} – {formatLocalTime(p.stop_utc)}
                          </span>
                        </div>
                        <div className="text-[10px] text-slate-500">{formatLocalDate(p.start_utc)}</div>
                      </td>
                      <td className="px-3 py-2">
                        <div className="font-semibold text-white">{p.title}</div>
                        {p.description && (
                          <div className="mt-0.5 line-clamp-2 text-[11px] text-slate-400">
                            {p.description}
                          </div>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-right font-mono text-[10px] uppercase text-slate-400">
                        {p.language}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
