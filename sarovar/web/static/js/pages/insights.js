// ==========================================================================
// Insights Page — Fleet-wide issue summary by type
// ==========================================================================

import { api } from '../api.js?v30';
import { safeInt, safeFloat, fmtMB, statusBadge } from '../utils.js?v30';
import { renderLoader, metricCard, sectionCard, pageWrapper, renderEmpty, dataTable, paginatedTable } from '../components.js?v30';

export async function renderInsights(container, params) {
  container.innerHTML = renderLoader('Loading insights...', 'Analyzing fleet-wide issues from Trino');

  try {
    const data = await api.getLatest();
    const tables = data.tables || [];

    if (tables.length === 0) {
      container.innerHTML = pageWrapper('Insights', '', renderEmpty('hourglass_empty', 'No data yet.'));
      return;
    }

    // ── Count issues by type ──
    const insightDefs = [
      { id: 'IN-01', title: 'Small File Problem', icon: 'description', color: 'var(--yellow)',
        desc: 'Tables with >30% small files (<64MB)', check: t => safeFloat(t.latest_pct_small) > 30 },
      { id: 'IN-06', title: 'Excessive Manifests', icon: 'folder_open', color: 'var(--orange)',
        desc: 'Tables with >200 manifest files', check: t => safeInt(t.manifest_count) > 200 },
      { id: 'IN-07', title: 'Snapshot Accumulation', icon: 'camera', color: 'var(--orange)',
        desc: 'Tables with excessive snapshots', check: t => {
          const isStream = (t.full_table_name || '').startsWith('flink_stream.');
          return safeInt(t.snapshot_count) > (isStream ? 500 : 100);
        }},
      { id: 'IN-08', title: 'High Delete Ratio', icon: 'delete', color: 'var(--red)',
        desc: 'Tables with >10% delete files', check: t => safeFloat(t.delete_ratio) > 10 },
      { id: 'IN-16', title: 'Orphan Files', icon: 'delete_sweep', color: 'var(--yellow)',
        desc: 'Tables with orphan file percentage >10%', check: t => safeFloat(t.orphan_pct) > 10 },
      { id: 'IN-05', title: 'Low Health Score', icon: 'trending_down', color: 'var(--red)',
        desc: 'Tables with health score <50', check: t => safeInt(t.health_score) < 50 && safeInt(t.health_score) > 0 },
      { id: 'IN-03', title: 'Unpartitioned Tables', icon: 'view_module', color: 'var(--blue)',
        desc: 'Large tables without partitioning', check: t => (t.is_unpartitioned === true || t.is_unpartitioned === 'true') && safeFloat(t.data_total_gb) > 1 },
      { id: 'IN-02', title: 'Critical Status', icon: 'swap_vert', color: 'var(--yellow)',
        desc: 'Tables with critical status (unhealthy or extreme counts)', check: t => t.status === 'CRITICAL' },
      { id: 'IN-10', title: 'Partition Skew', icon: 'analytics', color: 'var(--orange)',
        desc: 'Tables with partition skew >10x', check: t => safeFloat(t.partition_skew) > 10 },
    ];

    const insights = insightDefs.map(def => {
      const affected = tables.filter(def.check);
      return { ...def, count: affected.length, tables: affected };
    });

    const totalIssues = insights.reduce((sum, i) => sum + i.count, 0);

    container.innerHTML = pageWrapper('Insights', `${totalIssues} total issues across ${tables.length} tables`, `
      <div class="metric-grid">
        ${metricCard('Total Issues', totalIssues, 'Across all insights', 'orange')}
        ${metricCard('Critical Tables', tables.filter(t => t.status === 'CRITICAL').length, 'Status = CRITICAL', 'red')}
        ${metricCard('High Severity', tables.filter(t => t.status === 'WARNING').length, 'Status = WARNING', 'yellow')}
        ${metricCard('Stable Tables', tables.filter(t => t.status === 'STABLE').length, 'No issues', 'green')}
      </div>

      ${insights.map(insight => insight.count > 0 ? sectionCard(`${insight.id}: ${insight.title}`, insight.icon, `
        <div class="flex items-center gap-4 mb-4">
          <div class="count" style="font-size:32px;font-weight:800;color:${insight.color}">${insight.count}</div>
          <div class="text-muted text-sm">${insight.desc}</div>
        </div>
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
          { label: 'Score', key: 'health_score', render: t => safeInt(t.health_score) },
        ], insight.tables, 50)}
      `) : '').join('')}
    `);
  } catch (err) {
    container.innerHTML = pageWrapper('Insights', '', `
      <div class="error-state"><span class="material-icons">error</span><p>${err.message}</p></div>
    `);
  }
}
