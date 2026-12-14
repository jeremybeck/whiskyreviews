from src.tasting_evaluation import (
    build_report, compare_tasting_modes, markdown_examples_report, markdown_report,
    performance_summary, summarize_tasting_records,
)


def row(identifier, observations, *, families=None):
    profile = {
        "observations": [{"phase": phase, "concept_id": concept} for phase, concept in observations],
        "basic_tastes": ["sweet"], "body": "medium", "textures": [], "heat": None,
        "astringency": None, "finish_length": None, "balance": None, "complexity": None,
    }
    return {
        "source": {"uuid": identifier},
        "metadata": {
            "uuid": identifier, "tasting_profile": profile,
            "nose_tags": sorted({concept for phase, concept in observations if phase == "nose"}),
            "palette_tags": sorted({concept for phase, concept in observations if phase == "palate"}),
            "finish_tags": sorted({concept for phase, concept in observations if phase == "finish"}),
        },
        "decisions": {"tasting_families": families or {}},
        "structured_metrics": {"requests": 1, "input_tokens": 10, "output_tokens": 4},
        "decision_metrics": {},
    }


def test_summary_checks_hierarchy_specificity_other_and_projection():
    summary = summarize_tasting_records([row("one", [("nose", "fruity.citrus.lemon"), ("finish", "other.fruity")])])
    assert summary["hierarchy_consistency_rate"] == 1
    assert summary["legacy_projection_consistency_rate"] == 1
    assert summary["family_coverage"] == {"fruity": 2}
    assert summary["specificity_distribution"] == {"descriptor": 1, "other": 1}
    assert summary["other_rate"] == 0.5


def test_pair_comparison_and_audit_report():
    structured = [row("one", [("nose", "fruity.citrus.lemon")]), row("two", [("palate", "other.woody")])]
    hybrid = [
        row("one", [("nose", "fruity.citrus.lemon")]),
        row("two", [("palate", "woody.oak_wood.oak")], families={"woody": {"accepted": True, "confidence": 0.55}}),
    ]
    comparison = compare_tasting_modes(structured, hybrid)
    assert comparison["paired_reviews"] == 2
    assert comparison["exact_observation_agreement"] == 0.5
    report = build_report(structured, hybrid, {"run_id": "test", "ontology_version": "whiskey-tasting-v1"})
    assert report["human_audit_candidates"]["disagreements"] == ["two"]
    assert report["human_audit_candidates"]["other"] == ["two"]
    assert report["human_audit_candidates"]["low_probability_admitted"] == ["two"]
    assert "Whiskey Tasting Ontology Pilot" in markdown_report(report)


def test_global_other_has_no_family_and_does_not_break_comparison():
    structured = [row("one", [("nose", "other.unknown")])]
    hybrid = [row("one", [])]
    comparison = compare_tasting_modes(structured, hybrid)
    assert comparison["paired_reviews"] == 1
    assert comparison["exact_family_agreement"] == 1.0
    assert comparison["exact_observation_agreement"] == 0.0


def test_examples_report_shows_source_probabilities_and_mode_differences():
    structured = [row("one", [("nose", "fruity.citrus.lemon")])]
    hybrid = [row("one", [("palate", "woody.oak_wood.oak")], families={
        "fruity": {"raw_value": 0.4, "accepted": False},
        "woody": {"raw_value": 0.8, "accepted": True},
    })]
    structured[0]["source"]["title"] = "Example Dram"
    structured[0]["source"]["review_text"] = "Lemon on the nose and oak on the palate."
    hybrid[0]["source"].update(structured[0]["source"])
    rendered = markdown_examples_report(structured, hybrid, run_id="example-run", maximum=1)
    assert "Example Dram" in rendered
    assert "| Woody | 0.800 | Yes |" in rendered
    assert "Structured only" in rendered
    assert "Hybrid only" in rendered


def test_performance_summary_separates_decision_and_generation_stages():
    structured = [row("one", [])]
    structured[0]["structured_metrics"]["walltime_ms"] = 2000
    hybrid = [row("one", [], families={})]
    hybrid[0]["decision_metrics"] = {"walltime_ms": 300}
    hybrid[0]["structured_metrics"]["walltime_ms"] = 1500
    hybrid[0]["decisions"].update({
        "whiskey_type": {"latency_ms": 200},
        "distillery_region": {"answer_type": "choice", "latency_ms": 100},
    })
    summary = performance_summary(structured, hybrid)
    assert summary["structured_baseline"]["mean_ms"] == 2000
    assert summary["hybrid_initial_decisions"]["mean_ms"] == 200
    assert summary["hybrid_conditional_region_decisions"]["mean_ms"] == 100
    assert summary["hybrid_end_to_end"]["mean_ms"] == 1800
