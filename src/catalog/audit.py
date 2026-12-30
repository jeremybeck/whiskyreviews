"""Read-only inventory of an extraction run and its evidence."""
from collections import Counter, defaultdict
from hashlib import sha256

from ..corpus_pipeline import source_digest
from ..local_store import LocalStore, serialize
from ..multi_review_pipeline import VERSION
from ..shadow_pipeline import source_from_submission
from ..whiskey_tasting_ontology import ONTOLOGY_VERSION


def audit_run(store: LocalStore, run_id: str, expression_report: dict | None = None) -> dict:
    runs = [row for row in store.records("extraction_runs") if row.get("run_id") == run_id]
    if len(runs) != 1 or runs[0].get("schema_version") != VERSION:
        raise ValueError(f"Expected one {VERSION} run named {run_id!r}")
    run = runs[0]
    hashes = {"extraction_runs": sha256(serialize(run)).hexdigest()}
    counts = Counter()
    problems = defaultdict(list)

    def rows(collection):
        record_hashes = []
        for row in store.records(collection):
            record_hashes.append(sha256(serialize(row)).digest())
            yield row
        hashes[collection] = sha256(b"".join(sorted(record_hashes))).hexdigest()

    items = {}
    for row in rows("extraction_run_items"):
        if row.get("run_id") != run_id:
            counts["out_of_run_items"] += 1
            continue
        source_id = str(row["source_id"])
        if source_id in items:
            raise ValueError(f"Duplicate manifest item for {source_id}")
        items[source_id] = row

    source_hashes = {}
    signatures = {}
    for row in rows("submissions"):
        source_id = str(row["_id"])
        if source_id in items:
            source = source_from_submission(row)
            if source:
                source_hashes[source_id] = source_digest(source)
                signatures[source_id] = (row.get("submission_id"), source_hashes[source_id])
    post_ids = {row["post_extraction_id"] for row in items.values() if row.get("post_extraction_id")}
    posts = {}
    for row in rows("post_extractions"):
        if row["_id"] in post_ids:
            posts[row["_id"]] = row
        else:
            counts["out_of_run_extractions"] += 1

    valid_posts = set()
    for source_id, item in items.items():
        post_id = item.get("post_extraction_id")
        post = posts.get(post_id)
        if source_id not in source_hashes:
            problems["missing_source_text"].append(source_id)
        elif source_hashes[source_id] != item.get("source_hash"):
            problems["stale_source"].append(source_id)
        elif item["status"] not in {"complete", "no_reviews"}:
            continue
        elif post is None:
            problems["missing_extraction"].append(source_id)
        elif (post["status"] != "complete"
              or str(post.get("source_post_id")) != source_id
              or post.get("source_hash") != item["source_hash"]
              or any(post.get(key) != run[key] for key in ("model", "fingerprint", "schema_version"))):
            problems["incompatible_extraction"].append(source_id)
        else:
            valid_posts.add(post_id)

    units = {}
    attribution = Counter()
    for row in rows("review_units"):
        post_id = row["post_extraction_id"]
        if post_id not in post_ids:
            counts["out_of_run_units"] += 1
            continue
        unit_id = str(row["_id"])
        units[unit_id] = row
        attribution[row["attribution_status"]] += 1
        post = posts.get(post_id)
        if (post_id not in valid_posts or row.get("source_hash") != post["source_hash"]
                or row.get("source_post_id") != post["source_post_id"]):
            problems["stale_or_unlinked_units"].append(unit_id)

    remaining = {kind: set(units) for kind in ("identity", "evidence")}
    statuses = Counter()
    invalid_units = set(problems.get("stale_or_unlinked_units", ()))
    for kind, collection in (("identity", "review_unit_identities"), ("evidence", "review_unit_sensory_evidence")):
        seen = set()
        for row in rows(collection):
            unit_id = str(row["review_unit_id"])
            unit = units.get(unit_id)
            if unit is None:
                counts[f"out_of_run_{kind}_records"] += 1
                continue
            expected = {"source_post_id": unit["source_post_id"]}
            if kind == "evidence":
                expected.update(model=run["model"], fingerprint=run["fingerprint"],
                                ontology_version=ONTOLOGY_VERSION, source_hash=unit["source_hash"],
                                post_extraction_id=unit["post_extraction_id"])
            if unit_id in invalid_units or any(row.get(k) != v for k, v in expected.items()):
                problems[f"incompatible_{kind}"].append(str(row["_id"]))
                continue
            if unit_id in seen:
                problems[f"duplicate_{kind}"].append(unit_id)
            seen.add(unit_id)
            remaining[kind].discard(unit_id)
            if kind == "identity":
                statuses[row["status"]] += 1
        problems[f"missing_compatible_{kind}"].extend(remaining[kind])

    report = {
        "version": 1, "run_id": run_id, "model": run["model"], "fingerprint": run["fingerprint"],
        "schema_version": VERSION, "ontology_version": ONTOLOGY_VERSION,
        "collection_hashes": hashes, "source_hashes": source_hashes,
        "counts": {**counts, "run_items": len(items), "units": len(units), "valid_extractions": len(valid_posts)},
        "item_status": dict(Counter(row["status"] for row in items.values())),
        "unit_attribution": dict(attribution), "identity_record_status": dict(statuses),
        "problems": {key: sorted(ids) for key, ids in problems.items() if ids},
    }
    if expression_report is not None:
        if expression_report.get("run_id") != run_id:
            raise ValueError("Expression report belongs to a different run")
        contributions = 0
        distinct = set()
        missing = []
        for profile in expression_report["profiles"]:
            for unit_id in profile["review_unit_ids"]:
                contributions += 1
                unit = units.get(unit_id)
                signature = signatures.get(str(unit["source_post_id"])) if unit else None
                if signature and signature[0]:
                    distinct.add((profile["expression_id"], *signature))
                else:
                    missing.append(unit_id)
        report["expression_report"] = {
            "contributions": contributions, "distinct_expression_source_combinations": len(distinct),
            "missing_source_signatures": sorted(missing),
        }
    return report
