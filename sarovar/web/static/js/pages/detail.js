// ==========================================================================
// Detail Page — Per-table drill-down
// ==========================================================================

import { api } from '../api.js?v30';
import { safeInt, safeFloat, fmtMB, fmtNum, fmtBytes, fmtMs, fmtPct, statusBadge, compactionBadge, parseTableName, markdownToHtml, SEVERITY_INFO } from '../utils.js?v30';
import { renderLoader, metricCard, sectionCard, pageWrapper, renderEmpty, paginatedTable, timeline7day, aiAnalysisBox, tableBanner } from '../components.js?v30';

export async function renderDetail(container, params) {
  const tableName = params.get('table');
  
  if (!tableName) {
    container.innerHTML = pageWrapper('Detail', '', renderEmpty('table_chart', 'No table selected. Go to the Tables page and click a table.'));
    return;
  }

  container.innerHTML = renderLoader(`Loading details for ${tableName}...`, 'Fetching table metrics and history');

  try {
    const [detail, config] = await Promise.all([
      api.getDetail(tableName),
      api.getConfig().catch(() => ({ thresholds: {}, severity_info: {} })),
    ]);

    if (!detail) {
      container.innerHTML = pageWrapper('Detail', '', `
        <div class="error-state"><span class="material-icons">cloud_off</span><p>Could not load table details. Trino may be unavailable.</p></div>
      `);
      return;
    }

    if (detail.error) {
      container.innerHTML = pageWrapper('Detail', '', `
        <div class="error-state"><span class="material-icons">error</span><p>${detail.error}</p></div>
      `);
      return;
    }

    const row = detail.row || {};
    const history = detail.history || [];
    const schema = detail.schema || {};
    const hRules = detail.h_rules || [];
    const uRules = detail.u_rules || [];
    const last10Partitions = detail.last_10_partitions || [];
    const thresholds = config.thresholds || {};

    const parts = parseTableName(tableName);
    const hasComp = row.compaction_status === 'Yes';

    // ── AI Analysis (async, loaded after main render) ──
    setTimeout(async () => {
      const aiDiv = document.getElementById('ai-analysis');
      if (!aiDiv) return;
      aiDiv.innerHTML = '<div class="skeleton" style="height:80px"></div>';
      try {
        const result = await api.getDetailAnalysis(tableName);
        if (result.ok) {
          aiDiv.innerHTML = aiAnalysisBox('Analysis', markdownToHtml(result.text));
        } else {
          // Silent fallback to rules-based analysis
          let fallback = '';
          if (row.health === 'UNHEALTHY') {
            fallback = `This table is **UNHEALTHY**. Both U-rules fired: >75% of files are small and average file size is below 256 MB. `;
            fallback += `Compaction is strongly recommended. The table currently has ${safeInt(row.data_files)} data files averaging ${fmtMB(row.data_avg_mb)}.`;
          } else if (row.health === 'WARNING') {
            fallback = `This table has a **WARNING** status. One unhealthy signal was detected. `;
            fallback += `Monitor file sizes and consider compaction if the trend continues.`;
          } else {
            fallback = `This table is **HEALTHY**. File sizes are within acceptable ranges.`;
          }
          aiDiv.innerHTML = aiAnalysisBox('Analysis', markdownToHtml(fallback));
        }
      } catch (e) {
        aiDiv.innerHTML = '';
      }
    }, 100);

    container.innerHTML = `
      <div class="main-content">
        ${tableBanner(tableName)}

        <div class="metric-grid">
          ${metricCard('Status', statusBadge(row.status), row.data_health || '', 'orange')}
          ${metricCard('Health Score', safeInt(row.health_score), 'out of 100', safeInt(row.health_score) < 25 ? 'red' : safeInt(row.health_score) < 50 ? 'yellow' : 'green')}
          ${metricCard('Compaction', compactionBadge(hasComp), hasComp ? 'Compaction job active' : 'No compaction', hasComp ? 'green' : 'orange')}
        </div>

        ${sectionCard('7-Day Health Trend', 'timeline', timeline7day(history))}

        ${sectionCard('File Layout (Latest Partition)', 'folder', `
          <div class="metric-grid">
            ${metricCard('Files', safeInt(row.latest_n_files), '', 'orange')}
            ${metricCard('Avg Size', fmtMB(row.latest_avg_mb), '', 'blue')}
            ${metricCard('Min / Max', `${fmtMB(row.latest_min_mb)} / ${fmtMB(row.latest_max_mb)}`, '', 'orange')}
            ${metricCard('Small Files', `${safeInt(row.latest_small_files)} (${safeFloat(row.latest_pct_small).toFixed(1)}%)`, `< ${fmtMB(safeFloat(thresholds.target_mb) * 0.5)} each`, 'yellow')}
          </div>
        `)}

        ${sectionCard('Table-Wide File Stats', 'storage', `
          <div class="metric-grid">
            ${metricCard('Total Files', safeInt(row.data_files), '', 'orange')}
            ${metricCard('Total Size', safeFloat(row.data_total_gb).toFixed(2) + ' GB', '', 'blue')}
            ${metricCard('Avg File Size', fmtMB(row.data_avg_mb), '', 'green')}
            ${metricCard('Target Size', fmtMB(row.target_mb || 512), 'Sarovar spec', 'orange')}
          </div>
        `)}

        ${sectionCard('U/H Rule Results', 'rule', `
          <div class="grid-2">
            <div>
              <h4 style="font-size:13px;font-weight:700;color:var(--green-text);margin-bottom:8px;">H-Rules (Escape Hatches — any passing = HEALTHY)</h4>
              ${hRules.length > 0 ? hRules.map(r => `
                <div class="insight-item" style="background:var(--green-bg);">
                  <div class="icon" style="background:var(--green);color:white;"><span class="material-icons" style="font-size:18px;">check</span></div>
                  <div class="content">
                    <div class="title">${r[0]}: ${r[1]}</div>
                    <div class="desc">${r[2]}</div>
                  </div>
                </div>
              `).join('') : '<p class="text-muted text-sm">No escape-hatch rules passed.</p>'}
            </div>
            <div>
              <h4 style="font-size:13px;font-weight:700;color:var(--red-text);margin-bottom:8px;">U-Rules (Unhealthy Signals — both firing = UNHEALTHY)</h4>
              ${uRules.length > 0 ? uRules.map(r => `
                <div class="insight-item" style="background:var(--red-bg);">
                  <div class="icon" style="background:var(--red);color:white;"><span class="material-icons" style="font-size:18px;">close</span></div>
                  <div class="content">
                    <div class="title">${r[0]}: ${r[1]}</div>
                    <div class="desc">${r[2]}</div>
                  </div>
                </div>
              `).join('') : '<p class="text-muted text-sm">No unhealthy rules fired.</p>'}
            </div>
          </div>
        `)}

        ${sectionCard('Manifest Optimization', 'folder_open', `
          <div class="metric-grid">
            ${metricCard('Manifest Count', safeInt(row.manifest_count), `Warning: >${thresholds.manifest_warn || 200} · Critical: >${thresholds.manifest_crit || 1000}`, 
              safeInt(row.manifest_count) > (thresholds.manifest_crit || 1000) ? 'red' : safeInt(row.manifest_count) > (thresholds.manifest_warn || 200) ? 'yellow' : 'green')}
            ${metricCard('Manifest Files', safeInt(row.manifest_files_count), '', 'orange')}
            ${metricCard('Avro Manifests', safeInt(row.avro_manifest_count), '', 'blue')}
            ${metricCard('Metadata Size', fmtMB(row.metadata_json_size_mb), `Warn: >${thresholds.metadata_warn_mb || 50}MB`, 
              safeFloat(row.metadata_json_size_mb) > (thresholds.metadata_crit_mb || 200) ? 'red' : safeFloat(row.metadata_json_size_mb) > (thresholds.metadata_warn_mb || 50) ? 'yellow' : 'green')}
          </div>
        `)}

        ${sectionCard('Snapshot Management', 'camera', `
          <div class="metric-grid">
            ${metricCard('Snapshot Count', safeInt(row.snapshot_count), `Warn: >${parts.catalog === 'flink_stream' ? thresholds.snapshot_warn_stream || 500 : thresholds.snapshot_warn_batch || 100}`, 
              safeInt(row.snapshot_count) > (parts.catalog === 'flink_stream' ? thresholds.snapshot_crit_stream || 2000 : thresholds.snapshot_crit_batch || 500) ? 'red' : 
              safeInt(row.snapshot_count) > (parts.catalog === 'flink_stream' ? thresholds.snapshot_warn_stream || 500 : thresholds.snapshot_warn_batch || 100) ? 'yellow' : 'green')}
            ${metricCard('Old Snapshots', safeInt(row.old_snapshots_count), '>7 days old', 'orange')}
            ${metricCard('Freshness', safeFloat(row.freshness_hours).toFixed(1) + 'h', 'Since last commit', 
              safeFloat(row.freshness_hours) > 5 * (parts.catalog === 'flink_stream' ? 1 : 24) ? 'red' : 
              safeFloat(row.freshness_hours) > 2 * (parts.catalog === 'flink_stream' ? 1 : 24) ? 'yellow' : 'green')}
            ${metricCard('Unpartitioned', row.is_unpartitioned === true || row.is_unpartitioned === 'true' ? 'Yes' : 'No', '', 'orange')}
          </div>
        `)}

        ${sectionCard('Storage Hygiene', 'cleaning_services', `
          <div class="metric-grid">
            ${metricCard('Delete Ratio', safeFloat(row.delete_ratio).toFixed(1) + '%', `Warn: >${thresholds.delete_ratio_warn || 10}% · Critical: >${thresholds.delete_ratio_crit || 30}%`,
              safeFloat(row.delete_ratio) > (thresholds.delete_ratio_crit || 30) ? 'red' : safeFloat(row.delete_ratio) > (thresholds.delete_ratio_warn || 10) ? 'yellow' : 'green')}
            ${metricCard('Eq Deletes', safeInt(row.eq_delete_files), 'Equality delete files', 'orange')}
            ${metricCard('Pos Deletes', safeInt(row.pos_delete_files), 'Position delete files', 'orange')}
            ${metricCard('Orphan Pct', safeFloat(row.orphan_pct).toFixed(1) + '%', 'Orphan file ratio', 'yellow')}
          </div>
        `)}

        ${last10Partitions.length > 0 ? sectionCard('Last 10 Partitions Analysis', 'view_list', `
          ${paginatedTable([
            { label: 'Partition', key: 'partition', render: p => `<code>${JSON.stringify(p.partition || p.partition_value || p)}</code>` },
            { label: 'Files', key: 'file_count', render: p => safeInt(p.file_count || p.files || p.n_files) },
            { label: 'Size', key: 'size_bytes', render: p => fmtBytes(p.size_bytes || p.total_size || p.bytes || 0) },
            { label: 'Avg File', key: 'avg_file_size', render: p => fmtBytes(p.avg_file_size || (p.size_bytes / p.file_count) || 0) },
          ], last10Partitions, 10)}
        `) : ''}

        ${row.partition_skew ? sectionCard('Partition Skew', 'analytics', `
          <div class="metric-grid">
            ${metricCard('Skew Ratio', safeFloat(row.partition_skew).toFixed(1) + 'x', 'Largest ÷ median', 
              safeFloat(row.partition_skew) > (thresholds.partition_skew_crit || 50) ? 'red' : safeFloat(row.partition_skew) > (thresholds.partition_skew_warn || 10) ? 'yellow' : 'green')}
            ${metricCard('Max Files/Partition', safeInt(row.files_per_partition_max), '', 'orange')}
            ${metricCard('Total Partitions', safeInt(row.total_partitions), '', 'blue')}
            ${metricCard('Latest Partition', row.latest_partition ? `<code style="font-size:11px;">${String(row.latest_partition)}</code>` : '—', '', 'orange')}
          </div>
        `) : ''}

        ${row.health_message ? sectionCard('Health Message', 'message', `
          <div style="font-size:13px;line-height:1.7;color:var(--gray-700);">${row.health_message}</div>
        `) : ''}

        ${row.issues && row.issues !== 'No issues recorded' ? sectionCard('Issues Detected', 'warning', `
          <div style="font-size:13px;line-height:1.7;color:var(--gray-700);">${(row.issues || '').split(' | ').map(i => `<div style="padding:4px 0;">• ${i}</div>`).join('')}</div>
        `) : ''}

        <div id="ai-analysis"></div>

        <div class="flex gap-2 mt-4" style="margin-top:20px;">
          <a href="/query-metrics?table=${encodeURIComponent(tableName)}" class="btn btn-primary" data-route>
            <span class="material-icons">query_stats</span>Query Metrics
          </a>
          <a href="/user-metrics?table=${encodeURIComponent(tableName)}" class="btn btn-secondary" data-route>
            <span class="material-icons">people</span>User Metrics
          </a>
          <a href="/tables" class="btn btn-secondary" data-route>
            <span class="material-icons">arrow_back</span>Back to Tables
          </a>
        </div>
      </div>
    `;
  } catch (err) {
    container.innerHTML = pageWrapper('Detail', '', `
      <div class="error-state"><span class="material-icons">error</span><p>${err.message}</p></div>
    `);
  }
}
