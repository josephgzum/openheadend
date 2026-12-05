import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Pause, Play, Search, Terminal, Trash2 } from 'lucide-react';
import { api, buildWsUrl } from '../api/client.js';

const LEVELS = ['ALL', 'Info', 'WARN', 'ERRO'];

export default function LogsView({ telemetry }) {
  const muxInstances = useMemo(() => {
    const list = (telemetry?.multiplexes || []).map((m) => m.instance_name);
    const defaults = ['tuner0', 'tuner1', 'tuner2', 'tuner3', 'tuner4', 'tuner5', 'tuner6', 'tuner7', 'openheadend'];
    return Array.from(new Set([...list, ...defaults]));
  }, [telemetry?.multiplexes]);

  const [instance, setInstance] = useState(muxInstances[0] || 'tuner0');
  const [levelFilter, setLevelFilter] = useState('ALL');
  const [search, setSearch] = useState('');
  const [paused, setPaused] = useState(false);
  const [lines, setLines] = useState([]);
  const [connected, setConnected] = useState(false);

  const wsRef = useRef(null);
  const pausedRef = useRef(false);
  const bottomRef = useRef(null);

  useEffect(() => {
    pausedRef.current = paused;
  }, [paused]);

  useEffect(() => {
    setLines([]);
    setConnected(false);
    if (wsRef.current) wsRef.current.close();

    // Load initial snapshot + open live WebSocket stream
    api
      .getLogs(instance, 100, 'ALL')
      .then((res) => {
        if (res?.entries) setLines(res.entries.slice(-400));
      })
      .catch(() => {});

    const ws = new WebSocket(buildWsUrl(`/ws/logs/${encodeURIComponent(instance)}`));
    wsRef.current = ws;

    ws.onopen = () => setConnected(true);
    ws.onclose = () => setConnected(false);
    ws.onmessage = (ev) => {
      if (pausedRef.current) return;
      try {
        const entry = JSON.parse(ev.data);
        setLines((prev) => [...prev.slice(-599), entry]);
      } catch {
        // ignore malformed frames
      }
    };

    return () => {
      ws.close();
    };
  }, [instance]);

  useEffect(() => {
    if (!paused) {
      bottomRef.current?.scrollIntoView({ behavior: 'auto' });
    }
  }, [lines, paused]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return lines.filter((entry) => {
      if (levelFilter !== 'ALL' && entry.level !== levelFilter) return false;
      if (q && !String(entry.line || '').toLowerCase().includes(q)) return false;
      return true;
    });
  }, [lines, levelFilter, search]);

  return (
    <div className="flex h-[calc(100vh-5rem)] flex-col space-y-3">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4 text-emerald-400" />
            <select
              value={instance}
              onChange={(e) => setInstance(e.target.value)}
              className="noc-select w-auto font-mono text-xs"
            >
              {muxInstances.map((inst) => (
                <option key={inst} value={inst}>
                  {inst === 'openheadend' ? 'openheadend.service' : `mumudvb@${inst}.service`}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-1 rounded-md border border-[#24324a] bg-[#0b101b] p-0.5">
            {LEVELS.map((lvl) => (
              <button
                key={lvl}
                onClick={() => setLevelFilter(lvl)}
                className={`rounded px-2.5 py-1 font-mono text-[10px] font-semibold transition ${
                  levelFilter === lvl
                    ? lvl === 'ERRO'
                      ? 'bg-rose-600 text-white'
                      : lvl === 'WARN'
                      ? 'bg-amber-500 text-slate-950'
                      : 'bg-blue-600 text-white'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                {lvl}
              </button>
            ))}
          </div>

          <div className="relative w-56">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filtrar texto..."
              className="noc-input py-1 pl-8 text-xs"
            />
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`font-mono text-[10px] font-semibold ${
              connected ? 'text-emerald-400' : 'text-amber-400'
            }`}
          >
            {connected ? '● STREAMING' : '○ CONECTANDO'}
          </span>
          <button onClick={() => setPaused((p) => !p)} className="noc-btn-secondary">
            {paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
            {paused ? 'Reanudar' : 'Pausar'}
          </button>
          <button onClick={() => setLines([])} className="noc-btn-secondary">
            <Trash2 className="h-3.5 w-3.5" /> Limpiar
          </button>
        </div>
      </div>

      {/* Console Output */}
      <div className="flex-1 overflow-y-auto rounded-lg border border-[#1f2a3d] bg-[#070a10] p-3 font-mono text-[11px] leading-relaxed">
        {filtered.length === 0 ? (
          <p className="text-slate-600">
            Esperando eventos de <code className="text-slate-400">journalctl -u {instance === 'openheadend' ? 'openheadend' : `mumudvb@${instance}`} -f</code>...
          </p>
        ) : (
          filtered.map((entry, idx) => (
            <div
              key={idx}
              className={`whitespace-pre-wrap break-all py-0.5 ${
                entry.level === 'ERRO'
                  ? 'text-rose-400'
                  : entry.level === 'WARN'
                  ? 'text-amber-300'
                  : entry.level === 'DEBUG'
                  ? 'text-slate-500'
                  : 'text-slate-300'
              }`}
            >
              {entry.line}
            </div>
          ))
        )}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}
