import json
from types import SimpleNamespace

from src.decision_cache import cache_options, compact_specs, shared_context
from src.durable_sensory import _call
from src.tasting_cost_comparison import detail_questions, screening_questions


def test_context_is_stable_and_cache_key_excludes_review():
    first, second = cache_options("Review A", "gpt-6-luna"), cache_options("Review B", "gpt-6-luna")
    assert first["input"][0] == second["input"][0]
    assert first["extra_body"] == second["extra_body"]
    assert first["input"][1] != second["input"][1]
    assert "Review A" not in shared_context()
    assert "fruity.citrus.lemon" in shared_context()
    assert first["extra_body"]["prompt_cache_options"] == {"mode": "explicit", "ttl": "30m"}
    assert len(first["extra_body"]["prompt_cache_key"]) <= 64
    assert all("prompt_cache_breakpoint" in message["content"][0] for message in first["input"])
    off = cache_options("Review A", "gpt-6-luna", enabled=False)
    assert all("prompt_cache_breakpoint" not in message["content"][0] for message in off["input"])


def test_compaction_preserves_targets_choices_and_reduces_question_text():
    specs = screening_questions() + detail_questions({("fruity", "nose"), ("woody", "palate")}, "gpt-6-luna")
    compact = compact_specs(specs)
    assert len(compact) == len(specs)
    assert sum(len(s["question"]["instructions"]) for s in compact) < sum(len(s["question"]["instructions"]) for s in specs)
    for original, short in zip(specs, compact):
        assert original["question"]["name"] == short["question"]["name"]
        assert original["question"].get("choices") == short["question"].get("choices")
        assert original.get("concept_id") == short.get("concept_id")
        assert original.get("phase") == short.get("phase")


def test_ontology_change_invalidates_cache_partition(monkeypatch):
    import src.decision_cache as cache
    before = cache.cache_options("Review", "gpt-6-luna")["extra_body"]["prompt_cache_key"]
    original = cache.shared_context()
    monkeypatch.setattr(cache, "shared_context", lambda: original + " Changed definition.")
    after = cache.cache_options("Review", "gpt-6-luna")["extra_body"]["prompt_cache_key"]
    assert before != after


def test_installed_sdk_serializes_cache_controls_and_preserves_raw_usage():
    import httpx
    from openai import OpenAI

    captured = []
    def handler(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={"model": "gpt-6-luna", "answers": [],
            "usage": {"input_tokens": 3000, "input_tokens_details": {"cached_tokens": 1000, "cache_write_tokens": 500}}})
    client = OpenAI(api_key="test-not-real", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    response, _, attempts = _call(client, "gpt-6-luna", "Review A", compact_specs(screening_questions()),
                                  request_options=cache_options("Review A", "gpt-6-luna"))
    assert response is not None
    assert captured[0]["input"][0]["content"][0]["prompt_cache_breakpoint"] == {"mode": "explicit"}
    assert captured[0]["prompt_cache_options"]["mode"] == "explicit"
    assert attempts[0]["raw_usage"]["input_tokens"] == 3000
    assert abs(attempts[0]["estimated_cost_usd"] - .0002225) < 1e-10
