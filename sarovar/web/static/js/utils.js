// ==========================================================================
// Utility functions — formatters, helpers
// ==========================================================================

// ── Safe number conversion ──
export function safeInt(v) {
  if (v === null || v === undefined) return 0;
  if (typeof v === 'number') return isNaN(v) ? 0 : v;
  const n = parseInt(v);
  return isNaN(n) ? 0 : n;
}

export function safeFloat(v) {
  if (v === null || v === undefined) return 0;
  if (typeof v === 'number') return isNaN(v) ? 0 : v;
  const n = parseFloat(v);
  return isNaN(n) ? 0 : n;
}

// ── Number formatting ──
export function fmtNum(n) {
  n = safeInt(n);
  if (n >= 1e9) return (n / 1e9).toFixed(1) + 'B';
  if (n >= 1e6) return (n / 1e6).toFixed(1) + 'M';
  if (n >= 1e3) return (n / 1e3).toFixed(1) + 'K';
  return n.toString();
}

export function fmtBytes(bytes) {
  bytes = safeInt(bytes);
  if (bytes === 0) return '0 B';
  if (bytes >= 1e12) return (bytes / 1e12).toFixed(2) + ' TB';
  if (bytes >= 1e9) return (bytes / 1e9).toFixed(2) + ' GB';
  if (bytes >= 1e6) return (bytes / 1e6).toFixed(1) + ' MB';
  if (bytes >= 1e3) return (bytes / 1e3).toFixed(0) + ' KB';
  return bytes + ' B';
}

export function fmtMB(mb) {
  mb = safeFloat(mb);
  if (mb >= 1024) return (mb / 1024).toFixed(2) + ' GB';
  return mb.toFixed(1) + ' MB';
}

export function fmtMs(ms) {
  ms = safeInt(ms);
  if (ms >= 60000) return (ms / 60000).toFixed(1) + ' min';
  if (ms >= 1000) return (ms / 1000).toFixed(1) + ' s';
  return ms + ' ms';
}

export function fmtPct(v) {
  return safeFloat(v).toFixed(1) + '%';
}

// ── Date/time formatting ──
export function fmtDate(d) {
  if (!d) return '—';
  try {
    const dt = new Date(d);
    return dt.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' });
  } catch { return String(d); }
}

export function fmtDateTime(d) {
  if (!d) return '—';
  try {
    const dt = new Date(d);
    return dt.toLocaleString('en-US', { 
      year: 'numeric', month: 'short', day: 'numeric',
      hour: '2-digit', minute: '2-digit'
    });
  } catch { return String(d); }
}

// ── Table name parsing ──
export function parseTableName(fullName) {
  const parts = String(fullName || '').split('.');
  return {
    catalog: parts[0] || '',
    schema: parts[1] || '',
    table: parts[2] || '',
    full: fullName || '',
    short: parts[parts.length - 1] || fullName || '',
  };
}

// ── Health badge ──
export function healthBadge(status) {
  if (!status || (typeof status === 'number' && isNaN(status))) status = 'UNKNOWN';
  status = String(status);
  const cls = {
    'HEALTHY': 'badge-healthy',
    'UNHEALTHY': 'badge-unhealthy',
    'WARNING': 'badge-warning',
    'SKIPPED': 'badge-skipped',
    'ERROR': 'badge-skipped',
    'UNKNOWN': 'badge-skipped',
    'MODERATE': 'badge-warning',
    'EMPTY': 'badge-healthy',
  }[status] || 'badge-skipped';
  return `<span class="health-badge ${cls}"><span class="dot"></span>${status}</span>`;
}

// ── Severity badge ──
export function severityBadge(severity) {
  if (!severity) return '';
  const colors = {
    'CRITICAL': '#991b1b',
    'HIGH': '#d97706',
    'WARNING': '#eab308',
    'LOW': '#3b82f6',
    'HEALTHY': '#22c55e',
    'STABLE': '#15803d',
  };
  const color = colors[severity];
  if (!color) return '';
  return `<span class="severity-badge" style="background:${color}20;color:${color};border:1px solid ${color}40;">
    <span class="dot" style="background:${color}"></span>${severity}
  </span>`;
}

// ── Unified status badge (replaces health + severity) ──
export function statusBadge(status) {
  if (!status) return '';
  const colors = {
    'CRITICAL':   '#991b1b',
    'WARNING':    '#eab308',
    'RECOVERING': '#3b82f6',
    'HEALTHY':    '#22c55e',
    'STABLE':     '#15803d',
    'SKIPPED':    '#6b7280',
    'ERROR':      '#6b7280',
    'UNKNOWN':    '#6b7280',
  };
  const icons = {
    'CRITICAL':   'cancel',
    'WARNING':    'warning',
    'RECOVERING': 'restore',
    'HEALTHY':    'check_circle',
    'STABLE':     'verified',
    'SKIPPED':    'remove',
    'ERROR':      'error',
    'UNKNOWN':    'help',
  };
  const color = colors[status];
  if (!color) return '';
  return `<span class="status-badge" style="background:${color}20;color:${color};border:1px solid ${color}40;display:inline-flex;align-items:center;gap:4px;padding:3px 10px;border-radius:20px;font-size:12px;font-weight:600;">
    <span class="material-icons" style="font-size:14px;">${icons[status] || 'help'}</span>${status}
  </span>`;
}

// ── Compaction badge ──
export function compactionBadge(hasCompaction) {
  if (hasCompaction) {
    return `<span class="compaction-badge compaction-yes">Yes</span>`;
  }
  return `<span class="compaction-badge compaction-no">No</span>`;
}

// ── Health dot icon ──
export function healthDotIcon(status) {
  if (!status) status = 'UNKNOWN';
  status = String(status);
  const icons = {
    'HEALTHY': { icon: 'check_circle', color: 'var(--green-text)', bg: 'var(--green-bg)' },
    'UNHEALTHY': { icon: 'cancel', color: 'var(--red-text)', bg: 'var(--red-bg)' },
    'WARNING': { icon: 'warning', color: 'var(--yellow-text)', bg: 'var(--yellow-bg)' },
    'SKIPPED': { icon: 'remove', color: 'var(--gray-400)', bg: 'var(--gray-100)' },
    'ERROR': { icon: 'error', color: 'var(--gray-400)', bg: 'var(--gray-100)' },
    'UNKNOWN': { icon: 'help', color: 'var(--gray-400)', bg: 'var(--gray-100)' },
  };
  const info = icons[status] || icons['UNKNOWN'];
  return `<span class="health-dot-icon" style="display:inline-flex;align-items:center;justify-content:center;width:24px;height:24px;border-radius:50%;background:${info.bg};color:${info.color};">
    <span class="material-icons" style="font-size:16px;">${info.icon}</span>
  </span>`;
}

// ── Markdown to HTML (simple) ──
export function markdownToHtml(md) {
  if (!md) return '';
  let html = md;
  // Code blocks
  html = html.replace(/```([\s\S]*?)```/g, (_, code) => `<pre><code>${escapeHtml(code.trim())}</code></pre>`);
  // Inline code
  html = html.replace(/`([^`]+)`/g, '<code>$1</code>');
  // Headers
  html = html.replace(/^### (.+)$/gm, '<h4>$1</h4>');
  html = html.replace(/^## (.+)$/gm, '<h3>$1</h3>');
  html = html.replace(/^# (.+)$/gm, '<h3>$1</h3>');
  // Bold
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  // Italic
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');
  // Lists
  html = html.replace(/^(\d+)\. (.+)$/gm, '<li>$2</li>');
  html = html.replace(/^- (.+)$/gm, '<li>$1</li>');
  // Wrap consecutive <li> in <ul>
  html = html.replace(/(<li>.*<\/li>)/gs, (match) => `<ul>${match}</ul>`);
  // Paragraphs (split by double newline, skip if already a block element)
  const blocks = html.split(/\n\n+/);
  html = blocks.map(b => {
    const trimmed = b.trim();
    if (!trimmed) return '';
    if (/^<(h[234]|ul|ol|pre|div)/.test(trimmed)) return trimmed;
    return `<p>${trimmed.replace(/\n/g, '<br>')}</p>`;
  }).join('\n');
  return html;
}

function escapeHtml(s) {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

// ── Severity ordering ──
export const SEVERITY_ORDER = {
  'CRITICAL': 0, 'HIGH': 1, 'WARNING': 2, 'LOW': 3, 'HEALTHY': 4, 'STABLE': 5,
};

// ── Unified status ordering ──
export const STATUS_ORDER = {
  'CRITICAL': 0, 'WARNING': 1, 'RECOVERING': 2, 'HEALTHY': 3, 'STABLE': 4,
  'SKIPPED': 5, 'ERROR': 6, 'UNKNOWN': 7,
};

// ── Health ordering ──
export const HEALTH_ORDER = {
  'UNHEALTHY': 0, 'WARNING': 1, 'HEALTHY': 2, 'SKIPPED': 3, 'ERROR': 4, 'UNKNOWN': 5,
};

// ── Severity info ──
export const SEVERITY_INFO = {
  'CRITICAL': { score: 1, color: '#991b1b', desc: 'Today is unhealthy, or extreme snapshot/manifest counts. Immediate action needed.' },
  'HIGH':     { score: 2, color: '#d97706', desc: 'Excessive manifests, snapshots, old snapshots, or health is flapping.' },
  'WARNING':  { score: 3, color: '#eab308', desc: 'One unhealthy signal detected, or moderate issues.' },
  'LOW':      { score: 4, color: '#3b82f6', desc: 'Healthy but has minor issues.' },
  'HEALTHY':  { score: 5, color: '#22c55e', desc: 'Healthy today, but had issues earlier this week.' },
  'STABLE':   { score: 6, color: '#15803d', desc: 'Healthy for all 7 days. No concerns.' },
};
