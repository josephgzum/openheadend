import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Code2,
  Cpu,
  Link2,
  Lock,
  Play,
  Power,
  RefreshCw,
  RotateCw,
  Save,
  Square,
  AlertTriangle,
  X,
} from 'lucide-react';
import { api } from '../api/client.js';
import StatusLed from './StatusLed.jsx';

const STANDARDS = ['ISDBT', 'DVBT', 'DVBT2', 'DVBS', 'DVBS2', 'DVBC_ANNEX_A'];

export default function AdaptersView({ onNotify }) {
  const [adapters, setAdapters] = useState([]);
  const [loading, setLoading] = useState(true);
  const [detecting, setDetecting] = useState(false);
  const [edits, setEdits] = useState({});
  const [busyAction, setBusyAction] = useState('');
  const [udevModal, setUdevModal] = useState(null);
  const [applyingUdev, setApplyingUdev] = useState(false);

  const loadAdapters = async (refresh = false) => {
    try {
      const data = await api.listAdapters(refresh);
      setAdapters(data);
      const nextEdits = {};
      data.forEach((a) => {
        nextEdits[a.adapter_num] = {
          alias: a.alias,
          active_standard: a.active_standard,
          active_frontend: a.active_frontend,
          pinned_adapter_num: a.pinned_adapter_num ?? a.adapter_num,
          persist_sat_symlinks: Boolean(a.persist_sat_symlinks),
          mac_address: a.mac_address || '',
        };
      });
      setEdits(nextEdits);
    } catch (err) {
      onNotify?.(err.message || 'Error cargando adaptadores DVB', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAdapters(false);
  }, []);

  const handleDetect = async () => {
    setDetecting(true);
    try {
      const data = await api.detectAdapters();
      setAdapters(data);
      const nextEdits = {};
      data.forEach((a) => {
        nextEdits[a.adapter_num] = {
          alias: a.alias,
          active_standard: a.active_standard,
          active_frontend: a.active_frontend,
          pinned_adapter_num: a.pinned_adapter_num ?? a.adapter_num,
          persist_sat_symlinks: Boolean(a.persist_sat_symlinks),
          mac_address: a.mac_address || '',
        };
      });
      setEdits(nextEdits);
      onNotify?.(`Detección completada: ${data.length} adaptadores DVB encontrados.`);
    } catch (err) {
      onNotify?.(err.message || 'Error ejecutando detección de hardware', 'error');
    } finally {
      setDetecting(false);
    }
  };

  const handlePreviewUdev = async () => {
    try {
      const data = await api.previewUdevRules();
      setUdevModal(data);
    } catch (err) {
      onNotify?.(err.message || 'Error generando vista previa udev', 'error');
    }
  };

  const handleApplyUdev = async () => {
    setApplyingUdev(true);
    try {
      const res = await api.applyUdevRules();
      onNotify?.(res.message || 'Reglas udev y modprobe aplicadas correctamente.');
      setUdevModal(null);
    } catch (err) {
      onNotify?.(err.message || 'Error aplicando reglas udev', 'error');
    } finally {
      setApplyingUdev(false);
    }
  };

  const handleSave = async (adapterNum) => {
    setBusyAction(`save-${adapterNum}`);
    try {
      const curr = edits[adapterNum] || {};
      await api.updateAdapter(adapterNum, {
        ...curr,
        pinned_adapter_num:
          curr.pinned_adapter_num !== '' && curr.pinned_adapter_num !== undefined
            ? Number(curr.pinned_adapter_num)
            : adapterNum,
      });
      onNotify?.(`Configuración de adapter${adapterNum} guardada.`);
      await loadAdapters(false);
    } catch (err) {
      onNotify?.(err.message || 'Error guardando adaptador', 'error');
    } finally {
      setBusyAction('');
    }
  };

  const handleSatSymlinks = async (adapterNum) => {
    setBusyAction(`sym-${adapterNum}`);
    try {
      const res = await api.createSatSymlinks(adapterNum);
      onNotify?.(res.message || 'Enlaces simbólicos creados.');
      await loadAdapters(false);
    } catch (err) {
      onNotify?.(err.message || 'Error creando enlaces simbólicos', 'error');
    } finally {
      setBusyAction('');
    }
  };

  const handleService = async (adapterNum, action) => {
    setBusyAction(`svc-${adapterNum}-${action}`);
    try {
      const res = await api.adapterServiceAction(adapterNum, action);
      onNotify?.(res.message || `Acción '${action}' ejecutada.`);
      await loadAdapters(false);
    } catch (err) {
      onNotify?.(err.message || `Error ejecutando '${action}'`, 'error');
    } finally {
      setBusyAction('');
    }
  };

  const updateField = (adapterNum, field, value) => {
    setEdits((prev) => {
      const curr = prev[adapterNum] || {};
      const updated = { ...curr, [field]: value };
      if (field === 'active_standard') {
        const adp = adapters.find((a) => a.adapter_num === adapterNum);
        if (adp?.has_frontend1) {
          updated.active_frontend = value === 'DVBS' || value === 'DVBS2' ? 1 : 0;
        }
      }
      return { ...prev, [adapterNum]: updated };
    });
  };

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
        <div>
          <h2 className="text-sm font-bold text-white">Adaptadores Físicos DVB (Hardware)</h2>
          <p className="text-xs text-slate-400">
            Detección automática mediante <code className="text-sky-300">mumudvb -l</code>,{' '}
            <code className="text-sky-300">/dev/dvb/adapter*</code> y{' '}
            <code className="text-sky-300">dvb-fe-tool</code> (TBS6508 Octa Tuner compatible).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={handlePreviewUdev} className="noc-btn-secondary">
            <Code2 className="h-3.5 w-3.5" /> Ver Reglas udev
          </button>
          <button onClick={handleApplyUdev} disabled={applyingUdev} className="noc-btn-secondary border-emerald-500/30 text-emerald-300">
            <Lock className="h-3.5 w-3.5" />
            {applyingUdev ? 'Aplicando...' : 'Aplicar Anclaje udev'}
          </button>
          <button onClick={handleDetect} disabled={detecting} className="noc-btn-primary">
            <RefreshCw className={`h-3.5 w-3.5 ${detecting ? 'animate-spin' : ''}`} />
            {detecting ? 'Escaneando bus DVB...' : 'Redetectar Hardware'}
          </button>
        </div>
      </div>

      {loading ? (
        <div className="rounded-lg border border-[#1f2a3d] bg-[#111827] p-10 text-center text-xs text-slate-400">
          Cargando adaptadores DVB...
        </div>
      ) : adapters.length === 0 ? (
        <div className="rounded-lg border border-[#1f2a3d] bg-[#111827] p-10 text-center">
          <Cpu className="mx-auto mb-2 h-8 w-8 text-slate-600" />
          <p className="text-sm font-medium text-slate-200">
            No se detectaron tarjetas sintonizadoras en <code className="text-sky-300">/dev/dvb/</code>
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Verifique que los drivers TBS / DVB estén cargados (<code className="text-slate-400">ls -la /dev/dvb</code>) y pulse Redetectar Hardware.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {adapters.map((adp) => {
            const form = edits[adp.adapter_num] || {
              alias: adp.alias,
              active_standard: adp.active_standard,
              active_frontend: adp.active_frontend,
            };
            const isSatSelected = form.active_frontend === 1 || form.active_standard === 'DVBS' || form.active_standard === 'DVBS2';

            return (
              <div
                key={adp.adapter_num}
                className="flex flex-col justify-between rounded-lg border border-[#1f2a3d] bg-[#111827] p-4 shadow"
              >
                <div>
                  {/* Card Top */}
                  <div className="flex items-start justify-between gap-3 border-b border-[#1f2a3d] pb-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-blue-600/20 px-2 py-0.5 font-mono text-xs font-bold text-blue-300">
                          adapter{adp.adapter_num}
                        </span>
                        <StatusLed status={adp.service_status} />
                        {adp.busy && (
                          <span className="rounded bg-amber-500/15 px-1.5 py-0.5 font-mono text-[10px] text-amber-300">
                            BUSY (PID {adp.busy_pids.join(',')})
                          </span>
                        )}
                      </div>
                      <p className="mt-1.5 truncate text-xs font-medium text-slate-200">
                        {adp.hardware_name}
                      </p>
                      <div className="mt-1 space-y-0.5 font-mono text-[10px] text-slate-400">
                        <p>fe0 (Terr/Cable): {adp.frontend0_name || 'Disponible'}</p>
                        {adp.has_frontend1 && (
                          <p className="text-cyan-300">
                            fe1 (Satélite): {adp.frontend1_name || 'Disponible'}
                          </p>
                        )}
                      </div>
                    </div>

                    <div className="text-right font-mono text-[10px] text-slate-400">
                      <div>Unidad systemd</div>
                      <div className="text-slate-200">mumudvb@{adp.service_instance}</div>
                      {adp.multiplex_name && (
                        <div className="mt-1 text-emerald-400">{adp.multiplex_name}</div>
                      )}
                    </div>
                  </div>

                  {/* Supported Standards Pills */}
                  <div className="mt-3 flex flex-wrap gap-1">
                    {(adp.supported_standards || []).map((std) => (
                      <span
                        key={std}
                        className="rounded border border-[#24324a] bg-[#0b101b] px-1.5 py-0.5 font-mono text-[10px] text-slate-300"
                      >
                        {std}
                      </span>
                    ))}
                  </div>

                  {/* Persistent Hardware Identity (sysfs PCI / USB / Driver / MAC) */}
                  <div className="mt-2.5 flex flex-wrap items-center gap-2 rounded border border-[#1a2436] bg-[#090e18] px-2.5 py-1.5 font-mono text-[10px] text-slate-400">
                    <span>
                      Driver: <strong className="text-sky-300">{adp.driver_name || 'desconocido'}</strong>
                    </span>
                    {adp.pci_slot && (
                      <span>
                        • PCI: <strong className="text-slate-200">{adp.pci_slot}</strong>
                      </span>
                    )}
                    {adp.usb_serial && (
                      <span>
                        • USB: <strong className="text-slate-200">{adp.usb_serial}</strong>
                      </span>
                    )}
                    {adp.vendor_device && (
                      <span>
                        • ID: <strong className="text-slate-300">{adp.vendor_device}</strong>
                      </span>
                    )}
                  </div>

                  {/* Form Controls */}
                  <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <div className="sm:col-span-2">
                      <label className="mb-1 block text-[11px] font-medium text-slate-400">
                        Alias Descriptivo
                      </label>
                      <input
                        type="text"
                        value={form.alias}
                        onChange={(e) => updateField(adp.adapter_num, 'alias', e.target.value)}
                        placeholder={`Tuner ${adp.adapter_num} - Nacionales CH31`}
                        className="noc-input text-xs"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] font-medium text-slate-400">
                        Estándar Activo
                      </label>
                      <select
                        value={form.active_standard}
                        onChange={(e) =>
                          updateField(adp.adapter_num, 'active_standard', e.target.value)
                        }
                        className="noc-select text-xs"
                      >
                        {STANDARDS.map((s) => (
                          <option key={s} value={s}>
                            {s}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {/* Persistent Pinning Controls */}
                  <div className="mt-2.5 grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <div>
                      <label className="mb-1 block text-[10px] font-medium text-slate-400">
                        Anclar como adapter#
                      </label>
                      <input
                        type="number"
                        min={0}
                        max={63}
                        value={form.pinned_adapter_num ?? adp.adapter_num}
                        onChange={(e) =>
                          updateField(adp.adapter_num, 'pinned_adapter_num', e.target.value)
                        }
                        className="noc-input font-mono text-xs"
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="mb-1 block text-[10px] font-medium text-slate-400">
                        MAC Física (opcional para /dev/dvb/by-mac)
                      </label>
                      <input
                        type="text"
                        value={form.mac_address || ''}
                        onChange={(e) => updateField(adp.adapter_num, 'mac_address', e.target.value)}
                        placeholder="00:22:ab:90:12:34"
                        className="noc-input font-mono text-xs"
                      />
                    </div>
                  </div>

                  {/* TBS Satellite Frontend1 Symlink Helper */}
                  {adp.has_frontend1 && (
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#24324a] bg-[#0c1220] px-3 py-2 text-xs">
                      <div className="flex items-center gap-2">
                        {adp.sat_symlinks_ready ? (
                          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                        ) : (
                          <AlertTriangle className="h-4 w-4 text-amber-400" />
                        )}
                        <div>
                          <p className="font-medium text-slate-200">
                            Enlaces Satélite TBS (<code className="text-cyan-300">demux1/dvr1/net1</code>)
                          </p>
                          <p className="text-[10px] text-slate-400">
                            {adp.sat_symlinks_ready
                              ? 'Enlaces listos para sintonización en frontend1 (DVB-S/S2).'
                              : isSatSelected
                              ? 'Requerido para usar frontend1 en modo DVB-S/S2.'
                              : 'Disponible para habilitar modo satélite en esta tarjeta.'}
                          </p>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <label className="flex items-center gap-1.5 font-mono text-[10px] text-slate-300">
                          <input
                            type="checkbox"
                            checked={Boolean(form.persist_sat_symlinks)}
                            onChange={(e) =>
                              updateField(adp.adapter_num, 'persist_sat_symlinks', e.target.checked)
                            }
                          />
                          Auto al boot (udev)
                        </label>
                        <button
                          onClick={() => handleSatSymlinks(adp.adapter_num)}
                          disabled={busyAction === `sym-${adp.adapter_num}`}
                          className="noc-btn-secondary text-[11px]"
                        >
                          <Link2 className="h-3.5 w-3.5 text-cyan-400" />
                          {adp.sat_symlinks_ready ? 'Recrear Enlaces' : 'Crear Enlaces 1-Click'}
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                {/* Footer Actions: Save + Systemd */}
                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#1f2a3d] pt-3">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      onClick={() => handleService(adp.adapter_num, 'start')}
                      disabled={Boolean(busyAction)}
                      className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-300 transition hover:bg-emerald-500/20"
                    >
                      <Play className="h-3 w-3" /> Iniciar
                    </button>
                    <button
                      onClick={() => handleService(adp.adapter_num, 'stop')}
                      disabled={Boolean(busyAction)}
                      className="inline-flex items-center gap-1 rounded border border-rose-500/30 bg-rose-500/10 px-2.5 py-1 text-[11px] font-medium text-rose-300 transition hover:bg-rose-500/20"
                    >
                      <Square className="h-3 w-3" /> Detener
                    </button>
                    <button
                      onClick={() => handleService(adp.adapter_num, 'restart')}
                      disabled={Boolean(busyAction)}
                      className="inline-flex items-center gap-1 rounded border border-amber-500/30 bg-amber-500/10 px-2.5 py-1 text-[11px] font-medium text-amber-300 transition hover:bg-amber-500/20"
                    >
                      <RotateCw className="h-3 w-3" /> Reiniciar
                    </button>
                    <button
                      onClick={() =>
                        handleService(adp.adapter_num, adp.enabled_on_boot ? 'disable' : 'enable')
                      }
                      disabled={Boolean(busyAction)}
                      className={`inline-flex items-center gap-1 rounded border px-2.5 py-1 text-[11px] font-medium transition ${
                        adp.enabled_on_boot
                          ? 'border-blue-500/40 bg-blue-500/15 text-blue-300 hover:bg-blue-500/25'
                          : 'border-[#2a3954] bg-[#162033] text-slate-400 hover:text-slate-200'
                      }`}
                      title="Habilitar/Deshabilitar inicio automático con systemd"
                    >
                      <Power className="h-3 w-3" />
                      {adp.enabled_on_boot ? 'Boot: ON' : 'Boot: OFF'}
                    </button>
                  </div>

                  <button
                    onClick={() => handleSave(adp.adapter_num)}
                    disabled={busyAction === `save-${adp.adapter_num}`}
                    className="noc-btn-primary"
                  >
                    <Save className="h-3.5 w-3.5" />
                    Guardar
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* udev & modprobe.d Persistence Preview Modal */}
      {udevModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
          <div className="flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl">
            <div className="flex items-center justify-between border-b border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
              <h3 className="text-sm font-bold text-white">
                Anclaje Permanente de Adaptadores DVB (udev + modprobe.d)
              </h3>
              <button onClick={() => setUdevModal(null)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto p-5 font-mono text-[11px]">
              <div>
                <div className="mb-1 font-bold text-emerald-300">{udevModal.modprobe_path}</div>
                <pre className="overflow-auto rounded border border-[#1f2a3d] bg-[#070a10] p-3 text-emerald-300">
                  {udevModal.modprobe_conf}
                </pre>
              </div>
              <div>
                <div className="mb-1 font-bold text-sky-300">{udevModal.udev_path}</div>
                <pre className="overflow-auto rounded border border-[#1f2a3d] bg-[#070a10] p-3 text-slate-300">
                  {udevModal.udev_rules}
                </pre>
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t border-[#1f2a3d] bg-[#0e1420] px-5 py-3">
              <button onClick={() => setUdevModal(null)} className="noc-btn-secondary">
                Cerrar
              </button>
              <button onClick={handleApplyUdev} disabled={applyingUdev} className="noc-btn-primary">
                <Lock className="h-3.5 w-3.5" />
                {applyingUdev ? 'Aplicando...' : 'Escribir Archivos y Recargar udev'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
