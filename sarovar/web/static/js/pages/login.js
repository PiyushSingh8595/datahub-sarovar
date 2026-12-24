// ==========================================================================
// Login Page — WSO2 SSO authentication
// Split-screen: animated SVG scene on left, login form on right
// ==========================================================================

import { api } from '../api.js?v30';

export async function renderLogin(container, params) {
  // If already logged in, redirect to dashboard
  if (api.isLoggedIn()) {
    window.history.pushState({}, '', '/dashboard');
    window.dispatchEvent(new PopStateEvent('popstate'));
    return;
  }

  // Fetch SSO config from backend
  let ssoConfig = null;
  let configError = null;
  try {
    ssoConfig = await api.getSSOConfig();
  } catch (e) {
    configError = e.message;
  }

  const devMode = ssoConfig?.dev_mode ?? true;

  container.innerHTML = `
    <div class="login-page">
      <!-- ── LEFT: Animated visual panel ── -->
      <div class="login-visual">
        <img src="/static/img/lake-scene.svg" alt="" class="login-bg-img" />
        <div class="login-overlay"></div>

        <!-- Floating particles -->
        <div class="login-particles">
          ${Array.from({length: 18}, (_, i) => {
            const left = Math.random() * 100;
            const delay = Math.random() * 8;
            const duration = 6 + Math.random() * 8;
            const size = 2 + Math.random() * 4;
            return `<span class="particle" style="left:${left}%;animation-delay:${delay}s;animation-duration:${duration}s;width:${size}px;height:${size}px;"></span>`;
          }).join('')}
        </div>

        <!-- Animated data streams -->
        <div class="login-streams">
          ${Array.from({length: 5}, (_, i) => {
            const left = 10 + i * 20 + Math.random() * 8;
            const delay = i * 1.2;
            const duration = 4 + Math.random() * 3;
            return `<span class="stream" style="left:${left}%;animation-delay:${delay}s;animation-duration:${duration}s;"></span>`;
          }).join('')}
        </div>

        <!-- Branding overlay -->
        <div class="login-brand">
          <img src="/static/img/logo.png" alt="Sarovar" class="login-brand-logo" />
          <h1 class="login-brand-title">Sarovar</h1>
          <div class="login-brand-tagline">Iceberg Table Health Observatory</div>
          <div class="login-brand-sub">Monitor · Analyze · Optimize</div>
        </div>

        <!-- Bottom stats bar -->
        <div class="login-stats">
          <div class="login-stat">
            <div class="login-stat-num">993+</div>
            <div class="login-stat-label">Tables Monitored</div>
          </div>
          <div class="login-stat-divider"></div>
          <div class="login-stat">
            <div class="login-stat-num">24/7</div>
            <div class="login-stat-label">Health Checks</div>
          </div>
          <div class="login-stat-divider"></div>
          <div class="login-stat">
            <div class="login-stat-num">Real-time</div>
            <div class="login-stat-label">Query Analytics</div>
          </div>
        </div>
      </div>

      <!-- ── RIGHT: Login form ── -->
      <div class="login-form-side">
        <div class="login-form-wrap">
          <div class="login-form-header">
            <img src="/static/img/logo.png" alt="Sarovar" class="login-form-logo" />
            <h2>Welcome Back</h2>
            <p>Sign in to access the Sarovar dashboard</p>
          </div>

          <div id="login-error" class="login-error ${configError ? 'visible' : ''}">
            ${configError ? '⚠ Could not reach server. Is the backend running?' : ''}
          </div>

          <button id="sso-login-btn" class="login-sso-btn">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/>
              <polyline points="10 17 15 12 10 7"/>
              <line x1="15" y1="12" x2="3" y2="12"/>
            </svg>
            Sign In with SSO
          </button>

          ${devMode ? `
            <div class="login-divider">
              <span>DEV MODE</span>
            </div>
            <button id="dev-login-btn" class="login-dev-btn">
              Dev Login (Skip SSO)
            </button>
          ` : ''}

          <div class="login-footer">
            ${devMode
              ? 'SSO is in dev mode. Configure WSO2 credentials to enable SSO.'
              : '🔒 Authentication via WSO2 Identity Server'}
          </div>
        </div>
      </div>
    </div>

    <!-- ── Login page styles (scoped to .login-page) ── -->
    <style>
      /* ── Split screen layout ── */
      .login-page {
        display: flex;
        min-height: 100vh;
        background: #0f172a;
        font-family: 'Segoe UI', 'Inter', system-ui, sans-serif;
      }

      /* ── LEFT: Visual panel ── */
      .login-visual {
        flex: 1;
        position: relative;
        overflow: hidden;
        display: flex;
        flex-direction: column;
        justify-content: center;
        align-items: center;
        min-height: 100vh;
      }
      .login-bg-img {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        object-fit: cover;
        z-index: 0;
      }
      .login-overlay {
        position: absolute;
        inset: 0;
        background: linear-gradient(135deg, rgba(15,23,42,0.7) 0%, rgba(12,74,110,0.5) 50%, rgba(15,23,42,0.8) 100%);
        z-index: 1;
      }

      /* ── Floating particles ── */
      .login-particles {
        position: absolute;
        inset: 0;
        z-index: 2;
        pointer-events: none;
      }
      .particle {
        position: absolute;
        bottom: -10px;
        background: radial-gradient(circle, rgba(125,211,252,0.8) 0%, rgba(56,189,248,0) 70%);
        border-radius: 50%;
        animation: floatUp linear infinite;
      }
      @keyframes floatUp {
        0% { transform: translateY(0) translateX(0); opacity: 0; }
        10% { opacity: 0.7; }
        90% { opacity: 0.4; }
        100% { transform: translateY(-110vh) translateX(30px); opacity: 0; }
      }

      /* ── Data streams (vertical animated lines) ── */
      .login-streams {
        position: absolute;
        inset: 0;
        z-index: 2;
        pointer-events: none;
      }
      .stream {
        position: absolute;
        top: 40%;
        width: 1px;
        height: 200px;
        background: linear-gradient(to bottom, transparent, rgba(56,189,248,0.5), transparent);
        animation: streamFlow ease-in-out infinite;
      }
      @keyframes streamFlow {
        0% { transform: translateY(0); opacity: 0; }
        20% { opacity: 0.6; }
        80% { opacity: 0.3; }
        100% { transform: translateY(50vh); opacity: 0; }
      }

      /* ── Brand overlay ── */
      .login-brand {
        position: relative;
        z-index: 3;
        text-align: center;
        animation: fadeInUp 1s ease-out;
      }
      @keyframes fadeInUp {
        from { opacity: 0; transform: translateY(30px); }
        to { opacity: 1; transform: translateY(0); }
      }
      .login-brand-logo {
        width: 80px;
        height: 80px;
        border-radius: 20px;
        margin-bottom: 16px;
        box-shadow: 0 8px 32px rgba(249,115,22,0.3);
        animation: logoPulse 3s ease-in-out infinite;
      }
      @keyframes logoPulse {
        0%, 100% { transform: scale(1); box-shadow: 0 8px 32px rgba(249,115,22,0.3); }
        50% { transform: scale(1.05); box-shadow: 0 8px 40px rgba(249,115,22,0.5); }
      }
      .login-brand-title {
        font-size: 42px;
        font-weight: 800;
        color: #f97316;
        letter-spacing: -1px;
        margin: 0;
        text-shadow: 0 4px 24px rgba(249,115,22,0.4);
      }
      .login-brand-tagline {
        font-size: 16px;
        color: #e2e8f0;
        margin-top: 8px;
        font-weight: 500;
        letter-spacing: 0.5px;
        opacity: 0.9;
      }
      .login-brand-sub {
        font-size: 13px;
        color: #94a3b8;
        margin-top: 4px;
        letter-spacing: 2px;
        text-transform: uppercase;
        animation: textShimmer 4s ease-in-out infinite;
      }
      @keyframes textShimmer {
        0%, 100% { opacity: 0.5; }
        50% { opacity: 1; }
      }

      /* ── Stats bar ── */
      .login-stats {
        position: absolute;
        bottom: 48px;
        left: 0;
        right: 0;
        z-index: 3;
        display: flex;
        justify-content: center;
        align-items: center;
        gap: 24px;
        animation: fadeInUp 1.5s ease-out 0.3s both;
      }
      .login-stat { text-align: center; }
      .login-stat-num {
        font-size: 22px;
        font-weight: 700;
        color: #f97316;
      }
      .login-stat-label {
        font-size: 11px;
        color: #94a3b8;
        text-transform: uppercase;
        letter-spacing: 1px;
        margin-top: 2px;
      }
      .login-stat-divider {
        width: 1px;
        height: 30px;
        background: rgba(148,163,184,0.3);
      }

      /* ── RIGHT: Login form ── */
      .login-form-side {
        flex: 0 0 460px;
        display: flex;
        align-items: center;
        justify-content: center;
        background: white;
        min-height: 100vh;
      }
      .login-form-wrap {
        width: 100%;
        max-width: 360px;
        padding: 40px;
        animation: slideInRight 0.6s ease-out;
      }
      @keyframes slideInRight {
        from { opacity: 0; transform: translateX(40px); }
        to { opacity: 1; transform: translateX(0); }
      }
      .login-form-header {
        text-align: center;
        margin-bottom: 32px;
      }
      .login-form-logo {
        width: 56px;
        height: 56px;
        border-radius: 14px;
        margin-bottom: 16px;
      }
      .login-form-header h2 {
        font-size: 24px;
        font-weight: 700;
        color: #1f2937;
        margin: 0;
      }
      .login-form-header p {
        font-size: 14px;
        color: #6b7280;
        margin-top: 6px;
      }

      .login-error {
        color: #dc2626;
        font-size: 13px;
        text-align: center;
        padding: 10px 16px;
        background: #fef2f2;
        border-radius: 8px;
        margin-bottom: 16px;
        display: none;
      }
      .login-error.visible { display: block; }

      .login-sso-btn {
        width: 100%;
        padding: 14px;
        border: none;
        border-radius: 10px;
        background: linear-gradient(135deg, #f97316 0%, #ea580c 100%);
        color: white;
        font-size: 15px;
        font-weight: 700;
        cursor: pointer;
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 10px;
        transition: all 0.3s;
        box-shadow: 0 4px 16px rgba(249,115,22,0.3);
      }
      .login-sso-btn:hover {
        transform: translateY(-2px);
        box-shadow: 0 8px 24px rgba(249,115,22,0.4);
      }
      .login-sso-btn:active {
        transform: translateY(0);
      }
      .login-sso-btn:disabled {
        opacity: 0.6;
        cursor: not-allowed;
        transform: none;
      }

      .login-divider {
        text-align: center;
        margin: 20px 0;
        position: relative;
      }
      .login-divider::before {
        content: '';
        position: absolute;
        top: 50%;
        left: 0;
        right: 0;
        height: 1px;
        background: #e5e7eb;
      }
      .login-divider span {
        position: relative;
        background: white;
        padding: 0 12px;
        font-size: 11px;
        color: #9ca3af;
        font-weight: 600;
        letter-spacing: 1px;
      }

      .login-dev-btn {
        width: 100%;
        padding: 12px;
        border: 1px solid #d1d5db;
        border-radius: 10px;
        background: white;
        color: #4b5563;
        font-size: 14px;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.2s;
      }
      .login-dev-btn:hover {
        background: #f9fafb;
        border-color: #9ca3af;
      }
      .login-dev-btn:disabled {
        opacity: 0.6;
        cursor: not-allowed;
      }

      .login-footer {
        text-align: center;
        margin-top: 28px;
        font-size: 12px;
        color: #9ca3af;
      }

      /* ── Spinner ── */
      .login-spinner {
        display: inline-block;
        width: 16px;
        height: 16px;
        border: 2px solid rgba(255,255,255,0.3);
        border-top-color: white;
        border-radius: 50%;
        animation: spin 0.8s linear infinite;
      }
      @keyframes spin { to { transform: rotate(360deg); } }

      /* ── Responsive: stack on mobile ── */
      @media (max-width: 900px) {
        .login-page { flex-direction: column; }
        .login-visual { min-height: 280px; flex: 0 0 280px; }
        .login-form-side { flex: 1; min-height: auto; }
        .login-brand-title { font-size: 32px; }
        .login-stats { display: none; }
      }
    </style>
  `;

  // ── SSO Login button ──
  const ssoBtn = document.getElementById('sso-login-btn');
  if (ssoBtn) {
    ssoBtn.onclick = async () => {
      if (!ssoConfig || !ssoConfig.authorize_endpoint) {
        const err = document.getElementById('login-error');
        err.textContent = '⚠ SSO not configured';
        err.classList.add('visible');
        return;
      }

      ssoBtn.innerHTML = '<span class="login-spinner"></span> Redirecting...';
      ssoBtn.disabled = true;

      // Generate cryptographically secure random state (CSRF protection)
      const array = new Uint8Array(32);
      window.crypto.getRandomValues(array);
      const state = Array.from(array, byte => byte.toString(16).padStart(2, '0')).join('');

      // Store state + return URL in sessionStorage
      sessionStorage.setItem('sso_state', state);
      sessionStorage.setItem('sso_return_url', '/dashboard');

      // Construct the authorization URL
      const authUrl = new URL(ssoConfig.authorize_endpoint);
      authUrl.searchParams.set('client_id', ssoConfig.client_id);
      authUrl.searchParams.set('redirect_uri', ssoConfig.redirect_uri);
      authUrl.searchParams.set('response_type', ssoConfig.response_type);
      authUrl.searchParams.set('scope', ssoConfig.scope);
      authUrl.searchParams.set('state', state);

      // Redirect browser to WSO2 login page
      window.location.href = authUrl.toString();
    };
  }

  // ── Dev Login button ──
  const devBtn = document.getElementById('dev-login-btn');
  if (devBtn) {
    devBtn.onclick = async () => {
      devBtn.textContent = 'Signing in...';
      devBtn.disabled = true;
      try {
        const result = await api.devLogin();
        if (result.ok && result.id_token) {
          api.setAuth(result.id_token, result.user);
          window.history.pushState({}, '', '/dashboard');
          window.dispatchEvent(new PopStateEvent('popstate'));
        } else {
          const err = document.getElementById('login-error');
          err.textContent = '⚠ ' + (result.error || 'Dev login failed');
          err.classList.add('visible');
          devBtn.textContent = 'Dev Login (Skip SSO)';
          devBtn.disabled = false;
        }
      } catch (e) {
        const err = document.getElementById('login-error');
        err.textContent = '⚠ ' + e.message;
        err.classList.add('visible');
        devBtn.textContent = 'Dev Login (Skip SSO)';
        devBtn.disabled = false;
      }
    };
  }
}
