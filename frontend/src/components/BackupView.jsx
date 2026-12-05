import React, { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  DatabaseBackup,
  Download,
  FileJson,
  Upload,
} from 'lucide-react';
import { api } from '../api/client.js';

export default function BackupView({ onNotify }) {
  const [exporting, setExporting] = useState(false);
  const [importing, setImporting] = useState(false);
  const [parsedBackup, setParsedBackup] = useState(null);
  const [fileName, setFileName] = useState('');
  const [writeConfigs, setWriteConfigs] = useState(true);
  const [restartServices, setRestartServices] = useState(false);
  const [restoreResult, setRestoreResult] = useState(null);

  const handleExport = async () => {
    setExporting(true);
    try {
      const data = await api.exportBackup();
      const jsonStr = JSON.stringify(data, null, 2);
      const blob = new Blob([jsonStr], { type: 'application/json;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
      const a = document.createElement('a');
      a.href = url;
      a.download = `openheadend-backup-${stamp}.json`;
      a.click();
      URL.revokeObjectURL(url);
      onNotify?.(
        `Backup exportado: ${data.adapters?.length || 0} adaptadores, ${data.multiplexes?.length || 0} múltiplex.`
      );
    } catch (err) {
      onNotify?.(err.message || 'Error exportando backup', 'error');
    } finally {
      setExporting(false);
    }
  };

  const handleFileChange = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setFileName(file.name);
    setRestoreResult(null);
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const obj = JSON.parse(String(reader.result || '{}'));
        if (obj.app !== 'OpenHeadend') {
          throw new Error('El archivo no corresponde a un backup válido de OpenHeadend.');
        }
        setParsedBackup(obj);
      } catch (err) {
        setParsedBackup(null);
        onNotify?.(err.message || 'JSON inválido', 'error');
      }
    };
    reader.readAsText(file);
  };

  const handleRestore = async () => {
    if (!parsedBackup) return;
    setImporting(true);
    setRestoreResult(null);
    try {
      const res = await api.importBackup({
        backup: parsedBackup,
        write_configs: writeConfigs,
        restart_services: restartServices,
      });
      setRestoreResult(res.stats);
      onNotify?.(res.message || 'Respaldo restaurado correctamente.');
    } catch (err) {
      onNotify?.(err.message || 'Error restaurando backup', 'error');
    } finally {
      setImporting(false);
    }
  };

  const totalBackupChannels = parsedBackup
    ? (parsedBackup.multiplexes || []).reduce((acc, m) => acc + (m.channels?.length || 0), 0)
    : 0;

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-[#1f2a3d] bg-[#111827] px-4 py-3">
        <div className="flex items-center gap-2">
          <DatabaseBackup className="h-4 w-4 text-blue-400" />
          <div>
            <h2 className="text-sm font-bold text-white">Backup y Restauración Completa (JSON)</h2>
            <p className="text-xs text-slate-400">
              Exporta o restaura toda tu cabecera (adaptadores, alias, múltiplex, archivos <code>.conf</code>, canales, logos, failover y seguridad HTTP Play) para migrar o clonar servidores en segundos.
            </p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Export Card */}
        <div className="flex flex-col justify-between rounded-lg border border-[#1f2a3d] bg-[#111827] p-5">
          <div>
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500/15 text-emerald-400">
                <Download className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-white">Exportar Respaldo Completo</h3>
                <p className="text-xs text-slate-400">Descarga un único archivo JSON portable</p>
              </div>
            </div>

            <ul className="mt-4 space-y-1.5 text-xs text-slate-300">
              <li>• Adaptadores DVB físicos, alias y estándares asignados</li>
              <li>• Todos los múltiplex y su contenido real de <code>/etc/mumudvb/configs/*.conf</code></li>
              <li>• Canales, nombres amigables, categorías, logos, orden y URLs de Failover</li>
              <li>• Políticas de seguridad HTTP Play (Token y lista blanca de IPs)</li>
            </ul>
          </div>

          <button
            onClick={handleExport}
            disabled={exporting}
            className="noc-btn-primary mt-5 w-full py-2.5 text-xs"
          >
            <Download className="h-4 w-4" />
            {exporting ? 'Generando archivo JSON...' : 'Descargar Backup Completo (.json)'}
          </button>
        </div>

        {/* Import / Restore Card */}
        <div className="flex flex-col justify-between rounded-lg border border-[#1f2a3d] bg-[#111827] p-5">
          <div className="space-y-4">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-500/15 text-blue-400">
                <Upload className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-white">Restaurar desde Backup JSON</h3>
                <p className="text-xs text-slate-400">Importa y recrea la configuración en este servidor</p>
              </div>
            </div>

            <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-[#2c3f60] bg-[#0b101b] p-5 text-center transition hover:border-blue-500/60">
              <FileJson className="mb-2 h-7 w-7 text-slate-400" />
              <span className="text-xs font-medium text-slate-200">
                {fileName || 'Haz clic para seleccionar archivo openheadend-backup-*.json'}
              </span>
              <input
                type="file"
                accept=".json,application/json"
                onChange={handleFileChange}
                className="hidden"
              />
            </label>

            {parsedBackup && (
              <div className="rounded-md border border-blue-500/30 bg-blue-500/10 p-3 font-mono text-[11px] text-blue-200">
                <div>Exportado: {parsedBackup.exported_at}</div>
                <div className="mt-1">
                  Adaptadores: <strong>{parsedBackup.adapters?.length || 0}</strong> • Múltiplex:{' '}
                  <strong>{parsedBackup.multiplexes?.length || 0}</strong> • Canales:{' '}
                  <strong>{totalBackupChannels}</strong>
                </div>
              </div>
            )}

            <div className="space-y-2 text-xs text-slate-300">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={writeConfigs}
                  onChange={(e) => setWriteConfigs(e.target.checked)}
                />
                Escribir archivos <code>/etc/mumudvb/configs/*.conf</code> en disco
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={restartServices}
                  onChange={(e) => setRestartServices(e.target.checked)}
                />
                Reiniciar servicios <code>mumudvb@*</code> automáticamente al finalizar
              </label>
            </div>
          </div>

          <button
            onClick={handleRestore}
            disabled={!parsedBackup || importing}
            className="noc-btn-primary mt-5 w-full py-2.5 text-xs"
          >
            <Upload className="h-4 w-4" />
            {importing ? 'Restaurando configuración...' : 'Restaurar Cabecera'}
          </button>
        </div>
      </div>

      {restoreResult && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-950/30 p-4 text-xs">
          <div className="flex items-center gap-2 font-bold text-emerald-300">
            <CheckCircle2 className="h-4 w-4" />
            Restauración completada
          </div>
          <div className="mt-2 grid grid-cols-2 gap-2 font-mono text-[11px] text-slate-200 sm:grid-cols-6">
            <div>Ajustes: {restoreResult.settings_restored}</div>
            <div>Adaptadores: {restoreResult.adapters_restored}</div>
            <div>Múltiplex: {restoreResult.multiplexes_restored}</div>
            <div>Canales: {restoreResult.channels_restored}</div>
            <div>Configs .conf: {restoreResult.configs_written}</div>
            <div>Reiniciados: {restoreResult.services_restarted}</div>
          </div>
          {restoreResult.warnings?.length > 0 && (
            <div className="mt-3 rounded border border-amber-500/30 bg-amber-950/40 p-2.5 text-amber-200">
              <div className="mb-1 flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="h-3.5 w-3.5" /> Avisos:
              </div>
              {restoreResult.warnings.map((w, i) => (
                <div key={i} className="font-mono text-[10px]">
                  • {w}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
