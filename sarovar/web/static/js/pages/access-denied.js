// ==========================================================================
// Access Denied Page — shown when user's ADID is not in sarovar_users table
// ==========================================================================

export async function renderAccessDenied(container, params) {
  const adid = params.get('adid') || '';

  container.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:center;min-height:100vh;background:linear-gradient(135deg,#1a1a2e 0%,#16213e 50%,#0f3460 100%);">
      <div style="background:white;border-radius:16px;padding:48px;width:480px;max-width:90vw;box-shadow:0 20px 60px rgba(0,0,0,0.3);text-align:center;">
        <div style="width:72px;height:72px;margin:0 auto 24px;background:#fef2f2;border-radius:50%;display:flex;align-items:center;justify-content:center;">
          <span class="material-icons" style="font-size:40px;color:#dc2626;">lock</span>
        </div>
        <h1 style="font-size:24px;font-weight:700;color:#1f2937;margin-bottom:12px;">Access Denied</h1>
        <p style="font-size:15px;color:#6b7280;line-height:1.6;margin-bottom:8px;">
          Your account${adid ? ` (<strong>${adid}</strong>)` : ''} is not authorized to use Sarovar.
        </p>
        <p style="font-size:14px;color:#9ca3af;line-height:1.5;margin-bottom:32px;">
          Sarovar access is restricted to authorized users only. Please contact your <strong>Sarovar administrator</strong> to request access.
        </p>
        <a href="/login" data-route style="display:inline-flex;align-items:center;gap:8px;padding:10px 24px;background:#ea580c;color:white;text-decoration:none;border-radius:8px;font-size:14px;font-weight:600;">
          <span class="material-icons" style="font-size:18px;">arrow_back</span>
          Back to Login
        </a>
      </div>
    </div>
  `;
}
