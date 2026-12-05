import React, { useEffect, useState } from 'react';
import {
  Activity,
  Bell,
  CheckCircle2,
  Copy,
  RefreshCw,
  Save,
  Send,
  Trash2,
} from 'lucide-react';
import { api, copyToClipboard } from '../api/client.js';

const DEFAULT_SETTINGS = {
  enabled: false,
  telegram_enabled: false,
  telegram_bot_token: '',
  telegram_chat_id: '',
  webhook_enabled: false,
  webhook_url: '',
  min_cnr_db: 15.0,
  max_cc_errors: 10,
  cooldown_seconds: 300,
  alert_on_signal_loss: true,
  alert_on_low_cnr: true,
  alert_on_cc_spike: true,
  alert_on_watchdog_restart: true,
  alert_on_recovery: true,
};

function severityBadge(sev) {
  if (sev === 'critical') return 'border-rose-500/40 bg-rose-500/15 text-rose-300';
  if (sev === 'warning') return 'border-amber-500/40 bg-amber-500/15 text-amber-300';
  if (sev === 'recovery') return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300';
  return 'border-sky-500/40 bg-sky-500/15 text-sky-300';
}

export default function AlertsView({ telemetry, onNotify }) {
  const [form, setForm] = useState(DEFAULT_SETTINGS);
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);

  const serverIp = telemetry?.system?.server_ip || window.location.hostname;
  const port = window.location.port || '8000';
  const metricsUrl = `${window.location.protocol}//${serverIp}:${port}/metrics`;

  const loadAll = async () => {
    setLoading(true);
    try {
      const [cfg, evts] = await Promise.all([api.getAlertSettings(), api.listAlertEvents(100)]);
      setForm({ ...DEFAULT_SETTINGS, ...cfg });
      setEvents(evts || []);
    } catch (err) {
      onNotify?.(err.message || 'Error cargando alertas', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const saved = await api.updateAlertSettings({
        ...form,
        min_cnr_db: Number(form.min_cnr_db),
        max_cc_errors: Number(form.max_cc_errors),
        cooldown_seconds: Number(form.cooldown_seconds),
      });
      setForm(saved);
      onNotify?.('Configuración de alertas guardada.');
    } catch (err) {
      onNotify?.(err.message || 'Error guardando alertas', 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleSendTest = async () => {
    setTesting(true);
    try {
      const res = await api.sendTestAlert();
      const tg = res.delivery?.telegram;
      const wh = res.delivery?.webhook;
      const summary = [
        form.telegram_enabled ? `Telegram: ${tg?.ok ? 'OK' : tg?.detail}` : null,
        form.webhook_enabled ? `Webhook: ${wh?.ok ? 'OK' : wh?.detail}` : null,
      ]
        .filter(Boolean)
        .join(' | ');
      onNotify?.(summary || 'Alerta de prueba procesada.', tg?.ok || wh?.ok ? 'success' : 'warn');
      await loadAll();
    } catch (err) {
      onNotify?.(err.message || 'Error enviando alerta de prueba', 'error');
    } finally {
      setTesting(false);
    }
  };

  const handleClear = async () => {
    if (!window.confirm('¿Limpiar todo el historial de alertas?')) return;
    try {
      await api.clearAlertEvents();
      setEvents([]);
      onNotify?.('Historial de alertas limpiado.');
    } catch (err) {
      onNotify?.(err.message, 'error');
    }
  };

  const handleCopyMetricsUrl = async () => {
    const ok = await copyToClipboard(metricsUrl);
    onNotify?.(ok ? 'URL /metrics de Prometheus copiada.' : 'No se pudo copiar.', ok ? 'success' : 'error');
  };

  return (
    <div className="space-y-4">
      {/* Header & Prometheus /metrics integration */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
        <div className="flex items-center gap-2.5">
          <Bell className="h-4 w-4 text-amber-400" />
          <div>
            <h2 className="text-sm font-bold text-white">Alertas NOC y Telemetría Externa</h2>
            <p className="text-xs text-slate-400">
              Notificaciones en tiempo real por Telegram / Webhooks (Discord, Slack) y exportación{' '}
              <code className="text-emerald-300">/metrics</code> para Prometheus / Grafana / Zabbix.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 rounded-md border border-[#24324a] bg-[#0b101b] px-3 py-1.5 font-mono text-[11px]">
          <Activity className="h-3.5 w-3.5 text-emerald-400" />
          <span className="text-slate-400">Prometheus:</span>
          <code className="text-sky-300">{metricsUrl}</code>
          <button onClick={handleCopyMetricsUrl} className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white">
            <Copy className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Config Form */}
      <form onSubmit={handleSave} className="rounded-lg border border-[#1f2a3d] bg-[#111827] p-4 text-xs">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-[#1f2a3d] pb-3">
          <label className="flex items-center gap-2.5 text-sm font-semibold text-white">
            <input
              type="checkbox"
              checked={form.enabled}
              onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
              className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-blue-500"
            />
            Activar Motor de Alertas Automáticas
          </label>

          <div className="flex items-center gap-2">
            <button type="button" onClick={handleSendTest} disabled={testing} className="noc-btn-secondary">
              <Send className="h-3.5 w-3.5" />
              {testing ? 'Enviando...' : 'Enviar Prueba'}
            </button>
            <button type="submit" disabled={saving} className="noc-btn-primary">
              <Save className="h-3.5 w-3.5" />
              {saving ? 'Guardando...' : 'Guardar Configuración'}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {/* Telegram */}
          <div className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
            <label className="flex items-center justify-between font-mono text-[11px] font-bold uppercase text-sky-400">
              <span>1. Bot de Telegram</span>
              <input
                type="checkbox"
                checked={form.telegram_enabled}
                onChange={(e) => setForm({ ...form, telegram_enabled: e.target.checked })}
              />
            </label>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Bot Token (@BotFather)</label>
                <input
                  type="password"
                  value={form.telegram_bot_token}
                  onChange={(e) => setForm({ ...form, telegram_bot_token: e.target.value })}
                  placeholder="123456789:ABCdef..."
                  className="noc-input font-mono"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Chat ID / Grupo</label>
                <input
                  type="text"
                  value={form.telegram_chat_id}
                  onChange={(e) => setForm({ ...form, telegram_chat_id: e.target.value })}
                  placeholder="-1001234567890"
                  className="noc-input font-mono"
                />
              </div>
            </div>
          </div>

          {/* Webhook */}
          <div className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
            <label className="flex items-center justify-between font-mono text-[11px] font-bold uppercase text-cyan-400">
              <span>2. Webhook HTTP (Discord / Slack / NOC)</span>
              <input
                type="checkbox"
                checked={form.webhook_enabled}
                onChange={(e) => setForm({ ...form, webhook_enabled: e.target.checked })}
              />
            </label>
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">URL del Webhook (POST JSON)</label>
              <input
                type="url"
                value={form.webhook_url}
                onChange={(e) => setForm({ ...form, webhook_url: e.target.value })}
                placeholder="https://discord.com/api/webhooks/..."
                className="noc-input font-mono"
              />
            </div>
          </div>
        </div>

        {/* Thresholds & Events */}
        <div className="mt-4 rounded-lg border border-[#1f2a3d] bg-[#0d1320] p-3.5">
          <h4 className="mb-3 font-mono text-[11px] font-bold uppercase text-amber-400">
            3. Umbrales y Reglas de Disparo
          </h4>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">C/N mínimo (dB)</label>
              <input
                type="number"
                step="0.5"
                value={form.min_cnr_db}
                onChange={(e) => setForm({ ...form, min_cnr_db: e.target.value })}
                className="noc-input font-mono"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">Umbral pico errores CC</label>
              <input
                type="number"
                min={1}
                value={form.max_cc_errors}
                onChange={(e) => setForm({ ...form, max_cc_errors: e.target.value })}
                className="noc-input font-mono"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">Cooldown anti-spam (seg)</label>
              <input
                type="number"
                min={15}
                value={form.cooldown_seconds}
                onChange={(e) => setForm({ ...form, cooldown_seconds: e.target.value })}
                className="noc-input font-mono"
              />
            </div>
          </div>

          <div className="mt-3 flex flex-wrap gap-4 text-slate-300">
            {[
              ['alert_on_signal_loss', 'Caída de señal / NO LOCK'],
              ['alert_on_low_cnr', 'C/N debajo del mínimo'],
              ['alert_on_cc_spike', 'Pico de errores CC'],
              ['alert_on_watchdog_restart', 'Reinicio automático Watchdog'],
              ['alert_on_recovery', 'Aviso de recuperación'],
            ].map(([key, label]) => (
              <label key={key} className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={Boolean(form[key])}
                  onChange={(e) => setForm({ ...form, [key]: e.target.checked })}
                />
                {label}
              </label>
            ))}
          </div>
        </div>
      </form>

      {/* Alert History Table */}
      <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#111827]">
        <div className="flex items-center justify-between border-b border-[#1f2a3d] bg-[#0e1420] px-4 py-2.5">
          <span className="font-mono text-xs font-bold text-slate-200">
            Historial de Alertas ({events.length})
          </span>
          <div className="flex gap-2">
            <button onClick={loadAll} className="noc-btn-secondary py-1 text-[11px]">
              <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} /> Refrescar
            </button>
            <button onClick={handleClear} className="noc-btn-danger py-1 text-[11px]">
              <Trash2 className="h-3 w-3" /> Limpiar
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#1f2a3d] bg-[#0c1220] font-mono text-[10px] uppercase text-slate-500">
                <th className="px-3 py-2">Fecha</th>
                <th className="px-3 py-2">Severidad</th>
                <th className="px-3 py-2">Instancia</th>
                <th className="px-3 py-2">Evento / Detalle</th>
                <th className="px-3 py-2 text-right">Entregas</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1a2436]">
              {events.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-slate-500">
                    Sin alertas registradas todavía.
                  </td>
                </tr>
              ) : (
                events.map((ev) => (
                  <tr key={ev.id} className="hover:bg-[#162033]/60">
                    <td className="whitespace-nowrap px-3 py-2 font-mono text-[10px] text-slate-400">
                      {new Date(ev.created_at).toLocaleString()}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2">
                      <span
                        className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${severityBadge(
                          ev.severity
                        )}`}
                      >
                        {ev.severity}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 font-mono text-sky-300">
                      {ev.instance_name || 'system'}
                    </td>
                    <td className="px-3 py-2">
                      <div className="font-semibold text-slate-200">{ev.title}</div>
                      <div className="whitespace-pre-line text-[11px] text-slate-400">{ev.message}</div>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-right font-mono text-[10px]">
                      <div className="inline-flex gap-1.5">
                        {ev.delivered_telegram && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-sky-500/15 px-1.5 py-0.5 text-sky-300">
                            <CheckCircle2 className="h-3 w-3" /> TG
                          </span>
                        )}
                        {ev.delivered_webhook && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-cyan-500/15 px-1.5 py-0.5 text-cyan-300">
                            <CheckCircle2 className="h-3 w-3" /> WH
                          </span>
                        )}
                        {!ev.delivered_telegram && !ev.delivered_webhook && (
                          <span className="text-slate-500">Local</span>
                        )}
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
