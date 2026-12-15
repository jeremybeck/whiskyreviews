import pytest

from src.catalog.audit import audit_run


def test_comparison_audit_is_read_only_and_order_independent(comparison_store, monkeypatch):
    store = comparison_store.store
    before = {path: path.read_bytes() for path in store.root.rglob("*.json")}
    result = audit_run(store, comparison_store.run_id)
    assert result["counts"]["run_items"] == 3
    assert result["counts"]["units"] == 7
    assert result["problems"] == {"incompatible_evidence": ["stale-evidence"]}
    records = store.records
    monkeypatch.setattr(store, "records", lambda collection: reversed(list(records(collection))))
    assert audit_run(store, comparison_store.run_id) == result
    assert {path: path.read_bytes() for path in store.root.rglob("*.json")} == before


def test_missing_run_and_stale_source(comparison_store):
    store = comparison_store.store
    with pytest.raises(ValueError, match="Expected one"):
        audit_run(store, "missing")
    row = store.get("submissions", "archive-3")
    store.put("submissions", {**row, "first_comment": "Edited tasting"})
    store.put("extraction_run_items", {
        "_id": "other", "source_id": "archive-3", "run_id": "other", "status": "complete",
    })
    result = audit_run(store, comparison_store.run_id)
    assert result["counts"]["out_of_run_items"] == 1
    assert result["problems"]["stale_source"] == ["archive-3"]
    assert result["problems"]["stale_or_unlinked_units"] == ["extraction-3-0"]
def test_precision_gate_requires_identified_independent_audit():
    import pytest
    from src.catalog.quality import _precision

    sample = [{"review_id": "one"}, {"review_id": "two"}]
    labels = {"one": True, "two": True}
    sample_hash = _precision(sample, {})["sample_hash"]
    assert _precision(sample, labels)["target_met"] is None
    assert _precision(sample, {"labels": labels, "independent": True, "reviewer": "Reviewer", "sample_hash": sample_hash})["target_met"] is True
    assert _precision(sample, {"labels": {"one": True}, "independent": True, "reviewer": "Reviewer", "sample_hash": sample_hash})["target_met"] is None
    with pytest.raises(ValueError, match="named reviewer"):
        _precision(sample, {"labels": labels, "independent": True})
    with pytest.raises(ValueError, match="sample hash"):
        _precision([{"review_id": "one", "expression_id": "changed"}, sample[1]],
                   {"labels": labels, "independent": True, "reviewer": "Reviewer", "sample_hash": sample_hash})
