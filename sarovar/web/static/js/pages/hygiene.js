// ==========================================================================
// Hygiene Page — Storage hygiene
// ==========================================================================

import { api } from '../api.js?v30';
import { safeInt, safeFloat, fmtBytes, fmtMB, fmtPct, statusBadge } from '../utils.js?v30';
import { renderLoader, metricCard, sectionCard, pageWrapper, renderEmpty, dataTable, paginatedTable } from '../components.js?v30';

export async function renderHygiene(container, params) {
  container.innerHTML = renderLoader('Loading storage hygiene data...', 'Fetching hygiene metrics from Trino');

  try {
    const [data, config] = await Promise.all([api.getLatest(), api.getConfig()]);
    const tables = data.tables || [];
    const thresholds = config.thresholds || {};

    if (tables.length === 0) {
      container.innerHTML = pageWrapper('Hygiene', '', renderEmpty('hourglass_empty', 'No data yet.'));
      return;
    }

    // Delete ratio issues
    const delWarn = thresholds.delete_ratio_warn || 10;
    const delCrit = thresholds.delete_ratio_crit || 30;
    const withDeletes = tables.filter(t => safeInt(t.eq_delete_files) + safeInt(t.pos_delete_files) > 0);
    const highDeletes = withDeletes.filter(t => safeFloat(t.delete_ratio) > delWarn)
      .sort((a, b) => safeFloat(b.delete_ratio) - safeFloat(a.delete_ratio));

    // Orphan files
    const orphanWarn = thresholds.orphan_pct_warn || 10;
    const orphanCrit = thresholds.orphan_pct_crit || 25;
    const withOrphans = tables.filter(t => safeFloat(t.orphan_pct) > 0)
      .sort((a, b) => safeFloat(b.orphan_pct) - safeFloat(a.orphan_pct));

    // Metadata size
    const metaWarn = thresholds.metadata_warn_mb || 50;
    const metaCrit = thresholds.metadata_crit_mb || 200;
    const withLargeMeta = tables.filter(t => safeFloat(t.metadata_json_size_mb) > metaWarn)
      .sort((a, b) => safeFloat(b.metadata_json_size_mb) - safeFloat(a.metadata_json_size_mb));

    // Partition skew
    const skewWarn = thresholds.partition_skew_warn || 10;
    const withSkew = tables.filter(t => safeFloat(t.partition_skew) > skewWarn)
      .sort((a, b) => safeFloat(b.partition_skew) - safeFloat(a.partition_skew));

    // Unpartitioned large tables
    const unpartitionedLarge = tables.filter(t => 
      (t.is_unpartitioned === true || t.is_unpartitioned === 'true') && safeFloat(t.data_total_gb) > 1
    ).sort((a, b) => safeFloat(b.data_total_gb) - safeFloat(a.data_total_gb));

    container.innerHTML = pageWrapper('Hygiene', `Storage hygiene across ${tables.length} tables`, `
      <div class="metric-grid">
        ${metricCard('Delete File Issues', highDeletes.length, `>${delWarn}% delete ratio`, 'red')}
        ${metricCard('Orphan Files', withOrphans.length, 'Tables with orphans', 'yellow')}
        ${metricCard('Large Metadata', withLargeMeta.length, `>${metaWarn}MB metadata`, 'orange')}
        ${metricCard('Partition Skew', withSkew.length, `>${skewWarn}x skew ratio`, 'yellow')}
      </div>

      ${highDeletes.length > 0 ? sectionCard('High Delete Ratio', 'delete', `
        <p class="text-muted text-sm mb-4">Tables with high percentage of delete files. Consider rewrite to clean up.</p>
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Delete Ratio', key: 'delete_ratio', render: t => {
            const r = safeFloat(t.delete_ratio);
            const color = r > delCrit ? 'var(--red-text)' : r > delWarn ? 'var(--yellow-text)' : 'var(--green-text)';
            return `<span style="font-weight:700;color:${color}">${r.toFixed(1)}%</span>`;
          }},
          { label: 'Eq Deletes', key: 'eq_delete_files', render: t => safeInt(t.eq_delete_files) },
          { label: 'Pos Deletes', key: 'pos_delete_files', render: t => safeInt(t.pos_delete_files) },
          { label: 'Data Files', key: 'data_files', render: t => safeInt(t.data_files) },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
        ], highDeletes, 50)}
      `) : ''}

      ${withOrphans.length > 0 ? sectionCard('Orphan Files', 'delete_sweep', `
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Orphan %', key: 'orphan_pct', render: t => safeFloat(t.orphan_pct).toFixed(1) + '%' },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
        ], withOrphans, 50)}
      `) : ''}

      ${withLargeMeta.length > 0 ? sectionCard('Large Metadata Files', 'storage', `
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Metadata Size', key: 'metadata_json_size_mb', render: t => fmtMB(t.metadata_json_size_mb) },
          { label: 'Manifest Count', key: 'manifest_count', render: t => safeInt(t.manifest_count) },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
        ], withLargeMeta, 50)}
      `) : ''}

      ${withSkew.length > 0 ? sectionCard('Partition Skew', 'analytics', `
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Skew Ratio', key: 'partition_skew', render: t => safeFloat(t.partition_skew).toFixed(1) + 'x' },
          { label: 'Max Files/Part', key: 'files_per_partition_max', render: t => safeInt(t.files_per_partition_max) },
          { label: 'Total Partitions', key: 'total_partitions', render: t => safeInt(t.total_partitions) },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
        ], withSkew, 50)}
      `) : ''}

      ${unpartitionedLarge.length > 0 ? sectionCard('Unpartitioned Large Tables', 'view_module', `
        <p class="text-muted text-sm mb-4">Large tables without partitioning — consider adding partition columns.</p>
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Data Size', key: 'data_total_gb', render: t => safeFloat(t.data_total_gb).toFixed(2) + ' GB' },
          { label: 'Files', key: 'data_files', render: t => safeInt(t.data_files) },
          { label: 'Avg File Size', key: 'data_avg_mb', render: t => fmtMB(t.data_avg_mb) },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
        ], unpartitionedLarge, 50)}
      `) : ''}
    `);
  } catch (err) {
    container.innerHTML = pageWrapper('Hygiene', '', `
      <div class="error-state"><span class="material-icons">error</span><p>${err.message}</p></div>
    `);
  }
}
