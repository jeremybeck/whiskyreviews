"""Preview and replay reviewed catalog edits from a durable, versioned journal."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from ..durable_identity import digest
from .database import transaction
from .products import Assignment, Expression, ProductCatalog, Release
from .reviews import normalize_label, validate_duplicate_tasting

VERSION = 1

# Dependency order for applying row changes. All names and columns are internal.
_KEYS = {
    "producer": ("producer_id",),
    "producer_alias": ("producer_id", "alias_key"),
    "expression": ("expression_id",),
    "expression_producer": ("expression_id", "producer_id", "role"),
    "expression_alias": ("expression_id", "scope_producer_id", "alias_key"),
    "whiskey_release": ("release_id",),
    "catalog_attribute": ("expression_id", "attribute", "value"),
    "review_assignment": ("review_id",),
    "legacy_whiskey_crosswalk": ("whiskey_id",),
    "expression_redirect": ("source_id",),
    "review_redirect": ("source_id",),
}


def _snapshot(conn):
    return {
        table: {tuple(row[key] for key in keys): dict(row) for row in conn.execute(f"SELECT * FROM {table}")}
        for table, keys in _KEYS.items()
    }


def _state_hash(snapshot):
    # A pre-v9 journal has the same baseline as a catalog with no tasting redirects.
    return digest({name: sorted(rows.values(), key=digest) for name, rows in snapshot.items()
                   if name != "review_redirect" or rows})


def _changes(previous, current):
    result = []
    for table in _KEYS:
        before, after = previous[table], current[table]
        for key in sorted(before.keys() | after.keys(), key=digest):
            if before.get(key) != after.get(key):
                result.append({"table": table, "before": before.get(key), "after": after.get(key)})
    return result


def _merge(conn, source_id, target_id):
    if source_id == target_id:
        raise ValueError("A merge needs two distinct expressions")
    rows = conn.execute("SELECT * FROM expression WHERE expression_id IN (?, ?)", (source_id, target_id)).fetchall()
    if len(rows) != 2 or conn.execute(
        "SELECT 1 FROM expression_redirect WHERE source_id IN (?, ?)", (source_id, target_id)
    ).fetchone():
        raise ValueError("Merge requires two active expressions")
    left, right = rows
    if (left["age_status"] != "unknown" and right["age_status"] != "unknown"
            and (left["age_status"], left["age_years"]) != (right["age_status"], right["age_years"])):
        raise ValueError("Expressions have conflicting age statements")
    if left["is_blend"] is not None and right["is_blend"] is not None and left["is_blend"] != right["is_blend"]:
        raise ValueError("Expressions have conflicting blend status")
    attributes = {}
    for row in conn.execute("""
        SELECT * FROM catalog_attribute WHERE expression_id IN (?, ?)
          AND attribute IN ('country', 'region', 'designation')
    """, (source_id, target_id)):
        attributes.setdefault(row["attribute"], set()).add(row["value"])
    if any(len(values) > 1 for values in attributes.values()):
        raise ValueError("Resolve conflicting geographic or designation claims before merging")

    same_batches = conn.execute("""
        SELECT a.*, b.vintage_year AS target_vintage, b.bottling_year AS target_bottling,
               b.cask AS target_cask, b.abv AS target_abv
        FROM whiskey_release a JOIN whiskey_release b ON lower(trim(a.batch)) = lower(trim(b.batch))
        WHERE a.expression_id = ? AND b.expression_id = ? AND trim(a.batch) <> ''
    """, (source_id, target_id))
    for row in same_batches:
        for field, target in (("vintage_year", "target_vintage"), ("bottling_year", "target_bottling"),
                              ("cask", "target_cask"), ("abv", "target_abv")):
            if row[field] is not None and row[target] is not None and row[field] != row[target]:
                raise ValueError("Potentially identical release batches have conflicting facts")

    # Keep the retired identity addressable and move dependent references to the active one.
    conn.execute("PRAGMA defer_foreign_keys = ON")
    for table in ("review_assignment", "legacy_whiskey_crosswalk", "whiskey_release"):
        conn.execute(f"UPDATE {table} SET expression_id = ? WHERE expression_id = ?", (target_id, source_id))
    for table, columns in (
        ("expression_alias", "scope_producer_id, alias, alias_key"),
        ("expression_producer", "producer_id, role"),
        ("catalog_attribute", "attribute, value, evidence"),
    ):
        conn.execute(f"""
            INSERT OR IGNORE INTO {table} (expression_id, {columns})
            SELECT ?, {columns} FROM {table} WHERE expression_id = ?
        """, (target_id, source_id))
        conn.execute(f"DELETE FROM {table} WHERE expression_id = ?", (source_id,))
    old = next(row for row in rows if row["expression_id"] == source_id)
    conn.execute("INSERT OR IGNORE INTO expression_alias VALUES (?, NULL, ?, ?)",
                 (target_id, old["display_name"], normalize_label(old["display_name"])))
    conn.execute("UPDATE expression_redirect SET target_id = ? WHERE target_id = ?", (target_id, source_id))
    conn.execute("INSERT INTO expression_redirect VALUES (?, ?)", (source_id, target_id))


def _merge_reviews(conn, source_id, target_id, evidence):
    validate_duplicate_tasting(conn, source_id, target_id)
    assignments = {row["review_id"]: row for row in conn.execute(
        "SELECT * FROM review_assignment WHERE review_id IN (?, ?)", (source_id, target_id))}
    source, target = assignments.get(source_id), assignments.get(target_id)
    if source is not None and target is not None:
        if (source["expression_id"] != target["expression_id"]
                or (source["release_id"] and target["release_id"] and source["release_id"] != target["release_id"])):
            raise ValueError("Resolve conflicting expression or release assignments before merging tastings")
    if source is not None and (target is None or (source["release_id"] and target["release_id"] is None)):
        ProductCatalog(conn).assign(Assignment(target_id, source["expression_id"], source["release_id"],
                                                source["evidence"]))
    conn.execute("DELETE FROM review_assignment WHERE review_id = ?", (source_id,))
    conn.execute("UPDATE review_redirect SET target_id = ? WHERE target_id = ?", (target_id, source_id))
    conn.execute("INSERT INTO review_redirect VALUES (?, ?, ?)", (source_id, target_id, evidence))


def _apply_action(conn, action):
    catalog = ProductCatalog(conn)
    values = dict(action)
    kind = values.pop("kind")
    if kind in {"add_alias", "add_producer_role", "add_attribute", "correct_geography", "assign", "add_release", "link_legacy"}:
        if conn.execute("SELECT 1 FROM expression_redirect WHERE source_id = ?", (values["expression_id"],)).fetchone():
            raise ValueError("Use the active expression ID for new decisions")
    if kind == "add_expression":
        catalog.add_expression(Expression(**values))
    elif kind == "add_release":
        catalog.add_release(Release(**values))
    elif kind == "assign":
        catalog.assign(Assignment(**values))
    elif kind == "withdraw_assignment":
        review_id = values["review_id"]
        if not isinstance(values.get("evidence"), str) or not values["evidence"].strip():
            raise ValueError("An assignment withdrawal requires reviewed evidence")
        if conn.execute("DELETE FROM review_assignment WHERE review_id = ?", (review_id,)).rowcount != 1:
            raise ValueError("No approved assignment to withdraw")
    elif kind == "correct_geography":
        if values["attribute"] not in {"country", "region"}:
            raise ValueError("Geographic corrections require country or region")
        conn.execute("DELETE FROM catalog_attribute WHERE expression_id = ? AND attribute = ?",
                     (values["expression_id"], values["attribute"]))
        catalog.add_attribute(**values)
    elif kind == "merge_reviewed":
        reviewed = values.pop("reviewed_review_ids")
        if (not isinstance(reviewed, list) or any(not isinstance(item, str) for item in reviewed)
                or len(reviewed) != len(set(reviewed))):
            raise ValueError("Reviewed tasting IDs must be a list of distinct strings")
        affected = {row[0] for row in conn.execute(
            "SELECT review_id FROM review_assignment WHERE expression_id IN (?, ?)",
            (values["source_id"], values["target_id"]),
        )}
        if set(reviewed) != affected:
            raise ValueError("Reviewed tasting IDs must cover both expressions' assigned reviews")
        _merge(conn, **values)
    elif kind == "merge":
        raise ValueError("Use merge_reviewed with all assigned tasting IDs for new merges")
    elif kind == "merge_reviews":
        _merge_reviews(conn, **values)
    elif kind in {"add_producer", "add_producer_alias", "add_alias", "add_producer_role", "add_attribute", "link_legacy"}:
        getattr(catalog, kind)(**values)
    else:
        raise ValueError(f"Unknown catalog decision {kind!r}")


def _review_hashes(conn, actions):
    hashes = {}
    assignment_ids = set()
    merge_ids = set()
    for action in actions:
        if action.get("kind") in {"assign", "withdraw_assignment"}:
            assignment_ids.add(action["review_id"])
        elif action.get("kind") == "merge_reviews":
            merge_ids.update((action["source_id"], action["target_id"]))
        elif action.get("kind") == "merge_reviewed":
            reviewed = action.get("reviewed_review_ids")
            if (not isinstance(reviewed, list) or any(not isinstance(item, str) for item in reviewed)
                    or len(reviewed) != len(set(reviewed))):
                raise ValueError("Reviewed tasting IDs must be a list of distinct strings")
            merge_ids.update(reviewed)
    for review_id in sorted(assignment_ids | merge_ids):
        row = conn.execute("""
            SELECT r.*, u.raw_claims, c.revision_hash FROM tasting_review r
            JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
            JOIN source_content c ON c.content_id = r.content_id
            WHERE r.review_id = ?
        """, (review_id,)).fetchone()
        if not row:
            raise ValueError(f"Unknown tasting {review_id}")
        evidence = dict(row)
        if review_id in merge_ids:
            selected = conn.execute("SELECT product_label, sections FROM extraction_unit WHERE unit_id = ?",
                                    (row["selected_unit_id"],)).fetchone()
            evidence.update(dict(selected))
        hashes[review_id] = digest(evidence)
    return hashes


def _plan(conn, actions):
    if not actions:
        raise ValueError("A decision batch must contain at least one action")
    evidence = _review_hashes(conn, actions)
    before = _snapshot(conn)
    conn.execute("SAVEPOINT decision_preview")
    try:
        for action in actions:
            _apply_action(conn, action)
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Decision would violate catalog foreign keys")
        after = _snapshot(conn)
    finally:
        conn.execute("ROLLBACK TO decision_preview")
        conn.execute("RELEASE decision_preview")
    changes = _changes(before, after)
    if not changes:
        raise ValueError("Decision batch makes no changes")
    return {
        "version": VERSION, "actions": actions, "review_hashes": evidence,
        "before_hash": _state_hash(before), "after_hash": _state_hash(after), "changes": changes,
    }


def preview_decisions(conn: sqlite3.Connection, actions: list[dict]) -> dict:
    """Validate a proposed batch and return its reversible preview."""
    with transaction(conn):
        return _plan(conn, actions)


def _apply_changes(conn, changes):
    columns_by_table = {}
    for change in changes:
        table = change["table"]
        if table not in _KEYS:
            raise ValueError(f"Unsupported decision table {table!r}")
        if table not in columns_by_table:
            columns_by_table[table] = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for row in (change["before"], change["after"]):
            if row is not None and set(row) != columns_by_table[table]:
                raise ValueError(f"Unexpected decision columns for {table!r}")
    affected = set()
    conn.execute("PRAGMA defer_foreign_keys = ON")
    for change in reversed(changes):
        table, row = change["table"], change["before"]
        if row is not None:
            keys = _KEYS[table]
            where = " AND ".join(f"{key} IS ?" for key in keys)
            conn.execute(f"DELETE FROM {table} WHERE {where}", tuple(row[key] for key in keys))
    for change in changes:
        table, row = change["table"], change["after"]
        for value in (change["before"], row):
            if value and "expression_id" in value:
                affected.add(value["expression_id"])
            if value and table == "expression_redirect":
                affected.update((value["source_id"], value["target_id"]))
            if value and table == "review_redirect":
                affected.update(row[0] for row in conn.execute(
                    "SELECT expression_id FROM review_assignment WHERE review_id = ?", (value["target_id"],)))
        if row is not None:
            columns = ", ".join(row)
            placeholders = ", ".join("?" for _ in row)
            conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(row.values()))
    conn.executemany("""
        INSERT OR IGNORE INTO dirty_expression SELECT expression_id FROM expression WHERE expression_id = ?
    """, [(value,) for value in sorted(affected)])
    conn.execute("DELETE FROM dirty_expression WHERE expression_id NOT IN (SELECT expression_id FROM expression)")


def _read(path):
    if not path.exists():
        return []
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("version") != VERSION:
        raise ValueError("Unsupported decision journal version")
    entries = document["entries"]
    previous = None
    identifiers = set()
    for index, entry in enumerate(entries, 1):
        contents = {key: value for key, value in entry.items() if key != "entry_hash"}
        if (entry["entry_hash"] != digest(contents) or entry["sequence"] != index
                or entry["previous"] != previous or entry["operation_id"] in identifiers):
            raise ValueError(f"Invalid decision journal chain at sequence {index}")
        identifiers.add(entry["operation_id"])
        previous = entry["entry_hash"]
    return entries


@contextmanager
def _write_lock(path):
    with path.with_name(path.name + ".lock").open("a", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _persist(path, entries):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"version": VERSION, "entries": entries}, handle, ensure_ascii=False, sort_keys=True, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _materialize(conn, entry):
    plan = entry["plan"]
    if _state_hash(_snapshot(conn)) != plan["before_hash"]:
        raise ValueError("Catalog baseline differs from the reviewed decision")
    if _review_hashes(conn, plan["actions"]) != plan["review_hashes"]:
        raise ValueError("Tasting evidence changed since approval")
    _apply_changes(conn, plan["changes"])
    if _state_hash(_snapshot(conn)) != plan["after_hash"]:
        raise ValueError("Materialized catalog differs from the approved result")
    if conn.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Materialized catalog violates foreign keys")
    conn.execute("""
        INSERT INTO catalog_checkpoint VALUES (1, ?, ?, ?)
        ON CONFLICT (singleton) DO UPDATE SET sequence = excluded.sequence,
            entry_hash = excluded.entry_hash, state_hash = excluded.state_hash
    """, (entry["sequence"], entry["entry_hash"], plan["after_hash"]))


def _replay(conn, entries):
    checkpoint = conn.execute("SELECT * FROM catalog_checkpoint").fetchone()
    offset = checkpoint["sequence"] if checkpoint else 0
    if offset and (offset > len(entries) or entries[offset - 1]["entry_hash"] != checkpoint["entry_hash"]
                   or _state_hash(_snapshot(conn)) != checkpoint["state_hash"]):
        raise ValueError("Catalog checkpoint diverges from journal or contains unjournaled changes")
    for entry in entries[offset:]:
        _materialize(conn, entry)
    return len(entries) - offset


def replay_decisions(conn: sqlite3.Connection, path: Path) -> int:
    with transaction(conn):
        return _replay(conn, _read(path))


def _append(conn, path, entries, operation_id, reviewer, reason, plan, reversal_of=None):
    if not all(isinstance(value, str) and value.strip() for value in (operation_id, reviewer, reason)):
        raise ValueError("Operation ID, reviewer and reason are required")
    entry = {
        "sequence": len(entries) + 1, "previous": entries[-1]["entry_hash"] if entries else None,
        "operation_id": operation_id, "reviewer": reviewer, "reason": reason,
        "plan": plan, "reversal_of": reversal_of,
    }
    entry["entry_hash"] = digest(entry)
    _materialize(conn, entry)
    # Publish the journal first. A crash before SQLite commits is repaired by replay.
    _persist(path, [*entries, entry])
    return entry


def apply_decisions(conn, path, preview, *, operation_id, reviewer, reason):
    with _write_lock(path), transaction(conn):
        entries = _read(path)
        _replay(conn, entries)
        prior = next((entry for entry in entries if entry["operation_id"] == operation_id), None)
        if prior:
            if (prior["plan"] != preview or prior["reviewer"] != reviewer or prior["reason"] != reason
                    or prior["reversal_of"] is not None):
                raise ValueError("Operation ID already used for a different decision")
            return prior
        actual = _plan(conn, preview["actions"])
        if actual != preview:
            raise ValueError("Decision preview is stale or was edited")
        return _append(conn, path, entries, operation_id, reviewer, reason, actual)


def reverse_decision(conn, path, target_id, *, operation_id, reviewer, reason):
    with _write_lock(path), transaction(conn):
        entries = _read(path)
        _replay(conn, entries)
        prior = next((entry for entry in entries if entry["operation_id"] == operation_id), None)
        if prior:
            if (prior["reversal_of"], prior["reviewer"], prior["reason"]) != (target_id, reviewer, reason):
                raise ValueError("Operation ID already used for a different decision")
            return prior
        reversed_ids = {entry["reversal_of"] for entry in entries if entry["reversal_of"]}
        active = [entry for entry in entries if not entry["reversal_of"] and entry["operation_id"] not in reversed_ids]
        if not active or active[-1]["operation_id"] != target_id:
            raise ValueError("Reverse later catalog edits before reversing this batch")
        plan = active[-1]["plan"]
        inverse = {
            **plan, "before_hash": plan["after_hash"], "after_hash": plan["before_hash"],
            "changes": [{"table": change["table"], "before": change["after"], "after": change["before"]}
                        for change in plan["changes"]],
        }
        return _append(conn, path, entries, operation_id, reviewer, reason, inverse, reversal_of=target_id)
