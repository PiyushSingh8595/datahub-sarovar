// ==========================================================================
// API Client — XHR-based with in-memory cache (no timeout, let Trino run)
// SSO-based auth: id_token stored in sessionStorage
// ==========================================================================

const API_BASE = '';

// In-memory cache — data fetched once is reused across page navigations
const _cache = new Map();

// ── Auth token management (sessionStorage — cleared on tab close) ──
const _SESSION_TIMEOUT_MS = 2 * 60 * 60 * 1000; // 2 hours

function _getToken() {
  try { return sessionStorage.getItem('sarovar_token') || ''; } catch { return ''; }
}

function _setToken(token) {
  try {
    sessionStorage.setItem('sarovar_token', token);
    sessionStorage.setItem('sarovar_login_ts', String(Date.now()));
  } catch {}
}

function _setUser(user) {
  try { sessionStorage.setItem('sarovar_user', JSON.stringify(user)); } catch {}
}

function _clearAuth() {
  try {
    sessionStorage.removeItem('sarovar_token');
    sessionStorage.removeItem('sarovar_user');
    sessionStorage.removeItem('sso_state');
    sessionStorage.removeItem('sso_return_url');
    sessionStorage.removeItem('sarovar_login_ts');
  } catch {}
}

// ── Check session timeout (auto logout after 2 hours) ──
function _checkSessionTimeout() {
  try {
    const ts = sessionStorage.getItem('sarovar_login_ts');
    if (!ts) return false;
    const elapsed = Date.now() - parseInt(ts);
    if (elapsed > _SESSION_TIMEOUT_MS) {
      _clearAuth();
      _cache.clear();
      return true; // expired
    }
    return false;
  } catch { return false; }
}

// ── XHR GET (no timeout — let Trino take as long as it needs) ──
function xhrGet(url) {
  return new Promise((resolve, reject) => {
    // Auto logout if session expired
    if (_checkSessionTimeout()) {
      window.location.href = '/login';
      reject(new Error('Session expired'));
      return;
    }
    const xhr = new XMLHttpRequest();
    xhr.open('GET', url);
    const token = _getToken();
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    xhr.onload = () => {
      if (xhr.status === 401) {
        _clearAuth();
        if (window.location.pathname !== '/login' && window.location.pathname !== '/callback') {
          window.location.href = '/login';
        }
        reject(new Error('Session expired. Please login again.'));
        return;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch (e) {
          reject(new Error(`JSON parse error: ${e.message}`));
        }
      } else {
        reject(new Error(`HTTP ${xhr.status}: ${xhr.statusText}`));
      }
    };
    xhr.onerror = () => reject(new Error('Network error'));
    xhr.send();
  });
}

// ── XHR POST (no timeout) ──
function xhrPost(url, body) {
  return new Promise((resolve, reject) => {
    // Auto logout if session expired
    if (_checkSessionTimeout()) {
      window.location.href = '/login';
      reject(new Error('Session expired'));
      return;
    }
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.setRequestHeader('Content-Type', 'application/json');
    const token = _getToken();
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    xhr.onload = () => {
      if (xhr.status === 401) {
        _clearAuth();
        if (window.location.pathname !== '/login' && window.location.pathname !== '/callback') {
          window.location.href = '/login';
        }
        reject(new Error('Session expired. Please login again.'));
        return;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch (e) {
          reject(new Error(`JSON parse error: ${e.message}`));
        }
      } else {
        try {
          const errBody = JSON.parse(xhr.responseText);
          reject(new Error(errBody.error || errBody.detail || `HTTP ${xhr.status}`));
        } catch {
          reject(new Error(`HTTP ${xhr.status}: ${xhr.statusText}`));
        }
      }
    };
    xhr.onerror = () => reject(new Error('Network error'));
    xhr.send(JSON.stringify(body));
  });
}

// ── XHR POST Raw (returns full response body even on non-2xx, e.g. 403) ──
function xhrPostRaw(url, body) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.setRequestHeader('Content-Type', 'application/json');
    xhr.onload = () => {
      try {
        resolve(JSON.parse(xhr.responseText));
      } catch {
        reject(new Error(`HTTP ${xhr.status}: ${xhr.statusText}`));
      }
    };
    xhr.onerror = () => reject(new Error('Network error'));
    xhr.send(JSON.stringify(body));
  });
}

// ── GET with in-memory cache ──
async function getWithCache(url, ttl = 600) {
  const cached = _cache.get(url);
  if (cached && (Date.now() - cached.ts) / 1000 < ttl) {
    return cached.data;
  }
  const data = await xhrGet(url);
  _cache.set(url, { data, ts: Date.now() });
  return data;
}

export const api = {
  // ── Config (cached 1 hour) ──
  getConfig: () => getWithCache(`${API_BASE}/api/config`, 3600),

  // ── Tables (cached 10 min) ──
  getLatest: () => getWithCache(`${API_BASE}/api/tables/latest`, 600),
  getHistory: (table) => getWithCache(`${API_BASE}/api/tables/history?table=${encodeURIComponent(table)}`, 600),
  getSchema: (table) => getWithCache(`${API_BASE}/api/tables/schema?table=${encodeURIComponent(table)}`, 600),
  getDetail: (table) => getWithCache(`${API_BASE}/api/tables/detail?table=${encodeURIComponent(table)}`, 600),

  // ── Query/User metrics (cached 10 min) ──
  getQueryMetrics: (table, days = 7) => getWithCache(`${API_BASE}/api/query-metrics?table=${encodeURIComponent(table)}&days=${days}`, 600),
  getUserMetrics: (table, days = 7) => getWithCache(`${API_BASE}/api/user-metrics?table=${encodeURIComponent(table)}&days=${days}`, 600),

  // ── GLM Analysis ──
  getDetailAnalysis: (table) => xhrPost(`${API_BASE}/api/glm/detail-analysis`, { table }),
  getQueryMetricsAnalysis: (table, days = 7) => xhrPost(`${API_BASE}/api/glm/query-metrics-analysis`, { table, days }),
  getUserMetricsAnalysis: (table, days = 7) => xhrPost(`${API_BASE}/api/glm/user-metrics-analysis`, { table, days }),

  // ── CSV ──
  downloadCSV: () => {
    // For CSV download, open with auth token in URL
    const token = _getToken();
    window.open(`${API_BASE}/api/download/csv?token=${encodeURIComponent(token)}`, '_blank');
  },

  // ── Cache controls ──
  clearCache: () => xhrPost(`${API_BASE}/api/cache/clear`, {}),
  clearClientCache: () => { _cache.clear(); },

  // ── Settings: Thresholds ──
  getThresholds: () => getWithCache(`${API_BASE}/api/settings/thresholds`, 300),
  updateThreshold: (name, value, warn, crit) => xhrPost(`${API_BASE}/api/settings/thresholds/${encodeURIComponent(name)}`, { value, warn, crit }),

  // ── Settings: Rules ──
  getRules: () => getWithCache(`${API_BASE}/api/settings/rules`, 300),
  updateRule: (ruleId, param1Value, param2Value, isActive) => xhrPost(`${API_BASE}/api/settings/rules/${encodeURIComponent(ruleId)}`, { param1_value: param1Value, param2_value: param2Value, is_active: isActive }),

  // ── Settings: Compaction Tables ──
  getCompaction: () => getWithCache(`${API_BASE}/api/settings/compaction`, 300),
  addCompaction: (fullTableName) => xhrPost(`${API_BASE}/api/settings/compaction/add`, { full_table_name: fullTableName }),
  removeCompaction: (fullTableName) => xhrPost(`${API_BASE}/api/settings/compaction/remove`, { full_table_name: fullTableName }),

  // ── Settings: Audit Log ──
  getAuditLog: () => getWithCache(`${API_BASE}/api/settings/audit`, 60),

  // ── Health ──
  health: () => getWithCache(`${API_BASE}/api/health`, 60),

  // ── SSO Auth ──
  getSSOConfig: () => xhrGet(`${API_BASE}/api/sso/config`),
  ssoCallback: (code, state) => xhrPost(`${API_BASE}/api/auth/callback`, { code, state }),
  ssoVerify: (idToken) => xhrPostRaw(`${API_BASE}/api/auth/verify`, { id_token: idToken }),
  devLogin: () => xhrPost(`${API_BASE}/api/auth/dev-login`, {}),
  getCurrentUser: () => {
    try { return JSON.parse(sessionStorage.getItem('sarovar_user') || 'null'); } catch { return null; }
  },
  isLoggedIn: () => {
    if (!_getToken()) return false;
    if (_checkSessionTimeout()) return false;
    return true;
  },
  hasRole: (minRole) => {
    const user = api.getCurrentUser();
    if (!user) return false;
    const hierarchy = { viewer: 1, editor: 2, admin: 3 };
    return (hierarchy[user.role] || 0) >= (hierarchy[minRole] || 0);
  },
  setAuth: (token, user) => { _setToken(token); _setUser(user); },
  logout: () => {
    _clearAuth();
    _cache.clear();
  },

  // ── Session timeout check (for periodic timer) ──
  isSessionExpired: () => _checkSessionTimeout(),

  // ── User Management (admin only) ──
  getUsers: () => getWithCache(`${API_BASE}/api/users`, 60),
  addUser: (adid, displayName, role) => xhrPost(`${API_BASE}/api/users`, { adid, display_name: displayName, role }),
  updateUser: (adid, role, isActive) => xhrPost(`${API_BASE}/api/users/${encodeURIComponent(adid)}/update`, { role, is_active: isActive }),
  removeUser: (adid) => xhrPost(`${API_BASE}/api/users/${encodeURIComponent(adid)}/delete`, {}),
};
