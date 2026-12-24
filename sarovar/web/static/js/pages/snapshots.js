// ==========================================================================
// Snapshots Page — Snapshot management
// ==========================================================================

import { api } from '../api.js?v30';
import { safeInt, safeFloat, statusBadge } from '../utils.js?v30';
import { renderLoader, metricCard, sectionCard, pageWrapper, renderEmpty, dataTable, paginatedTable } from '../components.js?v30';

export async function renderSnapshots(container, params) {
  container.innerHTML = renderLoader('Loading snapshot data...', 'Fetching snapshot metrics from Trino');

  try {
    const [data, config] = await Promise.all([api.getLatest(), api.getConfig()]);
    const tables = data.tables || [];
    const thresholds = config.thresholds || {};

    if (tables.length === 0) {
      container.innerHTML = pageWrapper('Snapshots', '', renderEmpty('hourglass_empty', 'No data yet.'));
      return;
    }

    // Categorize by batch vs streaming
    const batchTables = tables.filter(t => (t.full_table_name || '').startsWith('strot.'));
    const streamTables = tables.filter(t => (t.full_table_name || '').startsWith('flink_stream.'));

    const batchWarn = thresholds.snapshot_warn_batch || 100;
    const batchCrit = thresholds.snapshot_crit_batch || 500;
    const streamWarn = thresholds.snapshot_warn_stream || 500;
    const streamCrit = thresholds.snapshot_crit_stream || 2000;

    const withSnapshots = tables.filter(t => safeInt(t.snapshot_count) > 0);

    // Find tables with excessive snapshots
    const excessiveSnapshots = withSnapshots.filter(t => {
      const isStream = (t.full_table_name || '').startsWith('flink_stream.');
      const warn = isStream ? streamWarn : batchWarn;
      return safeInt(t.snapshot_count) > warn;
    }).sort((a, b) => safeInt(b.snapshot_count) - safeInt(a.snapshot_count));

    // Old snapshots
    const withOldSnapshots = withSnapshots.filter(t => safeInt(t.old_snapshots_count) > 0)
      .sort((a, b) => safeInt(b.old_snapshots_count) - safeInt(a.old_snapshots_count));

    // Freshness issues
    const staleTables = withSnapshots.filter(t => {
      const isStream = (t.full_table_name || '').startsWith('flink_stream.');
      const cadence = isStream ? 1 : 24;
      return safeFloat(t.freshness_hours) > 2 * cadence;
    }).sort((a, b) => safeFloat(b.freshness_hours) - safeFloat(a.freshness_hours));

    container.innerHTML = pageWrapper('Snapshots', `Snapshot management across ${withSnapshots.length} tables`, `
      <div class="metric-grid">
        ${metricCard('Total Tables', withSnapshots.length, 'With snapshot data', 'orange')}
        ${metricCard('Excessive Snapshots', excessiveSnapshots.length, 'Above warning threshold', 'red')}
        ${metricCard('Old Snapshots', withOldSnapshots.length, 'Snapshots >7 days old', 'yellow')}
        ${metricCard('Stale Tables', staleTables.length, 'Freshness >2x cadence', 'yellow')}
      </div>

      <div class="metric-grid">
        ${metricCard('Batch Warn Threshold', batchWarn, 'strot catalog', 'blue')}
        ${metricCard('Batch Crit Threshold', batchCrit, 'strot catalog', 'orange')}
        ${metricCard('Stream Warn Threshold', streamWarn, 'flink_stream catalog', 'blue')}
        ${metricCard('Stream Crit Threshold', streamCrit, 'flink_stream catalog', 'orange')}
      </div>

      ${sectionCard('Tables with Excessive Snapshots', 'camera_alt', `
        <p class="text-muted text-sm mb-4">Tables exceeding the warning threshold. Consider running expiry.</p>
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Snapshots', key: 'snapshot_count', render: t => {
            const c = safeInt(t.snapshot_count);
            const isStream = (t.full_table_name || '').startsWith('flink_stream.');
            const crit = isStream ? streamCrit : batchCrit;
            const warn = isStream ? streamWarn : batchWarn;
            const color = c > crit ? 'var(--red-text)' : c > warn ? 'var(--yellow-text)' : 'var(--green-text)';
            return `<span style="font-weight:700;color:${color}">${c}</span>`;
          }},
          { label: 'Type', key: '_type', render: t => (t.full_table_name || '').startsWith('flink_stream.') ? 'Streaming' : 'Batch' },
          { label: 'Old Snapshots', key: 'old_snapshots_count', render: t => safeInt(t.old_snapshots_count) },
          { label: 'Freshness (h)', key: 'freshness_hours', render: t => safeFloat(t.freshness_hours).toFixed(1) },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
        ], excessiveSnapshots, 50)}
      `)}

      ${withOldSnapshots.length > 0 ? sectionCard('Tables with Old Snapshots', 'history', `
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Old Snapshots', key: 'old_snapshots_count', render: t => safeInt(t.old_snapshots_count) },
          { label: 'Total Snapshots', key: 'snapshot_count', render: t => safeInt(t.snapshot_count) },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
        ], withOldSnapshots, 50)}
      `) : ''}

      ${staleTables.length > 0 ? sectionCard('Stale Tables (Freshness Issues)', 'schedule', `
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Freshness (h)', key: 'freshness_hours', render: t => `${safeFloat(t.freshness_hours).toFixed(1)}h` },
          { label: 'Type', key: '_type', render: t => (t.full_table_name || '').startsWith('flink_stream.') ? 'Streaming (1h)' : 'Batch (24h)' },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
        ], staleTables, 50)}
      `) : ''}
    `);
  } catch (err) {
    container.innerHTML = pageWrapper('Snapshots', '', `
      <div class="error-state"><span class="material-icons">error</span><p>${err.message}</p></div>
    `);
  }
}
