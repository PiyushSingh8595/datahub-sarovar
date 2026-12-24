"""
WSO2 OIDC SSO integration for Sarovar — RBAC via Iceberg users table.

Architecture:
  Frontend → WSO2 authorize → callback → browser token exchange → id_token to backend
  Backend decodes JWT → extracts ADID → looks up role in Iceberg sarovar_users table
  If ADID not in table (or inactive) → access denied (403)
  If found → login with that role (admin/editor/viewer)

Environment variables:
  SAROVAR_SSO_AUTHORITY       WSO2 IS base URL (for example https://sso.example.com/oauth2)
  SAROVAR_SSO_ISSUER          The issuer in its tokens (default: the base URL)
  SAROVAR_SSO_CLIENT_ID       OAuth client ID
  SAROVAR_SSO_CLIENT_SECRET   OAuth client secret (server-side only, never sent to frontend)
  SAROVAR_SSO_REDIRECT_URI    Callback URL (default: http://localhost:3000/callback)
  SAROVAR_SSO_POST_LOGOUT_URI Post-logout redirect (default: http://localhost:3000/login)
  SAROVAR_SSO_DEV_MODE        "true" = skip WSO2 for local dev, all users = admin (default: false)
  SAROVAR_FALLBACK_USERS      Comma-separated "adid:role" pairs used ONLY when Trino is
                              unreachable.
                              Example: "user1:admin,user2:viewer"
                              Also readable from the config file (sso.fallback_users).
                              A user genuinely absent from the Iceberg table is still
                              denied — the fallback applies only on connection failure.
"""

import os
import time
import json
import base64
import requests

from api.connections import ICEBERG_USERS_TABLE, SSO as SSO_CFG, TRINO, get_file_config

# ── SSO Configuration ──

SSO_AUTHORITY = SSO_CFG["authority"]
SSO_CLIENT_ID = SSO_CFG["client_id"]
SSO_CLIENT_SECRET = SSO_CFG["client_secret"]
SSO_REDIRECT_URI = SSO_CFG["redirect_uri"]
SSO_POST_LOGOUT_URI = SSO_CFG["post_logout_uri"]
SSO_DEV_MODE = SSO_CFG["dev_mode"]
# WSO2 often names itself <authority>/token in its tokens, not <authority>
SSO_ISSUER = (os.environ.get("SAROVAR_SSO_ISSUER") or (get_file_config().get("sso") or {}).get("issuer")
              or SSO_AUTHORITY)

# WSO2 OIDC Endpoints
AUTHORIZE_ENDPOINT = f"{SSO_AUTHORITY}/authorize"
TOKEN_ENDPOINT = f"{SSO_AUTHORITY}/token"
USERINFO_ENDPOINT = f"{SSO_AUTHORITY}/userinfo"
END_SESSION_ENDPOINT = SSO_AUTHORITY.replace("/oauth2", "/oidc") + "/logout"
JWKS_URI = f"{SSO_AUTHORITY}/jwks"

# JWKS cache
_jwks_cache = None
_jwks_cache_time = 0
_JWKS_CACHE_TTL = 3600  # 1 hour

ROLE_HIERARCHY = {"viewer": 1, "editor": 2, "admin": 3}

# ── User role cache (avoids querying Iceberg on every API request) ──
_user_cache = {}          # adid -> (role, display_name, expiry_ts)
_USER_CACHE_TTL = 300     # 5 minutes


# ── Fallback users (used ONLY when Trino is unreachable) ──
# Scenario: Sarovar cannot reach Trino, so the Iceberg
# sarovar_users lookup fails with a connection error. Instead of denying
# everyone, check this list (env var or config file).
# Format: SAROVAR_FALLBACK_USERS="adid:role,adid2:role2"
# Note: a user genuinely absent from the Iceberg table (Trino reachable)
# is STILL denied — fallback applies only on connection failure.
def _load_fallback_users():
    raw = os.environ.get("SAROVAR_FALLBACK_USERS", "").strip()
    if not raw:
        sso_cfg = get_file_config().get("sso")
        if isinstance(sso_cfg, dict):
            raw = str(sso_cfg.get("fallback_users") or "").strip()
    users = {}
    for part in raw.split(","):
        part = part.strip()
        if not part or ":" not in part:
            continue
        adid, role = part.split(":", 1)
        adid = adid.strip()
        role = role.strip().lower()
        if adid and role in ("admin", "editor", "viewer"):
            users[adid] = role
    return users


_FALLBACK_USERS = _load_fallback_users()
if _FALLBACK_USERS:
    print(f"[SSO] Fallback users configured (used when Trino is unreachable): "
          f"{', '.join(f'{k}={v}' for k, v in _FALLBACK_USERS.items())}")


# ===========================================================================
# CONFIG
# ===========================================================================

def get_sso_config():
    """Return SSO config for the frontend.
    Includes client_secret for frontend-side token exchange (SPA OIDC flow).
    """
    return {
        "authority": SSO_AUTHORITY,
        "client_id": SSO_CLIENT_ID,
        "client_secret": SSO_CLIENT_SECRET,
        "redirect_uri": SSO_REDIRECT_URI,
        "post_logout_uri": SSO_POST_LOGOUT_URI,
        "authorize_endpoint": AUTHORIZE_ENDPOINT if SSO_AUTHORITY else "",
        "token_endpoint": TOKEN_ENDPOINT if SSO_AUTHORITY else "",
        "end_session_endpoint": END_SESSION_ENDPOINT if SSO_AUTHORITY else "",
        "scope": "openid profile email",
        "response_type": "code",
        "dev_mode": SSO_DEV_MODE,
    }


# ===========================================================================
# RBAC — look up user role from Iceberg (sarovar_users table)
# ===========================================================================

def _get_user_from_iceberg(adid):
    """Query Iceberg for user role + display_name. Cached for 5 minutes.
    Returns (role, display_name) or (None, None) if not found / error.
    """
    if not adid:
        return None, None

    # Check cache
    cached = _user_cache.get(adid)
    if cached and time.time() < cached[2]:
        return cached[0], cached[1]

    # Query Iceberg via Trino (parameterized — adid is never interpolated into SQL)
    try:
        from trino.dbapi import connect as trino_connect
        conn = trino_connect(host=TRINO["host"], port=TRINO["port"], user=TRINO["user"])
        cur = conn.cursor()
        cur.execute(
            f"SELECT role, display_name FROM {ICEBERG_USERS_TABLE} "
            "WHERE adid = ? AND is_active = true LIMIT 1",
            (adid,),
        )
        rows = cur.fetchall()
        conn.close()

        if rows:
            role, display_name = rows[0][0], rows[0][1]
            _user_cache[adid] = (role, display_name, time.time() + _USER_CACHE_TTL)
            return role, display_name
        else:
            # User not found or inactive — cache the negative result too
            _user_cache[adid] = (None, None, time.time() + _USER_CACHE_TTL)
            return None, None
    except Exception as e:
        print(f"[SSO] User lookup failed for '{adid}': {e}")
        # Trino unreachable → try fallback list
        if _FALLBACK_USERS:
            role = _FALLBACK_USERS.get(adid)
            if role:
                print(f"[SSO] Trino unreachable — using fallback role for '{adid}': {role}")
                _user_cache[adid] = (role, adid, time.time() + _USER_CACHE_TTL)
                return role, adid
            print(f"[SSO] Trino unreachable and '{adid}' not in fallback list — denying")
        return None, None


def invalidate_user_cache(adid=None):
    """Clear cached user role(s). Called when users are added/updated/removed."""
    if adid:
        _user_cache.pop(adid, None)
    else:
        _user_cache.clear()


def get_role_for_user(username):
    """Determine Sarovar role for an SSO user.
    Dev mode: everyone is admin.
    Prod mode: look up in Iceberg sarovar_users table.
    Returns role string, or None if user not authorized.
    """
    if SSO_DEV_MODE:
        return "admin"
    if not username:
        return None
    role, _display_name = _get_user_from_iceberg(username)
    return role  # None if not found


def has_role(user_role, min_role):
    """Check if user_role meets minimum required role."""
    return ROLE_HIERARCHY.get(user_role or "", 0) >= ROLE_HIERARCHY.get(min_role, 0)


# ===========================================================================
# TOKEN EXCHANGE (code → tokens)
# ===========================================================================

def exchange_code_for_tokens(code):
    """
    Exchange authorization code for tokens (server-side, keeps client_secret secure).
    Returns (token_data, error).
    """
    try:
        resp = requests.post(
            TOKEN_ENDPOINT,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": SSO_REDIRECT_URI,
                "client_id": SSO_CLIENT_ID,
                "client_secret": SSO_CLIENT_SECRET,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=30,
        )
        if resp.status_code != 200:
            return None, f"Token exchange failed: HTTP {resp.status_code} - {resp.text[:200]}"
        return resp.json(), None
    except Exception as e:
        return None, f"Token exchange error: {e}"


# ===========================================================================
# TOKEN VALIDATION
# ===========================================================================

def _fetch_jwks():
    """Fetch JWKS from WSO2 with caching."""
    global _jwks_cache, _jwks_cache_time
    now = time.time()
    if _jwks_cache and (now - _jwks_cache_time) < _JWKS_CACHE_TTL:
        return _jwks_cache
    try:
        resp = requests.get(JWKS_URI, timeout=10)
        resp.raise_for_status()
        _jwks_cache = resp.json()
        _jwks_cache_time = now
        return _jwks_cache
    except Exception as e:
        print(f"[SSO] JWKS fetch failed: {e}")
        return None


def _decode_jwt_unsafe(token):
    """Decode JWT without signature verification (dev mode / fallback). Returns claims dict or None."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            print(f"[SSO] Token has {len(parts)} parts, expected 3")
            return None

        def _b64url_decode(data):
            """Decode base64url with proper padding."""
            # Remove any existing padding
            data = data.rstrip("=")
            # Add correct padding
            padding = 4 - len(data) % 4
            if padding != 4:
                data += "=" * padding
            return base64.urlsafe_b64decode(data)

        # Decode header (for debugging)
        try:
            header = json.loads(_b64url_decode(parts[0]))
            print(f"[SSO] Token header: {header}")
        except Exception as e:
            print(f"[SSO] Could not decode header: {e}")

        # Decode payload
        payload_bytes = _b64url_decode(parts[1])
        claims = json.loads(payload_bytes)
        print(f"[SSO] Token claims keys: {list(claims.keys())}")
        print(f"[SSO] Token sub={claims.get('sub')}, preferred_username={claims.get('preferred_username')}, name={claims.get('name')}")
        return claims
    except Exception as e:
        print(f"[SSO] Unsafe decode failed: {e}")
        import traceback
        traceback.print_exc()
        return None


def decode_id_token(id_token):
    """
    Decode and validate the id_token JWT.
    Dev mode: decode without signature verification.
    Prod mode: try JWKS validation, refuse the token if it cannot be verified.
    Returns (claims_dict, error_string).
    """
    if not id_token:
        return None, "No id_token provided"

    # Dev mode: just decode, no signature verification — but still check expiry
    if SSO_DEV_MODE:
        claims = _decode_jwt_unsafe(id_token)
        if claims:
            exp = claims.get("exp")
            if exp and time.time() > exp:
                return None, "Token has expired"
            return claims, None
        return None, "Invalid dev token"

    # Production: try full JWKS validation first
    try:
        import jwt as pyjwt
        from jwt import PyJWKClient
        jwks_client = PyJWKClient(JWKS_URI)
        signing_key = jwks_client.get_signing_key_from_jwt(id_token)
        claims = pyjwt.decode(
            id_token,
            signing_key.key,
            algorithms=["RS256"],
            audience=SSO_CLIENT_ID,
            issuer=SSO_ISSUER,
        )
        return claims, None
    except Exception as e:
        print(f"[SSO] Token refused: {e}")
        return None, "The sign-in token could not be verified"


# ===========================================================================
# USER EXTRACTION
# ===========================================================================

def extract_user_from_claims(claims):
    """Extract user info from JWT claims + look up role from Iceberg.
    Returns user dict with role=None and access_denied=True if not authorized.
    """
    username = (claims.get("preferred_username")
               or claims.get("sub")
               or claims.get("email")
               or "unknown")
    name = claims.get("name") or username

    if SSO_DEV_MODE:
        # Dev mode: everyone is admin
        return {
            "username": username,
            "email": claims.get("email", ""),
            "name": name,
            "display_name": name,
            "role": "admin",
        }

    # Production: look up role from Iceberg sarovar_users table
    role, display_name = _get_user_from_iceberg(username)
    if role is None:
        # User not in table or inactive → access denied
        print(f"[SSO] Access denied for '{username}' — not in sarovar_users table")
        return {
            "username": username,
            "email": claims.get("email", ""),
            "name": name,
            "display_name": name,
            "role": None,
            "access_denied": True,
        }
    return {
        "username": username,
        "email": claims.get("email", ""),
        "name": name,
        "display_name": display_name or name,
        "role": role,
    }


# ===========================================================================
# CALLBACK HANDLER (code → tokens → user)
# ===========================================================================

def handle_callback(code):
    """
    Full callback flow: exchange code → validate token → extract user.
    Returns (result_dict, error_string).
    """
    token_data, err = exchange_code_for_tokens(code)
    if err:
        return None, err

    id_token = token_data.get("id_token")
    if not id_token:
        return None, "No id_token in token response"

    claims, err = decode_id_token(id_token)
    if err:
        return None, err

    user = extract_user_from_claims(claims)

    return {
        "ok": True,
        "id_token": id_token,
        "user": user,
    }, None


# ===========================================================================
# DEV MODE LOGIN (skip WSO2 entirely)
# ===========================================================================

def dev_login():
    """
    Dev mode login — returns a dummy unsigned JWT + admin user.
    Only available when SAROVAR_SSO_DEV_MODE=true.
    """
    if not SSO_DEV_MODE:
        return None, "Dev mode is not enabled"

    header = base64.urlsafe_b64encode(
        json.dumps({"alg": "none", "typ": "JWT"}).encode()
    ).decode().rstrip("=")

    payload_data = {
        "sub": "dev-user",
        "preferred_username": "dev-user",
        "name": "Local Dev User",
        "email": "dev-user@localhost",
        "iss": "dev-mode",
        "aud": "sarovar-dev",
        "exp": int(time.time()) + 12 * 3600,  # 12 hours
    }
    payload = base64.urlsafe_b64encode(
        json.dumps(payload_data).encode()
    ).decode().rstrip("=")
    dev_token = f"{header}.{payload}.dev-unsigned"

    user = extract_user_from_claims(payload_data)
    user["role"] = "admin"  # Dev user is always admin

    return {
        "ok": True,
        "id_token": dev_token,
        "user": user,
    }, None


# ===========================================================================
# TOKEN VERIFICATION (for API request auth)
# ===========================================================================

def verify_sso_token(token):
    """
    Verify an SSO id_token from the Authorization header.
    Returns (user_dict, error_string). If valid, error is None.
    If user is not in sarovar_users table, returns (None, "access_denied").
    """
    if not token:
        return None, "No token provided"

    claims, err = decode_id_token(token)
    if err:
        return None, err

    user = extract_user_from_claims(claims)
    if user.get("access_denied"):
        return None, "access_denied"
    return user, None
