import React, { useState } from 'react';
import { Lock, Radio, User } from 'lucide-react';
import { api, setSession } from '../api/client.js';

export default function LoginPage({ onAuthenticated }) {
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await api.login(username.trim(), password);
      setSession(res.access_token, { username: res.username, role: res.role });
      onAuthenticated({ username: res.username, role: res.role });
    } catch (err) {
      setError(err.message || 'Credenciales inválidas.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#0b0f17] px-4">
      <div className="w-full max-w-sm rounded-xl border border-[#1f2a3d] bg-[#111827] p-7 shadow-2xl">
        <div className="mb-6 flex flex-col items-center text-center">
          <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-blue-600/20 text-blue-400 ring-1 ring-blue-500/40">
            <Radio className="h-6 w-6" />
          </div>
          <h1 className="text-lg font-bold tracking-wider text-white">OPENHEADEND</h1>
          <p className="mt-1 text-xs text-slate-400">
            DVB / ISDB-T / IPTV Headend Control Panel
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Usuario</label>
            <div className="relative">
              <User className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="noc-input pl-9"
                placeholder="admin"
                required
                autoFocus
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Contraseña</label>
            <div className="relative">
              <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="noc-input pl-9"
                placeholder="••••••••"
                required
              />
            </div>
          </div>

          {error && (
            <div className="rounded-md border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="noc-btn-primary w-full py-2 text-sm"
          >
            {loading ? 'Verificando...' : 'Iniciar Sesión'}
          </button>
        </form>

        <p className="mt-5 text-center font-mono text-[10px] text-slate-500">
          MuMuDVB 2.1.0 • dvbv5-scan • Ubuntu 22.04 LTS
        </p>
      </div>
    </div>
  );
}
