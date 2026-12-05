import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Code2,
  Edit3,
  KeyRound,
  Play,
  Plus,
  RefreshCw,
  RotateCw,
  Save,
  Shield,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../api/client.js';
import StatusLed from './StatusLed.jsx';

const EMPTY_SOFTCAM = {
  display_name: '',
  protocol: 'newcamd',
  enabled: true,
  host: '',
  port: 10000,
  username: '',
  password: '',
  des_key: '0102030405060708091011121314',
  caid: '',
  ident: '',
  group_num: 1,
  fallback: false,
  reconnect_timeout: 20,
  constcw_entries: '',
  notes: '',
  apply_now: true,
};

export default function SoftcamView({ onNotify }) {
  const [service, setService] = useState(null);
  const [profiles, setProfiles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState(EMPTY_SOFTCAM);
  const [saving, setSaving] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewData, setPreviewData] = useState(null);

  const loadSoftcams = async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await api.listSoftcams();
      setService(data.service);
      setProfiles(data.profiles || []);
    } catch (err) {
      if (!silent) onNotify?.(err.message || 'Error cargando perfiles Softcam', 'error');
    } finally {
      if (!silent) setLoading(false);
    }
  };

  useEffect(() => {
    loadSoftcams(false);
    const timer = setInterval(() => loadSoftcams(true), 5000);
    return () => clearInterval(timer);
  }, []);

  const openCreate = () => {
    setEditingId(null);
    setForm({ ...EMPTY_SOFTCAM });
    setModalOpen(true);
  };

  const openEdit = (p) => {
    setEditingId(p.id);
    setForm({
      ...EMPTY_SOFTCAM,
      ...p,
      apply_now: true,
    });
    setModalOpen(true);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        ...form,
        port: Number(form.port || 10000),
        group_num: Number(form.group_num || 1),
        reconnect_timeout: Number(form.reconnect_timeout || 20),
      };
      if (editingId) {
        await api.updateSoftcam(editingId, payload);
        onNotify?.(`Softcam '${payload.display_name}' actualizado y aplicado en OSCam.`);
      } else {
        await api.createSoftcam(payload);
        onNotify?.(`Softcam '${payload.display_name}' creado y aplicado en OSCam.`);
      }
      setModalOpen(false);
      await loadSoftcams(false);
    } catch (err) {
      onNotify?.(err.message || 'Error guardando perfil Softcam', 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (p) => {
    if (!window.confirm(`¿Eliminar el perfil Softcam "${p.display_name}"?`)) return;
    try {
      await api.deleteSoftcam(p.id);
      onNotify?.(`Softcam '${p.display_name}' eliminado.`);
      await loadSoftcams(false);
    } catch (err) {
      onNotify?.(err.message, 'error');
    }
  };

  const handleServiceAction = async (action) => {
    try {
      const res = await api.softcamServiceAction(action);
      onNotify?.(res.message);
      await loadSoftcams(false);
    } catch (err) {
      onNotify?.(err.message || `Error ejecutando '${action}'`, 'error');
    }
  };

  const openPreview = async () => {
    try {
      const res = await api.previewSoftcamConfigs();
      setPreviewData(res);
      setPreviewOpen(true);
    } catch (err) {
      onNotify?.(err.message, 'error');
    }
  };

  const isConstCw = form.protocol === 'constcw';
  const isNewcamd = form.protocol === 'newcamd';

  return (
    <div className="space-y-4">
      {/* Header & Managed OSCam Engine Status */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
        <div className="flex items-center gap-2.5">
          <Shield className="h-4 w-4 text-purple-400" />
          <div>
            <h2 className="text-sm font-bold text-white">Softcam / CAM Gestionado (estilo Astra)</h2>
            <p className="text-xs text-slate-400">
              Administra lectores remotos <strong className="text-slate-200">Newcamd</strong>,{' '}
              <strong className="text-slate-200">CS378X / Camd35</strong> y{' '}
              <strong className="text-slate-200">ConstCW / BISS</strong> mediante el motor{' '}
              <code className="text-purple-300">openheadend-oscam.service</code> enlazado a MuMuDVB (<code className="text-sky-300">/tmp/camd.socket</code>).
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button onClick={openPreview} className="noc-btn-secondary">
            <Code2 className="h-3.5 w-3.5" /> Ver oscam.server
          </button>
          <button onClick={openCreate} className="noc-btn-primary">
            <Plus className="h-3.5 w-3.5" /> Nuevo Softcam
          </button>
        </div>
      </div>

      {/* OSCam Daemon Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#0e1420] px-4 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <StatusLed status={service?.status || 'inactive'} />
          <span className="font-mono text-[11px] text-slate-300">
            Motor OSCam: <strong className="text-white">{service?.unit || 'openheadend-oscam.service'}</strong>
          </span>
          {service && !service.binary_installed && (
            <span className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[11px] text-amber-200">
              <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
              Binario <code className="text-amber-100">oscam</code> no detectado — instale con{' '}
              <code className="text-white">sudo ./install.sh --with-oscam</code>
            </span>
          )}
          {service?.binary_installed && (
            <span className="font-mono text-[10px] text-emerald-400">{service.binary_path}</span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            onClick={() => handleServiceAction('start')}
            className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] text-emerald-300 hover:bg-emerald-500/20"
          >
            <Play className="h-3 w-3" /> Iniciar
          </button>
          <button
            onClick={() => handleServiceAction('stop')}
            className="inline-flex items-center gap-1 rounded border border-rose-500/30 bg-rose-500/10 px-2.5 py-1 text-[11px] text-rose-300 hover:bg-rose-500/20"
          >
            <Square className="h-3 w-3" /> Detener
          </button>
          <button
            onClick={() => handleServiceAction('restart')}
            className="inline-flex items-center gap-1 rounded border border-amber-500/30 bg-amber-500/10 px-2.5 py-1 text-[11px] text-amber-300 hover:bg-amber-500/20"
          >
            <RotateCw className="h-3 w-3" /> Reiniciar
          </button>
          <button onClick={() => loadSoftcams(false)} className="noc-btn-secondary py-1">
            <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Profiles Table */}
      <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#111827]">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#1f2a3d] bg-[#0e1420] font-mono text-[10px] uppercase text-slate-400">
                <th className="px-3 py-2.5">Estado en Vivo</th>
                <th className="px-3 py-2.5">Perfil / Protocolo</th>
                <th className="px-3 py-2.5">Servidor / Usuario</th>
                <th className="px-3 py-2.5">CAID / Grupo</th>
                <th className="px-3 py-2.5 text-right">ECM Latencia</th>
                <th className="px-3 py-2.5 text-right">OK / NOK</th>
                <th className="px-3 py-2.5 text-right">Acciones</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1a2436]">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-400">
                    Cargando perfiles Softcam...
                  </td>
                </tr>
              ) : profiles.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center">
                    <KeyRound className="mx-auto mb-2 h-7 w-7 text-slate-600" />
                    <p className="text-sm font-medium text-slate-300">
                      No hay perfiles Softcam configurados
                    </p>
                    <p className="mt-1 text-xs text-slate-500">
                      Agregue un servidor Newcamd / CS378X remoto o claves ConstCW/BISS para descifrar canales CA.
                    </p>
                  </td>
                </tr>
              ) : (
                profiles.map((p) => (
                  <tr key={p.id} className="hover:bg-[#162033]/70">
                    <td className="whitespace-nowrap px-3 py-2.5">
                      <StatusLed
                        status={
                          !p.enabled ? 'OFFLINE' : p.connected ? 'ON_AIR' : service?.status === 'active' ? 'TUNING' : 'OFFLINE'
                        }
                      />
                      <div className="mt-0.5 font-mono text-[10px] text-slate-500">{p.status_text}</div>
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-1.5 font-semibold text-white">
                        <span>{p.display_name}</span>
                        {p.fallback && (
                          <span className="rounded bg-amber-500/15 px-1.5 py-0.5 font-mono text-[9px] text-amber-300">
                            FALLBACK
                          </span>
                        )}
                      </div>
                      <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[10px]">
                        <span className="rounded border border-purple-500/30 bg-purple-500/15 px-1.5 py-0.5 uppercase text-purple-300">
                          {p.protocol}
                        </span>
                        <span className="text-slate-500">{p.name}</span>
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px]">
                      {p.protocol === 'constcw' ? (
                        <span className="text-cyan-300">constant.cw (local)</span>
                      ) : (
                        <>
                          <div className="text-slate-200">
                            {p.host}:{p.port}
                          </div>
                          <div className="text-[10px] text-slate-500">user: {p.username || '—'}</div>
                        </>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px]">
                      <div className="text-slate-200">{p.caid || p.current_caid || 'AUTO'}</div>
                      <div className="text-[10px] text-slate-500">Grupo {p.group_num}</div>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono tabular-nums">
                      {p.ecm_time_ms != null ? (
                        <span
                          className={
                            p.ecm_time_ms < 250
                              ? 'text-emerald-300'
                              : p.ecm_time_ms < 700
                              ? 'text-amber-300'
                              : 'text-rose-300'
                          }
                        >
                          {p.ecm_time_ms} ms
                        </span>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-[11px] tabular-nums">
                      <span className="text-emerald-300">{p.ecm_ok}</span>
                      <span className="text-slate-600"> / </span>
                      <span className={p.ecm_nok > 0 ? 'text-rose-400' : 'text-slate-500'}>
                        {p.ecm_nok}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          onClick={() => openEdit(p)}
                          title="Editar Softcam"
                          className="rounded border border-blue-500/30 bg-blue-500/10 p-1.5 text-blue-300 hover:bg-blue-500/25"
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => handleDelete(p)}
                          title="Eliminar Softcam"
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

      {/* Add/Edit Softcam Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
          <form
            onSubmit={handleSave}
            className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
              <h3 className="text-sm font-bold text-white">
                {editingId ? 'Editar Perfil Softcam' : 'Nuevo Perfil Softcam / CAM'}
              </h3>
              <button type="button" onClick={() => setModalOpen(false)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto p-5 text-xs">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-[11px] text-slate-400">Nombre Descriptivo</label>
                  <input
                    type="text"
                    value={form.display_name}
                    onChange={(e) => setForm({ ...form, display_name: e.target.value })}
                    placeholder="Newcamd Principal Sat"
                    className="noc-input"
                    required
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Protocolo</label>
                  <select
                    value={form.protocol}
                    onChange={(e) => setForm({ ...form, protocol: e.target.value })}
                    className="noc-select"
                  >
                    <option value="newcamd">Newcamd</option>
                    <option value="cs378x">CS378X (Camd35 TCP)</option>
                    <option value="camd35">Camd35 (UDP)</option>
                    <option value="constcw">ConstCW / BISS</option>
                  </select>
                </div>
              </div>

              {!isConstCw ? (
                <div className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <div className="sm:col-span-2">
                      <label className="mb-1 block text-[11px] text-slate-400">Host / IP Remota</label>
                      <input
                        type="text"
                        value={form.host}
                        onChange={(e) => setForm({ ...form, host: e.target.value })}
                        placeholder="192.168.1.50 o oscam.midominio.com"
                        className="noc-input font-mono"
                        required
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">Puerto</label>
                      <input
                        type="number"
                        min={1}
                        max={65535}
                        value={form.port}
                        onChange={(e) => setForm({ ...form, port: e.target.value })}
                        className="noc-input font-mono"
                        required
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">Usuario</label>
                      <input
                        type="text"
                        value={form.username}
                        onChange={(e) => setForm({ ...form, username: e.target.value })}
                        className="noc-input font-mono"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">Contraseña</label>
                      <input
                        type="password"
                        value={form.password}
                        onChange={(e) => setForm({ ...form, password: e.target.value })}
                        className="noc-input font-mono"
                      />
                    </div>
                  </div>

                  {isNewcamd && (
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">DES Key (28 hex)</label>
                      <input
                        type="text"
                        value={form.des_key}
                        onChange={(e) => setForm({ ...form, des_key: e.target.value })}
                        className="noc-input font-mono"
                      />
                    </div>
                  )}
                </div>
              ) : (
                <div className="rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
                  <label className="mb-1 block text-[11px] text-slate-400">
                    Entradas constant.cw / BISS (formato CAID:PROV:SID:PMT:PID::XX XX ...)
                  </label>
                  <textarea
                    rows={5}
                    value={form.constcw_entries}
                    onChange={(e) => setForm({ ...form, constcw_entries: e.target.value })}
                    placeholder="2600:000000:0001:0100:1FFF::11 22 33 66 44 55 66 FF 11 22 33 66 44 55 66 FF"
                    className="w-full rounded-md border border-[#24324a] bg-[#070a10] p-2.5 font-mono text-xs text-emerald-300"
                  />
                </div>
              )}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">CAID (opcional)</label>
                  <input
                    type="text"
                    value={form.caid}
                    onChange={(e) => setForm({ ...form, caid: e.target.value })}
                    placeholder="1802 / 0B00"
                    className="noc-input font-mono"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Ident (opcional)</label>
                  <input
                    type="text"
                    value={form.ident}
                    onChange={(e) => setForm({ ...form, ident: e.target.value })}
                    placeholder="1802:000000"
                    className="noc-input font-mono"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Grupo (1–64)</label>
                  <input
                    type="number"
                    min={1}
                    max={64}
                    value={form.group_num}
                    onChange={(e) => setForm({ ...form, group_num: e.target.value })}
                    className="noc-input font-mono"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Reconexión (s)</label>
                  <input
                    type="number"
                    min={5}
                    max={300}
                    value={form.reconnect_timeout}
                    onChange={(e) => setForm({ ...form, reconnect_timeout: e.target.value })}
                    className="noc-input font-mono"
                  />
                </div>
              </div>

              <div className="flex flex-wrap gap-5 pt-1 text-slate-300">
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={form.enabled}
                    onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
                  />
                  Habilitado
                </label>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={form.fallback}
                    onChange={(e) => setForm({ ...form, fallback: e.target.checked })}
                  />
                  Modo Fallback (respaldo si falla el lector primario)
                </label>
              </div>
            </div>

            <div className="flex justify-end gap-2 border-t border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
              <button type="button" onClick={() => setModalOpen(false)} className="noc-btn-secondary">
                Cancelar
              </button>
              <button type="submit" disabled={saving} className="noc-btn-primary">
                <Save className="h-3.5 w-3.5" />
                {saving ? 'Aplicando...' : 'Guardar y Aplicar OSCam'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Preview Generated OSCam Configs Modal */}
      {previewOpen && previewData && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
          <div className="flex max-h-[85vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl">
            <div className="flex items-center justify-between border-b border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
              <h3 className="text-sm font-bold text-white">Configuración OSCam Generada</h3>
              <button onClick={() => setPreviewOpen(false)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto p-5 font-mono text-[11px]">
              <div>
                <div className="mb-1 font-bold text-purple-300">/etc/openheadend/oscam/oscam.server</div>
                <pre className="overflow-auto rounded border border-[#1f2a3d] bg-[#070a10] p-3 text-emerald-300">
                  {previewData.oscam_server}
                </pre>
              </div>
              <div>
                <div className="mb-1 font-bold text-sky-300">/etc/openheadend/oscam/oscam.conf</div>
                <pre className="overflow-auto rounded border border-[#1f2a3d] bg-[#070a10] p-3 text-slate-300">
                  {previewData.oscam_conf}
                </pre>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
