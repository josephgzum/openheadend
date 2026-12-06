import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Copy,
  Edit3,
  KeyRound,
  Lock,
  Plus,
  RefreshCw,
  RotateCw,
  Save,
  Shield,
  Sparkles,
  Trash2,
  Unlock,
  UserPlus,
  Users,
  UserX,
  Webhook,
  X,
} from 'lucide-react';
import { api, copyToClipboard } from '../api/client.js';

function formatDuration(sec) {
  const s = Number(sec || 0);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h > 0) return `${h}h ${m}m ${r}s`;
  if (m > 0) return `${m}m ${r}s`;
  return `${r}s`;
}

const EMPTY_CLIENT = {
  username: '',
  password: '',
  enabled: true,
  max_connections: 2,
  allowed_ips_text: '',
  notes: '',
};

export default function UsersSessionsView({ currentUser, onNotify }) {
  const [subTab, setSubTab] = useState('sessions'); // sessions | clients | panel_users
  const [sessionsData, setSessionsData] = useState({ total: 0, total_mb_sent: 0, sessions: [] });
  const [clients, setClients] = useState([]);
  const [panelUsers, setPanelUsers] = useState([]);
  const [secCfg, setSecCfg] = useState({
    token_enabled: false,
    token: '',
    ip_whitelist_enabled: false,
    ip_whitelist: [],
    client_accounts_enabled: false,
    session_webhook_url: '',
  });
  const [loading, setLoading] = useState(true);

  // Client Modal
  const [clientModal, setClientModal] = useState(false);
  const [editingClientId, setEditingClientId] = useState(null);
  const [clientForm, setClientForm] = useState(EMPTY_CLIENT);

  // Panel User Modal
  const [userModal, setUserModal] = useState(false);
  const [newUser, setNewUser] = useState({ username: '', password: '', role: 'operator' });

  // HTTPS / TLS State
  const [tlsStatus, setTlsStatus] = useState(null);
  const [tlsForm, setTlsForm] = useState({
    enabled: false,
    mode: 'paths', // 'paths' | 'pem'
    cert_path: '',
    key_path: '',
    cert_pem: '',
    key_pem: '',
  });
  const [selfSignedForm, setSelfSignedForm] = useState({
    common_name: '',
    extra_sans: '',
    days: 3650,
    enable_now: true,
  });
  const [tlsBusy, setTlsBusy] = useState(false);
  const [restartBanner, setRestartBanner] = useState(null);

  const loadSessions = async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await api.listSessions();
      setSessionsData(data);
    } catch (err) {
      if (!silent) onNotify?.(err.message || 'Error cargando sesiones', 'error');
    } finally {
      if (!silent) setLoading(false);
    }
  };

  const loadClientsAndSettings = async () => {
    try {
      const [cl, sec] = await Promise.all([api.listIptvClients(), api.getHttpPlaySettings()]);
      setClients(cl || []);
      setSecCfg(sec);
    } catch (err) {
      onNotify?.(err.message || 'Error cargando clientes IPTV', 'error');
    }
  };

  const loadPanelUsers = async () => {
    if (currentUser?.role !== 'admin') return;
    try {
      const users = await api.listUsers();
      setPanelUsers(users || []);
    } catch {
      // non-admin cannot list users
    }
  };

  const loadTlsStatus = async () => {
    try {
      const st = await api.getTlsStatus();
      setTlsStatus(st);
      setTlsForm((prev) => ({
        ...prev,
        enabled: Boolean(st.enabled),
        cert_path: st.cert_path || '',
        key_path: st.key_path || '',
      }));
      setSelfSignedForm((prev) => ({
        ...prev,
        common_name: prev.common_name || st.server_ip || '',
      }));
    } catch {
      // ignore if endpoint unavailable
    }
  };

  useEffect(() => {
    loadSessions(false);
    loadClientsAndSettings();
    loadPanelUsers();
    loadTlsStatus();
    const timer = setInterval(() => loadSessions(true), 3000);
    return () => clearInterval(timer);
  }, []);

  const handleKick = async (sess) => {
    try {
      await api.kickSession(sess.session_id);
      onNotify?.(`Sesión de ${sess.client_ip} (${sess.channel_name}) desconectada.`);
      await loadSessions(true);
    } catch (err) {
      onNotify?.(err.message || 'Error desconectando sesión', 'error');
    }
  };

  const handleSaveSessionPolicy = async (nextSec) => {
    try {
      const saved = await api.updateHttpPlaySettings(nextSec);
      setSecCfg(saved);
      onNotify?.('Configuración de sesiones y clientes guardada.');
    } catch (err) {
      onNotify?.(err.message || 'Error guardando configuración', 'error');
    }
  };

  const openCreateClient = () => {
    setEditingClientId(null);
    setClientForm({ ...EMPTY_CLIENT });
    setClientModal(true);
  };

  const openEditClient = (cl) => {
    setEditingClientId(cl.id);
    setClientForm({
      username: cl.username,
      password: cl.password,
      enabled: Boolean(cl.enabled),
      max_connections: cl.max_connections,
      allowed_ips_text: (cl.allowed_ips || []).join('\n'),
      notes: cl.notes || '',
    });
    setClientModal(true);
  };

  const handleSaveClient = async (e) => {
    e.preventDefault();
    const allowed_ips = String(clientForm.allowed_ips_text || '')
      .split(/[\n,;]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    try {
      if (editingClientId) {
        await api.updateIptvClient(editingClientId, {
          password: clientForm.password,
          enabled: Boolean(clientForm.enabled),
          max_connections: Number(clientForm.max_connections || 2),
          allowed_ips,
          notes: clientForm.notes,
        });
        onNotify?.(`Cuenta IPTV '${clientForm.username}' actualizada.`);
      } else {
        await api.createIptvClient({
          username: clientForm.username.trim(),
          password: clientForm.password.trim(),
          enabled: Boolean(clientForm.enabled),
          max_connections: Number(clientForm.max_connections || 2),
          allowed_ips,
          notes: clientForm.notes,
        });
        onNotify?.(`Cuenta IPTV '${clientForm.username}' creada.`);
      }
      setClientModal(false);
      await loadClientsAndSettings();
    } catch (err) {
      onNotify?.(err.message || 'Error guardando cuenta IPTV', 'error');
    }
  };

  const handleDeleteClient = async (cl) => {
    if (!window.confirm(`¿Eliminar la cuenta IPTV "${cl.username}"?`)) return;
    try {
      await api.deleteIptvClient(cl.id);
      onNotify?.(`Cuenta IPTV '${cl.username}' eliminada.`);
      await loadClientsAndSettings();
    } catch (err) {
      onNotify?.(err.message, 'error');
    }
  };

  const handleCreatePanelUser = async (e) => {
    e.preventDefault();
    try {
      await api.createUser(newUser);
      onNotify?.(`Usuario de panel '${newUser.username}' (${newUser.role}) creado.`);
      setUserModal(false);
      setNewUser({ username: '', password: '', role: 'operator' });
      await loadPanelUsers();
    } catch (err) {
      onNotify?.(err.message || 'Error creando usuario', 'error');
    }
  };

  const handleDeletePanelUser = async (u) => {
    if (!window.confirm(`¿Eliminar el usuario del panel "${u.username}"?`)) return;
    try {
      await api.deleteUser(u.id);
      onNotify?.(`Usuario '${u.username}' eliminado.`);
      await loadPanelUsers();
    } catch (err) {
      onNotify?.(err.message, 'error');
    }
  };

  const handleSaveTlsConfig = async (e) => {
    e.preventDefault();
    setTlsBusy(true);
    try {
      const payload = {
        enabled: Boolean(tlsForm.enabled),
        cert_path: tlsForm.cert_path,
        key_path: tlsForm.key_path,
      };
      if (tlsForm.mode === 'pem' && (tlsForm.cert_pem.trim() || tlsForm.key_pem.trim())) {
        payload.cert_pem = tlsForm.cert_pem;
        payload.key_pem = tlsForm.key_pem;
      }
      const res = await api.updateTlsConfig(payload);
      setTlsStatus(res);
      setTlsForm((prev) => ({
        ...prev,
        enabled: Boolean(res.enabled),
        cert_path: res.cert_path || '',
        key_path: res.key_path || '',
        cert_pem: '',
        key_pem: '',
        mode: 'paths',
      }));
      onNotify?.(res.message || 'Configuración HTTPS/TLS guardada.');
    } catch (err) {
      onNotify?.(err.message || 'Error guardando configuración TLS', 'error');
    } finally {
      setTlsBusy(false);
    }
  };

  const handleGenerateSelfSigned = async (e) => {
    e.preventDefault();
    setTlsBusy(true);
    try {
      const res = await api.generateSelfSignedCert({
        common_name: selfSignedForm.common_name.trim() || undefined,
        extra_sans: selfSignedForm.extra_sans.trim() || undefined,
        days: Number(selfSignedForm.days || 3650),
        enable_now: Boolean(selfSignedForm.enable_now),
      });
      setTlsStatus(res);
      setTlsForm((prev) => ({
        ...prev,
        enabled: Boolean(res.enabled),
        cert_path: res.cert_path || '',
        key_path: res.key_path || '',
      }));
      onNotify?.(res.message || 'Certificado autofirmado generado.');
    } catch (err) {
      onNotify?.(err.message || 'Error generando certificado autofirmado', 'error');
    } finally {
      setTlsBusy(false);
    }
  };

  const handleRestartPanel = async () => {
    if (!window.confirm('¿Reiniciar el servicio web de OpenHeadend para aplicar el cambio HTTP/HTTPS?')) {
      return;
    }
    setTlsBusy(true);
    try {
      const res = await api.restartPanelService();
      setRestartBanner({
        targetUrl: res.target_url,
        willUseHttps: res.will_use_https,
      });
      onNotify?.(res.message || 'Reiniciando servicio OpenHeadend...');
    } catch (err) {
      onNotify?.(err.message || 'Error reiniciando el panel', 'error');
    } finally {
      setTlsBusy(false);
    }
  };

  const copyClientM3u = async (url, username) => {
    const ok = await copyToClipboard(url);
    onNotify?.(
      ok ? `Playlist M3U de '${username}' copiada al portapapeles.` : 'No se pudo copiar.',
      ok ? 'success' : 'error'
    );
  };

  return (
    <div className="space-y-4">
      {/* Header & Sub-Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
        <div className="flex items-center gap-2.5">
          <Users className="h-4 w-4 text-sky-400" />
          <div>
            <h2 className="text-sm font-bold text-white">Sesiones en Vivo, Clientes IPTV y Usuarios</h2>
            <p className="text-xs text-slate-400">
              Monitor de conexiones activas con desconexión (Kick), webhooks de sesión, cuentas IPTV con límite de streams y roles del panel.
            </p>
          </div>
        </div>

        <div className="flex rounded-md border border-[#24324a] bg-[#0b101b] p-0.5 text-xs">
          {[
            { id: 'sessions', label: `Sesiones Activas (${sessionsData.total})`, icon: Activity },
            { id: 'clients', label: `Clientes IPTV (${clients.length})`, icon: KeyRound },
            { id: 'panel_users', label: `Usuarios Panel (${panelUsers.length})`, icon: Shield },
            { id: 'tls', label: tlsStatus?.running_https ? 'HTTPS / TLS (Activo)' : 'HTTPS / TLS', icon: Lock },
          ].map((tab) => {
            const Icon = tab.icon;
            return (
              <button
                key={tab.id}
                onClick={() => setSubTab(tab.id)}
                className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 font-medium transition ${
                  subTab === tab.id ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {tab.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* SUB-TAB 1: LIVE SESSIONS */}
      {subTab === 'sessions' && (
        <div className="space-y-4">
          {/* Session Webhook Bar */}
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3 text-xs">
            <Webhook className="h-4 w-4 text-cyan-400" />
            <span className="font-mono text-[11px] font-semibold text-slate-300">Session Webhook:</span>
            <input
              type="url"
              value={secCfg.session_webhook_url || ''}
              onChange={(e) => setSecCfg({ ...secCfg, session_webhook_url: e.target.value })}
              placeholder="https://mi-sistema.com/api/openheadend-sessions (recibe session_start y session_stop)"
              className="noc-input flex-1 font-mono text-xs"
            />
            <button
              onClick={() => handleSaveSessionPolicy(secCfg)}
              className="noc-btn-primary"
            >
              <Save className="h-3.5 w-3.5" /> Guardar Webhook
            </button>
            <button onClick={() => loadSessions(false)} className="noc-btn-secondary">
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>

          <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#111827]">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[#1f2a3d] bg-[#0e1420] font-mono text-[10px] uppercase text-slate-400">
                    <th className="px-3 py-2.5">IP Cliente</th>
                    <th className="px-3 py-2.5">Cuenta / Usuario</th>
                    <th className="px-3 py-2.5">Canal</th>
                    <th className="px-3 py-2.5">Reproductor (User-Agent)</th>
                    <th className="px-3 py-2.5 text-right">Duración</th>
                    <th className="px-3 py-2.5 text-right">Tráfico</th>
                    <th className="px-3 py-2.5 text-right">Acción</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1a2436]">
                  {(sessionsData.sessions || []).length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-10 text-center text-slate-500">
                        No hay clientes conectados por HTTP Play o Restream en este momento.
                      </td>
                    </tr>
                  ) : (
                    sessionsData.sessions.map((s) => (
                      <tr key={s.session_id} className="hover:bg-[#162033]/70">
                        <td className="whitespace-nowrap px-3 py-2 font-mono text-sky-300">
                          {s.client_ip}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 font-mono text-slate-200">
                          {s.username}
                        </td>
                        <td className="px-3 py-2">
                          <span className="font-semibold text-white">{s.channel_name}</span>
                          <span className="ml-1.5 rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[9px] uppercase text-slate-400">
                            {s.stream_type}
                          </span>
                        </td>
                        <td className="max-w-xs truncate px-3 py-2 font-mono text-[10px] text-slate-400" title={s.user_agent}>
                          {s.user_agent || '—'}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 text-right font-mono tabular-nums text-slate-300">
                          {formatDuration(s.duration_seconds)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 text-right font-mono tabular-nums">
                          <div className="text-emerald-300">{s.mb_sent} MB</div>
                          <div className="text-[10px] text-slate-500">{s.avg_kbps} kbps</div>
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 text-right">
                          <button
                            onClick={() => handleKick(s)}
                            className="noc-btn-danger py-1 text-[11px]"
                            title="Desconectar cliente inmediatamente"
                          >
                            <UserX className="h-3.5 w-3.5" /> Kick
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* SUB-TAB 2: IPTV CLIENT ACCOUNTS */}
      {subTab === 'clients' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3 text-xs">
            <label className="flex items-center gap-2 font-medium text-slate-200">
              <input
                type="checkbox"
                checked={Boolean(secCfg.client_accounts_enabled)}
                onChange={(e) => {
                  const next = { ...secCfg, client_accounts_enabled: e.target.checked };
                  setSecCfg(next);
                  handleSaveSessionPolicy(next);
                }}
              />
              Exigir cuenta IPTV (<code className="text-sky-300">?user=...&pass=...</code> o HTTP Basic) en HTTP Play, HLS y Master M3U
            </label>
            <button onClick={openCreateClient} className="noc-btn-primary">
              <Plus className="h-3.5 w-3.5" /> Nueva Cuenta IPTV
            </button>
          </div>

          <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#111827]">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[#1f2a3d] bg-[#0e1420] font-mono text-[10px] uppercase text-slate-400">
                    <th className="px-3 py-2.5">Usuario</th>
                    <th className="px-3 py-2.5">Estado</th>
                    <th className="px-3 py-2.5">Conexiones</th>
                    <th className="px-3 py-2.5">IPs Permitidas</th>
                    <th className="px-3 py-2.5">Notas</th>
                    <th className="px-3 py-2.5 text-right">Acciones</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1a2436]">
                  {clients.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                        Sin cuentas IPTV creadas todavía.
                      </td>
                    </tr>
                  ) : (
                    clients.map((cl) => (
                      <tr key={cl.id} className="hover:bg-[#162033]/70">
                        <td className="whitespace-nowrap px-3 py-2.5 font-mono font-semibold text-white">
                          {cl.username}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5">
                          <span
                            className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                              cl.enabled
                                ? 'border-emerald-500/30 bg-emerald-500/15 text-emerald-300'
                                : 'border-slate-700 bg-slate-800 text-slate-400'
                            }`}
                          >
                            {cl.enabled ? 'ACTIVA' : 'BLOQUEADA'}
                          </span>
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5 font-mono tabular-nums">
                          <span
                            className={
                              cl.active_connections >= cl.max_connections
                                ? 'font-bold text-rose-400'
                                : 'text-emerald-300'
                            }
                          >
                            {cl.active_connections}
                          </span>
                          <span className="text-slate-500"> / {cl.max_connections}</span>
                        </td>
                        <td className="px-3 py-2.5 font-mono text-[10px] text-slate-400">
                          {cl.allowed_ips?.length ? cl.allowed_ips.join(', ') : 'Cualquiera'}
                        </td>
                        <td className="px-3 py-2.5 text-slate-400">{cl.notes || '—'}</td>
                        <td className="whitespace-nowrap px-3 py-2.5 text-right">
                          <div className="inline-flex items-center gap-1">
                            <button
                              onClick={() => copyClientM3u(cl.m3u_url, cl.username)}
                              className="rounded border border-[#24324a] bg-[#0e1420] px-2 py-1 font-mono text-[10px] text-sky-300 hover:border-blue-500/50"
                            >
                              <Copy className="mr-1 inline h-3 w-3" /> M3U
                            </button>
                            <button
                              onClick={() => openEditClient(cl)}
                              className="rounded border border-blue-500/30 bg-blue-500/10 p-1.5 text-blue-300 hover:bg-blue-500/25"
                            >
                              <Edit3 className="h-3.5 w-3.5" />
                            </button>
                            <button
                              onClick={() => handleDeleteClient(cl)}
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
        </div>
      )}

      {/* SUB-TAB 3: PANEL ADMIN/OPERATOR USERS */}
      {subTab === 'panel_users' && (
        <div className="space-y-4">
          <div className="flex items-center justify-between rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3 text-xs">
            <span className="text-slate-300">
              Control de acceso al panel web con roles <code className="text-amber-300">admin</code>,{' '}
              <code className="text-sky-300">operator</code> y <code className="text-slate-400">viewer</code>.
            </span>
            {currentUser?.role === 'admin' && (
              <button onClick={() => setUserModal(true)} className="noc-btn-primary">
                <UserPlus className="h-3.5 w-3.5" /> Nuevo Usuario Panel
              </button>
            )}
          </div>

          <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#111827]">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#1f2a3d] bg-[#0e1420] font-mono text-[10px] uppercase text-slate-400">
                  <th className="px-3 py-2.5">Usuario</th>
                  <th className="px-3 py-2.5">Rol</th>
                  <th className="px-3 py-2.5">Creado</th>
                  <th className="px-3 py-2.5 text-right">Acciones</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1a2436]">
                {panelUsers.map((u) => (
                  <tr key={u.id} className="hover:bg-[#162033]/70">
                    <td className="px-3 py-2.5 font-mono font-semibold text-white">{u.username}</td>
                    <td className="px-3 py-2.5 font-mono uppercase">
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${
                          u.role === 'admin'
                            ? 'border-amber-500/30 bg-amber-500/15 text-amber-300'
                            : u.role === 'operator'
                            ? 'border-sky-500/30 bg-sky-500/15 text-sky-300'
                            : 'border-slate-600/40 bg-slate-700/30 text-slate-300'
                        }`}
                      >
                        {u.role}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[10px] text-slate-400">
                      {new Date(u.created_at).toLocaleString()}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      {u.username !== currentUser?.username && (
                        <button
                          onClick={() => handleDeletePanelUser(u)}
                          className="rounded border border-slate-700 bg-slate-800/70 p-1.5 text-slate-400 hover:border-rose-500/40 hover:text-rose-300"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* SUB-TAB 4: NATIVE HTTPS / TLS */}
      {subTab === 'tls' && (
        <div className="space-y-4">
          {/* Status Banner */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
            <div className="flex items-center gap-3">
              {tlsStatus?.running_https ? (
                <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
                  <Lock className="h-4 w-4" />
                </div>
              ) : (
                <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-amber-500/30 bg-amber-500/10 text-amber-400">
                  <Unlock className="h-4 w-4" />
                </div>
              )}
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-bold text-white">
                    Protocolo Actual del Panel: {tlsStatus?.running_https ? 'HTTPS (TLS Nativo)' : 'HTTP (Sin Cifrar)'}
                  </span>
                  {tlsStatus?.pair_valid ? (
                    <span className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300">
                      <CheckCircle2 className="h-3 w-3" /> Cert/Key Válidos
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded border border-rose-500/30 bg-rose-500/10 px-1.5 py-0.5 font-mono text-[10px] text-rose-300">
                      <AlertTriangle className="h-3 w-3" /> Sin Certificado Válido
                    </span>
                  )}
                </div>
                <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                  {tlsStatus?.cert_info?.exists
                    ? `CN: ${tlsStatus.cert_info.subject || '-'} · Expira: ${tlsStatus.cert_info.not_after || '-'} (${tlsStatus.cert_info.days_remaining ?? '?'} días)`
                    : tlsStatus?.pair_message || 'Genera un certificado autofirmado en 1 clic o apunta a tus archivos Let’s Encrypt.'}
                </p>
              </div>
            </div>

            {currentUser?.role === 'admin' && (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={loadTlsStatus}
                  className="noc-btn-secondary text-xs"
                  title="Refrescar estado TLS"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  disabled={tlsBusy}
                  onClick={handleRestartPanel}
                  className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-semibold transition ${
                    tlsStatus?.restart_required
                      ? 'border-amber-500/50 bg-amber-500/20 text-amber-200 hover:bg-amber-500/30'
                      : 'border-[#24324a] bg-[#0e1420] text-slate-300 hover:border-blue-500/40 hover:text-white'
                  }`}
                >
                  <RotateCw className="h-3.5 w-3.5" />
                  {tlsStatus?.restart_required ? 'Reiniciar Panel para Aplicar' : 'Reiniciar Panel'}
                </button>
              </div>
            )}
          </div>

          {restartBanner && (
            <div className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-4 py-3 text-xs text-sky-200">
              <p className="font-semibold">
                El servicio OpenHeadend se está reiniciando en modo {restartBanner.willUseHttps ? 'HTTPS' : 'HTTP'}.
              </p>
              <p className="mt-1 text-sky-300/90">
                Espera 3-4 segundos y abre el panel en:{' '}
                <a
                  href={restartBanner.targetUrl}
                  className="font-mono font-bold underline hover:text-white"
                >
                  {restartBanner.targetUrl}
                </a>
                {restartBanner.willUseHttps &&
                  ' (si usas certificado autofirmado, acepta la advertencia de seguridad del navegador).'}
              </p>
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* Left: TLS Config Form (Paths or PEM Upload) */}
            <form
              onSubmit={handleSaveTlsConfig}
              className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#111827] p-4"
            >
              <div className="flex items-center justify-between border-b border-[#1f2a3d] pb-2.5">
                <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-white">
                  <Lock className="h-3.5 w-3.5 text-sky-400" />
                  Configuración SSL / TLS (Puerto {tlsStatus?.port || 8000})
                </h3>
                <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-200">
                  <input
                    type="checkbox"
                    checked={tlsForm.enabled}
                    onChange={(e) => setTlsForm((f) => ({ ...f, enabled: e.target.checked }))}
                    disabled={currentUser?.role !== 'admin'}
                  />
                  Habilitar HTTPS
                </label>
              </div>

              <div className="flex rounded-md border border-[#24324a] bg-[#0b101b] p-0.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setTlsForm((f) => ({ ...f, mode: 'paths' }))}
                  className={`flex-1 rounded py-1 font-medium transition ${
                    tlsForm.mode === 'paths' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                  }`}
                >
                  Rutas en Disco (Let&apos;s Encrypt / Local)
                </button>
                <button
                  type="button"
                  onClick={() => setTlsForm((f) => ({ ...f, mode: 'pem' }))}
                  className={`flex-1 rounded py-1 font-medium transition ${
                    tlsForm.mode === 'pem' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                  }`}
                >
                  Pegar Certificado PEM
                </button>
              </div>

              {tlsForm.mode === 'paths' ? (
                <div className="space-y-2.5 text-xs">
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">
                      Ruta del Certificado (.crt / fullchain.pem)
                    </label>
                    <input
                      type="text"
                      value={tlsForm.cert_path}
                      onChange={(e) => setTlsForm((f) => ({ ...f, cert_path: e.target.value }))}
                      placeholder="/etc/letsencrypt/live/tudominio.com/fullchain.pem"
                      className="noc-input font-mono text-xs"
                      disabled={currentUser?.role !== 'admin'}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">
                      Ruta de la Llave Privada (.key / privkey.pem)
                    </label>
                    <input
                      type="text"
                      value={tlsForm.key_path}
                      onChange={(e) => setTlsForm((f) => ({ ...f, key_path: e.target.value }))}
                      placeholder="/etc/letsencrypt/live/tudominio.com/privkey.pem"
                      className="noc-input font-mono text-xs"
                      disabled={currentUser?.role !== 'admin'}
                    />
                  </div>
                </div>
              ) : (
                <div className="space-y-2.5 text-xs">
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">
                      Certificado PEM (-----BEGIN CERTIFICATE-----)
                    </label>
                    <textarea
                      rows={4}
                      value={tlsForm.cert_pem}
                      onChange={(e) => setTlsForm((f) => ({ ...f, cert_pem: e.target.value }))}
                      placeholder="-----BEGIN CERTIFICATE-----&#10;...&#10;-----END CERTIFICATE-----"
                      className="noc-input font-mono text-[11px]"
                      disabled={currentUser?.role !== 'admin'}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">
                      Llave Privada PEM (-----BEGIN PRIVATE KEY-----)
                    </label>
                    <textarea
                      rows={4}
                      value={tlsForm.key_pem}
                      onChange={(e) => setTlsForm((f) => ({ ...f, key_pem: e.target.value }))}
                      placeholder="-----BEGIN PRIVATE KEY-----&#10;...&#10;-----END PRIVATE KEY-----"
                      className="noc-input font-mono text-[11px]"
                      disabled={currentUser?.role !== 'admin'}
                    />
                  </div>
                </div>
              )}

              <p className="text-[11px] text-slate-500">
                Protección anti-bloqueo: si el certificado faltase al arrancar, OpenHeadend caerá automáticamente a HTTP
                para que nunca pierdas acceso al panel. WebSockets cambia a <code className="text-sky-300">wss://</code>{' '}
                automáticamente.
              </p>

              {currentUser?.role === 'admin' && (
                <button type="submit" disabled={tlsBusy} className="noc-btn-primary w-full justify-center">
                  <Save className="h-3.5 w-3.5" /> Guardar Configuración TLS
                </button>
              )}
            </form>

            {/* Right: 1-Click Self-Signed Certificate Generator */}
            <form
              onSubmit={handleGenerateSelfSigned}
              className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#111827] p-4"
            >
              <div className="border-b border-[#1f2a3d] pb-2.5">
                <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-white">
                  <Sparkles className="h-3.5 w-3.5 text-amber-400" />
                  Generador Rápido Autofirmado (RSA 2048 + SANs)
                </h3>
                <p className="mt-0.5 text-[11px] text-slate-400">
                  Ideal para redes LAN/VPN sin dominio público. Incluye automáticamente tu IP local y{' '}
                  <code className="text-slate-300">localhost</code>.
                </p>
              </div>

              <div className="grid grid-cols-2 gap-2.5 text-xs">
                <div className="col-span-2 sm:col-span-1">
                  <label className="mb-1 block text-[11px] text-slate-400">Common Name (IP o Dominio)</label>
                  <input
                    type="text"
                    value={selfSignedForm.common_name}
                    onChange={(e) => setSelfSignedForm((f) => ({ ...f, common_name: e.target.value }))}
                    placeholder={tlsStatus?.server_ip || '192.168.1.4'}
                    className="noc-input font-mono text-xs"
                    disabled={currentUser?.role !== 'admin'}
                  />
                </div>
                <div className="col-span-2 sm:col-span-1">
                  <label className="mb-1 block text-[11px] text-slate-400">Validez (días)</label>
                  <input
                    type="number"
                    min={30}
                    max={3650}
                    value={selfSignedForm.days}
                    onChange={(e) => setSelfSignedForm((f) => ({ ...f, days: e.target.value }))}
                    className="noc-input font-mono text-xs"
                    disabled={currentUser?.role !== 'admin'}
                  />
                </div>
                <div className="col-span-2">
                  <label className="mb-1 block text-[11px] text-slate-400">
                    SANs adicionales (IPs o dominios separados por coma)
                  </label>
                  <input
                    type="text"
                    value={selfSignedForm.extra_sans}
                    onChange={(e) => setSelfSignedForm((f) => ({ ...f, extra_sans: e.target.value }))}
                    placeholder="headend.miisp.com, 10.0.0.5"
                    className="noc-input font-mono text-xs"
                    disabled={currentUser?.role !== 'admin'}
                  />
                </div>
              </div>

              <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={selfSignedForm.enable_now}
                  onChange={(e) => setSelfSignedForm((f) => ({ ...f, enable_now: e.target.checked }))}
                  disabled={currentUser?.role !== 'admin'}
                />
                Activar HTTPS automáticamente al generar el certificado
              </label>

              {currentUser?.role === 'admin' && (
                <button type="submit" disabled={tlsBusy} className="noc-btn-secondary w-full justify-center">
                  <Sparkles className="h-3.5 w-3.5 text-amber-400" /> Generar Certificado Autofirmado
                </button>
              )}

              {tlsStatus?.cert_info?.exists && (
                <div className="rounded border border-[#1f2a3d] bg-[#0b101b] p-2.5 font-mono text-[10px] text-slate-400 space-y-1">
                  <div>
                    <span className="text-slate-500">CERT:</span> {tlsStatus.cert_path}
                  </div>
                  <div>
                    <span className="text-slate-500">ISSUER:</span> {tlsStatus.cert_info.issuer || '-'}
                  </div>
                  <div>
                    <span className="text-slate-500">VENCE:</span> {tlsStatus.cert_info.not_after || '-'}
                  </div>
                </div>
              )}
            </form>
          </div>
        </div>
      )}

      {/* Modal: IPTV Client */}
      {clientModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
          <form
            onSubmit={handleSaveClient}
            className="w-full max-w-md rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[#1f2a3d] bg-[#0e1420] px-4 py-3">
              <h3 className="text-sm font-bold text-white">
                {editingClientId ? `Editar Cuenta IPTV — ${clientForm.username}` : 'Nueva Cuenta IPTV'}
              </h3>
              <button type="button" onClick={() => setClientModal(false)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3 p-4 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-slate-400">Usuario</label>
                  <input
                    type="text"
                    value={clientForm.username}
                    disabled={Boolean(editingClientId)}
                    onChange={(e) => setClientForm({ ...clientForm, username: e.target.value })}
                    className="noc-input font-mono"
                    required
                  />
                </div>
                <div>
                  <label className="mb-1 block text-slate-400">Contraseña</label>
                  <input
                    type="text"
                    value={clientForm.password}
                    onChange={(e) => setClientForm({ ...clientForm, password: e.target.value })}
                    className="noc-input font-mono"
                    required
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-slate-400">Máx. Conexiones Simultáneas</label>
                  <input
                    type="number"
                    min={1}
                    max={500}
                    value={clientForm.max_connections}
                    onChange={(e) => setClientForm({ ...clientForm, max_connections: e.target.value })}
                    className="noc-input font-mono"
                  />
                </div>
                <div className="flex items-end pb-1.5">
                  <label className="flex items-center gap-2 text-slate-300">
                    <input
                      type="checkbox"
                      checked={clientForm.enabled}
                      onChange={(e) => setClientForm({ ...clientForm, enabled: e.target.checked })}
                    />
                    Cuenta Habilitada
                  </label>
                </div>
              </div>
              <div>
                <label className="mb-1 block text-slate-400">IPs / Subredes permitidas (1 por línea, opcional)</label>
                <textarea
                  rows={2}
                  value={clientForm.allowed_ips_text}
                  onChange={(e) => setClientForm({ ...clientForm, allowed_ips_text: e.target.value })}
                  placeholder="192.168.1.0/24"
                  className="noc-input font-mono"
                />
              </div>
              <div>
                <label className="mb-1 block text-slate-400">Notas</label>
                <input
                  type="text"
                  value={clientForm.notes}
                  onChange={(e) => setClientForm({ ...clientForm, notes: e.target.value })}
                  placeholder="Servidor XUI Principal"
                  className="noc-input"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t border-[#1f2a3d] bg-[#0e1420] px-4 py-3">
              <button type="button" onClick={() => setClientModal(false)} className="noc-btn-secondary">
                Cancelar
              </button>
              <button type="submit" className="noc-btn-primary">
                <Save className="h-3.5 w-3.5" /> Guardar
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Modal: New Panel User */}
      {userModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
          <form
            onSubmit={handleCreatePanelUser}
            className="w-full max-w-sm rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[#1f2a3d] bg-[#0e1420] px-4 py-3">
              <h3 className="text-sm font-bold text-white">Nuevo Usuario del Panel</h3>
              <button type="button" onClick={() => setUserModal(false)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3 p-4 text-xs">
              <div>
                <label className="mb-1 block text-slate-400">Usuario</label>
                <input
                  type="text"
                  minLength={3}
                  value={newUser.username}
                  onChange={(e) => setNewUser({ ...newUser, username: e.target.value })}
                  className="noc-input font-mono"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-slate-400">Contraseña (mín. 6)</label>
                <input
                  type="password"
                  minLength={6}
                  value={newUser.password}
                  onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
                  className="noc-input"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-slate-400">Rol</label>
                <select
                  value={newUser.role}
                  onChange={(e) => setNewUser({ ...newUser, role: e.target.value })}
                  className="noc-select"
                >
                  <option value="admin">admin (Control total)</option>
                  <option value="operator">operator (Operación diaria)</option>
                  <option value="viewer">viewer (Solo monitoreo)</option>
                </select>
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t border-[#1f2a3d] bg-[#0e1420] px-4 py-3">
              <button type="button" onClick={() => setUserModal(false)} className="noc-btn-secondary">
                Cancelar
              </button>
              <button type="submit" className="noc-btn-primary">
                Crear Usuario
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
