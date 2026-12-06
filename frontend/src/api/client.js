const TOKEN_KEY = 'openheadend_token';
const USER_KEY = 'openheadend_user';

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || '';
}

export function setSession(token, user) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export function getStoredUser() {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function buildWsUrl(path) {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const token = encodeURIComponent(getToken());
  const sep = path.includes('?') ? '&' : '?';
  return `${proto}//${window.location.host}${path}${sep}token=${token}`;
}

export async function copyToClipboard(text) {
  if (!text) return false;
  if (window.isSecureContext && navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback below
    }
  }
  const textarea = document.createElement('textarea');
  textarea.value = text;
  textarea.setAttribute('readonly', '');
  textarea.style.position = 'fixed';
  textarea.style.top = '-9999px';
  textarea.style.left = '-9999px';
  document.body.appendChild(textarea);
  textarea.focus();
  textarea.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch {
    ok = false;
  }
  document.body.removeChild(textarea);
  return ok;
}

export async function apiRequest(path, options = {}) {
  const token = getToken();
  const headers = {
    ...(options.headers || {}),
  };

  if (!(options.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(path, {
    ...options,
    headers,
  });

  if (response.status === 401) {
    clearSession();
    window.dispatchEvent(new Event('openheadend:unauthorized'));
  }

  const contentType = response.headers.get('content-type') || '';
  const data = contentType.includes('application/json')
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const error = new Error(
      typeof data === 'object' && data !== null
        ? typeof data.detail === 'string'
          ? data.detail
          : data.detail?.message || JSON.stringify(data.detail || data)
        : String(data || `HTTP ${response.status}`)
    );
    error.status = response.status;
    error.detail = typeof data === 'object' ? data.detail : data;
    throw error;
  }

  return data;
}

export const api = {
  login: (username, password) =>
    apiRequest('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  me: () => apiRequest('/api/auth/me'),
  changePassword: (current_password, new_password) =>
    apiRequest('/api/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password, new_password }),
    }),
  listUsers: () => apiRequest('/api/auth/users'),
  createUser: (payload) =>
    apiRequest('/api/auth/users', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteUser: (id) => apiRequest(`/api/auth/users/${id}`, { method: 'DELETE' }),

  // Adapters
  listAdapters: (refresh = false) => apiRequest(`/api/adapters?refresh=${refresh}`),
  detectAdapters: () => apiRequest('/api/adapters/detect', { method: 'POST' }),
  previewUdevRules: () => apiRequest('/api/adapters/udev/preview'),
  applyUdevRules: () => apiRequest('/api/adapters/udev/apply', { method: 'POST' }),
  updateAdapter: (adapterNum, payload) =>
    apiRequest(`/api/adapters/${adapterNum}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  createSatSymlinks: (adapterNum) =>
    apiRequest(`/api/adapters/${adapterNum}/sat-symlinks`, { method: 'POST' }),
  adapterServiceAction: (adapterNum, action) =>
    apiRequest(`/api/adapters/${adapterNum}/service`, {
      method: 'POST',
      body: JSON.stringify({ action }),
    }),
  checkAdapterBusy: (adapterNum, frontend = 0) =>
    apiRequest(`/api/adapters/${adapterNum}/busy?frontend=${frontend}`),

  // Multiplexes
  listMultiplexes: () => apiRequest('/api/multiplexes'),
  importExistingMultiplexes: () =>
    apiRequest('/api/multiplexes/import-existing', { method: 'POST' }),
  restartAllMultiplexes: () =>
    apiRequest('/api/multiplexes/restart-all', { method: 'POST' }),
  createMultiplex: (payload) =>
    apiRequest('/api/multiplexes', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateMultiplex: (id, payload) =>
    apiRequest(`/api/multiplexes/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteMultiplex: (id) =>
    apiRequest(`/api/multiplexes/${id}`, { method: 'DELETE' }),
  previewMultiplexConfig: (payload) =>
    apiRequest('/api/multiplexes/preview-config', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateMultiplexRawConfig: (id, payload) =>
    apiRequest(`/api/multiplexes/${id}/raw-config`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  applyMultiplex: (id) =>
    apiRequest(`/api/multiplexes/${id}/apply`, { method: 'POST' }),
  multiplexServiceAction: (id, action) =>
    apiRequest(`/api/multiplexes/${id}/service`, {
      method: 'POST',
      body: JSON.stringify({ action }),
    }),

  // Scanner
  listScanPlans: () => apiRequest('/api/scanner/plans'),
  startScan: (payload) =>
    apiRequest('/api/scanner/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stopScan: (jobId) => apiRequest(`/api/scanner/${jobId}/stop`, { method: 'POST' }),
  listScanJobs: () => apiRequest('/api/scanner/jobs'),
  getScanJob: (jobId) => apiRequest(`/api/scanner/jobs/${jobId}`),
  createMultiplexFromScan: (payload) =>
    apiRequest('/api/scanner/create-multiplex', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Streams, Channels, HTTP Play Security & Logs
  getTelemetry: () => apiRequest('/api/streams/telemetry'),
  analyzeStream: (muxId, sid, probe = false) =>
    apiRequest(`/api/streams/analyze/${muxId}/${sid}?probe=${probe}`),
  getMasterPlaylist: (mode = 'play', online = false) =>
    apiRequest(`/api/playlist/master.m3u?mode=${mode}&online=${online}`),
  listChannels: () => apiRequest('/api/channels'),
  updateChannel: (channelId, payload) =>
    apiRequest(`/api/channels/${channelId}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  getHttpPlaySettings: () => apiRequest('/api/settings/http-play'),
  updateHttpPlaySettings: (payload) =>
    apiRequest('/api/settings/http-play', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  regenerateHttpPlayToken: () =>
    apiRequest('/api/settings/http-play/regenerate-token', { method: 'POST' }),
  exportBackup: () => apiRequest('/api/backup/export'),
  importBackup: (payload) =>
    apiRequest('/api/backup/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getAlertSettings: () => apiRequest('/api/alerts/settings'),
  updateAlertSettings: (payload) =>
    apiRequest('/api/alerts/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  sendTestAlert: () => apiRequest('/api/alerts/test', { method: 'POST' }),
  listAlertEvents: (limit = 80) => apiRequest(`/api/alerts/events?limit=${limit}`),
  clearAlertEvents: () => apiRequest('/api/alerts/events', { method: 'DELETE' }),
  getMultiplexHistory: (muxId, hours = 24) =>
    apiRequest(`/api/metrics/history/${muxId}?hours=${hours}`),
  listEpgPrograms: (limit = 200) => apiRequest(`/api/epg/programs?limit=${limit}`),
  refreshEpg: (duration = 4.5) =>
    apiRequest(`/api/epg/refresh?duration=${duration}`, { method: 'POST' }),
  listSoftcams: () => apiRequest('/api/softcams'),
  createSoftcam: (payload) =>
    apiRequest('/api/softcams', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateSoftcam: (id, payload) =>
    apiRequest(`/api/softcams/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteSoftcam: (id) => apiRequest(`/api/softcams/${id}`, { method: 'DELETE' }),
  softcamServiceAction: (action) =>
    apiRequest('/api/softcams/service', {
      method: 'POST',
      body: JSON.stringify({ action }),
    }),
  previewSoftcamConfigs: () => apiRequest('/api/softcams/preview-configs'),
  listRestreams: () => apiRequest('/api/restreams'),
  createRestream: (payload) =>
    apiRequest('/api/restreams', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateRestream: (id, payload) =>
    apiRequest(`/api/restreams/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteRestream: (id) => apiRequest(`/api/restreams/${id}`, { method: 'DELETE' }),
  restreamAction: (id, action) =>
    apiRequest(`/api/restreams/${id}/action?action=${action}`, { method: 'POST' }),
  listSessions: () => apiRequest('/api/sessions'),
  kickSession: (sessionId) => apiRequest(`/api/sessions/${sessionId}`, { method: 'DELETE' }),
  listIptvClients: () => apiRequest('/api/iptv-clients'),
  createIptvClient: (payload) =>
    apiRequest('/api/iptv-clients', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateIptvClient: (id, payload) =>
    apiRequest(`/api/iptv-clients/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteIptvClient: (id) => apiRequest(`/api/iptv-clients/${id}`, { method: 'DELETE' }),
  getTlsStatus: () => apiRequest('/api/tls/status'),
  updateTlsConfig: (payload) =>
    apiRequest('/api/tls/config', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  generateSelfSignedCert: (payload) =>
    apiRequest('/api/tls/generate-self-signed', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  restartPanelService: () => apiRequest('/api/tls/restart-panel', { method: 'POST' }),
  getLogs: (instance, lines = 200, level = 'ALL') =>
    apiRequest(`/api/logs/${instance}?lines=${lines}&level=${level}`),
};
