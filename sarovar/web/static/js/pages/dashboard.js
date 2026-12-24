// ==========================================================================
// Dashboard Page — Fleet Overview
// ==========================================================================

import { api } from '../api.js?v30';
import { safeInt, safeFloat, fmtNum, fmtMB, statusBadge, compactionBadge, STATUS_ORDER } from '../utils.js?v30';
import { renderLoader, metricCard, sectionCard, pageWrapper, renderEmpty, dataTable, paginatedTable, barChart } from '../components.js?v30';

export async function renderDashboard(container, params) {
  container.innerHTML = renderLoader('Loading fleet overview...', 'Fetching table health metrics from Trino');

  try {
    const data = await api.getLatest();

    if (data.error && data.error !== 'waiting') {
      container.innerHTML = pageWrapper('Dashboard', '', `
        <div class="error-state">
          <span class="material-icons">cloud_off</span>
          <h2>Cannot connect to Trino</h2>
          <p>${data.error}</p>
        </div>
      `);
      return;
    }

    const tables = data.tables || [];
    
    if (tables.length === 0) {
      container.innerHTML = pageWrapper('Dashboard', '', renderEmpty('hourglass_empty', 'No data yet. Waiting for the first DAG run.'));
      return;
    }

    // ── Compute stats ──
    const total = tables.length;
    const critical = tables.filter(t => t.status === 'CRITICAL').length;
    const warning = tables.filter(t => t.status === 'WARNING').length;
    const recovering = tables.filter(t => t.status === 'RECOVERING').length;
    const healthy = tables.filter(t => t.status === 'HEALTHY').length;
    const stable = tables.filter(t => t.status === 'STABLE').length;
    const skipped = tables.filter(t => ['SKIPPED', 'ERROR', 'UNKNOWN'].includes(t.status)).length;
    
    const withCompaction = tables.filter(t => t.compaction_status === 'Yes').length;

    // Status counts
    const statusCounts = {};
    tables.forEach(t => {
        const s = t.status || 'UNKNOWN';
        statusCounts[s] = (statusCounts[s] || 0) + 1;
    });

    // Health score stats
    const scores = tables.map(t => safeInt(t.health_score)).filter(s => s > 0);
    const avgScore = scores.length > 0 ? Math.round(scores.reduce((a, b) => a + b, 0) / scores.length) : 0;
    const criticalScore = scores.filter(s => s < 25).length;

    // Catalog breakdown
    const catalogCounts = {};
    tables.forEach(t => {
      const cat = (t.full_table_name || '').split('.')[0] || 'unknown';
      catalogCounts[cat] = (catalogCounts[cat] || 0) + 1;
    });

    // Top tables needing attention (CRITICAL + WARNING, sorted by score)
    const needyTables = tables
      .filter(t => t.status === 'CRITICAL' || t.status === 'WARNING' || t.status === 'RECOVERING')
      .sort((a, b) => safeInt(a.health_score || 100) - safeInt(b.health_score || 100));

    const runTime = data.run_time || '';

    container.innerHTML = pageWrapper('Dashboard', `Last updated: ${runTime || '—'} · ${total} tables monitored`, `
      ${sectionCard('', '', `
        <div class="flex gap-2 mb-2" style="margin-bottom:16px;">
          <button class="btn btn-secondary" onclick="location.reload()"><span class="material-icons">refresh</span>Refresh</button>
          <button class="btn btn-secondary" onclick="window.open('/api/download/csv')"><span class="material-icons">download</span>Download CSV</button>
        </div>
      `)}

      <div class="metric-grid">
        ${metricCard('Total Tables', total, 'Across all catalogs', 'orange')}
        ${metricCard('Critical', critical, 'Act now', 'red')}
        ${metricCard('Warning', warning, 'Monitor', 'yellow')}
        ${metricCard('Recovering', recovering, 'Was bad, better now', 'blue')}
      </div>

      <div class="metric-grid">
        ${metricCard('Healthy', healthy, 'Good today', 'green')}
        ${metricCard('Stable', stable, 'Healthy all 7 days', 'green')}
        ${metricCard('Avg Health Score', avgScore, 'out of 100', 'blue')}
        ${metricCard('Skipped/Error', skipped, 'Non-Iceberg or failed', 'orange')}
      </div>

      ${sectionCard('Status Breakdown', 'priority_high', `
        <div class="metric-grid">
          ${Object.entries(statusCounts).sort((a, b) => (STATUS_ORDER[a[0]] ?? 99) - (STATUS_ORDER[b[0]] ?? 99)).map(([st, count]) => 
            metricCard(st, count, '', st === 'CRITICAL' ? 'red' : st === 'WARNING' ? 'yellow' : st === 'RECOVERING' ? 'blue' : st === 'HEALTHY' || st === 'STABLE' ? 'green' : 'orange')
          ).join('')}
        </div>
      `)}

      ${sectionCard('Catalog Distribution', 'storage', `
        ${barChart(
          Object.entries(catalogCounts).map(([cat, count]) => ({ label: cat, value: count })),
          { color: 'var(--orange)' }
        )}
      `)}

      ${needyTables.length > 0 ? sectionCard('Top Tables Needing Attention', 'warning', `
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
          { label: 'Score', key: 'health_score', render: t => safeInt(t.health_score) },
          { label: 'Issues', key: 'issues', render: t => (t.issues || '—') },
        ], needyTables, 10)}
      `) : ''}
    `);
  } catch (err) {
    container.innerHTML = pageWrapper('Dashboard', '', `
      <div class="error-state">
        <span class="material-icons">error</span>
        <h2>Failed to load</h2>
        <p>${err.message}</p>
      </div>
    `);
  }
}
