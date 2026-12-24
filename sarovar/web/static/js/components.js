// ==========================================================================
// Shared UI Components — header, footer, nav, cards, tables, loaders
// ==========================================================================

import { healthDotIcon, severityBadge, compactionBadge, healthBadge, parseTableName } from './utils.js?v30';
import { api } from './api.js';

// ── Header ──
export function renderHeader() {
  const user = api.getCurrentUser();
  const userSection = user
    ? `<div style="display:flex;align-items:center;gap:12px;margin-left:auto;">
        <div style="text-align:right;">
          <div style="font-size:13px;font-weight:600;color:var(--gray-700);">${user.display_name || user.username}</div>
          <div style="font-size:11px;color:var(--gray-400);text-transform:uppercase;">${user.role}</div>
        </div>
        <div style="width:36px;height:36px;border-radius:50%;background:var(--orange);color:white;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:14px;">
          ${(user.display_name || user.username || '?').charAt(0).toUpperCase()}
        </div>
        <a href="/login" data-route onclick="window.__sarovarLogout()" title="Logout" style="color:var(--gray-500);text-decoration:none;display:flex;align-items:center;">
          <span class="material-icons" style="font-size:20px;">logout</span>
        </a>
      </div>`
    : `<a href="/login" data-route style="display:flex;align-items:center;gap:6px;padding:6px 16px;border:1px solid var(--gray-300);border-radius:8px;color:var(--gray-600);text-decoration:none;font-size:13px;font-weight:600;margin-left:auto;">
        <span class="material-icons" style="font-size:18px;">login</span>Login
      </a>`;

  return `
    <header class="app-header">
      <div class="header-inner">
        <a href="/dashboard" class="header-logo-link" data-route>
          <img src="/static/img/logo.png" alt="Sarovar" class="header-logo">
          <div class="header-titles">
            <h1>Sarovar</h1>
            <div class="tagline">Table Health and Monitoring Dashboard</div>
          </div>
        </a>
        ${userSection}
      </div>
    </header>
  `;
}

// ── Nav bar ──
const NAV_TABS = [
  { path: '/dashboard', label: 'Dashboard', icon: 'dashboard' },
  { path: '/tables', label: 'Tables', icon: 'table_chart' },
  { path: '/insights', label: 'Insights', icon: 'lightbulb' },
  { path: '/manifests', label: 'Manifests', icon: 'folder_open' },
  { path: '/snapshots', label: 'Snapshots', icon: 'camera' },
  { path: '/hygiene', label: 'Hygiene', icon: 'cleaning_services' },
  { path: '/settings', label: 'Settings', icon: 'settings' },
];

export function renderNav(currentPath) {
  const tabs = NAV_TABS.filter(tab => {
    if (tab.adminOnly && !api.hasRole('admin')) return false;
    return true;
  }).map(tab => {
    const active = currentPath === tab.path ? 'active' : '';
    return `<a href="${tab.path}" class="nav-tab ${active}" data-route="${tab.path}">
      <span class="material-icons">${tab.icon}</span>
      ${tab.label}
    </a>`;
  }).join('');
  return `<nav class="nav-bar"><div class="nav-inner">${tabs}</div></nav>`;
}

// ── Footer ──
export function renderFooter() {
  return `
    <footer class="app-footer">
      Sarovar — Iceberg Table Health Observatory &middot; Powered by Trino, Spark Connect &amp; GLM
    </footer>
  `;
}

// ── Scroll buttons ──
export function renderScrollButtons() {
  return `
    <button class="scroll-btn top" onclick="window.scrollTo({top:0,behavior:'smooth'})" title="Scroll to top">
      <span class="material-icons">arrow_upward</span>
    </button>
    <button class="scroll-btn bottom" onclick="window.scrollTo({top:document.body.scrollHeight,behavior:'smooth'})" title="Scroll to bottom">
      <span class="material-icons">arrow_downward</span>
    </button>
  `;
}

// ── Full-screen loader ──
export function renderLoader(text = 'Loading data...', subtext = '') {
  return `
    <div class="fullscreen-loader">
      <div class="spinner"></div>
      <div class="text">${text}</div>
      ${subtext ? `<div class="subtext">${subtext}</div>` : ''}
    </div>
  `;
}

// ── Skeleton cards ──
export function renderSkeletons(count = 4) {
  let html = '<div class="metric-grid">';
  for (let i = 0; i < count; i++) {
    html += `<div class="metric-card"><div class="skeleton skeleton-line" style="width:60%"></div><div class="skeleton" style="height:28px;width:40%"></div></div>`;
  }
  html += '</div>';
  return html;
}

// ── Skeleton section (card with title + content placeholder) ──
export function skeletonSection(count = 1) {
  let html = '';
  for (let i = 0; i < count; i++) {
    html += `
      <div class="section-card">
        <div class="section-title"><span class="skeleton" style="height:20px;width:200px;display:inline-block;"></span></div>
        <div class="metric-grid">
          ${renderSkeletons(4)}
        </div>
      </div>
    `;
  }
  return html;
}

// ── Skeleton table rows ──
export function skeletonTable(rows = 5, cols = 5) {
  let tbody = '';
  for (let r = 0; r < rows; r++) {
    let tds = '';
    for (let c = 0; c < cols; c++) {
      tds += `<td><div class="skeleton" style="height:16px;width:${60 + Math.random() * 40}%;"></div></td>`;
    }
    tbody += `<tr>${tds}</tr>`;
  }
  let thead = '';
  for (let c = 0; c < cols; c++) {
    thead += `<th><div class="skeleton" style="height:16px;width:80px;"></div></th>`;
  }
  return `<table class="data-table"><thead><tr>${thead}</tr></thead><tbody>${tbody}</tbody></table>`;
}

// ── Full page skeleton (shows page structure while loading) ──
export function renderPageSkeleton(pageTitle = 'Loading...', sections = 3) {
  return `
    <div class="main-content">
      <div class="page-title">${pageTitle}</div>
      ${renderSkeletons(4)}
      ${skeletonSection(sections)}
    </div>
  `;
}

// ── Empty/error states ──
export function renderEmpty(icon = 'inbox', message = 'No data available') {
  return `<div class="empty-state"><span class="material-icons">${icon}</span><div>${message}</div></div>`;
}

export function renderError(message) {
  return `<div class="error-state"><span class="material-icons">error_outline</span><div>${message}</div></div>`;
}

// ── Metric card ──
export function metricCard(label, value, sub = '', colorClass = 'orange') {
  return `
    <div class="metric-card ${colorClass}">
      <div class="label">${label}</div>
      <div class="value">${value}</div>
      ${sub ? `<div class="sub">${sub}</div>` : ''}
    </div>
  `;
}

// ── Section card ──
export function sectionCard(title, icon, contentHtml) {
  return `
    <div class="section-card">
      ${title ? `<div class="section-title"><span class="material-icons">${icon || 'info'}</span>${title}</div>` : ''}
      ${contentHtml}
    </div>
  `;
}

// ── Table banner ──
export function tableBanner(fullTableName) {
  const parts = parseTableName(fullTableName);
  return `
    <div class="table-banner">
      <a href="javascript:history.back()" class="back-arrow" title="Go back">
        <span class="material-icons">arrow_back</span>
      </a>
      <span class="material-icons">table_chart</span>
      <div>
        <div class="name">${parts.table}</div>
        <div class="meta">${parts.catalog} &rsaquo; ${parts.schema} &rsaquo; ${parts.table}</div>
      </div>
    </div>
  `;
}

// ── Data table ──
export function dataTable(headers, rows) {
  if (!rows || rows.length === 0) {
    return renderEmpty('inbox', 'No rows to display');
  }
  const thead = headers.map(h => `<th>${h.label}</th>`).join('');
  const tbody = rows.map(row => {
    const tds = headers.map(h => {
      let val = typeof h.render === 'function' ? h.render(row) : (row[h.key] ?? '—');
      if (typeof val !== 'string') val = String(val);
      return `<td>${val}</td>`;
    }).join('');
    return `<tr>${tds}</tr>`;
  }).join('');
  return `<table class="data-table"><thead><tr>${thead}</tr></thead><tbody>${tbody}</tbody></table>`;
}

// ── Paginated table (50 rows per page with page controls) ──
const _ptState = new Map();
let _ptCounter = 0;
let _ptDelegationSetup = false;

function _renderPageRows(headers, rows) {
  return rows.map(row => {
    const tds = headers.map(h => {
      let val = typeof h.render === 'function' ? h.render(row) : (row[h.key] ?? '—');
      if (typeof val !== 'string') val = String(val);
      return `<td>${val}</td>`;
    }).join('');
    return `<tr>${tds}</tr>`;
  }).join('');
}

function _renderPaginationControls(id) {
  const t = _ptState.get(id);
  if (!t) return '';
  const totalPages = Math.ceil(t.rows.length / t.pageSize);
  if (totalPages <= 1) return '';

  const cur = t.currentPage;
  let buttons = '';

  // Previous
  buttons += `<button class="pt-btn pt-nav" data-ptable="${id}" data-page="${cur - 1}" ${cur === 0 ? 'disabled' : ''}><span class="material-icons">chevron_left</span></button>`;

  // Smart page range
  const maxVisible = 7;
  let startP = Math.max(0, cur - Math.floor(maxVisible / 2));
  let endP = Math.min(totalPages, startP + maxVisible);
  if (endP - startP < maxVisible) startP = Math.max(0, endP - maxVisible);

  if (startP > 0) {
    buttons += `<button class="pt-btn" data-ptable="${id}" data-page="0">1</button>`;
    if (startP > 1) buttons += `<span class="pt-ellipsis">…</span>`;
  }
  for (let i = startP; i < endP; i++) {
    buttons += `<button class="pt-btn ${i === cur ? 'pt-active' : ''}" data-ptable="${id}" data-page="${i}">${i + 1}</button>`;
  }
  if (endP < totalPages) {
    if (endP < totalPages - 1) buttons += `<span class="pt-ellipsis">…</span>`;
    buttons += `<button class="pt-btn" data-ptable="${id}" data-page="${totalPages - 1}">${totalPages}</button>`;
  }

  // Next
  buttons += `<button class="pt-btn pt-nav" data-ptable="${id}" data-page="${cur + 1}" ${cur === totalPages - 1 ? 'disabled' : ''}><span class="material-icons">chevron_right</span></button>`;

  const from = cur * t.pageSize + 1;
  const to = Math.min((cur + 1) * t.pageSize, t.rows.length);
  return `<div class="pt-controls">
    <span class="pt-info">Showing ${from}–${to} of ${t.rows.length}</span>
    <div class="pt-buttons">${buttons}</div>
  </div>`;
}

function _renderPageBody(id) {
  const t = _ptState.get(id);
  if (!t) return '';
  const start = t.currentPage * t.pageSize;
  const pageRows = t.rows.slice(start, start + t.pageSize);
  const thead = t.headers.map(h => `<th>${h.label}</th>`).join('');
  return `<table class="data-table"><thead><tr>${thead}</tr></thead><tbody>${_renderPageRows(t.headers, pageRows)}</tbody></table>`;
}

function _ptGoToPage(id, page) {
  const t = _ptState.get(id);
  if (!t) return;
  const totalPages = Math.ceil(t.rows.length / t.pageSize);
  if (page < 0 || page >= totalPages) return;
  t.currentPage = page;
  const el = document.getElementById(id);
  if (el) el.innerHTML = _renderPageBody(id) + _renderPaginationControls(id);
}

function _setupPtDelegation() {
  if (_ptDelegationSetup) return;
  _ptDelegationSetup = true;
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-ptable]');
    if (!btn || btn.disabled) return;
    e.preventDefault();
    _ptGoToPage(btn.getAttribute('data-ptable'), parseInt(btn.getAttribute('data-page'), 10));
  });
}

// Clear stale pagination state (call on page navigation)
export function clearPaginatedTables() {
  _ptState.clear();
  _ptCounter = 0;
}

export function paginatedTable(headers, rows, pageSize = 50) {
  _setupPtDelegation();
  if (!rows || rows.length === 0) {
    return renderEmpty('inbox', 'No rows to display');
  }
  const id = `pt_${++_ptCounter}`;
  _ptState.set(id, { headers, rows, pageSize, currentPage: 0 });
  return `<div class="paginated-table" id="${id}">
    ${_renderPageBody(id)}
    ${_renderPaginationControls(id)}
  </div>`;
}

// Keep old name as alias for backward compat
export const collapsibleTable = paginatedTable;

// ── Bar chart (CSS-based) ──
export function barChart(data, options = {}) {
  if (!data || data.length === 0) return renderEmpty('bar_chart', 'No chart data');
  const maxVal = Math.max(...data.map(d => d.value), 1);
  const color = options.color || 'var(--orange)';
  const chartHeight = 180;
  const bars = data.map(d => {
    const barHeight = Math.max(2, Math.round((d.value / maxVal) * chartHeight));
    return `
      <div class="bar-group">
        <div class="bar" style="height:${barHeight}px;background:${color};">
          <span class="bar-tooltip">${d.value}</span>
        </div>
        <div class="bar-label">${d.label}</div>
      </div>
    `;
  }).join('');
  return `<div class="bar-chart">${bars}</div>`;
}

// ── 7-day timeline ──
export function timeline7day(history) {
  if (!history || history.length === 0) {
    return '<p class="text-muted text-sm">No history available yet.</p>';
  }
  const colorMap = {
    'HEALTHY': { bg: '#dcfce7', text: '#15803d', short: 'Healthy' },
    'UNHEALTHY': { bg: '#fee2e2', text: '#b91c1c', short: 'Unhealthy' },
    'WARNING': { bg: '#fef9c3', text: '#a16207', short: 'Warning' },
    'SKIPPED': { bg: '#f1f5f9', text: '#64748b', short: 'Skipped' },
    'ERROR': { bg: '#f1f5f9', text: '#64748b', short: 'Error' },
    'UNKNOWN': { bg: '#f1f5f9', text: '#64748b', short: '?' },
  };

  // Build calendar for last 7 days
  const histMap = {};
  history.forEach(h => { if (h.date) histMap[h.date] = h.health; });

  const today = new Date();
  const days = [];
  for (let i = 6; i >= 0; i--) {
    const d = new Date(today);
    d.setDate(d.getDate() - i);
    const dateStr = d.toISOString().slice(0, 10);
    days.push({ dateStr, d, health: histMap[dateStr] || null });
  }

  const hasCalendar = days.some(x => x.health !== null);
  let displayDays = days;
  if (!hasCalendar) {
    // Use raw history entries
    const entries = [...history].reverse();
    displayDays = [];
    for (let i = 0; i < 7; i++) {
      const d = new Date(today);
      d.setDate(d.getDate() - (6 - i));
      const entry = entries[i];
      displayDays.push({
        dateStr: entry ? entry.date : '',
        d,
        health: entry ? entry.health : null,
      });
    }
  }

  const html = displayDays.map(day => {
    const dayName = day.d.toLocaleDateString('en-US', { weekday: 'short' });
    const dateLabel = day.d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
    if (day.health === null) {
      return `<div class="timeline-day" style="background:#fafafa;border-style:dashed;border-color:#e5e7eb;" title="${day.dateStr}: No data">
        <div class="day-name" style="color:#d1d5db">${dayName}</div>
        <div class="date" style="color:#e5e7eb">${dateLabel}</div>
        <div class="status" style="color:#e5e7eb">—</div>
      </div>`;
    }
    const info = colorMap[day.health] || colorMap['UNKNOWN'];
    return `<div class="timeline-day" style="background:${info.bg};" title="${day.dateStr}: ${info.short}">
      <div class="day-name" style="color:#6b7280">${dayName}</div>
      <div class="date" style="color:#9ca3af">${dateLabel}</div>
      <div class="status" style="color:${info.text}">${info.short}</div>
    </div>`;
  }).join('');

  return `<div class="timeline">${html}</div>`;
}

// ── AI analysis box ──
export function aiAnalysisBox(title, htmlContent) {
  return `
    <div class="ai-analysis">
      <h4><span class="material-icons" style="font-size:18px;">auto_awesome</span>${title}</h4>
      <div class="content">${htmlContent}</div>
    </div>
  `;
}

// ── Page wrapper ──
export function pageWrapper(title, subtitle, contentHtml) {
  return `
    <div class="main-content">
      ${title ? `<div class="page-title">${title}</div>` : ''}
      ${subtitle ? `<div class="page-subtitle">${subtitle}</div>` : ''}
      ${contentHtml}
    </div>
  `;
}

// ── Toast notification (bottom-right, auto-dismiss after 3s) ──
export function showToast(message, type = 'success') {
  const toast = document.createElement('div');
  const bg = type === 'success' ? '#22c55e' : type === 'error' ? '#dc2626' : '#f59e0b';
  toast.style.cssText = `
    position: fixed; bottom: 20px; right: 20px;
    padding: 12px 20px; border-radius: 8px;
    font-size: 14px; font-weight: 600; color: white;
    z-index: 10000; opacity: 0; transform: translateY(20px);
    transition: all 0.3s ease;
    background: ${bg};
    box-shadow: 0 4px 12px rgba(0,0,0,0.15);
    max-width: 400px;
  `;
  toast.textContent = message;
  document.body.appendChild(toast);
  requestAnimationFrame(() => {
    toast.style.opacity = '1';
    toast.style.transform = 'translateY(0)';
  });
  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(20px)';
    setTimeout(() => toast.remove(), 300);
  }, 3000);
}

// ── SSO Logout (global, called from header onclick) ──
// Clears sessionStorage and redirects to WSO2 end_session_endpoint (or /login in dev mode)
window.__sarovarLogout = async function() {
  // Clear local session
  api.logout();

  // Try to get SSO config for WSO2 logout redirect
  try {
    const config = await api.getSSOConfig();
    if (config && !config.dev_mode && config.end_session_endpoint) {
      // Redirect to WSO2 end_session_endpoint
      const logoutUrl = new URL(config.end_session_endpoint);
      logoutUrl.searchParams.set('post_logout_redirect_uri', config.post_logout_uri);
      window.location.href = logoutUrl.toString();
      return;
    }
  } catch (e) {
    console.error('SSO logout config fetch failed:', e);
  }

  // Dev mode or config fetch failed — just redirect to login
  window.location.href = '/login';
};
