// ==========================================================================
// Query Metrics Page — Trino query analysis
// ==========================================================================

import { api } from '../api.js?v30';
import { safeInt, safeFloat, fmtNum, fmtBytes, fmtMs, fmtPct, fmtDateTime, markdownToHtml } from '../utils.js?v30';
import { renderLoader, metricCard, sectionCard, pageWrapper, renderEmpty, paginatedTable, barChart, tableBanner, aiAnalysisBox, renderSkeletons } from '../components.js?v30';

export async function renderQueryMetrics(container, params) {
  const tableName = params.get('table');

  if (!tableName) {
    container.innerHTML = pageWrapper('Query Metrics', '', renderEmpty('query_stats', 'No table selected.'));
    return;
  }

  container.innerHTML = pageWrapper('', '', tableBanner(tableName) + renderLoader('Loading query metrics...', 'Fetching Trino query history and performance data'));

  try {
    const result = await api.getQueryMetrics(tableName, 7);

    if (result.error) {
      container.innerHTML = pageWrapper('Query Metrics', '', tableBanner(tableName) + `
        <div class="error-state"><span class="material-icons">error</span><p>${result.error}</p></div>
      `);
      return;
    }

    if (result.notice) {
      container.innerHTML = pageWrapper('Query Metrics', '', tableBanner(tableName) + `
        <div class="empty-state"><span class="material-icons">info</span><p>${result.notice}</p></div>
      `);
      return;
    }

    const lat = result.latency || {};
    const phase = result.phase || {};
    const res = result.resources || {};

    // ── AI Analysis (async) ──
    setTimeout(async () => {
      const aiDiv = document.getElementById('ai-analysis');
      if (!aiDiv) return;
      aiDiv.innerHTML = '<div class="skeleton" style="height:80px"></div>';
      try {
        const aiResult = await api.getQueryMetricsAnalysis(tableName, 7);
        if (aiResult.ok) {
          aiDiv.innerHTML = aiAnalysisBox('Analysis', markdownToHtml(aiResult.text));
        } else {
          aiDiv.innerHTML = '';
        }
      } catch (e) {
        aiDiv.innerHTML = '';
      }
    }, 100);

    container.innerHTML = `
      <div class="main-content">
        ${tableBanner(tableName)}

        <div class="metric-grid">
          ${metricCard('Total Queries', fmtNum(result.total), `Last 7 days`, 'orange')}
          ${metricCard('Failed', fmtNum(result.failed), `${safeFloat(result.failure_rate).toFixed(1)}% failure rate`, result.failure_rate > 5 ? 'red' : 'green')}
          ${metricCard('P50 Latency', fmtMs(lat.p50), 'Median', 'blue')}
          ${metricCard('P99 Latency', fmtMs(lat.p99), '99th percentile', lat.p99 > 30000 ? 'red' : 'yellow')}
        </div>

        <div class="metric-grid">
          ${metricCard('Avg Latency', fmtMs(lat.avg), '', 'orange')}
          ${metricCard('Peak Memory', fmtBytes(res.peak_mem_max), 'Max across queries', 'blue')}
          ${metricCard('Total CPU', fmtMs(res.cpu_total), 'Sum across queries', 'orange')}
          ${metricCard('Total Compute', fmtMs(result.total_compute_ms), 'Wall time', 'green')}
        </div>

        <div class="metric-grid">
          ${metricCard('Input Data', fmtBytes(res.input_bytes), `${fmtNum(res.input_rows)} rows`, 'blue')}
          ${metricCard('Output Data', fmtBytes(res.output_bytes), `${fmtNum(res.output_rows)} rows`, 'green')}
          ${metricCard('Peak Concurrency', result.max_concurrent, 'Hourly query starts', 'orange')}
          ${metricCard('Avg Queue Wait', fmtMs(result.avg_queue_wait_ms), '', 'yellow')}
        </div>

        ${sectionCard('Query Volume Trend', 'trending_up', `
          ${barChart(
            (result.trend || []).map(t => ({ label: t.day, value: t.queries })),
            { color: 'var(--orange)' }
          )}
        `)}

        ${sectionCard('Failure Trend', 'error_outline', `
          ${barChart(
            (result.failure_trend || []).map(t => ({ label: t.day, value: t.failed })),
            { color: 'var(--red)' }
          )}
        `)}

        ${sectionCard('Latency Distribution', 'bar_chart', `
          ${barChart(
            (result.latency_dist || []).map(d => ({ label: d.bucket, value: d.count })),
            { color: 'var(--blue)' }
          )}
        `)}

        ${sectionCard('Hourly Traffic Pattern', 'schedule', `
          ${barChart(
            (result.hourly || []).map(h => ({ label: h.hour + ':00', value: h.queries })),
            { color: 'var(--orange)' }
          )}
        `)}

        ${sectionCard('Time Breakdown', 'timer', `
          <div class="metric-grid">
            ${metricCard('Queued', fmtMs(phase.queued), '', 'yellow')}
            ${metricCard('Analysis', fmtMs(phase.analysis), '', 'blue')}
            ${metricCard('Planning', fmtMs(phase.planning), '', 'blue')}
            ${metricCard('Execution', fmtMs(phase.execution), '', 'green')}
          </div>
        `)}

        ${(result.by_host || []).length > 0 ? sectionCard('Queries by Host', 'dns', `
          ${paginatedTable([
            { label: 'Host', key: 'host' },
            { label: 'Queries', key: 'queries', render: r => safeInt(r.queries) },
          ], result.by_host, 50)}
        `) : ''}

        ${(result.by_source || []).length > 0 ? sectionCard('Queries by Source', 'source', `
          ${paginatedTable([
            { label: 'Source', key: 'source' },
            { label: 'Queries', key: 'queries', render: r => safeInt(r.queries) },
          ], result.by_source, 50)}
        `) : ''}

        ${(result.failure_reasons || []).length > 0 ? sectionCard('Top Failure Reasons', 'bug_report', `
          ${paginatedTable([
            { label: 'Error Type', key: 'error_type' },
            { label: 'Error Code', key: 'error_code' },
            { label: 'Count', key: 'count', render: r => safeInt(r.count) },
          ], result.failure_reasons, 10)}
        `) : ''}

        ${(result.slowest || []).length > 0 ? sectionCard('Slowest Queries', 'slow_motion_video', `
          ${paginatedTable([
            { label: 'Query ID', key: 'query_id' },
            { label: 'User', key: 'user' },
            { label: 'Duration', key: 'elapsed_ms', render: r => fmtMs(r.elapsed_ms) },
            { label: 'Created', key: 'created', render: r => fmtDateTime(r.created) },
            { label: 'Preview', key: 'query_preview', render: r => `<code style="font-size:11px;">${r.query_preview || ''}</code>` },
          ], result.slowest, 10)}
        `) : ''}

        ${(result.top_mem_queries || []).length > 0 ? sectionCard('Top Memory Queries', 'memory', `
          ${paginatedTable([
            { label: 'Query ID', key: 'query_id' },
            { label: 'User', key: 'user' },
            { label: 'Peak Memory', key: 'peak_mem', render: r => fmtBytes(r.peak_mem) },
            { label: 'CPU', key: 'cpu_ms', render: r => fmtMs(r.cpu_ms) },
            { label: 'Created', key: 'created', render: r => fmtDateTime(r.created) },
          ], result.top_mem_queries, 10)}
        `) : ''}

        ${(result.join_partners || []).length > 0 ? sectionCard('Join Partners', 'merge', `
          ${paginatedTable([
            { label: 'Table', key: 'table_name' },
            { label: 'Count', key: 'count', render: r => safeInt(r.count) },
          ], result.join_partners, 10)}
        `) : ''}

        ${(result.recent || []).length > 0 ? sectionCard('Recent Queries', 'history', `
          ${paginatedTable([
            { label: 'Query ID', key: 'query_id' },
            { label: 'User', key: 'user' },
            { label: 'State', key: 'state', render: r => r.state === 'FAILED' ? `<span style="color:var(--red-text);font-weight:600;">FAILED</span>` : r.state },
            { label: 'Duration', key: 'duration_ms', render: r => r.duration_ms ? fmtMs(r.duration_ms) : '—' },
            { label: 'Created', key: 'created', render: r => fmtDateTime(r.created) },
            { label: 'Preview', key: 'query_preview', render: r => `<code style="font-size:11px;">${r.query_preview || ''}</code>` },
          ], result.recent, 10)}
        `) : ''}

        <div id="ai-analysis"></div>

        <div class="flex gap-2 mt-4" style="margin-top:20px;">
          <a href="/detail?table=${encodeURIComponent(tableName)}" class="btn btn-primary" data-route>
            <span class="material-icons">table_chart</span>Table Detail
          </a>
          <a href="/user-metrics?table=${encodeURIComponent(tableName)}" class="btn btn-secondary" data-route>
            <span class="material-icons">people</span>User Metrics
          </a>
        </div>
      </div>
    `;
  } catch (err) {
    container.innerHTML = pageWrapper('Query Metrics', '', `
      <div class="error-state"><span class="material-icons">error</span><p>${err.message}</p></div>
    `);
  }
}
