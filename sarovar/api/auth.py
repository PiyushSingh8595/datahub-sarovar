"""
Authentication & authorization for Sarovar — SSO-based.

WSO2 Identity Server handles authentication via OIDC.
This module provides role hierarchy constants used by both main.py and sso.py.

Roles: viewer (read-only), editor (read+write settings), admin (read+write+all)
Role mapping is done via environment variables in sso.py:
  SAROVAR_ADMIN_USERS  — comma-separated SSO usernames with admin role
  SAROVAR_EDITOR_USERS — comma-separated SSO usernames with editor role
  Everyone else = viewer
"""

# Role hierarchy (higher = more permissions)
ROLE_HIERARCHY = {"viewer": 1, "editor": 2, "admin": 3}
VALID_ROLES = {"viewer", "editor", "admin"}


def has_role(user_role, min_role):
    """Check if user_role meets minimum required role."""
    if not user_role:
        return False
    return ROLE_HIERARCHY.get(user_role, 0) >= ROLE_HIERARCHY.get(min_role, 0)
