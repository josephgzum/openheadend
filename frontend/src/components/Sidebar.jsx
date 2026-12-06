import React from 'react';
import {
  Activity,
  Bell,
  CalendarDays,
  Cpu,
  DatabaseBackup,
  Globe,
  ListMusic,
  LogOut,
  Radio,
  Radar,
  Shield,
  Sliders,
  Terminal,
  Users,
  Wifi,
  WifiOff,
  KeyRound,
} from 'lucide-react';

const NAV_ITEMS = [
  { id: 'dashboard', label: 'Monitor en Vivo', icon: Activity },
  { id: 'adapters', label: 'Adaptadores DVB', icon: Cpu },
  { id: 'scanner', label: 'Escáner dvbv5', icon: Radar },
  { id: 'multiplexes', label: 'Múltiplex / MuMuDVB', icon: Sliders },
  { id: 'restreams', label: 'Entradas IP / SRT / HLS', icon: Globe },
  { id: 'softcams', label: 'Softcam / CAM', icon: Shield },
  { id: 'playlist', label: 'Playlist M3U / IPTV', icon: ListMusic },
  { id: 'epg', label: 'Guía EPG / XMLTV', icon: CalendarDays },
  { id: 'alerts', label: 'Alertas / Métricas', icon: Bell },
  { id: 'sessions', label: 'Sesiones y Usuarios', icon: Users },
  { id: 'backup', label: 'Backup / Migración', icon: DatabaseBackup },
  { id: 'logs', label: 'Logs en Vivo', icon: Terminal },
];

export default function Sidebar({
  activeTab,
  onSelectTab,
  wsConnected,
  user,
  onLogout,
  onOpenPasswordModal,
  telemetry,
}) {
  const onAir = telemetry?.summary?.on_air_channels ?? 0;
  const totalMux = telemetry?.summary?.total_multiplexes ?? 0;

  return (
    <aside className="flex h-screen w-60 shrink-0 flex-col border-r border-[#1f2a3d] bg-[#0e1420]">
      {/* Brand header */}
      <div className="flex items-center gap-2.5 border-b border-[#1f2a3d] px-4 py-4">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600/20 text-blue-400 ring-1 ring-blue-500/40">
          <Radio className="h-5 w-5" />
        </div>
        <div className="min-w-0">
          <h1 className="truncate text-sm font-bold tracking-wide text-white">OPENHEADEND</h1>
          <p className="font-mono text-[10px] text-slate-400">MuMuDVB 2.1.0 NOC</p>
        </div>
      </div>

      {/* Navigation */}
      <nav className="flex-1 space-y-1 overflow-y-auto px-2.5 py-3">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => onSelectTab(item.id)}
              className={`flex w-full items-center justify-between rounded-md px-3 py-2 text-xs font-medium transition ${
                active
                  ? 'bg-blue-600/15 text-blue-300 ring-1 ring-inset ring-blue-500/30'
                  : 'text-slate-400 hover:bg-[#162033] hover:text-slate-100'
              }`}
            >
              <span className="flex items-center gap-2.5">
                <Icon className="h-4 w-4" />
                {item.label}
              </span>
              {item.id === 'dashboard' && onAir > 0 && (
                <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-emerald-300">
                  {onAir}
                </span>
              )}
              {item.id === 'multiplexes' && totalMux > 0 && (
                <span className="rounded bg-slate-700/60 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                  {totalMux}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Bottom Telemetry & User Panel */}
      <div className="space-y-2.5 border-t border-[#1f2a3d] p-3">
        <div className="flex items-center justify-between rounded-md border border-[#1f2a3d] bg-[#0b0f17] px-2.5 py-2 text-[11px]">
          <span className="flex items-center gap-1.5 text-slate-400">
            {wsConnected ? (
              <Wifi className="h-3.5 w-3.5 text-emerald-400" />
            ) : (
              <WifiOff className="h-3.5 w-3.5 text-rose-400" />
            )}
            Telemetría WS
          </span>
          <span
            className={`font-mono text-[10px] font-semibold ${
              wsConnected ? 'text-emerald-400' : 'text-rose-400'
            }`}
          >
            {wsConnected ? 'LIVE' : 'RETRY'}
          </span>
        </div>

        <div className="flex items-center justify-between px-1">
          <div className="min-w-0">
            <p className="truncate text-xs font-semibold text-slate-200">{user?.username || 'admin'}</p>
            <p className="font-mono text-[10px] uppercase text-slate-500">{user?.role || 'admin'}</p>
          </div>
          <div className="flex items-center gap-1">
            <button
              onClick={onOpenPasswordModal}
              title="Cambiar contraseña"
              className="rounded p-1.5 text-slate-400 transition hover:bg-[#192338] hover:text-slate-100"
            >
              <KeyRound className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={onLogout}
              title="Cerrar sesión"
              className="rounded p-1.5 text-slate-400 transition hover:bg-rose-500/20 hover:text-rose-300"
            >
              <LogOut className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
}
