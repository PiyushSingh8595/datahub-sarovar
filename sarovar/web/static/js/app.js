// ==========================================================================
// Sarovar — Main App with Router
// SSO-protected routes — redirects to /login if not authenticated
// ==========================================================================

import { renderHeader, renderNav, renderFooter, renderScrollButtons, clearPaginatedTables, showToast } from './components.js?v30';
import { renderDashboard } from './pages/dashboard.js?v30';
import { renderTables } from './pages/tables.js?v30';
import { renderDetail } from './pages/detail.js?v30';
import { renderInsights } from './pages/insights.js?v30';
import { renderManifests } from './pages/manifests.js?v30';
import { renderSnapshots } from './pages/snapshots.js?v30';
import { renderHygiene } from './pages/hygiene.js?v30';
import { renderQueryMetrics } from './pages/queryMetrics.js?v30';
import { renderUserMetrics } from './pages/userMetrics.js?v30';
import { renderSettings } from './pages/settings.js?v30';
import { renderLogin } from './pages/login.js?v31';
import { renderCallback } from './pages/callback.js?v31';
import { renderAccessDenied } from './pages/access-denied.js?v30';
import { api } from './api.js';

// ── Routes ──
// bare = render without header/nav/footer (login, callback)
// public = accessible without authentication
const routes = [
  { path: '/', redirect: '/dashboard' },
  { path: '/login', render: renderLogin, bare: true, public: true },
  { path: '/callback', render: renderCallback, bare: true, public: true },
  { path: '/access-denied', render: renderAccessDenied, bare: true, public: true },
  { path: '/dashboard', render: renderDashboard },
  { path: '/tables', render: renderTables },
  { path: '/detail', render: renderDetail },
  { path: '/insights', render: renderInsights },
  { path: '/manifests', render: renderManifests },
  { path: '/snapshots', render: renderSnapshots },
  { path: '/hygiene', render: renderHygiene },
  { path: '/query-metrics', render: renderQueryMetrics },
  { path: '/user-metrics', render: renderUserMetrics },
  { path: '/settings', render: renderSettings },
];

// ── Parse URL ──
function parseURL() {
  const path = window.location.pathname;
  const params = new URLSearchParams(window.location.search);
  return { path, params };
}

// ── Match route ──
function matchRoute(path) {
  for (const route of routes) {
    if (route.path === path) {
      return route;
    }
  }
  for (const route of routes) {
    if (route.path !== '/' && path.startsWith(route.path)) {
      return route;
    }
  }
  return null;
}

// ── Render page ──
async function renderPage() {
  const { path, params } = parseURL();
  const app = document.getElementById('app');

  // Clear stale paginated table state from previous page
  clearPaginatedTables();

  let route = matchRoute(path);

  if (route && route.redirect) {
    window.history.replaceState({}, '', route.redirect);
    return renderPage();
  }

  // Route protection: if not public and not logged in → redirect to /login
  if (route && !route.public && !api.isLoggedIn()) {
    window.location.href = '/login';
    return;
  }

  // If no route matched and user is logged in, show 404
  // If no route and not logged in, redirect to login
  if (!route) {
    if (!api.isLoggedIn()) {
      window.location.href = '/login';
      return;
    }
    app.innerHTML = `
      ${renderHeader()}
      ${renderNav(path)}
      <div class="main-content">
        <div class="empty-state">
          <span class="material-icons">error_outline</span>
          <h2>Page not found</h2>
          <p>The page "${path}" does not exist.</p>
          <a href="/dashboard" class="btn btn-primary mt-4">Go to Dashboard</a>
        </div>
      </div>
      ${renderFooter()}
      ${renderScrollButtons()}
    `;
    return;
  }

  // Bare routes (login, callback) render without header/nav/footer
  if (route.bare) {
    app.innerHTML = `<div id="page-content"></div>`;
    const pageContent = document.getElementById('page-content');
    try {
      await route.render(pageContent, params);
    } catch (err) {
      console.error('Page render error:', err);
    }
    return;
  }

  // Render shell first
  app.innerHTML = `
    ${renderHeader()}
    ${renderNav(path)}
    <div id="page-content"></div>
    ${renderFooter()}
    ${renderScrollButtons()}
  `;

  // Render page content
  const pageContent = document.getElementById('page-content');
  try {
    await route.render(pageContent, params);
  } catch (err) {
    pageContent.innerHTML = `
      <div class="main-content">
        <div class="error-state">
          <span class="material-icons">error</span>
          <h2>Something went wrong</h2>
          <p>${err.message}</p>
        </div>
      </div>
    `;
    console.error('Page render error:', err);
  }
}

// ── Navigation ──
function navigate(path) {
  window.history.pushState({}, '', path);
  renderPage();
  window.scrollTo(0, 0);
}

// ── Intercept link clicks ──
document.addEventListener('click', (e) => {
  const link = e.target.closest('a[data-route]');
  if (link) {
    e.preventDefault();
    navigate(link.getAttribute('href'));
  }
});

// ── Handle browser back/forward ──
window.addEventListener('popstate', () => {
  renderPage();
});

// ── Start ──

// ── Global logout function (called from header onclick) ──
// Clears local session only — does NOT redirect to WSO2 logout page.
// WSO2 session stays alive so re-login is seamless; local token is gone.
window.__sarovarLogout = function() {
  api.logout();
};

// ── Periodic session timeout check (every 1 min) ──
setInterval(() => {
  if (api.isLoggedIn() === false && sessionStorage.getItem('sarovar_token')) {
    // Session just expired — was logged in, now timed out
    window.location.href = '/login';
  }
}, 60000);

renderPage();
