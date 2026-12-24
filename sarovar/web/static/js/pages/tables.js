// ==========================================================================
// Tables Page — All tables with filters and sorting
// ==========================================================================

import { api } from '../api.js?v30';
import { safeInt, safeFloat, fmtMB, statusBadge, compactionBadge, parseTableName, STATUS_ORDER } from '../utils.js?v30';
import { renderLoader, metricCard, sectionCard, pageWrapper, renderEmpty, paginatedTable } from '../components.js?v30';

let _tablesData = null;

export async function renderTables(container, params) {
  container.innerHTML = renderLoader('Loading tables...', 'Fetching table health metrics from Trino');

  try {
    if (!_tablesData) {
      _tablesData = await api.getLatest();
    }
    const data = _tablesData;

    if (data.error && data.error !== 'waiting') {
      container.innerHTML = pageWrapper('Tables', '', `
        <div class="error-state"><span class="material-icons">cloud_off</span><p>${data.error}</p></div>
      `);
      return;
    }

    const tables = data.tables || [];
    if (tables.length === 0) {
      container.innerHTML = pageWrapper('Tables', '', renderEmpty('hourglass_empty', 'No data yet.'));
      return;
    }

    // ── Get unique schemas ──
    const schemas = [...new Set(tables.map(t => {
      const parts = (t.full_table_name || '').split('.');
      return parts.length >= 2 ? `${parts[0]}.${parts[1]}` : parts[0];
    }))].sort();

    // Count compaction from data
    const compactionCount = tables.filter(t => t.compaction_status === 'Yes').length;

    // ── Render page structure ONCE (filter bar stays, only table updates) ──
    container.innerHTML = `
      <div class="main-content">
        <div class="page-title">Tables</div>
        <div class="page-subtitle">All Iceberg tables across strot and flink_stream catalogs</div>

        <div id="tables-summary"></div>

        <div class="filter-bar">
          <label>Schema:</label>
          <select id="schema-filter">
            <option value="">All schemas</option>
            ${schemas.map(s => `<option value="${s}">${s}</option>`).join('')}
          </select>

          <label>Compaction:</label>
          <select id="compaction-filter">
            <option value="">All</option>
            <option value="yes">Yes</option>
            <option value="no">No</option>
          </select>

          <label>Status:</label>
          <select id="status-filter">
            <option value="">All</option>
            <option value="CRITICAL">Critical</option>
            <option value="WARNING">Warning</option>
            <option value="RECOVERING">Recovering</option>
            <option value="HEALTHY">Healthy</option>
            <option value="STABLE">Stable</option>
            <option value="SKIPPED">Skipped</option>
          </select>

          <label>Search:</label>
          <input type="text" id="search-filter" placeholder="Table name..." style="width:200px;">

          <label>Sort by:</label>
          <select id="sort-select">
            <option value="name-asc">Name (A-Z)</option>
            <option value="name-desc">Name (Z-A)</option>
            <option value="status-asc">Status (worst first)</option>
            <option value="status-desc">Status (best first)</option>
            <option value="score-asc">Score (lowest first)</option>
            <option value="score-desc">Score (highest first)</option>
            <option value="files-desc">File count (most first)</option>
            <option value="size-desc">Data size (largest first)</option>
            <option value="snapshots-desc">Snapshots (most first)</option>
            <option value="manifests-desc">Manifests (most first)</option>
            <option value="avg-desc">Avg file size (largest first)</option>
          </select>

          <button class="btn btn-secondary" onclick="window.open('/api/download/csv')"><span class="material-icons">download</span>CSV</button>
          <button class="btn btn-secondary" id="refresh-btn"><span class="material-icons">refresh</span>Refresh</button>
        </div>

        <div id="tables-grid"></div>
      </div>
    `;

    // ── Render only the table + summary (NOT the filter bar) ──
    function renderTable(filtered) {
      const total = filtered.length;
      const critical = filtered.filter(t => t.status === 'CRITICAL').length;
      const warning = filtered.filter(t => t.status === 'WARNING').length;
      const recovering = filtered.filter(t => t.status === 'RECOVERING').length;
      const healthy = filtered.filter(t => t.status === 'HEALTHY').length;
      const stable = filtered.filter(t => t.status === 'STABLE').length;

      // Summary cards
      const summaryDiv = document.getElementById('tables-summary');
      if (summaryDiv) {
        summaryDiv.innerHTML = `
          <div class="metric-grid">
            ${metricCard('Showing', total, `of ${tables.length} total`, 'orange')}
            ${metricCard('Critical', critical, 'Act now', 'red')}
            ${metricCard('Warning', warning, 'Monitor', 'yellow')}
            ${metricCard('Recovering', recovering, 'Was bad', 'blue')}
          </div>
          <div class="metric-grid" style="margin-top:12px;">
            ${metricCard('Healthy', healthy, 'Good today', 'green')}
            ${metricCard('Stable', stable, 'All 7 days', 'green')}
            ${metricCard('Compaction', compactionCount, 'Tables with compaction', 'orange')}
            ${metricCard('No Compaction', tables.length - compactionCount, 'Tables without', 'gray')}
          </div>
        `;
      }

      // Table only
      const gridDiv = document.getElementById('tables-grid');
      if (gridDiv) {
        gridDiv.innerHTML = sectionCard('', '', paginatedTable([
          { label: 'Table', key: 'full_table_name', render: t => `<a href="/detail?table=${encodeURIComponent(t.full_table_name)}" class="table-link" data-route>${t.full_table_name}</a>` },
          { label: 'Status', key: 'status', render: t => statusBadge(t.status) },
          { label: 'Score', key: 'health_score', render: t => {
            const s = safeInt(t.health_score);
            const color = s < 25 ? 'var(--red-text)' : s < 50 ? 'var(--yellow-text)' : s < 75 ? 'var(--blue-text)' : 'var(--green-text)';
            return `<span style="font-weight:700;color:${color}">${s}</span>`;
          }},
          { label: 'Files', key: 'data_files', render: t => safeInt(t.data_files) },
          { label: 'Data Size', key: 'data_total_gb', render: t => safeFloat(t.data_total_gb).toFixed(2) + ' GB' },
          { label: 'Avg MB', key: 'data_avg_mb', render: t => fmtMB(t.data_avg_mb) },
          { label: 'Small Files', key: 'latest_small_files', render: t => safeInt(t.latest_small_files) },
          { label: 'Snapshots', key: 'snapshot_count', render: t => safeInt(t.snapshot_count) },
          { label: 'Manifests', key: 'manifest_count', render: t => safeInt(t.manifest_count) },
          { label: 'Compaction', key: '_compaction', render: t => compactionBadge(t.compaction_status === 'Yes') },
        ], filtered, 50));
      }
    }

    // ── Apply filters (reads from the DOM elements that stay alive) ──
    function applyFilters() {
      const schemaFilter = document.getElementById('schema-filter').value;
      const compactionFilter = document.getElementById('compaction-filter').value;
      const statusFilter = document.getElementById('status-filter').value;
      const searchQuery = document.getElementById('search-filter').value.toLowerCase();
      const sortBy = document.getElementById('sort-select').value;

      let filtered = [...tables];

      if (schemaFilter) {
        filtered = filtered.filter(t => (t.full_table_name || '').startsWith(schemaFilter));
      }
      if (statusFilter) {
        filtered = filtered.filter(t => t.status === statusFilter);
      }
      if (searchQuery) {
        filtered = filtered.filter(t => (t.full_table_name || '').toLowerCase().includes(searchQuery));
      }
      if (compactionFilter) {
        filtered = filtered.filter(t => {
          return compactionFilter === 'yes' ? t.compaction_status === 'Yes' : t.compaction_status !== 'Yes';
        });
      }

      // Sort
      const [field, dir] = sortBy.split('-');
      const mult = dir === 'desc' ? -1 : 1;
      filtered.sort((a, b) => {
        let va, vb;
        switch (field) {
          case 'name': va = a.full_table_name || ''; vb = b.full_table_name || ''; return va.localeCompare(vb) * mult;
          case 'status': {
            const order = STATUS_ORDER;
            va = order[a.status] ?? 99; vb = order[b.status] ?? 99; return (va - vb) * mult;
          }
          case 'score': va = safeInt(a.health_score); vb = safeInt(b.health_score); return (va - vb) * mult;
          case 'files': va = safeInt(a.data_files); vb = safeInt(b.data_files); return (va - vb) * mult;
          case 'size': va = safeFloat(a.data_total_gb); vb = safeFloat(b.data_total_gb); return (va - vb) * mult;
          case 'snapshots': va = safeInt(a.snapshot_count); vb = safeInt(b.snapshot_count); return (va - vb) * mult;
          case 'manifests': va = safeInt(a.manifest_count); vb = safeInt(b.manifest_count); return (va - vb) * mult;
          case 'avg': va = safeFloat(a.data_avg_mb); vb = safeFloat(b.data_avg_mb); return (va - vb) * mult;
          default: return 0;
        }
      });

      renderTable(filtered);
    }

    // ── Attach listeners (only once — elements stay alive) ──
    ['schema-filter', 'compaction-filter', 'status-filter', 'sort-select'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.onchange = applyFilters;
    });
    const search = document.getElementById('search-filter');
    if (search) search.oninput = applyFilters;
    const refresh = document.getElementById('refresh-btn');
    if (refresh) refresh.onclick = async () => {
      _tablesData = null;
      api.clearClientCache();
      await renderTables(container, params);
    };

    // Initial render
    renderTable(tables);

  } catch (err) {
    container.innerHTML = pageWrapper('Tables', '', `
      <div class="error-state"><span class="material-icons">error</span><p>${err.message}</p></div>
    `);
  }
}
