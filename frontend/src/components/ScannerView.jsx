import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Play,
  PlusCircle,
  Radar,
  Square,
  Terminal,
  X,
} from 'lucide-react';
import { api, buildWsUrl } from '../api/client.js';

export default function ScannerView({ onNotify, onNavigate }) {
  const [adapters, setAdapters] = useState([]);
  const [plans, setPlans] = useState([]);
  const [jobs, setJobs] = useState([]);

  // Wizard form
  const [adapterNum, setAdapterNum] = useState(0);
  const [frontendNum, setFrontendNum] = useState(0);
  const [planId, setPlanId] = useState('isdbt_peru_latam');
  const [deliverySystem, setDeliverySystem] = useState('ISDBT');
  const [channelStart, setChannelStart] = useState(14);
  const [channelEnd, setChannelEnd] = useState(51);
  const [freqKhz, setFreqKhz] = useState(575143);
  const [bandwidthMhz, setBandwidthMhz] = useState(6);
  // Satellite
  const [satFreqMhz, setSatFreqMhz] = useState(11880);
  const [polarization, setPolarization] = useState('H');
  const [symbolRateKsps, setSymbolRateKsps] = useState(30000);
  const [lnbType, setLnbType] = useState('UNIVERSAL');
  const [diseqcPort, setDiseqcPort] = useState('');

  // Busy & Live Scan State
  const [busyWarning, setBusyWarning] = useState(null);
  const [activeJobId, setActiveJobId] = useState(null);
  const [scanning, setScanning] = useState(false);
  const [progress, setProgress] = useState({ current: 0, total: 0, label: '', freqHz: 0 });
  const [liveSignal, setLiveSignal] = useState({ locked: false, lockHex: '', dbm: null, cnr: null });
  const [consoleLines, setConsoleLines] = useState([]);
  const [selectedJob, setSelectedJob] = useState(null);

  // Create Multiplex Modal
  const [muxModal, setMuxModal] = useState(null);
  const [creatingMux, setCreatingMux] = useState(false);

  const wsRef = useRef(null);
  const consoleEndRef = useRef(null);

  useEffect(() => {
    Promise.all([api.listAdapters(false), api.listScanPlans(), api.listScanJobs()])
      .then(([adps, pl, jbs]) => {
        setAdapters(adps);
        setPlans(pl);
        setJobs(jbs);
        if (adps.length > 0) setAdapterNum(adps[0].adapter_num);
        if (jbs.length > 0) setSelectedJob(jbs[0]);
      })
      .catch((err) => onNotify?.(err.message, 'error'));

    return () => {
      if (wsRef.current) wsRef.current.close();
    };
  }, []);

  useEffect(() => {
    consoleEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [consoleLines]);

  const selectedPlan = useMemo(() => plans.find((p) => p.id === planId), [plans, planId]);

  const handlePlanChange = (newPlanId) => {
    setPlanId(newPlanId);
    const p = plans.find((item) => item.id === newPlanId);
    if (!p) return;
    setDeliverySystem(p.delivery_system);
    if (p.default_start) setChannelStart(p.default_start);
    if (p.default_end) setChannelEnd(p.default_end);
    if (p.bandwidth_mhz) setBandwidthMhz(p.bandwidth_mhz);
    if (p.category === 'satellite') {
      const adp = adapters.find((a) => a.adapter_num === Number(adapterNum));
      if (adp?.has_frontend1) setFrontendNum(1);
    } else {
      setFrontendNum(0);
    }
  };

  const connectScanWs = (jobId) => {
    if (wsRef.current) wsRef.current.close();
    const ws = new WebSocket(buildWsUrl(`/ws/scanner/${jobId}`));
    wsRef.current = ws;

    ws.onmessage = async (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === 'ping') return;

      if (msg.type === 'frequency') {
        setProgress({
          current: msg.scanned_frequencies || msg.index || 0,
          total: msg.total_frequencies || progress.total,
          label: msg.label || '',
          freqHz: msg.frequency_hz || 0,
        });
        setConsoleLines((prev) => [
          ...prev.slice(-300),
          { type: 'freq', text: `>> Escaneando #${msg.index} ${msg.label || ''} (${msg.frequency_hz} Hz)` },
        ]);
      } else if (msg.type === 'signal') {
        setLiveSignal({
          locked: Boolean(msg.locked),
          lockHex: msg.lock_hex || '',
          dbm: msg.signal_dbm,
          cnr: msg.cnr_db,
        });
        setConsoleLines((prev) => [
          ...prev.slice(-300),
          {
            type: msg.locked ? 'lock' : 'log',
            text: msg.line,
          },
        ]);
      } else if (msg.type === 'service') {
        setConsoleLines((prev) => [
          ...prev.slice(-300),
          {
            type: 'service',
            text: `[SERVICIO] ${msg.service_name}${msg.provider ? ` (${msg.provider})` : ''} — ${msg.service_type}`,
          },
        ]);
      } else if (msg.type === 'completed' || msg.type === 'error' || (msg.type === 'status' && msg.status === 'cancelled')) {
        setScanning(false);
        setConsoleLines((prev) => [
          ...prev.slice(-300),
          { type: msg.type === 'error' ? 'error' : 'lock', text: msg.message || 'Escaneo finalizado.' },
        ]);
        try {
          const [jobDetail, allJobs] = await Promise.all([api.getScanJob(jobId), api.listScanJobs()]);
          setSelectedJob(jobDetail);
          setJobs(allJobs);
        } catch {
          // ignore
        }
      } else if (msg.line || msg.message) {
        setConsoleLines((prev) => [
          ...prev.slice(-300),
          { type: msg.level === 'ERRO' ? 'error' : 'log', text: msg.line || msg.message },
        ]);
      }
    };
  };

  const launchScan = async (stopIfBusy = false) => {
    setBusyWarning(null);
    setConsoleLines([]);
    setLiveSignal({ locked: false, lockHex: '', dbm: null, cnr: null });

    const payload = {
      adapter_num: Number(adapterNum),
      frontend_num: Number(frontendNum),
      plan_id: planId,
      delivery_system: deliverySystem,
      channel_start: Number(channelStart),
      channel_end: Number(channelEnd),
      freq_khz: Number(freqKhz),
      bandwidth_mhz: Number(bandwidthMhz),
      sat_freq_mhz: Number(satFreqMhz),
      polarization,
      symbol_rate_ksps: Number(symbolRateKsps),
      lnb_type: lnbType,
      diseqc_port: diseqcPort ? Number(diseqcPort) : null,
      stop_service_if_busy: stopIfBusy,
    };

    try {
      const res = await api.startScan(payload);
      setActiveJobId(res.job_id);
      setScanning(true);
      setProgress({ current: 0, total: 0, label: 'Iniciando...', freqHz: 0 });
      connectScanWs(res.job_id);
      onNotify?.(`Escaneo #${res.job_id} iniciado en adapter${adapterNum}/frontend${frontendNum}.`);
    } catch (err) {
      if (err.status === 409 && err.detail?.code === 'ADAPTER_BUSY') {
        setBusyWarning(err.detail);
      } else {
        onNotify?.(err.message || 'No se pudo iniciar el escaneo', 'error');
      }
    }
  };

  const handleStopScan = async () => {
    if (!activeJobId) return;
    try {
      await api.stopScan(activeJobId);
      setScanning(false);
      onNotify?.('Escaneo detenido.');
    } catch (err) {
      onNotify?.(err.message, 'error');
    }
  };

  // Group selectedJob results by frequency
  const groupedResults = useMemo(() => {
    if (!selectedJob?.results) return [];
    const map = new Map();
    selectedJob.results.forEach((r) => {
      if (!map.has(r.frequency_hz)) {
        map.set(r.frequency_hz, {
          frequency_hz: r.frequency_hz,
          channel_label: r.channel_label,
          delivery_system: r.delivery_system,
          signal_dbm: r.signal_dbm,
          cnr_db: r.cnr_db,
          services: [],
        });
      }
      map.get(r.frequency_hz).services.push(r);
    });
    return Array.from(map.values());
  }, [selectedJob]);

  const openCreateMuxModal = (group) => {
    setMuxModal({
      job_id: selectedJob.id,
      frequency_hz: group.frequency_hz,
      label: group.channel_label,
      delivery_system: group.delivery_system,
      card: selectedJob.adapter_num,
      tuner: selectedJob.frontend_num,
      name: `${group.delivery_system} ${group.channel_label}`,
      port_http: 4240 + Number(selectedJob.adapter_num),
      autoconfiguration: 'full',
      sids: group.services.map((s) => s.sid),
      allServices: group.services,
      multicast_enabled: false,
      autoconf_ip4: '239.100.%card.%number',
      autoconf_multicast_port: '10000+%number',
      apply_and_start: true,
    });
  };

  const submitCreateMultiplex = async (e) => {
    e.preventDefault();
    if (!muxModal) return;
    setCreatingMux(true);
    try {
      const res = await api.createMultiplexFromScan({
        job_id: muxModal.job_id,
        frequency_hz: muxModal.frequency_hz,
        card: Number(muxModal.card),
        tuner: Number(muxModal.tuner),
        name: muxModal.name,
        port_http: Number(muxModal.port_http),
        autoconfiguration: muxModal.autoconfiguration,
        sids: muxModal.autoconfiguration === 'none' ? muxModal.sids : [],
        multicast_enabled: muxModal.multicast_enabled,
        autoconf_ip4: muxModal.autoconf_ip4,
        autoconf_multicast_port: muxModal.autoconf_multicast_port,
        apply_and_start: muxModal.apply_and_start,
      });
      onNotify?.(
        res.warning
          ? `Múltiplex creado (${res.instance_name}), aviso: ${res.warning}`
          : `Múltiplex ${res.instance_name} creado e iniciado correctamente.`
      );
      setMuxModal(null);
      onNavigate('dashboard');
    } catch (err) {
      onNotify?.(err.message || 'Error creando múltiplex', 'error');
    } finally {
      setCreatingMux(false);
    }
  };

  const progressPct = progress.total > 0 ? Math.min(100, Math.round((progress.current / progress.total) * 100)) : 0;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* Left: Wizard Form */}
        <div className="rounded-lg border border-[#1f2a3d] bg-[#111827] p-4 xl:col-span-5">
          <div className="mb-3 flex items-center gap-2 border-b border-[#1f2a3d] pb-2.5">
            <Radar className="h-4 w-4 text-blue-400" />
            <h2 className="text-sm font-bold text-white">Asistente de Escaneo (dvbv5-scan)</h2>
          </div>

          <div className="space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Adaptador Físico</label>
                <select
                  value={adapterNum}
                  onChange={(e) => setAdapterNum(Number(e.target.value))}
                  className="noc-select text-xs"
                  disabled={scanning}
                >
                  {adapters.length > 0
                    ? adapters.map((a) => (
                        <option key={a.adapter_num} value={a.adapter_num}>
                          adapter{a.adapter_num} — {a.alias}
                        </option>
                      ))
                    : [0, 1, 2, 3, 4, 5, 6, 7].map((n) => (
                        <option key={n} value={n}>
                          adapter{n}
                        </option>
                      ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Frontend</label>
                <select
                  value={frontendNum}
                  onChange={(e) => setFrontendNum(Number(e.target.value))}
                  className="noc-select text-xs"
                  disabled={scanning}
                >
                  <option value={0}>frontend0 (Terrestre / Cable)</option>
                  <option value={1}>frontend1 (Satélite DVB-S/S2)</option>
                </select>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-slate-400">Plan de Frecuencias</label>
              <select
                value={planId}
                onChange={(e) => handlePlanChange(e.target.value)}
                className="noc-select text-xs"
                disabled={scanning}
              >
                {plans.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              {selectedPlan && (
                <p className="mt-1 text-[11px] text-slate-500">{selectedPlan.description}</p>
              )}
            </div>

            {/* Terrestrial range */}
            {selectedPlan?.category === 'terrestrial' && planId !== 'dvbt_7mhz' && (
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Canal UHF Inicial</label>
                  <input
                    type="number"
                    value={channelStart}
                    onChange={(e) => setChannelStart(e.target.value)}
                    className="noc-input font-mono text-xs"
                    disabled={scanning}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Canal UHF Final</label>
                  <input
                    type="number"
                    value={channelEnd}
                    onChange={(e) => setChannelEnd(e.target.value)}
                    className="noc-input font-mono text-xs"
                    disabled={scanning}
                  />
                </div>
              </div>
            )}

            {/* Single Frequency Manual */}
            {planId === 'single_freq' && (
              <div className="grid grid-cols-3 gap-2.5">
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Estándar</label>
                  <select
                    value={deliverySystem}
                    onChange={(e) => setDeliverySystem(e.target.value)}
                    className="noc-select text-xs"
                  >
                    <option value="ISDBT">ISDB-T</option>
                    <option value="DVBT">DVB-T</option>
                    <option value="DVBT2">DVB-T2</option>
                    <option value="DVBC_ANNEX_A">DVB-C</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Frecuencia (kHz)</label>
                  <input
                    type="number"
                    value={freqKhz}
                    onChange={(e) => setFreqKhz(e.target.value)}
                    className="noc-input font-mono text-xs"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Ancho (MHz)</label>
                  <select
                    value={bandwidthMhz}
                    onChange={(e) => setBandwidthMhz(Number(e.target.value))}
                    className="noc-select text-xs"
                  >
                    <option value={6}>6 MHz</option>
                    <option value={7}>7 MHz</option>
                    <option value={8}>8 MHz</option>
                  </select>
                </div>
              </div>
            )}

            {/* Satellite DVB-S / S2 */}
            {planId === 'dvbs_manual' && (
              <div className="space-y-3 rounded-md border border-[#24324a] bg-[#0b101b] p-3">
                <div className="grid grid-cols-3 gap-2.5">
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">Estándar</label>
                    <select
                      value={deliverySystem}
                      onChange={(e) => setDeliverySystem(e.target.value)}
                      className="noc-select text-xs"
                    >
                      <option value="DVBS2">DVB-S2</option>
                      <option value="DVBS">DVB-S</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">Frecuencia (MHz)</label>
                    <input
                      type="number"
                      value={satFreqMhz}
                      onChange={(e) => setSatFreqMhz(e.target.value)}
                      className="noc-input font-mono text-xs"
                      placeholder="11880"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">Polaridad</label>
                    <select
                      value={polarization}
                      onChange={(e) => setPolarization(e.target.value)}
                      className="noc-select text-xs"
                    >
                      <option value="H">Horizontal (H)</option>
                      <option value="V">Vertical (V)</option>
                      <option value="L">Left (L)</option>
                      <option value="R">Right (R)</option>
                    </select>
                  </div>
                </div>
                <div className="grid grid-cols-3 gap-2.5">
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">Symbol Rate (kS/s)</label>
                    <input
                      type="number"
                      value={symbolRateKsps}
                      onChange={(e) => setSymbolRateKsps(e.target.value)}
                      className="noc-input font-mono text-xs"
                      placeholder="30000"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">LNB</label>
                    <select
                      value={lnbType}
                      onChange={(e) => setLnbType(e.target.value)}
                      className="noc-select text-xs"
                    >
                      <option value="UNIVERSAL">Universal (Ku)</option>
                      <option value="C-BAND">Banda C (5150)</option>
                      <option value="STANDARD">Standard</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">DiSEqC</label>
                    <select
                      value={diseqcPort}
                      onChange={(e) => setDiseqcPort(e.target.value)}
                      className="noc-select text-xs"
                    >
                      <option value="">Ninguno</option>
                      <option value="1">Puerto 1 (A)</option>
                      <option value="2">Puerto 2 (B)</option>
                      <option value="3">Puerto 3 (C)</option>
                      <option value="4">Puerto 4 (D)</option>
                    </select>
                  </div>
                </div>
              </div>
            )}

            {/* Busy Warning Banner */}
            {busyWarning && (
              <div className="rounded-md border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200">
                <div className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                  <div className="space-y-2">
                    <p className="font-semibold">Adaptador ocupado</p>
                    <p className="text-[11px] text-amber-200/80">{busyWarning.message}</p>
                    <button
                      onClick={() => launchScan(true)}
                      className="rounded bg-amber-500 px-3 py-1 text-[11px] font-semibold text-slate-950 hover:bg-amber-400"
                    >
                      Detener mumudvb@{busyWarning.service_instance} y Escanear
                    </button>
                  </div>
                </div>
              </div>
            )}

            <div className="flex gap-2 pt-2">
              {!scanning ? (
                <button onClick={() => launchScan(false)} className="noc-btn-primary flex-1 py-2">
                  <Play className="h-3.5 w-3.5" /> Iniciar Escaneo dvbv5
                </button>
              ) : (
                <button onClick={handleStopScan} className="noc-btn-danger flex-1 py-2">
                  <Square className="h-3.5 w-3.5" /> Detener Escaneo
                </button>
              )}
            </div>
          </div>
        </div>

        {/* Right: Live WebSocket Telemetry & Console */}
        <div className="flex flex-col rounded-lg border border-[#1f2a3d] bg-[#111827] p-4 xl:col-span-7">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[#1f2a3d] pb-2.5">
            <div className="flex items-center gap-2">
              <Terminal className="h-4 w-4 text-emerald-400" />
              <h3 className="text-sm font-bold text-white">Progreso en Tiempo Real</h3>
            </div>
            <div className="flex items-center gap-2 font-mono text-[11px]">
              <span
                className={`rounded border px-2 py-0.5 ${
                  liveSignal.locked
                    ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                    : 'border-slate-700 bg-slate-800/60 text-slate-400'
                }`}
              >
                {liveSignal.locked ? `LOCK ${liveSignal.lockHex || '0x1f'}` : 'NO LOCK'}
              </span>
              <span className="rounded border border-[#24324a] bg-[#0b101b] px-2 py-0.5 text-slate-300">
                {liveSignal.dbm != null ? `${liveSignal.dbm.toFixed(1)} dBm` : '-- dBm'}
              </span>
              <span className="rounded border border-[#24324a] bg-[#0b101b] px-2 py-0.5 text-sky-300">
                C/N {liveSignal.cnr != null ? `${liveSignal.cnr.toFixed(1)} dB` : '-- dB'}
              </span>
            </div>
          </div>

          {/* Progress Bar */}
          <div className="mb-3">
            <div className="mb-1 flex justify-between font-mono text-[11px] text-slate-400">
              <span>{progress.label ? `Sintonizando ${progress.label}` : 'En espera...'}</span>
              <span>
                {progress.current}/{progress.total} ({progressPct}%)
              </span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full bg-blue-500 transition-all duration-300"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>

          {/* Console */}
          <div className="h-64 flex-1 overflow-y-auto rounded-md border border-[#1f2a3d] bg-[#070a10] p-3 font-mono text-[11px] leading-relaxed">
            {consoleLines.length === 0 ? (
              <p className="text-slate-600">
                Salida en vivo de dvbv5-scan aparecerá aquí al iniciar el escaneo...
              </p>
            ) : (
              consoleLines.map((item, idx) => (
                <div
                  key={idx}
                  className={
                    item.type === 'lock'
                      ? 'text-emerald-400'
                      : item.type === 'service'
                      ? 'font-semibold text-cyan-300'
                      : item.type === 'freq'
                      ? 'text-blue-400'
                      : item.type === 'error'
                      ? 'text-rose-400'
                      : 'text-slate-400'
                  }
                >
                  {item.text}
                </div>
              ))
            )}
            <div ref={consoleEndRef} />
          </div>
        </div>
      </div>

      {/* Scan Results & Direct Multiplex Assignment */}
      <div className="rounded-lg border border-[#1f2a3d] bg-[#111827] p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-bold text-white">Servicios Detectados</h3>
            <p className="text-xs text-slate-400">
              Seleccione una frecuencia detectada para crear o asignar su múltiplex en MuMuDVB.
            </p>
          </div>
          {jobs.length > 0 && (
            <select
              value={selectedJob?.id || ''}
              onChange={(e) => {
                const found = jobs.find((j) => j.id === Number(e.target.value));
                if (found) setSelectedJob(found);
              }}
              className="noc-select w-auto text-xs"
            >
              {jobs.map((j) => (
                <option key={j.id} value={j.id}>
                  Escaneo #{j.id} — adapter{j.adapter_num} ({j.delivery_system}) • {j.services_found} servicios [{j.status}]
                </option>
              ))}
            </select>
          )}
        </div>

        {groupedResults.length === 0 ? (
          <div className="rounded-md border border-dashed border-[#24324a] p-8 text-center text-xs text-slate-500">
            No hay servicios registrados en el escaneo seleccionado.
          </div>
        ) : (
          <div className="space-y-3">
            {groupedResults.map((grp) => (
              <div
                key={grp.frequency_hz}
                className="overflow-hidden rounded-lg border border-[#24324a] bg-[#0d1320]"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1f2a3d] bg-[#121a2b] px-4 py-2.5">
                  <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                    <span className="font-bold text-white">{grp.channel_label}</span>
                    <span className="text-slate-400">({Math.round(grp.frequency_hz / 1000)} kHz)</span>
                    <span className="rounded bg-blue-500/15 px-1.5 py-0.5 text-[10px] text-blue-300">
                      {grp.delivery_system}
                    </span>
                    {grp.signal_dbm != null && (
                      <span className="text-[11px] text-slate-300">{grp.signal_dbm} dBm</span>
                    )}
                    {grp.cnr_db != null && (
                      <span className="text-[11px] text-emerald-300">C/N {grp.cnr_db} dB</span>
                    )}
                  </div>

                  <button
                    onClick={() => openCreateMuxModal(grp)}
                    className="noc-btn-primary text-[11px]"
                  >
                    <PlusCircle className="h-3.5 w-3.5" />
                    Crear Múltiplex / Asignar a Tuner
                  </button>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-[#1a2436] font-mono text-[10px] uppercase text-slate-500">
                        <th className="px-4 py-1.5">Canal</th>
                        <th className="px-4 py-1.5">SID</th>
                        <th className="px-4 py-1.5">Video PID</th>
                        <th className="px-4 py-1.5">Audio PIDs</th>
                        <th className="px-4 py-1.5">Acceso</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#172033]">
                      {grp.services.map((svc) => (
                        <tr key={svc.id} className="hover:bg-[#141d30]">
                          <td className="px-4 py-1.5 font-medium text-slate-200">{svc.service_name}</td>
                          <td className="px-4 py-1.5 font-mono text-sky-300">{svc.sid}</td>
                          <td className="px-4 py-1.5 font-mono text-slate-400">{svc.video_pid || '-'}</td>
                          <td className="px-4 py-1.5 font-mono text-slate-400">{svc.audio_pids || '-'}</td>
                          <td className="px-4 py-1.5 font-mono text-[10px]">
                            {svc.scrambled ? (
                              <span className="text-amber-300">CIFRADO (CA)</span>
                            ) : (
                              <span className="text-emerald-400">FTA (Libre)</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Create Multiplex from Scan Modal */}
      {muxModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <form
            onSubmit={submitCreateMultiplex}
            className="w-full max-w-lg rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[#1f2a3d] px-4 py-3">
              <h3 className="text-sm font-bold text-white">
                Crear Múltiplex — {muxModal.label} ({muxModal.delivery_system})
              </h3>
              <button type="button" onClick={() => setMuxModal(null)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3 p-4 text-xs">
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Nombre del Múltiplex</label>
                <input
                  type="text"
                  value={muxModal.name}
                  onChange={(e) => setMuxModal({ ...muxModal, name: e.target.value })}
                  className="noc-input"
                  required
                />
              </div>
              <div className="grid grid-cols-3 gap-2.5">
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Tuner (card)</label>
                  <input
                    type="number"
                    min={0}
                    max={31}
                    value={muxModal.card}
                    onChange={(e) =>
                      setMuxModal({
                        ...muxModal,
                        card: Number(e.target.value),
                        port_http: 4240 + Number(e.target.value),
                      })
                    }
                    className="noc-input font-mono"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Frontend</label>
                  <select
                    value={muxModal.tuner}
                    onChange={(e) => setMuxModal({ ...muxModal, tuner: Number(e.target.value) })}
                    className="noc-select"
                  >
                    <option value={0}>0 (Terr/Cable)</option>
                    <option value={1}>1 (Satélite)</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Puerto HTTP</label>
                  <input
                    type="number"
                    value={muxModal.port_http}
                    onChange={(e) => setMuxModal({ ...muxModal, port_http: Number(e.target.value) })}
                    className="noc-input font-mono"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-4 pt-1">
                <label className="flex items-center gap-2 text-slate-300">
                  <input
                    type="checkbox"
                    checked={muxModal.multicast_enabled}
                    onChange={(e) => setMuxModal({ ...muxModal, multicast_enabled: e.target.checked })}
                    className="rounded border-slate-600 bg-slate-900 text-blue-500"
                  />
                  Habilitar salida UDP / Multicast (apagado por defecto)
                </label>
                <label className="flex items-center gap-2 text-slate-300">
                  <input
                    type="checkbox"
                    checked={muxModal.apply_and_start}
                    onChange={(e) => setMuxModal({ ...muxModal, apply_and_start: e.target.checked })}
                    className="rounded border-slate-600 bg-slate-900 text-blue-500"
                  />
                  Aplicar e iniciar servicio
                </label>
              </div>

              {muxModal.multicast_enabled && (
                <div className="grid grid-cols-2 gap-2.5 rounded-md border border-[#24324a] bg-[#0b101b] p-3">
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">
                      IP Destino (autoconf_ip4)
                    </label>
                    <input
                      type="text"
                      value={muxModal.autoconf_ip4}
                      onChange={(e) => setMuxModal({ ...muxModal, autoconf_ip4: e.target.value })}
                      className="noc-input font-mono"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">
                      Puerto Base (autoconf_multicast_port)
                    </label>
                    <input
                      type="text"
                      value={muxModal.autoconf_multicast_port}
                      onChange={(e) =>
                        setMuxModal({ ...muxModal, autoconf_multicast_port: e.target.value })
                      }
                      className="noc-input font-mono"
                    />
                  </div>
                </div>
              )}
            </div>

            <div className="flex justify-end gap-2 border-t border-[#1f2a3d] px-4 py-3">
              <button type="button" onClick={() => setMuxModal(null)} className="noc-btn-secondary">
                Cancelar
              </button>
              <button type="submit" disabled={creatingMux} className="noc-btn-primary">
                {creatingMux ? 'Creando...' : 'Guardar y Aplicar'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
