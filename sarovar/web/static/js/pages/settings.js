// ==========================================================================
// Settings Page — Editable thresholds, rules, compaction tables
// ==========================================================================

import { api } from '../api.js?v30';
import { renderLoader, metricCard, sectionCard, pageWrapper, renderEmpty, paginatedTable, showToast } from '../components.js?v30';

export async function renderSettings(container, params) {
  container.innerHTML = renderLoader('Loading settings...', 'Fetching configuration from Trino');

  try {
    const [threshData, rulesData, compactionData] = await Promise.all([
      api.getThresholds(),
      api.getRules(),
      api.getCompaction(),
    ]);

    const thresholds = threshData.thresholds || [];
    const rules = rulesData.rules || [];
    const compaction = compactionData.tables || [];

    // Group thresholds by category
    const categories = {};
    thresholds.forEach(t => {
      const cat = t.category || 'general';
      if (!categories[cat]) categories[cat] = [];
      categories[cat].push(t);
    });

    const activeCompaction = compaction.filter(t => t.is_active);
    const inactiveCompaction = compaction.filter(t => !t.is_active);

    const canEdit = api.hasRole('editor');
    const isAdmin = api.hasRole('admin');
    const readOnlyBanner = canEdit ? '' : `
      <div style="background:var(--yellow-bg, #fef9c3);border:1px solid var(--yellow, #eab308);border-radius:8px;padding:10px 16px;margin-bottom:16px;display:flex;align-items:center;gap:8px;">
        <span class="material-icons" style="color:var(--yellow, #eab308);font-size:20px;">lock</span>
        <span style="font-size:13px;color:var(--gray-700);">Read-only mode. <a href="/login" data-route style="color:var(--orange);">Login</a> as an editor or admin to make changes.</span>
      </div>
    `;

    container.innerHTML = pageWrapper('Settings', 'Manage thresholds, rules, compaction tables, and users', `
      ${readOnlyBanner}
      <div class="settings-tabs" style="display:flex;gap:8px;margin-bottom:20px;border-bottom:2px solid var(--gray-200);padding-bottom:0;">
        <button class="btn settings-tab active" data-tab="thresholds" style="border-bottom:3px solid var(--orange);border-radius:0;">Thresholds</button>
        <button class="btn settings-tab" data-tab="rules" style="border-bottom:3px solid transparent;border-radius:0;">Rules</button>
        <button class="btn settings-tab" data-tab="compaction" style="border-bottom:3px solid transparent;border-radius:0;">Compaction Tables</button>
        ${isAdmin ? `<button class="btn settings-tab" data-tab="users" style="border-bottom:3px solid transparent;border-radius:0;">Users</button>` : ''}
        <button class="btn settings-tab" data-tab="audit" style="border-bottom:3px solid transparent;border-radius:0;">Audit Log</button>
      </div>

      <div id="settings-content"></div>
    `);

    // ── Tab switching ──
    const tabs = container.querySelectorAll('.settings-tab');
    tabs.forEach(tab => {
      tab.onclick = () => {
        tabs.forEach(t => { t.classList.remove('active'); t.style.borderBottom = '3px solid transparent'; });
        tab.classList.add('active');
        tab.style.borderBottom = '3px solid var(--orange)';
        renderTab(tab.getAttribute('data-tab'));
      };
    });

    // ── Render functions ──
    const contentDiv = document.getElementById('settings-content');

    function renderTab(tabName) {
      if (tabName === 'thresholds') renderThresholds();
      else if (tabName === 'rules') renderRules();
      else if (tabName === 'compaction') renderCompaction();
      else if (tabName === 'users') renderUsers();
      else if (tabName === 'audit') renderAudit();
    }

    // ── Thresholds tab ──
    function renderThresholds() {
      let html = '';
      Object.entries(categories).forEach(([cat, items]) => {
        html += sectionCard(cat.charAt(0).toUpperCase() + cat.slice(1), 'tune', `
          <div class="metric-grid" style="grid-template-columns:1fr;">
            ${items.map(t => `
              <div class="threshold-row" style="display:flex;align-items:center;gap:12px;padding:12px;background:var(--gray-50);border-radius:8px;margin-bottom:8px;">
                <div style="flex:1;">
                  <div style="font-weight:600;font-size:14px;">${t.display_name || t.name}</div>
                  <div style="font-size:12px;color:var(--gray-500);">${t.description || ''}</div>
                  <div style="font-size:11px;color:var(--gray-400);margin-top:2px;">Unit: ${t.unit || '—'}</div>
                </div>
                <div style="display:flex;gap:8px;align-items:center;">
                  ${t.value !== null && t.value !== undefined ? `
                    <div style="text-align:center;">
                      <div style="font-size:10px;color:var(--gray-400);">Value</div>
                      <input type="number" step="0.1" class="thresh-input" data-name="${t.name}" data-field="value" value="${t.value ?? ''}" style="width:80px;padding:4px 8px;border:1px solid var(--gray-300);border-radius:4px;font-size:13px;${canEdit ? '' : 'background:var(--gray-100);color:var(--gray-500);'}" ${canEdit ? '' : 'readonly'}>
                    </div>
                  ` : ''}
                  ${t.warn !== null && t.warn !== undefined ? `
                    <div style="text-align:center;">
                      <div style="font-size:10px;color:var(--gray-400);">Warn</div>
                      <input type="number" step="0.1" class="thresh-input" data-name="${t.name}" data-field="warn" value="${t.warn ?? ''}" style="width:70px;padding:4px 8px;border:1px solid var(--gray-300);border-radius:4px;font-size:13px;${canEdit ? '' : 'background:var(--gray-100);color:var(--gray-500);'}" ${canEdit ? '' : 'readonly'}>
                    </div>
                  ` : ''}
                  ${t.crit !== null && t.crit !== undefined ? `
                    <div style="text-align:center;">
                      <div style="font-size:10px;color:var(--gray-400);">Crit</div>
                      <input type="number" step="0.1" class="thresh-input" data-name="${t.name}" data-field="crit" value="${t.crit ?? ''}" style="width:70px;padding:4px 8px;border:1px solid var(--gray-300);border-radius:4px;font-size:13px;${canEdit ? '' : 'background:var(--gray-100);color:var(--gray-500);'}" ${canEdit ? '' : 'readonly'}>
                    </div>
                  ` : ''}
                  <button class="btn btn-primary thresh-save" data-name="${t.name}" style="padding:6px 12px;font-size:12px;${canEdit ? '' : 'display:none;'}">Save</button>
                </div>
              </div>
            `).join('')}
          </div>
        `);
      });
      contentDiv.innerHTML = html;

      // Attach save handlers
      contentDiv.querySelectorAll('.thresh-save').forEach(btn => {
        btn.onclick = async () => {
          const name = btn.getAttribute('data-name');
          const row = btn.closest('.threshold-row');
          const inputs = row.querySelectorAll('.thresh-input');
          const data = {};
          inputs.forEach(inp => {
            const field = inp.getAttribute('data-field');
            const val = inp.value.trim();
            data[field] = val === '' ? null : parseFloat(val);
          });
          btn.textContent = 'Saving...';
          btn.disabled = true;
          try {
            const result = await api.updateThreshold(name, data.value, data.warn, data.crit);
            if (result.ok) {
              btn.textContent = '✅ Saved';
              showToast(`Threshold "${name}" updated successfully`);
              api.clearClientCache();
              setTimeout(() => { btn.textContent = 'Save'; btn.disabled = false; }, 1500);
            } else {
              btn.textContent = '❌ Error';
              showToast(`Failed to update threshold: ${result.error || 'Unknown error'}`, 'error');
              setTimeout(() => { btn.textContent = 'Save'; btn.disabled = false; }, 2000);
            }
          } catch (e) {
            btn.textContent = '❌ Error';
            showToast(`Error: ${e.message}`, 'error');
            setTimeout(() => { btn.textContent = 'Save'; btn.disabled = false; }, 2000);
          }
        };
      });
    }

    // ── Rules tab ──
    function renderRules() {
      contentDiv.innerHTML = sectionCard('Health Rules (U/H)', 'rule', `
        <div style="margin-bottom:16px;">
          <h4 style="font-size:13px;font-weight:700;color:var(--green-text);margin-bottom:8px;">H-Rules (Escape Hatches — any one passing = HEALTHY)</h4>
          ${rules.filter(r => r.rule_type === 'H').map(r => renderRuleCard(r)).join('')}
        </div>
        <div>
          <h4 style="font-size:13px;font-weight:700;color:var(--red-text);margin-bottom:8px;">U-Rules (Unhealthy Signals — both must fire = UNHEALTHY)</h4>
          ${rules.filter(r => r.rule_type === 'U').map(r => renderRuleCard(r)).join('')}
        </div>
      `);

      // Attach save handlers
      contentDiv.querySelectorAll('.rule-save').forEach(btn => {
        btn.onclick = async () => {
          const ruleId = btn.getAttribute('data-rule');
          const row = btn.closest('.rule-card');
          const p1Input = row.querySelector('.rule-param1');
          const p2Input = row.querySelector('.rule-param2');
          const toggle = row.querySelector('.rule-toggle');

          const p1 = p1Input.value.trim();
          const p2 = p2Input ? p2Input.value.trim() : null;

          btn.textContent = 'Saving...';
          btn.disabled = true;
          try {
            const result = await api.updateRule(
              ruleId,
              p1 === '' ? null : parseFloat(p1),
              p2 === '' || p2 === null ? null : parseFloat(p2),
              toggle.checked
            );
            if (result.ok) {
              btn.textContent = '✅ Saved';
              showToast(`Rule ${ruleId} updated successfully`);
              api.clearClientCache();
              setTimeout(() => { btn.textContent = 'Save'; btn.disabled = false; }, 1500);
            } else {
              btn.textContent = '❌ Error';
              showToast(`Failed to update rule: ${result.error || 'Unknown error'}`, 'error');
              setTimeout(() => { btn.textContent = 'Save'; btn.disabled = false; }, 2000);
            }
          } catch (e) {
            btn.textContent = '❌ Error';
            showToast(`Error: ${e.message}`, 'error');
            setTimeout(() => { btn.textContent = 'Save'; btn.disabled = false; }, 2000);
          }
        };
      });
    }

    function renderRuleCard(r) {
      return `
        <div class="rule-card" style="display:flex;align-items:center;gap:12px;padding:12px;background:var(--gray-50);border-radius:8px;margin-bottom:8px;">
          <div style="flex:1;">
            <div style="font-weight:600;font-size:14px;">${r.rule_id}: ${r.rule_name}</div>
            <div style="font-size:12px;color:var(--gray-500);">${r.rule_description || ''}</div>
          </div>
          <div style="display:flex;gap:8px;align-items:center;">
            ${r.param1_name ? `
              <div style="text-align:center;">
                <div style="font-size:10px;color:var(--gray-400);">${r.param1_name}</div>
                <input type="number" step="0.1" class="rule-param1" value="${r.param1_value ?? ''}" style="width:80px;padding:4px 8px;border:1px solid var(--gray-300);border-radius:4px;font-size:13px;${canEdit ? '' : 'background:var(--gray-100);color:var(--gray-500);'}" ${canEdit ? '' : 'readonly'}>
              </div>
            ` : ''}
            ${r.param2_name ? `
              <div style="text-align:center;">
                <div style="font-size:10px;color:var(--gray-400);">${r.param2_name}</div>
                <input type="number" step="0.1" class="rule-param2" value="${r.param2_value ?? ''}" style="width:80px;padding:4px 8px;border:1px solid var(--gray-300);border-radius:4px;font-size:13px;${canEdit ? '' : 'background:var(--gray-100);color:var(--gray-500);'}" ${canEdit ? '' : 'readonly'}>
              </div>
            ` : ''}
            <div style="text-align:center;">
              <div style="font-size:10px;color:var(--gray-400);">Active</div>
              <label style="display:inline-flex;align-items:center;cursor:pointer;">
                <input type="checkbox" class="rule-toggle" ${r.is_active ? 'checked' : ''} style="width:20px;height:20px;" ${canEdit ? '' : 'disabled'}>
              </label>
            </div>
            <button class="btn btn-primary rule-save" data-rule="${r.rule_id}" style="padding:6px 12px;font-size:12px;${canEdit ? '' : 'display:none;'}">Save</button>
          </div>
        </div>
      `;
    }

    // ── Compaction tab ──
    function renderCompaction() {
      contentDiv.innerHTML = `
        ${canEdit ? sectionCard('Add Compaction Table', 'add_circle', `
          <div style="display:flex;gap:8px;align-items:center;">
            <input type="text" id="compaction-input" placeholder="catalog.schema.table_name" style="flex:1;padding:8px 12px;border:1px solid var(--gray-300);border-radius:4px;font-size:13px;">
            <button class="btn btn-primary" id="compaction-add-btn" style="padding:8px 16px;">Add</button>
          </div>
        `) : ''}
        ${sectionCard(`Active Compaction Tables (${activeCompaction.length})`, 'check_circle', `
          ${paginatedTable([
            { label: 'Table', key: 'full_table_name' },
            { label: 'Added By', key: 'added_by' },
            { label: 'Added At', key: 'added_at' },
            { label: 'Action', key: '_action', render: t => canEdit ? `<button class="btn btn-secondary compaction-remove" data-table="${t.full_table_name}" style="padding:4px 8px;font-size:11px;">Remove</button>` : '<span style="color:var(--gray-400);font-size:11px;">—</span>' },
          ], activeCompaction, 50)}
        `)}
        ${inactiveCompaction.length > 0 ? sectionCard(`Inactive (${inactiveCompaction.length})`, 'cancel', `
          ${paginatedTable([
            { label: 'Table', key: 'full_table_name' },
            { label: 'Removed By', key: 'added_by' },
            { label: 'Action', key: '_action', render: t => canEdit ? `<button class="btn btn-secondary compaction-reactivate" data-table="${t.full_table_name}" style="padding:4px 8px;font-size:11px;">Reactivate</button>` : '<span style="color:var(--gray-400);font-size:11px;">—</span>' },
          ], inactiveCompaction, 50)}
        `) : ''}
      `;

      // Add handler
      const addBtn = document.getElementById('compaction-add-btn');
      if (addBtn) {
        addBtn.onclick = async () => {
          const input = document.getElementById('compaction-input');
          const val = input.value.trim();
          if (!val) return;
          addBtn.textContent = 'Adding...';
          addBtn.disabled = true;
          try {
            const result = await api.addCompaction(val);
            if (result.ok) {
              input.value = '';
              showToast(`Added "${val}" to compaction tables`);
              api.clearClientCache();
              renderCompaction();
            } else {
              addBtn.textContent = '❌ Error';
              showToast(`Failed to add: ${result.error || 'Unknown error'}`, 'error');
              setTimeout(() => { addBtn.textContent = 'Add'; addBtn.disabled = false; }, 2000);
            }
          } catch (e) {
            addBtn.textContent = '❌ Error';
            showToast(`Error: ${e.message}`, 'error');
            setTimeout(() => { addBtn.textContent = 'Add'; addBtn.disabled = false; }, 2000);
          }
        };
      }

      // Remove handlers
      contentDiv.querySelectorAll('.compaction-remove').forEach(btn => {
        btn.onclick = async () => {
          const tableName = btn.getAttribute('data-table');
          btn.textContent = 'Removing...';
          btn.disabled = true;
          try {
            const result = await api.removeCompaction(tableName);
            if (result.ok) {
              showToast(`Removed "${tableName}" from compaction tables`);
              api.clearClientCache();
              renderCompaction();
            } else {
              btn.textContent = '❌ Error';
              showToast(`Failed to remove: ${result.error || 'Unknown error'}`, 'error');
              setTimeout(() => { btn.textContent = 'Remove'; btn.disabled = false; }, 2000);
            }
          } catch (e) {
            btn.textContent = '❌ Error';
            showToast(`Error: ${e.message}`, 'error');
            setTimeout(() => { btn.textContent = 'Remove'; btn.disabled = false; }, 2000);
          }
        };
      });

      // Reactivate handlers
      contentDiv.querySelectorAll('.compaction-reactivate').forEach(btn => {
        btn.onclick = async () => {
          const tableName = btn.getAttribute('data-table');
          btn.textContent = 'Adding...';
          btn.disabled = true;
          try {
            const result = await api.addCompaction(tableName);
            if (result.ok) {
              showToast(`Reactivated "${tableName}"`);
              api.clearClientCache();
              renderCompaction();
            } else {
              btn.textContent = '❌ Error';
              showToast(`Failed to reactivate: ${result.error || 'Unknown error'}`, 'error');
              setTimeout(() => { btn.textContent = 'Reactivate'; btn.disabled = false; }, 2000);
            }
          } catch (e) {
            btn.textContent = '❌ Error';
            showToast(`Error: ${e.message}`, 'error');
            setTimeout(() => { btn.textContent = 'Reactivate'; btn.disabled = false; }, 2000);
          }
        };
      });
    }

    // ── Users tab (admin only) ──
    async function renderUsers() {
      contentDiv.innerHTML = renderLoader('Loading users...', '');
      try {
        const data = await api.getUsers();
        const users = data.users || [];

        // Add user form
        let html = sectionCard('Add User', 'person_add', `
          <div style="display:flex;gap:8px;align-items:flex-end;flex-wrap:wrap;">
            <div>
              <div style="font-size:10px;color:var(--gray-400);margin-bottom:2px;">ADID</div>
              <input type="text" id="user-adid" placeholder="e.g. user1" style="width:200px;padding:8px 12px;border:1px solid var(--gray-300);border-radius:4px;font-size:13px;">
            </div>
            <div>
              <div style="font-size:10px;color:var(--gray-400);margin-bottom:2px;">Display Name</div>
              <input type="text" id="user-name" placeholder="e.g. First Last" style="width:200px;padding:8px 12px;border:1px solid var(--gray-300);border-radius:4px;font-size:13px;">
            </div>
            <div>
              <div style="font-size:10px;color:var(--gray-400);margin-bottom:2px;">Role</div>
              <select id="user-role" style="padding:8px 12px;border:1px solid var(--gray-300);border-radius:4px;font-size:13px;">
                <option value="viewer">Viewer</option>
                <option value="editor">Editor</option>
                <option value="admin">Admin</option>
              </select>
            </div>
            <button class="btn btn-primary" id="user-add-btn" style="padding:8px 16px;">Add User</button>
          </div>
        `);

        // Users table
        const activeUsers = users.filter(u => u.is_active);
        const inactiveUsers = users.filter(u => !u.is_active);

        html += sectionCard(`Active Users (${activeUsers.length})`, 'group', `
          ${paginatedTable([
            { label: 'ADID', key: 'adid' },
            { label: 'Name', key: 'display_name' },
            { label: 'Role', key: 'role', render: u => {
              const colors = { admin: '#dc2626', editor: '#ea580c', viewer: '#6b7280' };
              const bg = { admin: '#fef2f2', editor: '#fff7ed', viewer: '#f3f4f6' };
              return `<span style="padding:2px 10px;border-radius:12px;font-size:11px;font-weight:600;color:${colors[u.role]||'#6b7280'};background:${bg[u.role]||'#f3f4f6'};">${u.role}</span>`;
            }},
            { label: 'Updated', key: 'updated_at' },
            { label: 'By', key: 'updated_by' },
            { label: 'Action', key: '_action', render: u => `
              <div style="display:flex;gap:4px;">
                <select class="user-role-select" data-adid="${u.adid}" style="padding:2px 4px;border:1px solid var(--gray-300);border-radius:4px;font-size:11px;">
                  <option value="viewer" ${u.role === 'viewer' ? 'selected' : ''}>Viewer</option>
                  <option value="editor" ${u.role === 'editor' ? 'selected' : ''}>Editor</option>
                  <option value="admin" ${u.role === 'admin' ? 'selected' : ''}>Admin</option>
                </select>
                <button class="btn btn-secondary user-deactivate" data-adid="${u.adid}" style="padding:3px 8px;font-size:10px;">Deactivate</button>
                <button class="btn btn-secondary user-delete" data-adid="${u.adid}" style="padding:3px 8px;font-size:10px;color:#dc2626;">Delete</button>
              </div>
            `},
          ], activeUsers, 50)}
        `);

        if (inactiveUsers.length > 0) {
          html += sectionCard(`Inactive Users (${inactiveUsers.length})`, 'person_off', `
            ${paginatedTable([
              { label: 'ADID', key: 'adid' },
              { label: 'Name', key: 'display_name' },
              { label: 'Role', key: 'role' },
              { label: 'Action', key: '_action', render: u => `
                <button class="btn btn-primary user-reactivate" data-adid="${u.adid}" style="padding:3px 8px;font-size:10px;">Reactivate</button>
              `},
            ], inactiveUsers, 50)}
          `);
        }

        contentDiv.innerHTML = html;

        // Add user handler
        const addBtn = document.getElementById('user-add-btn');
        if (addBtn) {
          addBtn.onclick = async () => {
            const adid = document.getElementById('user-adid').value.trim();
            const name = document.getElementById('user-name').value.trim();
            const role = document.getElementById('user-role').value;
            if (!adid) { showToast('ADID is required', 'error'); return; }
            addBtn.textContent = 'Adding...';
            addBtn.disabled = true;
            try {
              const result = await api.addUser(adid, name, role);
              if (result.ok) {
                showToast(`User "${adid}" added successfully`);
                api.clearClientCache();
                renderUsers();
              } else {
                addBtn.textContent = 'Add User';
                addBtn.disabled = false;
                showToast(`Failed: ${result.error || 'Unknown error'}`, 'error');
              }
            } catch (e) {
              addBtn.textContent = 'Add User';
              addBtn.disabled = false;
              showToast(`Error: ${e.message}`, 'error');
            }
          };
        }

        // Role change handlers
        contentDiv.querySelectorAll('.user-role-select').forEach(sel => {
          sel.onchange = async () => {
            const adid = sel.getAttribute('data-adid');
            const role = sel.value;
            try {
              const result = await api.updateUser(adid, role, true);
              if (result.ok) {
                showToast(`Role updated for "${adid}" → ${role}`);
                api.clearClientCache();
              } else {
                showToast(`Failed: ${result.error || 'Unknown error'}`, 'error');
                renderUsers();
              }
            } catch (e) {
              showToast(`Error: ${e.message}`, 'error');
              renderUsers();
            }
          };
        });

        // Deactivate handlers
        contentDiv.querySelectorAll('.user-deactivate').forEach(btn => {
          btn.onclick = async () => {
            const adid = btn.getAttribute('data-adid');
            if (!confirm(`Deactivate user "${adid}"? They will lose access immediately.`)) return;
            btn.textContent = '...';
            btn.disabled = true;
            try {
              const result = await api.updateUser(adid, document.querySelector(`.user-role-select[data-adid="${adid}"]`)?.value || 'viewer', false);
              if (result.ok) {
                showToast(`User "${adid}" deactivated`);
                api.clearClientCache();
                renderUsers();
              } else {
                showToast(`Failed: ${result.error || 'Unknown error'}`, 'error');
                btn.textContent = 'Deactivate';
                btn.disabled = false;
              }
            } catch (e) {
              showToast(`Error: ${e.message}`, 'error');
              btn.textContent = 'Deactivate';
              btn.disabled = false;
            }
          };
        });

        // Delete handlers
        contentDiv.querySelectorAll('.user-delete').forEach(btn => {
          btn.onclick = async () => {
            const adid = btn.getAttribute('data-adid');
            if (!confirm(`Permanently delete user "${adid}"? This cannot be undone.`)) return;
            btn.textContent = '...';
            btn.disabled = true;
            try {
              const result = await api.removeUser(adid);
              if (result.ok) {
                showToast(`User "${adid}" deleted`);
                api.clearClientCache();
                renderUsers();
              } else {
                showToast(`Failed: ${result.error || 'Unknown error'}`, 'error');
                btn.textContent = 'Delete';
                btn.disabled = false;
              }
            } catch (e) {
              showToast(`Error: ${e.message}`, 'error');
              btn.textContent = 'Delete';
              btn.disabled = false;
            }
          };
        });

        // Reactivate handlers
        contentDiv.querySelectorAll('.user-reactivate').forEach(btn => {
          btn.onclick = async () => {
            const adid = btn.getAttribute('data-adid');
            btn.textContent = '...';
            btn.disabled = true;
            try {
              const result = await api.updateUser(adid, 'viewer', true);
              if (result.ok) {
                showToast(`User "${adid}" reactivated`);
                api.clearClientCache();
                renderUsers();
              } else {
                showToast(`Failed: ${result.error || 'Unknown error'}`, 'error');
                btn.textContent = 'Reactivate';
                btn.disabled = false;
              }
            } catch (e) {
              showToast(`Error: ${e.message}`, 'error');
              btn.textContent = 'Reactivate';
              btn.disabled = false;
            }
          };
        });

      } catch (e) {
        contentDiv.innerHTML = renderEmpty('error', `Could not load users: ${e.message}`);
      }
    }

    // ── Audit tab ──
    async function renderAudit() {
      contentDiv.innerHTML = renderLoader('Loading audit log...', '');
      try {
        const data = await api.getAuditLog();
        const entries = data.entries || [];
        if (entries.length === 0) {
          contentDiv.innerHTML = renderEmpty('history', 'No audit log entries yet.');
          return;
        }
        contentDiv.innerHTML = sectionCard('Recent Changes', 'history', `
          ${paginatedTable([
            { label: 'Timestamp', key: 'timestamp' },
            { label: 'User', key: 'username' },
            { label: 'Action', key: 'action' },
            { label: 'Type', key: 'entity_type' },
            { label: 'Entity', key: 'entity_id' },
            { label: 'Old Value', key: 'old_value', render: r => r.old_value ? `<code style="font-size:11px;">${r.old_value.substring(0, 80)}</code>` : '—' },
            { label: 'New Value', key: 'new_value', render: r => r.new_value ? `<code style="font-size:11px;">${r.new_value.substring(0, 80)}</code>` : '—' },
          ], entries, 50)}
        `);
      } catch (e) {
        contentDiv.innerHTML = renderEmpty('error', 'Could not load audit log.');
      }
    }

    // ── Initial render ──
    renderThresholds();

  } catch (err) {
    container.innerHTML = pageWrapper('Settings', '', `
      <div class="error-state"><span class="material-icons">error</span><p>${err.message}</p></div>
    `);
  }
}
