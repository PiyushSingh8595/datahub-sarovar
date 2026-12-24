// ==========================================================================
// SSO Callback Page — handles WSO2 redirect
// Does token exchange directly in the browser (browser → WSO2)
// Then sends id_token to backend for verification + role mapping
// ==========================================================================

import { api } from '../api.js?v30';

export async function renderCallback(container, params) {
  // Parse code and state from URL query params
  const urlParams = new URLSearchParams(window.location.search);
  const code = urlParams.get('code');
  const state = urlParams.get('state');
  const error = urlParams.get('error');
  const errorDesc = urlParams.get('error_description');

  // Show loading state
  container.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:center;min-height:100vh;background:linear-gradient(135deg,#1a1a2e 0%,#16213e 50%,#0f3460 100%);">
      <div style="background:white;border-radius:16px;padding:40px;width:420px;max-width:90vw;box-shadow:0 20px 60px rgba(0,0,0,0.3);text-align:center;">
        <img src="/static/img/logo.png" alt="Sarovar" style="width:48px;height:48px;margin-bottom:16px;">
        <div id="callback-status" style="font-size:16px;font-weight:600;color:var(--gray-700);">
          <div class="spinner" style="margin:0 auto 16px;width:32px;height:32px;border:3px solid var(--gray-200);border-top-color:var(--orange);border-radius:50%;animation:spin 0.8s linear infinite;"></div>
          Processing authentication...
        </div>
        <div id="callback-detail" style="font-size:13px;color:var(--gray-500);margin-top:8px;"></div>
      </div>
    </div>
    <style>@keyframes spin{to{transform:rotate(360deg)}}</style>
  `;

  const statusEl = document.getElementById('callback-status');
  const detailEl = document.getElementById('callback-detail');

  // Check for error from WSO2
  if (error) {
    statusEl.innerHTML = `<span style="color:#dc2626;">Authentication Failed</span>`;
    detailEl.textContent = errorDesc || error;
    setTimeout(() => { window.location.href = '/login'; }, 3000);
    return;
  }

  if (!code) {
    statusEl.innerHTML = `<span style="color:#dc2626;">No authorization code received</span>`;
    detailEl.textContent = 'Redirecting to login...';
    setTimeout(() => { window.location.href = '/login'; }, 2000);
    return;
  }

  // Validate state (CSRF protection)
  const storedState = sessionStorage.getItem('sso_state');
  if (state && storedState && state !== storedState) {
    statusEl.innerHTML = `<span style="color:#dc2626;">Security Error</span>`;
    detailEl.textContent = 'State mismatch — possible CSRF attack';
    setTimeout(() => { window.location.href = '/login'; }, 3000);
    return;
  }

  // ── Fetch SSO config (need client_id, client_secret, token_endpoint) ──
  detailEl.textContent = 'Loading SSO configuration...';

  let ssoConfig;
  try {
    ssoConfig = await api.getSSOConfig();
  } catch (e) {
    statusEl.innerHTML = `<span style="color:#dc2626;">Configuration Error</span>`;
    detailEl.textContent = 'Could not fetch SSO config from server';
    setTimeout(() => { window.location.href = '/login'; }, 3000);
    return;
  }

  // ── Exchange authorization code for tokens (browser → WSO2 directly) ──
  detailEl.textContent = 'Exchanging authorization code for tokens...';

  let tokenData;
  try {
    const tokenResponse = await fetch(ssoConfig.token_endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        grant_type: 'authorization_code',
        code: code,
        redirect_uri: ssoConfig.redirect_uri,
        client_id: ssoConfig.client_id,
        client_secret: ssoConfig.client_secret,
      }),
    });

    if (!tokenResponse.ok) {
      const errorText = await tokenResponse.text();
      throw new Error(`Token exchange failed: ${tokenResponse.status} ${errorText.substring(0, 200)}`);
    }

    tokenData = await tokenResponse.json();
  } catch (e) {
    statusEl.innerHTML = `<span style="color:#dc2626;">Token Exchange Failed</span>`;
    detailEl.textContent = e.message || 'Could not exchange code for tokens';
    sessionStorage.removeItem('sso_state');
    sessionStorage.removeItem('sso_return_url');
    setTimeout(() => { window.location.href = '/login'; }, 3000);
    return;
  }

  const idToken = tokenData.id_token;
  if (!idToken) {
    statusEl.innerHTML = `<span style="color:#dc2626;">No id_token received</span>`;
    detailEl.textContent = 'WSO2 did not return an id_token';
    setTimeout(() => { window.location.href = '/login'; }, 3000);
    return;
  }

  // ── Send id_token to backend for verification + role mapping ──
  detailEl.textContent = 'Verifying identity...';

  try {
    const result = await api.ssoVerify(idToken);
    if (result.ok && result.user) {
      // Store token + user in sessionStorage
      api.setAuth(idToken, result.user);

      statusEl.innerHTML = `<span style="color:#22c55e;">✓ Authentication successful!</span>`;
      detailEl.textContent = `Welcome, ${result.user.display_name || result.user.username}. Redirecting...`;

      // Get return URL (default to dashboard)
      const returnUrl = sessionStorage.getItem('sso_return_url') || '/dashboard';
      sessionStorage.removeItem('sso_return_url');
      sessionStorage.removeItem('sso_state');

      setTimeout(() => { window.location.href = returnUrl; }, 800);
    } else if (result.error === 'access_denied') {
      // User not in sarovar_users table — show access denied
      const adid = result.user?.username || '';
      statusEl.innerHTML = `<span style="color:#dc2626;">Access Denied</span>`;
      detailEl.innerHTML = result.message || 'You are not authorized to use Sarovar.';
      sessionStorage.removeItem('sso_state');
      sessionStorage.removeItem('sso_return_url');
      setTimeout(() => { window.location.href = `/access-denied?adid=${encodeURIComponent(adid)}`; }, 2000);
    } else {
      throw new Error(result.error || result.message || 'Verification failed');
    }
  } catch (e) {
    statusEl.innerHTML = `<span style="color:#dc2626;">Verification Failed</span>`;
    detailEl.textContent = e.message || 'Could not verify identity';
    sessionStorage.removeItem('sso_state');
    sessionStorage.removeItem('sso_return_url');
    setTimeout(() => { window.location.href = '/login'; }, 3000);
  }
}
