import React from 'react';
import { Activity, Cpu, HardDrive, Radio, Tv, UploadCloud } from 'lucide-react';

export default function TopStatsBar({ telemetry }) {
  const summary = telemetry?.summary || {};
  const system = telemetry?.system || {};

  const cards = [
    {
      label: 'Adaptadores Físicos',
      value: summary.physical_adapters ?? 0,
      sub: 'Sintonizadores /dev/dvb',
      icon: HardDrive,
      accent: 'text-sky-400 bg-sky-500/10 border-sky-500/20',
    },
    {
      label: 'Múltiplex Activos',
      value: `${summary.active_multiplexes ?? 0} / ${summary.total_multiplexes ?? 0}`,
      sub: 'Servicios mumudvb@tuner',
      icon: Radio,
      accent: 'text-indigo-400 bg-indigo-500/10 border-indigo-500/20',
    },
    {
      label: 'Canales en Transmisión',
      value: `${summary.on_air_channels ?? 0} / ${summary.total_channels ?? 0}`,
      sub: `${(summary.total_stream_mbps ?? 0).toFixed(2)} Mbps agregado`,
      icon: Tv,
      accent: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/20',
    },
    {
      label: 'CPU / RAM Servidor',
      value: `${(system.cpu_percent ?? 0).toFixed(0)}% / ${(system.ram_percent ?? 0).toFixed(0)}%`,
      sub: `${(system.ram_used_gb ?? 0).toFixed(1)} / ${(system.ram_total_gb ?? 0).toFixed(1)} GB`,
      icon: Cpu,
      accent: 'text-amber-400 bg-amber-500/10 border-amber-500/20',
    },
    {
      label: 'Tráfico Saliente (TX)',
      value: `${(system.net_tx_mbps ?? 0).toFixed(2)} Mbps`,
      sub: `RX ${(system.net_rx_mbps ?? 0).toFixed(2)} Mbps • ${system.server_ip || '127.0.0.1'}`,
      icon: UploadCloud,
      accent: 'text-cyan-400 bg-cyan-500/10 border-cyan-500/20',
    },
  ];

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
      {cards.map((card) => {
        const Icon = card.icon;
        return (
          <div
            key={card.label}
            className="flex items-center justify-between rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3 shadow-sm"
          >
            <div className="min-w-0">
              <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                {card.label}
              </p>
              <p className="mt-1 truncate font-mono text-xl font-bold tabular-nums text-white">
                {card.value}
              </p>
              <p className="mt-0.5 truncate text-[11px] text-slate-400">{card.sub}</p>
            </div>
            <div className={`ml-3 flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border ${card.accent}`}>
              <Icon className="h-5 w-5" />
            </div>
          </div>
        );
      })}
    </div>
  );
}
