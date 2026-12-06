import React, { useEffect, useState } from 'react';
import {
  Copy,
  Download,
  GitBranch,
  KeyRound,
  ListMusic,
  RefreshCw,
  Save,
  Shield,
  Sliders,
} from 'lucide-react';
import { api, copyToClipboard } from '../api/client.js';

export default function PlaylistView({ telemetry, onNotify }) {
  const [subTab, setSubTab] = useState('playlist'); // playlist | channels | security
  const [mode, setMode] = useState('play'); // play | http | udp
  const [onlyOnline, setOnlyOnline] = useState(false);
  const [m3uText, setM3uText] = useState('');
  const [loadingM3u, setLoadingM3u] = useState(true);

  // Channels & Failover editor state
  const [channels, setChannels] = useState([]);
  const [chEdits, setChEdits] = useState({});
  const [savingChId, setSavingChId] = useState(null);

  // HTTP Play Security state
  const [security, setSecurity] = useState({
    token_enabled: false,
    token: '',
    ip_whitelist_enabled: false,
    ip_whitelist: [],
  });
  const [ipText, setIpText] = useState('');
  const [savingSec, setSavingSec] = useState(false);

  const serverIp = telemetry?.system?.server_ip || window.location.hostname;
  const port = window.location.port || '8000';
  const keyParam = security.token_enabled && security.token ? `&key=${encodeURIComponent(security.token)}` : '';
  const masterUrl = `${window.location.protocol}//${serverIp}:${port}/api/playlist/master.m3u?mode=${mode}&online=${onlyOnline}${keyParam}`;

  const loadPlaylist = async () => {
    setLoadingM3u(true);
    try {
      const text = await api.getMasterPlaylist(mode, onlyOnline);
      setM3uText(typeof text === 'string' ? text : String(text));
    } catch (err) {
      onNotify?.(err.message || 'Error generando playlist M3U', 'error');
    } finally {
      setLoadingM3u(false);
    }
  };

  const loadChannels = async () => {
    try {
      const data = await api.listChannels();
      setChannels(data);
      const map = {};
      data.forEach((c) => {
        const urls = c.backup_urls && c.backup_urls.length > 0 ? c.backup_urls : c.backup_url ? [c.backup_url] : [];
        map[c.id] = {
          custom_name: c.custom_name || '',
          group_title: c.group_title || '',
          tvg_logo: c.tvg_logo || '',
          sort_order: c.sort_order ?? 0,
          enabled: Boolean(c.enabled),
          failover_enabled: Boolean(c.failover_enabled),
          backup_url: c.backup_url || '',
          backup_urls_text: urls.join('\n'),
          failover_return_delay: c.failover_return_delay ?? 30,
          failover_cc_threshold: c.failover_cc_threshold ?? 50,
        };
      });
      setChEdits(map);
    } catch (err) {
      onNotify?.(err.message || 'Error cargando canales', 'error');
    }
  };

  const loadSecurity = async () => {
    try {
      const data = await api.getHttpPlaySettings();
      setSecurity(data);
      setIpText((data.ip_whitelist || []).join('\n'));
    } catch (err) {
      onNotify?.(err.message || 'Error cargando seguridad HTTP Play', 'error');
    }
  };

  useEffect(() => {
    loadSecurity();
    loadChannels();
  }, []);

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

  const updateChField = (id, field, val) => {
    setChEdits((prev) => ({
      ...prev,
      [id]: { ...(prev[id] || {}), [field]: val },
    }));
  };

  const handleSaveChannel = async (ch) => {
    setSavingChId(ch.id);
    try {
      const form = chEdits[ch.id];
      const backupUrls = String(form.backup_urls_text || form.backup_url || '')
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
      await api.updateChannel(ch.id, {
        custom_name: form.custom_name,
        group_title: form.group_title,
        tvg_logo: form.tvg_logo,
        sort_order: Number(form.sort_order || 0),
        enabled: Boolean(form.enabled),
        failover_enabled: Boolean(form.failover_enabled),
        backup_url: backupUrls[0] || '',
        backup_urls: backupUrls,
        failover_return_delay: Number(form.failover_return_delay || 30),
        failover_cc_threshold: Number(form.failover_cc_threshold || 50),
      });
      onNotify?.(`Canal "${form.custom_name || ch.name}" guardado correctamente.`);
      await Promise.all([loadChannels(), loadPlaylist()]);
    } catch (err) {
      onNotify?.(err.message || 'Error guardando canal', 'error');
    } finally {
      setSavingChId(null);
    }
  };

  const handleSaveSecurity = async (e) => {
    e.preventDefault();
    setSavingSec(true);
    try {
      const ipList = ipText
        .split(/[\n,;]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      const updated = await api.updateHttpPlaySettings({
        token_enabled: Boolean(security.token_enabled),
        token: security.token || '',
        ip_whitelist_enabled: Boolean(security.ip_whitelist_enabled),
        ip_whitelist: ipList,
      });
      setSecurity(updated);
      setIpText((updated.ip_whitelist || []).join('\n'));
      onNotify?.('Políticas de seguridad HTTP Play guardadas correctamente.');
      await loadPlaylist();
    } catch (err) {
      onNotify?.(err.message || 'Error guardando seguridad HTTP Play', 'error');
    } finally {
      setSavingSec(false);
    }
  };

  const handleRegenerateToken = async () => {
    try {
      const updated = await api.regenerateHttpPlayToken();
      setSecurity(updated);
      onNotify?.('Nuevo token HTTP Play generado.');
      await loadPlaylist();
    } catch (err) {
      onNotify?.(err.message || 'Error regenerando token', 'error');
    }
  };

  const channelCount = (m3uText.match(/#EXTINF:/g) || []).length;

  return (
    <div className="space-y-4">
      {/* Top Sub-Navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
        <div className="flex items-center gap-2">
          <ListMusic className="h-4 w-4 text-emerald-400" />
          <div>
            <h2 className="text-sm font-bold text-white">Playlist M3U, Failover y Seguridad HTTP Play</h2>
            <p className="text-xs text-slate-400">
              Personaliza nombres, categorías, logos, respaldo automático por canal y acceso seguro para XUI / Flussonic / VLC.
            </p>
          </div>
        </div>

        <div className="flex rounded-md border border-[#24324a] bg-[#0b101b] p-0.5 text-xs">
          {[
            { id: 'playlist', label: 'Playlist M3U', icon: ListMusic },
            { id: 'channels', label: `Canales & Failover (${channels.length})`, icon: GitBranch },
            { id: 'security', label: 'Seguridad HTTP Play', icon: Shield },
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

      {/* TAB 1: Master M3U */}
      {subTab === 'playlist' && (
        <>
          <div className="rounded-lg border border-[#1f2a3d] bg-[#111827] p-4 space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              <div className="flex rounded-md border border-[#24324a] bg-[#0b101b] p-0.5 text-xs">
                <button
                  onClick={() => setMode('play')}
                  className={`rounded px-3 py-1 font-mono text-[11px] font-semibold ${
                    mode === 'play' ? 'bg-emerald-600 text-white' : 'text-slate-400 hover:text-white'
                  }`}
                >
                  HTTP Play + Failover (:8000)
                </button>
                <button
                  onClick={() => setMode('http')}
                  className={`rounded px-3 py-1 font-mono text-[11px] font-semibold ${
                    mode === 'http' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                  }`}
                >
                  HTTP Directo (MuMuDVB)
                </button>
                <button
                  onClick={() => setMode('hls')}
                  className={`rounded px-3 py-1 font-mono text-[11px] font-semibold ${
                    mode === 'hls' ? 'bg-purple-600 text-white' : 'text-slate-400 hover:text-white'
                  }`}
                >
                  HLS (.m3u8)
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
                Solo canales ON AIR
              </label>

              <div className="ml-auto flex items-center gap-2">
                <span className="font-mono text-xs text-emerald-400">{channelCount} canales</span>
                <button onClick={loadPlaylist} className="noc-btn-secondary">
                  <RefreshCw className={`h-3.5 w-3.5 ${loadingM3u ? 'animate-spin' : ''}`} />
                </button>
                <button onClick={handleDownload} className="noc-btn-primary">
                  <Download className="h-3.5 w-3.5" /> Descargar .m3u
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 rounded-md border border-[#24324a] bg-[#070a10] px-3 py-2">
              <code className="flex-1 truncate font-mono text-xs text-sky-300">{masterUrl}</code>
              <button onClick={handleCopyUrl} className="noc-btn-secondary text-[11px]">
                <Copy className="h-3.5 w-3.5" /> Copiar URL Directa
              </button>
            </div>

            <p className="text-[11px] text-slate-400">
              <strong className="text-emerald-300">HTTP Play + Failover (:8000)</strong> aplica automáticamente la protección por Token/IP y conmuta a la URL de respaldo si cae la señal RF principal.
            </p>
          </div>

          <div className="rounded-lg border border-[#1f2a3d] bg-[#111827] p-4">
            <div className="mb-2 flex items-center justify-between">
              <span className="font-mono text-xs font-semibold text-slate-300">Vista Previa #EXTM3U</span>
              <button onClick={handleCopyContent} className="noc-btn-secondary text-[11px]">
                <Copy className="h-3.5 w-3.5" /> Copiar Texto
              </button>
            </div>
            <pre className="max-h-[460px] overflow-auto rounded-md border border-[#1f2a3d] bg-[#070a10] p-3 font-mono text-[11px] leading-relaxed text-slate-300">
              {m3uText || '#EXTM3U\n# Sin canales disponibles.'}
            </pre>
          </div>
        </>
      )}

      {/* TAB 2: Channel M3U Customization & Failover */}
      {subTab === 'channels' && (
        <div className="overflow-hidden rounded-lg border border-[#1f2a3d] bg-[#111827]">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#1f2a3d] bg-[#0e1420] font-mono text-[10px] uppercase text-slate-400">
                  <th className="px-3 py-2.5">Orden / Activo</th>
                  <th className="px-3 py-2.5">Canal DVB / Nombre Amigable</th>
                  <th className="px-3 py-2.5">Categoría (group-title)</th>
                  <th className="px-3 py-2.5">Logo (tvg-logo)</th>
                  <th className="px-3 py-2.5">Failover / URL de Respaldo (HTTP / UDP)</th>
                  <th className="px-3 py-2.5 text-right">Guardar</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1a2436]">
                {channels.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-10 text-center text-slate-500">
                      Aún no hay canales detectados en la base de datos.
                    </td>
                  </tr>
                ) : (
                  channels.map((ch) => {
                    const form = chEdits[ch.id] || {};
                    return (
                      <tr key={ch.id} className="align-top hover:bg-[#162033]/60">
                        <td className="px-3 py-2.5">
                          <div className="flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={Boolean(form.enabled)}
                              onChange={(e) => updateChField(ch.id, 'enabled', e.target.checked)}
                              title="Incluir en Playlist M3U"
                            />
                            <input
                              type="number"
                              min={0}
                              max={9999}
                              value={form.sort_order ?? 0}
                              onChange={(e) => updateChField(ch.id, 'sort_order', e.target.value)}
                              className="noc-input w-16 py-1 font-mono text-xs"
                              title="Orden en Playlist"
                            />
                          </div>
                          <div className="mt-1 font-mono text-[10px] text-slate-500">
                            adp{ch.adapter_num} • SID {ch.sid}
                          </div>
                        </td>

                        <td className="px-3 py-2.5">
                          <input
                            type="text"
                            value={form.custom_name || ''}
                            onChange={(e) => updateChField(ch.id, 'custom_name', e.target.value)}
                            placeholder={ch.name}
                            className="noc-input py-1 text-xs"
                          />
                          <div className="mt-1 font-mono text-[10px] text-slate-500">
                            DVB: {ch.name}
                          </div>
                        </td>

                        <td className="px-3 py-2.5">
                          <input
                            type="text"
                            value={form.group_title || ''}
                            onChange={(e) => updateChField(ch.id, 'group_title', e.target.value)}
                            placeholder={ch.multiplex_name}
                            className="noc-input py-1 text-xs"
                          />
                        </td>

                        <td className="px-3 py-2.5">
                          <div className="flex items-center gap-2">
                            {form.tvg_logo && (
                              <img
                                src={form.tvg_logo}
                                alt=""
                                className="h-7 w-7 shrink-0 rounded border border-slate-700 bg-slate-900 object-contain p-0.5"
                                onError={(e) => {
                                  e.currentTarget.style.display = 'none';
                                }}
                              />
                            )}
                            <input
                              type="url"
                              value={form.tvg_logo || ''}
                              onChange={(e) => updateChField(ch.id, 'tvg_logo', e.target.value)}
                              placeholder="https://.../logo.png"
                              className="noc-input py-1 font-mono text-[11px]"
                            />
                          </div>
                        </td>

                        <td className="px-3 py-2.5 min-w-[270px]">
                          <div className="flex items-center justify-between gap-2 mb-1">
                            <label className="flex items-center gap-1.5 text-[11px] font-medium text-slate-300">
                              <input
                                type="checkbox"
                                checked={Boolean(form.failover_enabled)}
                                onChange={(e) =>
                                  updateChField(ch.id, 'failover_enabled', e.target.checked)
                                }
                              />
                              Conmutación automática
                            </label>
                            {ch.active_source && ch.active_source !== 'primary' && (
                              <span className="rounded bg-amber-500/20 px-1.5 py-0.5 font-mono text-[9px] font-bold uppercase text-amber-300">
                                EN {ch.active_source.replace('_', ' #')}
                              </span>
                            )}
                          </div>
                          {form.failover_enabled && (
                            <div className="space-y-1.5">
                              <textarea
                                rows={2}
                                value={form.backup_urls_text || ''}
                                onChange={(e) =>
                                  updateChField(ch.id, 'backup_urls_text', e.target.value)
                                }
                                placeholder={'1 URL por línea (orden de prioridad):\nhttp://127.0.0.1:4241/bysid/32\nsrt://backup:9000?mode=caller'}
                                className="noc-input py-1 font-mono text-[10px] leading-snug"
                              />
                              <div className="grid grid-cols-2 gap-1.5 font-mono text-[10px]">
                                <label className="flex items-center justify-between gap-1 text-slate-400">
                                  <span>Retorno (s)</span>
                                  <input
                                    type="number"
                                    min={5}
                                    max={600}
                                    value={form.failover_return_delay ?? 30}
                                    onChange={(e) =>
                                      updateChField(ch.id, 'failover_return_delay', e.target.value)
                                    }
                                    className="noc-input w-16 py-0.5 text-center font-mono text-[10px]"
                                  />
                                </label>
                                <label className="flex items-center justify-between gap-1 text-slate-400">
                                  <span>Max CC</span>
                                  <input
                                    type="number"
                                    min={1}
                                    max={10000}
                                    value={form.failover_cc_threshold ?? 50}
                                    onChange={(e) =>
                                      updateChField(ch.id, 'failover_cc_threshold', e.target.value)
                                    }
                                    className="noc-input w-16 py-0.5 text-center font-mono text-[10px]"
                                  />
                                </label>
                              </div>
                            </div>
                          )}
                        </td>

                        <td className="px-3 py-2.5 text-right">
                          <button
                            onClick={() => handleSaveChannel(ch)}
                            disabled={savingChId === ch.id}
                            className="noc-btn-primary py-1"
                          >
                            <Save className="h-3.5 w-3.5" />
                            {savingChId === ch.id ? '...' : 'Guardar'}
                          </button>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 3: HTTP Play Security */}
      {subTab === 'security' && (
        <form
          onSubmit={handleSaveSecurity}
          className="grid grid-cols-1 gap-4 lg:grid-cols-2"
        >
          {/* Token Auth */}
          <div className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#111827] p-4 text-xs">
            <div className="flex items-center justify-between border-b border-[#1f2a3d] pb-2.5">
              <div className="flex items-center gap-2">
                <KeyRound className="h-4 w-4 text-amber-400" />
                <div>
                  <h3 className="text-sm font-bold text-white">Protección por Token en URL</h3>
                  <p className="text-[11px] text-slate-400">
                    Requiere <code>?key=TOKEN</code> en <code>/api/playlist/master.m3u</code> y <code>/api/streams/play/*</code>.
                  </p>
                </div>
              </div>
              <input
                type="checkbox"
                checked={Boolean(security.token_enabled)}
                onChange={(e) => setSecurity({ ...security, token_enabled: e.target.checked })}
                className="h-4 w-4"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-slate-400">Clave Secreta (Token)</label>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={security.token || ''}
                  onChange={(e) => setSecurity({ ...security, token: e.target.value })}
                  placeholder="Se genera automáticamente al guardar si está vacío"
                  className="noc-input font-mono"
                />
                <button
                  type="button"
                  onClick={handleRegenerateToken}
                  className="noc-btn-secondary shrink-0"
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Generar
                </button>
              </div>
            </div>
          </div>

          {/* IP Whitelist */}
          <div className="space-y-3 rounded-lg border border-[#1f2a3d] bg-[#111827] p-4 text-xs">
            <div className="flex items-center justify-between border-b border-[#1f2a3d] pb-2.5">
              <div className="flex items-center gap-2">
                <Shield className="h-4 w-4 text-emerald-400" />
                <div>
                  <h3 className="text-sm font-bold text-white">Lista Blanca de IPs / Subredes CIDR</h3>
                  <p className="text-[11px] text-slate-400">
                    Permite consumir la playlist y el streaming solo desde servidores autorizados (ej. XUI / Flussonic).
                  </p>
                </div>
              </div>
              <input
                type="checkbox"
                checked={Boolean(security.ip_whitelist_enabled)}
                onChange={(e) =>
                  setSecurity({ ...security, ip_whitelist_enabled: e.target.checked })
                }
                className="h-4 w-4"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-slate-400">
                IPs o subredes permitidas (una por línea o separadas por coma)
              </label>
              <textarea
                rows={4}
                value={ipText}
                onChange={(e) => setIpText(e.target.value)}
                placeholder={'127.0.0.1\n192.168.1.50\n192.168.1.0/24'}
                className="noc-input font-mono text-xs"
              />
            </div>
          </div>

          <div className="flex justify-end lg:col-span-2">
            <button type="submit" disabled={savingSec} className="noc-btn-primary px-5 py-2">
              <Save className="h-4 w-4" />
              {savingSec ? 'Guardando...' : 'Guardar Políticas de Seguridad'}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
