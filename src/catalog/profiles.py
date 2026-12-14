"""Aggregate independent review, rating and sensory contributions by expression."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
import sqlite3
from statistics import mean, median

from .database import transaction


@dataclass
class Profile:
    reviews: set[str] = field(default_factory=set)
    reviewers: set[str] = field(default_factory=set)
    sensory_reviews: set[str] = field(default_factory=set)
    ratings: list[float] = field(default_factory=list)
    phases: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    axes: Counter = field(default_factory=Counter)
    direct: dict[tuple[str, str, str], set[str]] = field(default_factory=lambda: defaultdict(set))
    rolled: dict[tuple[str, str, str], set[str]] = field(default_factory=lambda: defaultdict(set))

    def export(self) -> dict:
        scores = sorted(self.ratings)
        counts = []
        for (version, phase, concept), reviews in sorted(self.rolled.items()):
            counts.append({
                "ontology_version": version, "phase": phase, "concept_id": concept,
                "direct_count": len(self.direct.get((version, phase, concept), ())),
                "review_count": len(reviews), "phase_review_count": len(self.phases[phase]),
            })
        return {
            "review_count": len(self.reviews), "distinct_reviewers": len(self.reviewers),
            "sensory_review_count": len(self.sensory_reviews), "axes_coverage": dict(sorted(self.axes.items())),
            "phase_review_counts": {phase: len(ids) for phase, ids in sorted(self.phases.items())},
            "rating_count": len(scores), "rating_mean": mean(scores) if scores else None,
            "rating_median": median(scores) if scores else None,
            "rating_distribution": [[score, count] for score, count in sorted(Counter(scores).items())],
            "concept_counts": counts,
        }


def _collect(conn, run_id):
    profiles = defaultdict(Profile)
    grouped = {}
    for row in conn.execute("""
        SELECT a.expression_id, r.review_id, r.reviewer
        FROM tasting_review r JOIN review_assignment a USING (review_id)
        WHERE r.run_id = ?
    """, (run_id,)):
        profile = profiles[row["expression_id"]]
        profile.reviews.add(row["review_id"])
        if row["reviewer"]:
            profile.reviewers.add(row["reviewer"])
        grouped[row["review_id"]] = profile
    for row in conn.execute("""
        SELECT review_id, normalized_score FROM rating_claim WHERE run_id = ? AND status = 'accepted'
    """, (run_id,)):
        if row["review_id"] in grouped:
            grouped[row["review_id"]].ratings.append(row["normalized_score"])
    for row in conn.execute("""
        SELECT s.review_id, s.core_axes FROM sensory_record s JOIN tasting_review r USING (review_id)
        WHERE r.run_id = ?
    """, (run_id,)):
        if row["review_id"] in grouped:
            profile = grouped[row["review_id"]]
            profile.sensory_reviews.add(row["review_id"])
            profile.axes.update(key for key, value in json.loads(row["core_axes"]).items()
                                if value is not None and value != [] and value != "")
    for row in conn.execute("""
        SELECT p.review_id, p.phase FROM sensory_phase p JOIN tasting_review r USING (review_id)
        WHERE r.run_id = ?
    """, (run_id,)):
        if row["review_id"] in grouped:
            grouped[row["review_id"]].phases[row["phase"]].add(row["review_id"])
    parents = {(r[0], r[1]): r[2] for r in conn.execute(
        "SELECT ontology_version, concept_id, parent_id FROM sensory_concept"
    )}
    for row in conn.execute("""
        SELECT o.review_id, o.ontology_version, o.phase, o.concept_id
        FROM sensory_observation o JOIN tasting_review r USING (review_id)
        WHERE r.run_id = ? AND (o.polarity IS NULL OR o.polarity = 'positive')
    """, (run_id,)):
        if row["review_id"] not in grouped:
            continue
        profile = grouped[row["review_id"]]
        phase, version, concept = row["phase"], row["ontology_version"], row["concept_id"]
        profile.direct[version, phase, concept].add(row["review_id"])
        visited = set()
        while concept:
            if concept in visited:
                raise ValueError("Sensory parent cycle during aggregation")
            visited.add(concept)
            profile.rolled[version, phase, concept].add(row["review_id"])
            concept = parents[version, concept]
    return profiles


def rebuild_profiles(conn: sqlite3.Connection, run_id: str) -> int:
    with transaction(conn):
        if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
            raise ValueError(f"Unknown staged run {run_id!r}")
        profiles = _collect(conn, run_id)
        conn.execute("DELETE FROM expression_profile WHERE run_id = ?", (run_id,))
        conn.executemany("INSERT INTO expression_profile VALUES (?, ?, ?)", [
            (run_id, expression_id, json.dumps(profile.export(), sort_keys=True))
            for expression_id, profile in sorted(profiles.items())
        ])
        # Invalidation applies across runs. Clear a dirty marker only when there
        # is no profile from another run that still needs rebuilding.
        conn.execute("""
            DELETE FROM dirty_expression WHERE NOT EXISTS (
                SELECT 1 FROM expression_profile p
                WHERE p.expression_id = dirty_expression.expression_id AND p.run_id <> ?
            )
        """, (run_id,))
        return len(profiles)
