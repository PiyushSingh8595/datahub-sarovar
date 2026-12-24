"""
Settings CRUD — thresholds, rules, compaction tables.
Config reads/writes go to MySQL (sarovar db).
Audit log stays in Iceberg (Trino).

SQL SECURITY: every query uses parameterized statements (bind parameters).
Values are passed as parameters — never interpolated into SQL strings.
Table names are fixed string literals — never built from variables.

API contract (used by main.py):
  load_thresholds()            -> dict {name: {name, display_name, value, warn, crit, unit, category, description, ...}}
  update_threshold(name, value, warn, crit, username) -> (success: bool, error: str|None)
  load_rules()                 -> list of rule dicts
  update_rule(rule_id, p1, p2, active, username)       -> (success: bool, error: str|None)
  load_compaction_tables()     -> list of compaction table dicts
  load_compaction_set()        -> set of active full_table_name strings (for has_compaction)
  add_compaction_table(name, username)                 -> (success: bool, error: str|None)
  remove_compaction_table(name, username)              -> (success: bool, error: str|None)
  load_audit_log(limit)        -> list of audit entry dicts
"""
import json
import uuid
from datetime import datetime

import mysql.connector

from api.connections import AUDIT_TABLE, ICEBERG_USERS_TABLE, MYSQL, TRINO, THRESHOLD_META
from api.data import clear_cache, cached


# ===========================================================================
# MYSQL CONNECTION
# ===========================================================================

def _get_mysql_conn():
    """Get a MySQL connection."""
    return mysql.connector.connect(
        host=MYSQL["host"],
        port=MYSQL["port"],
        user=MYSQL["user"],
        password=MYSQL["password"],
        database=MYSQL["database"],
    )


def _ts_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ===========================================================================
# AUDIT LOG (stays in Trino/Iceberg)
# ===========================================================================

def _write_audit(username, action, entity_type, entity_id, old_value=None, new_value=None):
    """Write an entry to the audit log in Iceberg (Trino). Never raises."""
    from trino.dbapi import connect as trino_connect
    log_id = str(uuid.uuid4())
    ts = _ts_str()
    old_json = json.dumps(old_value, default=str) if old_value else ""
    new_json = json.dumps(new_value, default=str) if new_value else ""
    try:
        conn = trino_connect(host=TRINO["host"], port=TRINO["port"], user=TRINO["user"])
        cur = conn.cursor()
        cur.execute(
            f"INSERT INTO {AUDIT_TABLE} "
            "(log_id, username, action, entity_type, entity_id, old_value, new_value, timestamp) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, CAST(? AS timestamp))",
            (log_id, username, action, entity_type, str(entity_id), old_json, new_json, ts),
        )
        cur.fetchall()
        conn.close()
    except Exception as e:
        print(f"[WARN] Audit log write failed: {e}")


# ===========================================================================
# THRESHOLDS (MySQL)
# ===========================================================================

@cached(ttl=300, key_fn=lambda *a, **k: "settings:thresholds")
def load_thresholds():
    """Load all thresholds from MySQL.

    Returns dict {threshold_name: {name, display_name, value, warn, crit,
    unit, category, description, is_active, updated_by, updated_at}}.
    Returns empty dict on error (config.py falls back to hardcoded values).
    """
    try:
        conn = _get_mysql_conn()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM sarovar_thresholds ORDER BY threshold_name")
        rows = cur.fetchall()
        conn.close()

        result = {}
        for d in rows:
            meta = THRESHOLD_META.get(d.get("threshold_name"), {})
            mapped = {
                "name": d.get("threshold_name"),
                "display_name": meta.get("display_name", d.get("threshold_name")),
                "value": float(d["threshold_value"]) if d.get("threshold_value") is not None else None,
                "warn": float(d["warn_value"]) if d.get("warn_value") is not None else None,
                "crit": float(d["crit_value"]) if d.get("crit_value") is not None else None,
                "unit": meta.get("unit", ""),
                "category": meta.get("category", "General"),
                "description": d.get("description"),
                "is_active": bool(d.get("is_active")),
                "updated_by": d.get("updated_by"),
                "updated_at": str(d.get("updated_at")) if d.get("updated_at") else None,
            }
            result[mapped["name"]] = mapped
        return result
    except Exception as e:
        print(f"[WARN] load_thresholds MySQL error: {e}")
        return {}


def update_threshold(name, value, warn, crit, username="system"):
    """Update threshold_value, warn_value, crit_value for a threshold.
    Returns (success, error).
    """
    old = None
    try:
        conn = _get_mysql_conn()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT * FROM sarovar_thresholds WHERE threshold_name = %s",
            (name,),
        )
        old_row = cur.fetchone()
        if old_row:
            old = dict(old_row)
        conn.close()
    except Exception:
        pass

    try:
        conn = _get_mysql_conn()
        cur = conn.cursor()
        cur.execute(
            "UPDATE sarovar_thresholds "
            "SET threshold_value = %s, warn_value = %s, crit_value = %s, "
            "updated_by = %s, updated_at = NOW() "
            "WHERE threshold_name = %s",
            (value, warn, crit, username, name),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        return False, str(e)

    new_val = {
        "threshold_name": name,
        "threshold_value": value,
        "warn_value": warn,
        "crit_value": crit,
    }
    _write_audit(username, "threshold_update", "threshold", name, old, new_val)
    clear_cache()
    return True, None


# ===========================================================================
# RULES (MySQL)
# ===========================================================================

@cached(ttl=300, key_fn=lambda *a, **k: "settings:rules")
def load_rules():
    """Load all rules from MySQL. Returns list of rule dicts."""
    try:
        conn = _get_mysql_conn()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM sarovar_rules ORDER BY rule_id")
        rows = cur.fetchall()
        conn.close()

        result = []
        for d in rows:
            d["param1_value"] = float(d["param1_value"]) if d.get("param1_value") is not None else None
            d["param2_value"] = float(d["param2_value"]) if d.get("param2_value") is not None else None
            d["is_active"] = bool(d.get("is_active"))
            d["updated_at"] = str(d.get("updated_at")) if d.get("updated_at") else None
            result.append(d)
        return result
    except Exception as e:
        print(f"[WARN] load_rules MySQL error: {e}")
        return []


def update_rule(rule_id, param1_value, param2_value, is_active, username="system"):
    """Update param1_value, param2_value, is_active for a rule.
    Returns (success, error).
    """
    old = None
    try:
        conn = _get_mysql_conn()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT * FROM sarovar_rules WHERE rule_id = %s",
            (rule_id,),
        )
        old_row = cur.fetchone()
        if old_row:
            old = dict(old_row)
        conn.close()
    except Exception:
        pass

    try:
        conn = _get_mysql_conn()
        cur = conn.cursor()
        cur.execute(
            "UPDATE sarovar_rules "
            "SET param1_value = %s, param2_value = %s, is_active = %s, "
            "updated_by = %s, updated_at = NOW() "
            "WHERE rule_id = %s",
            (param1_value, param2_value, bool(is_active), username, rule_id),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        return False, str(e)

    new_val = {
        "rule_id": rule_id,
        "param1_value": param1_value,
        "param2_value": param2_value,
        "is_active": is_active,
    }
    _write_audit(username, "rule_update", "rule", rule_id, old, new_val)
    clear_cache()
    return True, None


# ===========================================================================
# COMPACTION TABLES (MySQL)
# ===========================================================================

@cached(ttl=300, key_fn=lambda *a, **k: "settings:compaction")
def load_compaction_tables():
    """Load all compaction tables from MySQL. Returns list of dicts."""
    try:
        conn = _get_mysql_conn()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM sarovar_compaction_tables ORDER BY full_table_name")
        rows = cur.fetchall()
        conn.close()

        result = []
        for d in rows:
            d["is_active"] = bool(d.get("is_active"))
            d["updated_at"] = str(d.get("updated_at")) if d.get("updated_at") else None
            result.append(d)
        return result
    except Exception as e:
        print(f"[WARN] load_compaction_tables MySQL error: {e}")
        return []


@cached(ttl=300, key_fn=lambda *a, **k: "settings:compaction:active:set")
def load_compaction_set():
    """Get set of active compaction table names for has_compaction() check.
    Returns empty set on error (config.py falls back to hardcoded set).
    """
    try:
        conn = _get_mysql_conn()
        cur = conn.cursor()
        cur.execute("SELECT full_table_name FROM sarovar_compaction_tables WHERE is_active = 1")
        rows = cur.fetchall()
        conn.close()
        return {r[0] for r in rows}
    except Exception as e:
        print(f"[WARN] load_compaction_set MySQL error: {e}")
        return set()


def add_compaction_table(full_table_name, username="system"):
    """Add a new compaction table or reactivate an existing one.
    Returns (success, error).
    """
    try:
        conn = _get_mysql_conn()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO sarovar_compaction_tables (full_table_name, is_active, updated_by) "
            "VALUES (%s, 1, %s) "
            "ON DUPLICATE KEY UPDATE is_active = 1, updated_by = VALUES(updated_by), updated_at = NOW()",
            (full_table_name, username),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        return False, str(e)

    _write_audit(
        username, "compaction_add", "compaction", full_table_name,
        None, {"full_table_name": full_table_name, "is_active": True},
    )
    clear_cache()
    return True, None


def remove_compaction_table(full_table_name, username="system"):
    """Deactivate a compaction table (set is_active = false).
    Returns (success, error).
    """
    try:
        conn = _get_mysql_conn()
        cur = conn.cursor()
        cur.execute(
            "UPDATE sarovar_compaction_tables "
            "SET is_active = 0, updated_by = %s, updated_at = NOW() "
            "WHERE full_table_name = %s",
            (username, full_table_name),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        return False, str(e)

    _write_audit(
        username, "compaction_remove", "compaction", full_table_name,
        {"full_table_name": full_table_name, "is_active": True},
        {"full_table_name": full_table_name, "is_active": False},
    )
    clear_cache()
    return True, None


# ===========================================================================
# AUDIT LOG (stays in Trino/Iceberg)
# ===========================================================================

@cached(ttl=60, key_fn=lambda limit=50: f"settings:audit:{limit}")
def load_audit_log(limit=50):
    """Load recent audit log entries from Iceberg (Trino). Returns list of dicts."""
    from trino.dbapi import connect as trino_connect
    try:
        conn = trino_connect(host=TRINO["host"], port=TRINO["port"], user=TRINO["user"])
        cur = conn.cursor()
        cur.execute(
            f"SELECT * FROM {AUDIT_TABLE} "
            "ORDER BY timestamp DESC LIMIT ?",
            (int(limit),),
        )
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]
        conn.close()

        result = []
        for r in rows:
            d = dict(zip(cols, r))
            d["timestamp"] = (
                str(d.get("timestamp")) if d.get("timestamp") else None
            )
            result.append(d)
        return result
    except Exception:
        return []


# ===========================================================================
# USER MANAGEMENT (Iceberg — sarovar_users table)
# ===========================================================================

def _trino_execute(sql, params=None):
    """Execute a SQL statement on Trino (Iceberg) with bind parameters.
    Returns (success, error)."""
    from trino.dbapi import connect as trino_connect
    try:
        conn = trino_connect(host=TRINO["host"], port=TRINO["port"], user=TRINO["user"])
        cur = conn.cursor()
        cur.execute(sql, params)
        cur.fetchall()
        conn.close()
        return True, None
    except Exception as e:
        return False, str(e)


@cached(ttl=60, key_fn=lambda *a, **k: "settings:users")
def load_users():
    """Load all users from Iceberg. Returns list of dicts."""
    from trino.dbapi import connect as trino_connect
    try:
        conn = trino_connect(host=TRINO["host"], port=TRINO["port"], user=TRINO["user"])
        cur = conn.cursor()
        cur.execute(
            "SELECT adid, display_name, role, is_active, "
            "created_at, updated_at, updated_by "
            f"FROM {ICEBERG_USERS_TABLE} ORDER BY role, adid"
        )
        rows = cur.fetchall()
        conn.close()

        result = []
        for r in rows:
            result.append({
                "adid": r[0],
                "display_name": r[1],
                "role": r[2],
                "is_active": bool(r[3]),
                "created_at": str(r[4]) if r[4] else None,
                "updated_at": str(r[5]) if r[5] else None,
                "updated_by": r[6],
            })
        return result
    except Exception as e:
        print(f"[WARN] load_users error: {e}")
        return []


def add_user(adid, display_name, role, username="system"):
    """Add a new user or update existing one in Iceberg.
    Uses DELETE + INSERT (works without MERGE permissions).
    Returns (success, error).
    """
    ts = _ts_str()

    # Delete existing (if any) then insert
    del_ok, del_err = _trino_execute(
        f"DELETE FROM {ICEBERG_USERS_TABLE} WHERE adid = ?",
        (adid,),
    )
    # Ignore delete error (might be first insert, row doesn't exist)

    ins_ok, ins_err = _trino_execute(
        f"INSERT INTO {ICEBERG_USERS_TABLE} "
        "(adid, display_name, role, is_active, created_at, updated_at, updated_by) "
        "VALUES (?, ?, ?, true, CAST(? AS timestamp), CAST(? AS timestamp), ?)",
        (adid, display_name, role, ts, ts, username),
    )
    if not ins_ok:
        return False, ins_err

    _write_audit(username, "user_add", "user", adid, None,
                 {"adid": adid, "role": role, "display_name": display_name})
    _invalidate_user_role_cache(adid)
    clear_cache()
    return True, None


def update_user_role(adid, role, is_active, username="system"):
    """Update a user's role and/or active status in Iceberg.
    Returns (success, error).
    """
    ts = _ts_str()

    ok, err = _trino_execute(
        f"UPDATE {ICEBERG_USERS_TABLE} "
        "SET role = ?, is_active = ?, updated_at = CAST(? AS timestamp), updated_by = ? "
        "WHERE adid = ?",
        (role, bool(is_active), ts, username, adid),
    )
    if not ok:
        return False, err

    _write_audit(username, "user_update", "user", adid, None,
                 {"adid": adid, "role": role, "is_active": is_active})
    _invalidate_user_role_cache(adid)
    clear_cache()
    return True, None


def remove_user(adid, username="system"):
    """Remove a user from Iceberg.
    Returns (success, error).
    """
    ok, err = _trino_execute(
        f"DELETE FROM {ICEBERG_USERS_TABLE} WHERE adid = ?",
        (adid,),
    )
    if not ok:
        return False, err

    _write_audit(username, "user_remove", "user", adid, None, None)
    _invalidate_user_role_cache(adid)
    clear_cache()
    return True, None


def _invalidate_user_role_cache(adid):
    """Clear the SSO role cache for a user (lazy import to avoid circular dependency)."""
    try:
        from api.sso import invalidate_user_cache
        invalidate_user_cache(adid)
    except Exception:
        pass
