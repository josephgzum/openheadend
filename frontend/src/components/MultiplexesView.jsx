import React, { useEffect, useState } from 'react';
import {
  Code2,
  Edit3,
  Play,
  Plus,
  RotateCw,
  Save,
  Sliders,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../api/client.js';
import StatusLed from './StatusLed.jsx';

const EMPTY_FORM = {
  name: '',
  instance_name: 'tuner0',
  card: 0,
  tuner: 0,
  delivery_system: 'ISDBT',
  freq: 575143,
  bandwidth: '6MHz',
  pol: 'h',
  srate: 30000,
  modulation: '',
  coderate: '',
  lnb_type: 'universal',
  lnb_lof1: '',
  lnb_lof2: '',
  lnb_slof: '',
  diseqc_port: '',
  autoconfiguration: 'full',
  selected_sids_text: '',
  unicast: true,
  ip_http: '0.0.0.0',
  port_http: 4240,
  multicast_enabled: false,
  autoconf_ip4: '239.100.%card.%number',
  autoconf_multicast_port: '10000+%number',
  multicast_auto_join: false,
  multicast_ttl: 2,
  multicast_iface4: '',
  dvr_thread: false,
  dvr_buffer_size: 4096,
  dvr_thread_buffer_size: 5000,
  ring_buffer_default_size: 524288,
  timeout_no_diff: 60,
  sap: false,
  rewrite_pat: true,
  rewrite_pmt: true,
  rewrite_sdt: true,
  filter_transport_error: false,
  sort_eit: false,
  scam_support: false,
  softcam_id: '',
  decsa_delay: 500000,
  send_delay: 1500000,
  dont_send_scrambled: false,
  extra_directives: '',
  raw_override: false,
  raw_config: '',
  enabled: true,
  on_demand: false,
  on_demand_idle_seconds: 60,
  apply_and_restart: true,
};

function ToggleSwitch({ checked, onChange, label, color = 'emerald' }) {
  const activeBg = color === 'cyan' ? 'bg-cyan-500' : 'bg-emerald-500';
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="inline-flex items-center gap-2 focus:outline-none"
    >
      <span
        className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors ${
          checked ? activeBg : 'bg-slate-700'
        }`}
      >
        <span
          className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition-transform ${
            checked ? 'translate-x-[18px]' : 'translate-x-1'
          }`}
        />
      </span>
      {label && (
        <span className={`font-mono text-[11px] font-semibold ${checked ? 'text-slate-100' : 'text-slate-500'}`}>
          {label}
        </span>
      )}
    </button>
  );
}

function parseSidsText(text) {
  return String(text || '')
    .split(/[\s,;]+/)
    .map((s) => Number(s.trim()))
    .filter((n) => Number.isInteger(n) && n > 0)
    .map((sid) => ({ sid }));
}

export default function MultiplexesView({ onNotify }) {
  const [multiplexes, setMultiplexes] = useState([]);
  const [softcams, setSoftcams] = useState([]);
  const [loading, setLoading] = useState(true);
  const [editorOpen, setEditorOpen] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [editorTab, setEditorTab] = useState('visual'); // visual | raw
  const [form, setForm] = useState(EMPTY_FORM);
  const [previewText, setPreviewText] = useState('');
  const [saving, setSaving] = useState(false);

  const loadMultiplexes = async () => {
    try {
      const data = await api.listMultiplexes();
      setMultiplexes(data);
    } catch (err) {
      onNotify?.(err.message || 'Error cargando múltiplex', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadMultiplexes();
    api
      .listSoftcams()
      .then((res) => setSoftcams(res.profiles || []))
      .catch(() => {});
  }, []);

  const buildPayload = (f) => ({
    name: f.name.trim() || `Tuner ${f.card} - ${f.delivery_system}`,
    instance_name: f.instance_name.trim() || `tuner${f.card}`,
    card: Number(f.card),
    tuner: Number(f.tuner),
    delivery_system: f.delivery_system,
    freq: Number(f.freq),
    bandwidth: f.bandwidth,
    pol: f.pol,
    srate: f.srate ? Number(f.srate) : null,
    modulation: f.modulation,
    coderate: f.coderate,
    lnb_type: f.lnb_type,
    lnb_lof1: f.lnb_lof1 ? Number(f.lnb_lof1) : null,
    lnb_lof2: f.lnb_lof2 ? Number(f.lnb_lof2) : null,
    lnb_slof: f.lnb_slof ? Number(f.lnb_slof) : null,
    diseqc_port: f.diseqc_port ? Number(f.diseqc_port) : null,
    autoconfiguration: f.autoconfiguration,
    selected_sids: parseSidsText(f.selected_sids_text),
    unicast: Boolean(f.unicast),
    ip_http: f.ip_http || '0.0.0.0',
    port_http: Number(f.port_http),
    multicast_enabled: Boolean(f.multicast_enabled),
    autoconf_ip4: f.autoconf_ip4,
    autoconf_multicast_port: f.autoconf_multicast_port,
    multicast_auto_join: Boolean(f.multicast_auto_join),
    multicast_ttl: Number(f.multicast_ttl),
    multicast_iface4: f.multicast_iface4,
    dvr_thread: Boolean(f.dvr_thread),
    dvr_buffer_size: Number(f.dvr_buffer_size || 4096),
    dvr_thread_buffer_size: Number(f.dvr_thread_buffer_size || 5000),
    ring_buffer_default_size: Number(f.ring_buffer_default_size || 524288),
    timeout_no_diff: Number(f.timeout_no_diff || 60),
    sap: Boolean(f.sap),
    rewrite_pat: Boolean(f.rewrite_pat),
    rewrite_pmt: Boolean(f.rewrite_pmt),
    rewrite_sdt: Boolean(f.rewrite_sdt),
    filter_transport_error: Boolean(f.filter_transport_error),
    sort_eit: Boolean(f.sort_eit),
    scam_support: Boolean(f.scam_support),
    softcam_id: f.softcam_id ? Number(f.softcam_id) : null,
    decsa_delay: Number(f.decsa_delay || 500000),
    send_delay: Number(f.send_delay || 1500000),
    dont_send_scrambled: Boolean(f.dont_send_scrambled),
    extra_directives: f.extra_directives,
    raw_override: Boolean(f.raw_override),
    raw_config: f.raw_config,
    enabled: Boolean(f.enabled),
    on_demand: Boolean(f.on_demand),
    on_demand_idle_seconds: Number(f.on_demand_idle_seconds || 60),
    apply_and_restart: Boolean(f.apply_and_restart),
  });

  const openCreate = () => {
    const nextCard = multiplexes.length;
    setEditingId(null);
    setEditorTab('visual');
    setForm({
      ...EMPTY_FORM,
      card: nextCard,
      instance_name: `tuner${nextCard}`,
      port_http: 4240 + nextCard,
      name: `Tuner ${nextCard} - ISDB-T CH31`,
    });
    setPreviewText('');
    setEditorOpen(true);
  };

  const openEdit = (mux) => {
    setEditingId(mux.id);
    setEditorTab('visual');
    setForm({
      ...EMPTY_FORM,
      ...mux,
      srate: mux.srate || '',
      lnb_lof1: mux.lnb_lof1 || '',
      lnb_lof2: mux.lnb_lof2 || '',
      lnb_slof: mux.lnb_slof || '',
      diseqc_port: mux.diseqc_port || '',
      selected_sids_text: (mux.selected_sids || []).map((s) => s.sid).join(' '),
      apply_and_restart: true,
    });
    setPreviewText(mux.generated_config || mux.raw_config || '');
    setEditorOpen(true);
  };

  const refreshRawPreview = async (currentForm = form) => {
    try {
      const payload = buildPayload({ ...currentForm, raw_override: false });
      const res = await api.previewMultiplexConfig(payload);
      setPreviewText(res.config);
      if (!currentForm.raw_override) {
        setForm((prev) => ({ ...prev, raw_config: res.config }));
      }
    } catch {
      // ignore preview errors on incomplete form
    }
  };

  const handleSwitchTab = async (tab) => {
    setEditorTab(tab);
    if (tab === 'raw') {
      await refreshRawPreview(form);
    }
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = buildPayload(form);
      if (editingId) {
        await api.updateMultiplex(editingId, payload);
        onNotify?.(`Múltiplex '${payload.name}' actualizado${payload.apply_and_restart ? ' y reiniciado' : ''}.`);
      } else {
        await api.createMultiplex(payload);
        onNotify?.(`Múltiplex '${payload.name}' creado${payload.apply_and_restart ? ' e iniciado' : ''}.`);
      }
      setEditorOpen(false);
      await loadMultiplexes();
    } catch (err) {
      onNotify?.(err.message || 'Error guardando múltiplex', 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (mux) => {
    if (!window.confirm(`¿Eliminar el múltiplex "${mux.name}" (${mux.instance_name})?`)) return;
    try {
      await api.deleteMultiplex(mux.id);
      onNotify?.(`Múltiplex '${mux.name}' eliminado.`);
      await loadMultiplexes();
    } catch (err) {
      onNotify?.(err.message, 'error');
    }
  };

  const handleService = async (mux, action) => {
    try {
      const res = await api.multiplexServiceAction(mux.id, action);
      onNotify?.(res.message);
      await loadMultiplexes();
    } catch (err) {
      onNotify?.(err.message, 'error');
    }
  };

  const handleImportExisting = async () => {
    try {
      const res = await api.importExistingMultiplexes();
      onNotify?.(res.message);
      await loadMultiplexes();
    } catch (err) {
      onNotify?.(err.message || 'Error importando configuraciones existentes', 'error');
    }
  };

  const isSat = form.delivery_system === 'DVBS' || form.delivery_system === 'DVBS2';
  const isCable = form.delivery_system.startsWith('DVBC');

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
        <div>
          <h2 className="text-sm font-bold text-white">Múltiplex y Generador MuMuDVB 2.1.0</h2>
          <p className="text-xs text-slate-400">
            Genera automáticamente archivos válidos en{' '}
            <code className="text-sky-300">/etc/mumudvb/configs/tunerX.conf</code> con salidas HTTP Unicast y UDP Push/Multicast.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={handleImportExisting} className="noc-btn-secondary">
            <Code2 className="h-3.5 w-3.5" /> Importar .conf existentes
          </button>
          <button onClick={openCreate} className="noc-btn-primary">
            <Plus className="h-3.5 w-3.5" /> Nuevo Múltiplex
          </button>
        </div>
      </div>

      {/* Multiplex Table */}
      <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#111827]">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#1f2a3d] bg-[#0e1420] font-mono text-[10px] uppercase text-slate-400">
                <th className="px-3 py-2.5">Estado</th>
                <th className="px-3 py-2.5">Instancia / Nombre</th>
                <th className="px-3 py-2.5">Hardware</th>
                <th className="px-3 py-2.5">Sintonización</th>
                <th className="px-3 py-2.5">HTTP Unicast</th>
                <th className="px-3 py-2.5">UDP / Multicast</th>
                <th className="px-3 py-2.5 text-right">Acciones</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1a2436]">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-400">
                    Cargando múltiplex...
                  </td>
                </tr>
              ) : multiplexes.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-slate-400">
                    No hay múltiplex configurados. Cree uno nuevo o use el Escáner dvbv5.
                  </td>
                </tr>
              ) : (
                multiplexes.map((mux) => (
                  <tr key={mux.id} className="hover:bg-[#162033]/70">
                    <td className="px-3 py-2.5">
                      <StatusLed status={mux.service_status} />
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="font-semibold text-white">
                        {mux.name}
                        {mux.on_demand && (
                          <span className="ml-1.5 rounded bg-indigo-500/20 px-1.5 py-0.5 font-mono text-[9px] text-indigo-300">
                            ON-DEMAND
                          </span>
                        )}
                      </div>
                      <div className="font-mono text-[10px] text-slate-400">
                        {mux.config_path}
                        {mux.raw_override && (
                          <span className="ml-1.5 rounded bg-purple-500/20 px-1 text-purple-300">
                            RAW
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-sky-300">
                      adapter{mux.card} / fe{mux.tuner}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px]">
                      <span className="rounded bg-blue-500/15 px-1.5 py-0.5 text-[10px] text-blue-300">
                        {mux.delivery_system}
                      </span>{' '}
                      <span className="text-slate-200">
                        {mux.freq} {mux.delivery_system.startsWith('DVBS') ? 'MHz' : 'kHz'}
                      </span>
                      <span className="ml-1 text-slate-500">
                        {mux.delivery_system.startsWith('DVBS')
                          ? `${(mux.pol || '').toUpperCase()} SR:${mux.srate || ''}`
                          : mux.bandwidth}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px]">
                      {mux.unicast ? (
                        <span className="text-emerald-300">:{mux.port_http}</span>
                      ) : (
                        <span className="text-slate-500">OFF</span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px]">
                      {mux.multicast_enabled ? (
                        <span className="text-cyan-300">
                          {mux.autoconf_ip4}:{mux.autoconf_multicast_port}
                        </span>
                      ) : (
                        <span className="text-slate-500">OFF</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          onClick={() => handleService(mux, 'start')}
                          title="Iniciar"
                          className="rounded border border-emerald-500/30 bg-emerald-500/10 p-1.5 text-emerald-300 hover:bg-emerald-500/25"
                        >
                          <Play className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => handleService(mux, 'stop')}
                          title="Detener"
                          className="rounded border border-rose-500/30 bg-rose-500/10 p-1.5 text-rose-300 hover:bg-rose-500/25"
                        >
                          <Square className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => handleService(mux, 'restart')}
                          title="Reiniciar"
                          className="rounded border border-amber-500/30 bg-amber-500/10 p-1.5 text-amber-300 hover:bg-amber-500/25"
                        >
                          <RotateCw className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => openEdit(mux)}
                          title="Configurar / Editar .conf"
                          className="rounded border border-blue-500/30 bg-blue-500/10 p-1.5 text-blue-300 hover:bg-blue-500/25"
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => handleDelete(mux)}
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

      {/* Multiplex Visual & Raw Editor Modal */}
      {editorOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
          <form
            onSubmit={handleSave}
            className="flex max-h-[92vh] w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl"
          >
            {/* Modal Header */}
            <div className="flex items-center justify-between border-b border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
              <div className="flex items-center gap-3">
                <h3 className="text-sm font-bold text-white">
                  {editingId ? `Editar Múltiplex — ${form.instance_name}` : 'Nuevo Múltiplex MuMuDVB 2.1.0'}
                </h3>
                <div className="flex rounded-md border border-[#24324a] bg-[#0b101b] p-0.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() => handleSwitchTab('visual')}
                    className={`flex items-center gap-1 rounded px-2.5 py-1 font-medium ${
                      editorTab === 'visual' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    <Sliders className="h-3 w-3" /> Formulario Visual
                  </button>
                  <button
                    type="button"
                    onClick={() => handleSwitchTab('raw')}
                    className={`flex items-center gap-1 rounded px-2.5 py-1 font-medium ${
                      editorTab === 'raw' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    <Code2 className="h-3 w-3" /> Editor .conf Crudo
                  </button>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setEditorOpen(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="flex-1 overflow-y-auto p-5 text-xs">
              {editorTab === 'visual' ? (
                <div className="space-y-5">
                  {/* Section 1: Hardware & Tuning */}
                  <div>
                    <h4 className="mb-2.5 font-mono text-[11px] font-bold uppercase tracking-wider text-blue-400">
                      1. Sintonización y Hardware DVB
                    </h4>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                      <div className="sm:col-span-2">
                        <label className="mb-1 block text-[11px] text-slate-400">Nombre del Múltiplex</label>
                        <input
                          type="text"
                          value={form.name}
                          onChange={(e) => setForm({ ...form, name: e.target.value })}
                          className="noc-input"
                          placeholder="Tuner 0 - Nacionales CH31"
                          required
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">Instancia systemd</label>
                        <input
                          type="text"
                          value={form.instance_name}
                          onChange={(e) => setForm({ ...form, instance_name: e.target.value })}
                          className="noc-input font-mono"
                          placeholder="tuner0"
                          required
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">Estándar</label>
                        <select
                          value={form.delivery_system}
                          onChange={(e) => {
                            const ds = e.target.value;
                            setForm({
                              ...form,
                              delivery_system: ds,
                              tuner: ds === 'DVBS' || ds === 'DVBS2' ? 1 : 0,
                            });
                          }}
                          className="noc-select"
                        >
                          <option value="ISDBT">ISDBT (Perú/Latam)</option>
                          <option value="DVBT">DVBT</option>
                          <option value="DVBT2">DVBT2</option>
                          <option value="DVBS">DVBS</option>
                          <option value="DVBS2">DVBS2</option>
                          <option value="DVBC_ANNEX_A">DVBC_ANNEX_A</option>
                        </select>
                      </div>

                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">Card (adapterN)</label>
                        <input
                          type="number"
                          min={0}
                          max={63}
                          value={form.card}
                          onChange={(e) => {
                            const card = Number(e.target.value);
                            setForm({
                              ...form,
                              card,
                              instance_name: editingId ? form.instance_name : `tuner${card}`,
                              port_http: editingId ? form.port_http : 4240 + card,
                            });
                          }}
                          className="noc-input font-mono"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">Tuner (frontend)</label>
                        <select
                          value={form.tuner}
                          onChange={(e) => setForm({ ...form, tuner: Number(e.target.value) })}
                          className="noc-select font-mono"
                        >
                          <option value={0}>0 (Terrestre/Cable)</option>
                          <option value={1}>1 (Satélite TBS)</option>
                        </select>
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">
                          Frecuencia ({isSat ? 'MHz' : 'kHz'})
                        </label>
                        <input
                          type="number"
                          value={form.freq}
                          onChange={(e) => setForm({ ...form, freq: e.target.value })}
                          className="noc-input font-mono"
                          required
                        />
                      </div>
                      {!isSat && !isCable && (
                        <div>
                          <label className="mb-1 block text-[11px] text-slate-400">Ancho de Banda</label>
                          <select
                            value={form.bandwidth}
                            onChange={(e) => setForm({ ...form, bandwidth: e.target.value })}
                            className="noc-select font-mono"
                          >
                            <option value="6MHz">6MHz</option>
                            <option value="7MHz">7MHz</option>
                            <option value="8MHz">8MHz</option>
                            <option value="auto">auto</option>
                          </select>
                        </div>
                      )}
                      {(isSat || isCable) && (
                        <div>
                          <label className="mb-1 block text-[11px] text-slate-400">Symbol Rate (kS/s)</label>
                          <input
                            type="number"
                            value={form.srate}
                            onChange={(e) => setForm({ ...form, srate: e.target.value })}
                            className="noc-input font-mono"
                            placeholder="30000"
                          />
                        </div>
                      )}
                    </div>

                    {isSat && (
                      <div className="mt-3 grid grid-cols-1 gap-3 rounded-md border border-[#24324a] bg-[#0b101b] p-3 sm:grid-cols-4">
                        <div>
                          <label className="mb-1 block text-[11px] text-slate-400">Polaridad</label>
                          <select
                            value={form.pol}
                            onChange={(e) => setForm({ ...form, pol: e.target.value })}
                            className="noc-select"
                          >
                            <option value="h">Horizontal (h)</option>
                            <option value="v">Vertical (v)</option>
                            <option value="l">Left (l)</option>
                            <option value="r">Right (r)</option>
                          </select>
                        </div>
                        <div>
                          <label className="mb-1 block text-[11px] text-slate-400">Tipo LNB</label>
                          <select
                            value={form.lnb_type}
                            onChange={(e) => setForm({ ...form, lnb_type: e.target.value })}
                            className="noc-select"
                          >
                            <option value="universal">Universal (Ku)</option>
                            <option value="cband">Banda C (5150)</option>
                            <option value="standard">Standard</option>
                          </select>
                        </div>
                        <div>
                          <label className="mb-1 block text-[11px] text-slate-400">DiSEqC (sat_number)</label>
                          <select
                            value={form.diseqc_port}
                            onChange={(e) => setForm({ ...form, diseqc_port: e.target.value })}
                            className="noc-select"
                          >
                            <option value="">Ninguno</option>
                            <option value="1">1</option>
                            <option value="2">2</option>
                            <option value="3">3</option>
                            <option value="4">4</option>
                          </select>
                        </div>
                        <div>
                          <label className="mb-1 block text-[11px] text-slate-400">Modulación</label>
                          <input
                            type="text"
                            value={form.modulation}
                            onChange={(e) => setForm({ ...form, modulation: e.target.value })}
                            placeholder="PSK8 / QPSK"
                            className="noc-input font-mono"
                          />
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Section 2: Independent Output Protocol Switches */}
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    {/* Switch 1: HTTP Unicast (ON by default) */}
                    <div className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
                      <div className="flex items-center justify-between border-b border-[#1a2436] pb-2.5">
                        <div>
                          <h4 className="font-mono text-[11px] font-bold uppercase text-emerald-400">
                            2. Salida HTTP Unicast
                          </h4>
                          <p className="text-[10px] text-slate-500">
                            Streaming HTTP (/bysid) y API de monitoreo
                          </p>
                        </div>
                        <ToggleSwitch
                          checked={Boolean(form.unicast)}
                          onChange={(val) => setForm({ ...form, unicast: val })}
                          label={form.unicast ? 'ON' : 'OFF'}
                          color="emerald"
                        />
                      </div>

                      {form.unicast ? (
                        <div className="grid grid-cols-2 gap-2.5">
                          <div>
                            <label className="mb-1 block text-[11px] text-slate-400">Bind IP (ip_http)</label>
                            <input
                              type="text"
                              value={form.ip_http}
                              onChange={(e) => setForm({ ...form, ip_http: e.target.value })}
                              className="noc-input font-mono"
                            />
                          </div>
                          <div>
                            <label className="mb-1 block text-[11px] text-slate-400">Puerto (port_http)</label>
                            <input
                              type="number"
                              value={form.port_http}
                              onChange={(e) => setForm({ ...form, port_http: e.target.value })}
                              className="noc-input font-mono"
                            />
                          </div>
                        </div>
                      ) : (
                        <div className="rounded border border-slate-800 bg-[#080c14] px-3 py-2 font-mono text-[11px] text-slate-500">
                          Salida HTTP desactivada (<code className="text-slate-400">unicast=0</code>).
                        </div>
                      )}

                      <div className="pt-1">
                        <label className="mb-1 block text-[11px] text-slate-400">
                          Autoconfiguración / Filtro de SIDs
                        </label>
                        <div className="grid grid-cols-2 gap-2">
                          <select
                            value={form.autoconfiguration}
                            onChange={(e) => setForm({ ...form, autoconfiguration: e.target.value })}
                            className="noc-select"
                          >
                            <option value="full">autoconfiguration=full</option>
                            <option value="none">SIDs específicos</option>
                          </select>
                          <input
                            type="text"
                            value={form.selected_sids_text}
                            onChange={(e) => setForm({ ...form, selected_sids_text: e.target.value })}
                            placeholder="Ej: 59201 59202 (opcional)"
                            className="noc-input font-mono"
                          />
                        </div>
                      </div>
                    </div>

                    {/* Switch 2: UDP / Multicast (OFF by default) */}
                    <div className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
                      <div className="flex items-center justify-between border-b border-[#1a2436] pb-2.5">
                        <div>
                          <h4 className="font-mono text-[11px] font-bold uppercase text-cyan-400">
                            3. Salida UDP / Multicast
                          </h4>
                          <p className="text-[10px] text-slate-500">
                            UDP Push para XUI / Xtream UI / Flussonic
                          </p>
                        </div>
                        <ToggleSwitch
                          checked={Boolean(form.multicast_enabled)}
                          onChange={(val) => setForm({ ...form, multicast_enabled: val })}
                          label={form.multicast_enabled ? 'ON' : 'OFF'}
                          color="cyan"
                        />
                      </div>

                      {form.multicast_enabled ? (
                        <>
                          <div className="grid grid-cols-2 gap-2.5">
                            <div>
                              <label className="mb-1 block text-[11px] text-slate-400">
                                IP Destino (autoconf_ip4)
                              </label>
                              <input
                                type="text"
                                value={form.autoconf_ip4}
                                onChange={(e) => setForm({ ...form, autoconf_ip4: e.target.value })}
                                className="noc-input font-mono"
                                placeholder="239.100.%card.%number"
                              />
                            </div>
                            <div>
                              <label className="mb-1 block text-[11px] text-slate-400">
                                Puerto Base (autoconf_multicast_port)
                              </label>
                              <input
                                type="text"
                                value={form.autoconf_multicast_port}
                                onChange={(e) =>
                                  setForm({ ...form, autoconf_multicast_port: e.target.value })
                                }
                                className="noc-input font-mono"
                                placeholder="10000+%number"
                              />
                            </div>
                            <div>
                              <label className="mb-1 block text-[11px] text-slate-400">
                                TTL (multicast_ttl)
                              </label>
                              <input
                                type="number"
                                min={1}
                                max={255}
                                value={form.multicast_ttl}
                                onChange={(e) => setForm({ ...form, multicast_ttl: e.target.value })}
                                className="noc-input font-mono"
                              />
                            </div>
                            <div>
                              <label className="mb-1 block text-[11px] text-slate-400">
                                Interfaz (opcional)
                              </label>
                              <input
                                type="text"
                                value={form.multicast_iface4}
                                onChange={(e) =>
                                  setForm({ ...form, multicast_iface4: e.target.value })
                                }
                                placeholder="eth0 / ens18"
                                className="noc-input font-mono"
                              />
                            </div>
                          </div>
                          <label className="flex items-center gap-2 text-slate-300">
                            <input
                              type="checkbox"
                              checked={form.multicast_auto_join}
                              onChange={(e) =>
                                setForm({ ...form, multicast_auto_join: e.target.checked })
                              }
                            />
                            multicast_auto_join (recomendado OFF = 0 para UDP Push)
                          </label>
                        </>
                      ) : (
                        <div className="rounded border border-slate-800 bg-[#080c14] px-3 py-3 font-mono text-[11px] leading-relaxed text-slate-500">
                          Multicast y anuncios SAP desactivados por defecto:
                          <div className="mt-1 text-slate-400">
                            multicast_ipv4=0 • multicast_ipv6=0 • sap=0
                          </div>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Section 4: Performance & DVB Tables (TBS6508 Stable Profile) */}
                  <div className="rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
                    <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                      <h4 className="font-mono text-[11px] font-bold uppercase text-amber-400">
                        4. Estabilidad TBS6508, Buffers y Tablas DVB
                      </h4>
                      <span className="rounded bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] text-emerald-300">
                        Perfil 24/7: dvr_thread=0 • timeout_no_diff=60s
                      </span>
                    </div>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">
                          dvr_buffer_size
                        </label>
                        <input
                          type="number"
                          value={form.dvr_buffer_size}
                          onChange={(e) => setForm({ ...form, dvr_buffer_size: e.target.value })}
                          className="noc-input font-mono"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">
                          ring_buffer_default_size
                        </label>
                        <input
                          type="number"
                          value={form.ring_buffer_default_size}
                          onChange={(e) =>
                            setForm({ ...form, ring_buffer_default_size: e.target.value })
                          }
                          className="noc-input font-mono"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">
                          timeout_no_diff (seg)
                        </label>
                        <input
                          type="number"
                          min={10}
                          max={600}
                          value={form.timeout_no_diff}
                          onChange={(e) => setForm({ ...form, timeout_no_diff: e.target.value })}
                          className="noc-input font-mono"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">
                          Directivas Extra (opcional)
                        </label>
                        <input
                          type="text"
                          value={form.extra_directives}
                          onChange={(e) => setForm({ ...form, extra_directives: e.target.value })}
                          placeholder="ej. cam_support=0"
                          className="noc-input font-mono"
                        />
                      </div>
                    </div>

                    {form.dvr_thread && (
                      <div className="mt-3 max-w-xs">
                        <label className="mb-1 block text-[11px] text-amber-300">
                          dvr_thread_buffer_size (solo si dvr_thread=1)
                        </label>
                        <input
                          type="number"
                          value={form.dvr_thread_buffer_size}
                          onChange={(e) =>
                            setForm({ ...form, dvr_thread_buffer_size: e.target.value })
                          }
                          className="noc-input font-mono"
                        />
                      </div>
                    )}

                    <div className="mt-3 flex flex-wrap gap-4 text-slate-300">
                      {[
                        ['dvr_thread', 'dvr_thread (OFF recomendado TBS6508)'],
                        ['rewrite_pat', 'rewrite_pat=1'],
                        ['rewrite_pmt', 'rewrite_pmt=1'],
                        ['rewrite_sdt', 'rewrite_sdt=1'],
                        ['filter_transport_error', 'filter_transport_error'],
                        ['sap', 'sap (anuncios SAP)'],
                        ['sort_eit', 'sort_eit (habilita EPG EIT)'],
                        ['on_demand', 'on_demand (arranque solo con clientes)'],
                      ].map(([key, label]) => (
                        <label key={key} className="flex items-center gap-1.5 font-mono text-[11px]">
                          <input
                            type="checkbox"
                            checked={Boolean(form[key])}
                            onChange={(e) => setForm({ ...form, [key]: e.target.checked })}
                          />
                          {label}
                        </label>
                      ))}
                    </div>

                    {form.on_demand && (
                      <div className="mt-3 max-w-xs">
                        <label className="mb-1 block text-[11px] text-indigo-300">
                          Apagar tuner tras inactividad (segundos)
                        </label>
                        <input
                          type="number"
                          min={15}
                          max={3600}
                          value={form.on_demand_idle_seconds}
                          onChange={(e) =>
                            setForm({ ...form, on_demand_idle_seconds: e.target.value })
                          }
                          className="noc-input font-mono"
                        />
                      </div>
                    )}
                  </div>

                  {/* Section 5: Softcam / OSCam (scam_support + libdvbcsa) */}
                  <div className="rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
                    <div className="flex items-center justify-between">
                      <div>
                        <h4 className="font-mono text-[11px] font-bold uppercase text-purple-400">
                          5. Softcam / OSCam (Descifrado CA vía libdvbcsa)
                        </h4>
                        <p className="text-[10px] text-slate-500">
                          Habilita <code className="text-purple-300">scam_support=1</code> para descifrar canales codificados mediante OSCam dvbapi.
                        </p>
                      </div>
                      <ToggleSwitch
                        checked={Boolean(form.scam_support)}
                        onChange={(val) => setForm({ ...form, scam_support: val })}
                        label={form.scam_support ? 'ON' : 'OFF'}
                        color="emerald"
                      />
                    </div>

                    {form.scam_support && (
                      <div className="mt-3 space-y-3 border-t border-[#1a2436] pt-3">
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                          <div>
                            <label className="mb-1 block text-[11px] text-slate-400">
                              Perfil Softcam (OSCam)
                            </label>
                            <select
                              value={form.softcam_id || ''}
                              onChange={(e) => {
                                const id = e.target.value;
                                const found = softcams.find((s) => String(s.id) === id);
                                const isRemote =
                                  found &&
                                  found.protocol !== 'constcw' &&
                                  found.host &&
                                  !['127.0.0.1', 'localhost'].includes(found.host);
                                setForm({
                                  ...form,
                                  softcam_id: id,
                                  decsa_delay: isRemote ? 1000000 : form.decsa_delay,
                                  send_delay: isRemote ? 2000000 : form.send_delay,
                                });
                              }}
                              className="noc-select"
                            >
                              <option value="">Todos los Softcams activos</option>
                              {softcams.map((sc) => (
                                <option key={sc.id} value={String(sc.id)}>
                                  {sc.display_name} ({sc.protocol.toUpperCase()})
                                </option>
                              ))}
                            </select>
                          </div>
                          <div>
                            <label className="mb-1 block text-[11px] text-slate-400">
                              decsa_delay (µs)
                            </label>
                            <input
                              type="number"
                              value={form.decsa_delay}
                              onChange={(e) => setForm({ ...form, decsa_delay: e.target.value })}
                              className="noc-input font-mono"
                            />
                          </div>
                          <div>
                            <label className="mb-1 block text-[11px] text-slate-400">
                              send_delay (µs)
                            </label>
                            <input
                              type="number"
                              value={form.send_delay}
                              onChange={(e) => setForm({ ...form, send_delay: e.target.value })}
                              className="noc-input font-mono"
                            />
                          </div>
                        </div>
                        <label className="flex items-center gap-2 font-mono text-[11px] text-slate-300">
                          <input
                            type="checkbox"
                            checked={Boolean(form.dont_send_scrambled)}
                            onChange={(e) =>
                              setForm({ ...form, dont_send_scrambled: e.target.checked })
                            }
                          />
                          dont_send_scrambled=1 (descartar paquetes sin llave CW válida)
                        </label>
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                /* Raw .conf Editor Tab */
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#24324a] bg-[#0b101b] px-3 py-2">
                    <label className="flex items-center gap-2 text-xs font-medium text-slate-200">
                      <input
                        type="checkbox"
                        checked={form.raw_override}
                        onChange={(e) => {
                          const checked = e.target.checked;
                          setForm((prev) => ({
                            ...prev,
                            raw_override: checked,
                            raw_config: prev.raw_config || previewText,
                          }));
                        }}
                      />
                      Usar texto crudo personalizado (sobrescribe el generador visual)
                    </label>
                    <button
                      type="button"
                      onClick={() => refreshRawPreview({ ...form, raw_override: false })}
                      className="noc-btn-secondary text-[11px]"
                    >
                      Regenerar desde Formulario
                    </button>
                  </div>

                  <textarea
                    rows={18}
                    value={form.raw_override ? form.raw_config : previewText || form.raw_config}
                    onChange={(e) =>
                      setForm({ ...form, raw_override: true, raw_config: e.target.value })
                    }
                    className="w-full rounded-lg border border-[#24324a] bg-[#070a10] p-3 font-mono text-xs leading-relaxed text-emerald-300 focus:border-blue-500 focus:outline-none"
                    spellCheck={false}
                  />
                </div>
              )}
            </div>

            {/* Modal Footer */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={form.apply_and_restart}
                  onChange={(e) => setForm({ ...form, apply_and_restart: e.target.checked })}
                />
                Escribir <code className="text-sky-300">/etc/mumudvb/configs/{form.instance_name}.conf</code> y reiniciar servicio systemd
              </label>

              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setEditorOpen(false)}
                  className="noc-btn-secondary"
                >
                  Cancelar
                </button>
                <button type="submit" disabled={saving} className="noc-btn-primary">
                  <Save className="h-3.5 w-3.5" />
                  {saving ? 'Guardando...' : 'Guardar y Aplicar'}
                </button>
              </div>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
