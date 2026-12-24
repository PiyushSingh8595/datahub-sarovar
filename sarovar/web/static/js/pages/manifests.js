// ==========================================================================
// Manifests Page — Manifest optimization
// ==========================================================================

import { api } from '../api.js?v30';
import { safeInt, safeFloat, fmtMB, statusBadge } from '../utils.js?v30';
import { renderLoader, metricCard, sectionCard, pageWrapper, renderEmpty, dataTable, paginatedTable } from '../components.js?v30';

export async function renderManifests(container, params) {
  container.innerHTML = renderLoader('Loading manifest data...', 'Fetching manifest metrics from Trino');

  try {
    const [data, config] = await Promise.all([api.getLatest(), api.getConfig()]);
    const tables = data.tables || [];
    const thresholds = config.thresholds || {};

    if (tables.length === 0) {
      container.innerHTML = pageWrapper('Manifests', '', renderEmpty('hourglass_empty', 'No data yet.'));
      return;
    }

    const warnThreshold = thresholds.manifest_warn || 200;
    const critThreshold = thresholds.manifest_crit || 1000;

    // Filter tables with manifest issues
    const withManifests = tables.filter(t => safeInt(t.manifest_count) > 0);
    const warning = withManifests.filter(t => safeInt(t.manifest_count) > warnThreshold && safeInt(t.manifest_count) <= critThreshold);
    const critical = withManifests.filter(t => safeInt(t.manifest_count) > critThreshold);
    const healthy = withManifests.filter(t => safeInt(t.manifest_count) <= warnThreshold);

    // Sort by manifest count descending
    const sorted = [...withManifests].sort((a, b) => safeInt(b.manifest_count) - safeInt(a.manifest_count));

    container.innerHTML = pageWrapper('Manifests', `Manifest optimization across ${withManifests.length} tables`, `
      <div class="metric-grid">
        ${metricCard('Total Tables', withManifests.length, 'With manifest data', 'orange')}
        ${metricCard('Critical', critical.length, `> ${critThreshold} manifests`, 'red')}
        ${metricCard('Warning', warning.length, `> ${warnThreshold} manifests`, 'yellow')}
        ${metricCard('Healthy', healthy.length, `≤ ${warnThreshold} manifests`, 'green')}
      </div>

      ${sectionCard('Tables Needing Manifest Compaction', 'folder_open', `
        <p class="text-muted text-sm mb-4">Tables sorted by manifest count (highest first). Critical: >${critThreshold}, Warning: >${warnThreshold}.</p>
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Manifest Count', key: 'manifest_count', render: t => {
            const c = safeInt(t.manifest_count);
            const color = c > critThreshold ? 'var(--red-text)' : c > warnThreshold ? 'var(--yellow-text)' : 'var(--green-text)';
            return `<span style="font-weight:700;color:${color}">${c}</span>`;
          }},
          { label: 'Manifest Files', key: 'manifest_files_count', render: t => safeInt(t.manifest_files_count) },
          { label: 'Avro Manifests', key: 'avro_manifest_count', render: t => safeInt(t.avro_manifest_count) },
          { label: 'Metadata Size', key: 'metadata_json_size_mb', render: t => fmtMB(t.metadata_json_size_mb) },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
        ], sorted.filter(t => safeInt(t.manifest_count) > warnThreshold), 50)}
      `)}

      ${sectionCard('All Tables (Manifest Count)', 'list', `
        ${paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Manifest Count', key: 'manifest_count', render: t => safeInt(t.manifest_count) },
          { label: 'Status', key: '_status', render: t => {
            const c = safeInt(t.manifest_count);
            if (c > critThreshold) return `<span class="compaction-badge" style="background:var(--red-bg);color:var(--red-text);">Critical</span>`;
            if (c > warnThreshold) return `<span class="compaction-badge" style="background:var(--yellow-bg);color:var(--yellow-text);">Warning</span>`;
            return `<span class="compaction-badge compaction-yes">OK</span>`;
          }},
        ], sorted, 100)}
      `)}
    `);
  } catch (err) {
    container.innerHTML = pageWrapper('Manifests', '', `
      <div class="error-state"><span class="material-icons">error</span><p>${err.message}</p></div>
    `);
  }
}
