import React, { useCallback, useEffect, useRef, useState } from 'react';
import { CheckCircle2, AlertCircle, X } from 'lucide-react';
import { api, buildWsUrl, clearSession, getStoredUser, getToken } from './api/client.js';
import Sidebar from './components/Sidebar.jsx';
import LoginPage from './components/LoginPage.jsx';
import DashboardView from './components/DashboardView.jsx';
import AdaptersView from './components/AdaptersView.jsx';
import ScannerView from './components/ScannerView.jsx';
import MultiplexesView from './components/MultiplexesView.jsx';
import RestreamView from './components/RestreamView.jsx';
import SoftcamView from './components/SoftcamView.jsx';
import PlaylistView from './components/PlaylistView.jsx';
import EpgView from './components/EpgView.jsx';
import AlertsView from './components/AlertsView.jsx';
import UsersSessionsView from './components/UsersSessionsView.jsx';
import BackupView from './components/BackupView.jsx';
import LogsView from './components/LogsView.jsx';
import StreamPlayerModal from './components/StreamPlayerModal.jsx';
import StreamAnalyzeModal from './components/StreamAnalyzeModal.jsx';
import TunerHistoryModal from './components/TunerHistoryModal.jsx';

export default function App() {
  const [user, setUser] = useState(() => (getToken() ? getStoredUser() : null));
  const [activeTab, setActiveTab] = useState('dashboard');
  const [telemetry, setTelemetry] = useState(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [previewStream, setPreviewStream] = useState(null);
  const [analyzeStream, setAnalyzeStream] = useState(null);
  const [historyMux, setHistoryMux] = useState(null);
  const [toast, setToast] = useState(null);
  const [passwordModal, setPasswordModal] = useState(false);
  const [pwForm, setPwForm] = useState({ current: '', next: '' });

  const wsRef = useRef(null);
  const reconnectTimer = useRef(null);

  const notify = useCallback((message, type = 'success') => {
    setToast({ message, type, id: Date.now() });
  }, []);

  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(t);
  }, [toast]);

  // Listen for 401 global unauthorized event
  useEffect(() => {
    const onUnauth = () => {
      setUser(null);
      setTelemetry(null);
    };
    window.addEventListener('openheadend:unauthorized', onUnauth);
    return () => window.removeEventListener('openheadend:unauthorized', onUnauth);
  }, []);

  // Validate stored token on load without triggering unnecessary WS reconnects
  useEffect(() => {
    if (!getToken()) return;
    api
      .me()
      .then((me) =>
        setUser((prev) =>
          prev && prev.username === me.username && prev.role === me.role
            ? prev
            : { username: me.username, role: me.role }
        )
      )
      .catch(() => {
        clearSession();
        setUser(null);
      });
  }, []);

  // Live WebSocket telemetry with auto-reconnect
  const username = user?.username || '';
  useEffect(() => {
    if (!username) return undefined;

    let cancelled = false;

    const connect = () => {
      if (cancelled) return;
      const ws = new WebSocket(buildWsUrl('/ws/telemetry'));
      wsRef.current = ws;

      ws.onopen = () => {
        if (cancelled) {
          ws.close();
          return;
        }
        setWsConnected(true);
      };
      ws.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data);
          if (data.type === 'ping') return;
          setTelemetry(data);
        } catch {
          // ignore
        }
      };
      ws.onclose = () => {
        setWsConnected(false);
        if (!cancelled) {
          reconnectTimer.current = setTimeout(connect, 3000);
        }
      };
      ws.onerror = () => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.close();
        }
      };
    };

    // Immediate HTTP fetch so UI populates right away
    api.getTelemetry().then(setTelemetry).catch(() => {});
    connect();

    return () => {
      cancelled = true;
      clearTimeout(reconnectTimer.current);
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.close();
      }
    };
  }, [username]);

  const handleLogout = () => {
    clearSession();
    setUser(null);
    setTelemetry(null);
  };

  const handleChangePassword = async (e) => {
    e.preventDefault();
    try {
      await api.changePassword(pwForm.current, pwForm.next);
      notify('Contraseña actualizada correctamente.');
      setPasswordModal(false);
      setPwForm({ current: '', next: '' });
    } catch (err) {
      notify(err.message || 'Error actualizando contraseña', 'error');
    }
  };

  if (!user) {
    return <LoginPage onAuthenticated={(u) => setUser(u)} />;
  }

  return (
    <div className="flex h-screen overflow-hidden bg-[#0b0f17] text-slate-100">
      <Sidebar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        wsConnected={wsConnected}
        user={user}
        onLogout={handleLogout}
        onOpenPasswordModal={() => setPasswordModal(true)}
        telemetry={telemetry}
      />

      <main className="flex-1 overflow-y-auto p-5">
        {activeTab === 'dashboard' && (
          <DashboardView
            telemetry={telemetry}
            onPreviewStream={setPreviewStream}
            onAnalyzeStream={setAnalyzeStream}
            onShowHistory={setHistoryMux}
            onNotify={notify}
            onNavigate={setActiveTab}
          />
        )}
        {activeTab === 'adapters' && <AdaptersView onNotify={notify} />}
        {activeTab === 'scanner' && <ScannerView onNotify={notify} onNavigate={setActiveTab} />}
        {activeTab === 'multiplexes' && <MultiplexesView onNotify={notify} />}
        {activeTab === 'restreams' && (
          <RestreamView onPreviewStream={setPreviewStream} onNotify={notify} />
        )}
        {activeTab === 'softcams' && <SoftcamView onNotify={notify} />}
        {activeTab === 'playlist' && <PlaylistView telemetry={telemetry} onNotify={notify} />}
        {activeTab === 'epg' && <EpgView telemetry={telemetry} onNotify={notify} />}
        {activeTab === 'alerts' && <AlertsView telemetry={telemetry} onNotify={notify} />}
        {activeTab === 'sessions' && (
          <UsersSessionsView currentUser={user} onNotify={notify} />
        )}
        {activeTab === 'backup' && <BackupView onNotify={notify} />}
        {activeTab === 'logs' && <LogsView telemetry={telemetry} />}
      </main>

      {/* Live MPEG-TS / HLS Stream Player */}
      {previewStream && (
        <StreamPlayerModal
          stream={previewStream}
          onClose={() => setPreviewStream(null)}
          onNotify={notify}
        />
      )}

      {/* Astra-style Stream & PID Analyzer */}
      {analyzeStream && (
        <StreamAnalyzeModal
          stream={analyzeStream}
          onClose={() => setAnalyzeStream(null)}
          onNotify={notify}
        />
      )}

      {/* 24h RF & Bitrate History Chart Modal */}
      {historyMux && (
        <TunerHistoryModal
          multiplex={historyMux}
          onClose={() => setHistoryMux(null)}
        />
      )}

      {/* Change Password Modal */}
      {passwordModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <form
            onSubmit={handleChangePassword}
            className="w-full max-w-sm rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[#1f2a3d] px-4 py-3">
              <h3 className="text-sm font-bold text-white">Cambiar Contraseña</h3>
              <button
                type="button"
                onClick={() => setPasswordModal(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3 p-4 text-xs">
              <div>
                <label className="mb-1 block text-slate-400">Contraseña actual</label>
                <input
                  type="password"
                  value={pwForm.current}
                  onChange={(e) => setPwForm({ ...pwForm, current: e.target.value })}
                  className="noc-input"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-slate-400">Nueva contraseña (mín. 6 caracteres)</label>
                <input
                  type="password"
                  minLength={6}
                  value={pwForm.next}
                  onChange={(e) => setPwForm({ ...pwForm, next: e.target.value })}
                  className="noc-input"
                  required
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t border-[#1f2a3d] px-4 py-3">
              <button
                type="button"
                onClick={() => setPasswordModal(false)}
                className="noc-btn-secondary"
              >
                Cancelar
              </button>
              <button type="submit" className="noc-btn-primary">
                Actualizar
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Toast Notification */}
      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-lg border px-4 py-2.5 text-xs font-medium shadow-xl ${
            toast.type === 'error'
              ? 'border-rose-500/40 bg-rose-950/95 text-rose-200'
              : toast.type === 'warn'
              ? 'border-amber-500/40 bg-amber-950/95 text-amber-200'
              : 'border-emerald-500/40 bg-emerald-950/95 text-emerald-200'
          }`}
        >
          {toast.type === 'error' ? (
            <AlertCircle className="h-4 w-4 text-rose-400" />
          ) : (
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          )}
          <span>{toast.message}</span>
        </div>
      )}
    </div>
  );
}
