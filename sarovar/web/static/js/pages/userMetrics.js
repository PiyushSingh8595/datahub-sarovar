// ==========================================================================
// User Metrics Page — User behavior analysis
// ==========================================================================

import { api } from '../api.js?v30';
import { safeInt, safeFloat, fmtNum, fmtBytes, fmtMs, markdownToHtml } from '../utils.js?v30';
import { renderLoader, metricCard, sectionCard, pageWrapper, renderEmpty, paginatedTable, tableBanner, aiAnalysisBox } from '../components.js?v30';

export async function renderUserMetrics(container, params) {
  const tableName = params.get('table');

  if (!tableName) {
    container.innerHTML = pageWrapper('User Metrics', '', renderEmpty('people', 'No table selected.'));
    return;
  }

  container.innerHTML = pageWrapper('', '', tableBanner(tableName) + renderLoader('Loading user metrics...', 'Fetching user behavior and query patterns from Trino'));

  try {
    const result = await api.getUserMetrics(tableName, 7);

    if (result.error) {
      container.innerHTML = pageWrapper('User Metrics', '', tableBanner(tableName) + `
        <div class="error-state"><span class="material-icons">error</span><p>${result.error}</p></div>
      `);
      return;
    }

    const topUsers = result.top_users || [];
    const topUsersCpu = result.top_users_cpu || [];
    const topUsersMem = result.top_users_mem || [];
    const sources = result.sources || [];
    const failureRate = result.failure_rate || [];

    const totalQueries = topUsers.reduce((s, u) => s + safeInt(u.queries), 0);
    const totalFailed = topUsers.reduce((s, u) => s + safeInt(u.failed), 0);

    // ── AI Analysis (async) ──
    setTimeout(async () => {
      const aiDiv = document.getElementById('ai-analysis');
      if (!aiDiv) return;
      aiDiv.innerHTML = '<div class="skeleton" style="height:80px"></div>';
      try {
        const aiResult = await api.getUserMetricsAnalysis(tableName, 7);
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
          ${metricCard('Unique Users', topUsers.length, 'Active users (top 10)', 'orange')}
          ${metricCard('Total Queries', fmtNum(totalQueries), 'From top users', 'blue')}
          ${metricCard('Failed Queries', fmtNum(totalFailed), `${totalQueries > 0 ? (totalFailed * 100 / totalQueries).toFixed(1) : 0}% rate`, totalFailed > 0 ? 'red' : 'green')}
          ${metricCard('Client Sources', sources.length, 'Distinct tools/clients', 'green')}
        </div>

        ${topUsers.length > 0 ? sectionCard('Top Users by Query Count', 'people', `
          ${paginatedTable([
            { label: 'User', key: 'user' },
            { label: 'Queries', key: 'queries', render: r => safeInt(r.queries) },
            { label: 'Failed', key: 'failed', render: r => {
              const f = safeInt(r.failed);
              return f > 0 ? `<span style="color:var(--red-text);font-weight:600;">${f}</span>` : `<span style="color:var(--green-text);">0</span>`;
            }},
            { label: 'Failure %', key: '_fpct', render: r => {
              const q = safeInt(r.queries);
              const f = safeInt(r.failed);
              return q > 0 ? (f * 100 / q).toFixed(1) + '%' : '—';
            }},
          ], topUsers, 10)}
        `) : ''}

        ${topUsersCpu.length > 0 ? sectionCard('Top Users by Compute (CPU)', 'memory', `
          ${paginatedTable([
            { label: 'User', key: 'user' },
            { label: 'Queries', key: 'queries', render: r => safeInt(r.queries) },
            { label: 'Total CPU', key: 'cpu_total', render: r => fmtMs(r.cpu_total) },
            { label: 'Avg CPU', key: 'cpu_avg', render: r => fmtMs(r.cpu_avg) },
          ], topUsersCpu, 10)}
        `) : ''}

        ${topUsersMem.length > 0 ? sectionCard('Top Users by Memory', 'storage', `
          ${paginatedTable([
            { label: 'User', key: 'user' },
            { label: 'Queries', key: 'queries', render: r => safeInt(r.queries) },
            { label: 'Peak Memory', key: 'peak_mem_max', render: r => fmtBytes(r.peak_mem_max) },
            { label: 'Avg Memory', key: 'peak_mem_avg', render: r => fmtBytes(r.peak_mem_avg) },
          ], topUsersMem, 10)}
        `) : ''}

        ${sources.length > 0 ? sectionCard('Client Tools / Sources', 'code', `
          ${paginatedTable([
            { label: 'Source', key: 'source' },
            { label: 'Queries', key: 'queries', render: r => safeInt(r.queries) },
          ], sources, 50)}
        `) : ''}

        ${failureRate.length > 0 ? sectionCard('Per-User Failure Rate', 'error_outline', `
          ${paginatedTable([
            { label: 'User', key: 'user' },
            { label: 'Total', key: 'total', render: r => safeInt(r.total) },
            { label: 'Failed', key: 'failed', render: r => safeInt(r.failed) },
            { label: 'Failure %', key: 'failure_pct', render: r => {
              const pct = safeFloat(r.failure_pct);
              const color = pct > 20 ? 'var(--red-text)' : pct > 5 ? 'var(--yellow-text)' : 'var(--green-text)';
              return `<span style="font-weight:700;color:${color}">${pct.toFixed(1)}%</span>`;
            }},
          ], failureRate, 10)}
        `) : ''}

        <div id="ai-analysis"></div>

        <div class="flex gap-2 mt-4" style="margin-top:20px;">
          <a href="/detail?table=${encodeURIComponent(tableName)}" class="btn btn-primary" data-route>
            <span class="material-icons">table_chart</span>Table Detail
          </a>
          <a href="/query-metrics?table=${encodeURIComponent(tableName)}" class="btn btn-secondary" data-route>
            <span class="material-icons">query_stats</span>Query Metrics
          </a>
        </div>
      </div>
    `;
  } catch (err) {
    container.innerHTML = pageWrapper('User Metrics', '', `
      <div class="error-state"><span class="material-icons">error</span><p>${err.message}</p></div>
    `);
  }
}
