"""Aggregate independent review, rating and sensory contributions by expression."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
import sqlite3
from statistics import mean, median

from ..durable_identity import digest
from .database import transaction
from .ratings import RATING_RULE_VERSION

PROFILE_RULE_VERSION = "expression-profile-v3"



@dataclass
class Profile:
    reviews: set[str] = field(default_factory=set)
    reviewers: set[str] = field(default_factory=set)
    sensory_reviews: set[str] = field(default_factory=set)
    ratings: list[float] = field(default_factory=list)
    phases: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    version_phases: dict[tuple[str, str], set[str]] = field(default_factory=lambda: defaultdict(set))
    axes: Counter = field(default_factory=Counter)
    direct: dict[tuple[str, str, str], set[str]] = field(default_factory=lambda: defaultdict(set))
    rolled: dict[tuple[str, str, str], set[str]] = field(default_factory=lambda: defaultdict(set))
    input_rows: list[str] = field(default_factory=list)
    assignments: list[str] = field(default_factory=list)
    taxonomy_hash: str = ""

    def source(self, kind: str, row) -> None:
        self.input_rows.append(digest([kind, dict(row)]))

    def export(self) -> dict:
        scores = sorted(self.ratings)
        counts = []
        for (version, phase, concept), reviews in sorted(self.rolled.items()):
            direct = len(self.direct.get((version, phase, concept), ()))
            phase_reviews = len(self.version_phases[(version, phase)])
            counts.append({
                "ontology_version": version, "phase": phase, "concept_id": concept,
                "direct_count": direct, "review_count": len(reviews), "phase_review_count": phase_reviews,
                "direct_rate": direct / phase_reviews, "mention_rate": len(reviews) / phase_reviews,
                # Keep the phase-specific numerator but include every assigned review,
                # including those that do not describe this phase, in the denominator.
                "overall_rate": len(reviews) / len(self.reviews),
            })
        return {
            "review_count": len(self.reviews), "distinct_reviewers": len(self.reviewers),
            "sensory_review_count": len(self.sensory_reviews), "axes_coverage": dict(sorted(self.axes.items())),
            "phase_review_counts": {phase: len(ids) for phase, ids in sorted(self.phases.items())},
            "rating_count": len(scores), "rating_mean": mean(scores) if scores else None,
            "rating_median": median(scores) if scores else None,
            "rating_distribution": [[score, count] for score, count in sorted(Counter(scores).items())],
            "concept_counts": counts,
            "provenance": {
                "input_hash": digest(sorted(self.input_rows)),
                "assignment_hash": digest(sorted(self.assignments)),
                "taxonomy_hash": self.taxonomy_hash,
                "rule_hash": digest([PROFILE_RULE_VERSION, RATING_RULE_VERSION]),
                "profile_rule_version": PROFILE_RULE_VERSION,
            },
        }


def _collect(conn, run_id):
    taxonomy = {
        table: sorted(digest(dict(row)) for row in conn.execute(f"SELECT * FROM {table}"))
        for table in ("sensory_concept", "sensory_mapping")
    }
    taxonomy_hash = digest(taxonomy)
    profiles = defaultdict(lambda: Profile(taxonomy_hash=taxonomy_hash))
    grouped = {}
    for row in conn.execute("""
        SELECT a.expression_id, a.release_id, a.evidence, r.review_id, r.reviewer,
               r.selected_unit_id, r.matching_version, c.revision_hash
        FROM active_tasting r JOIN review_assignment a USING (review_id)
        JOIN source_content c USING (content_id)
        WHERE r.run_id = ?
    """, (run_id,)):
        profile = profiles[row["expression_id"]]
        profile.reviews.add(row["review_id"])
        profile.assignments.append(digest([row[key] for key in ("review_id", "expression_id", "release_id", "evidence")]))
        profile.source("review", {key: row[key] for key in
                                 ("review_id", "reviewer", "selected_unit_id", "matching_version", "revision_hash")})
        if row["reviewer"]:
            profile.reviewers.add(row["reviewer"])
        grouped[row["review_id"]] = profile
    for row in conn.execute("""
        SELECT q.* FROM rating_claim q JOIN review_assignment a USING (review_id)
        WHERE q.run_id = ? AND q.status = 'accepted'
    """, (run_id,)):
        if row["review_id"] in grouped:
            profile = grouped[row["review_id"]]
            profile.ratings.append(row["normalized_score"])
            profile.source("rating", row)
    for row in conn.execute("""
        SELECT s.* FROM sensory_record s JOIN active_tasting r USING (review_id)
        JOIN review_assignment a USING (review_id)
        WHERE r.run_id = ?
    """, (run_id,)):
        if row["review_id"] in grouped:
            profile = grouped[row["review_id"]]
            profile.sensory_reviews.add(row["review_id"])
            profile.source("sensory_record", row)
            profile.axes.update(key for key, value in json.loads(row["core_axes"]).items()
                                if value is not None and value != [] and value != "")
    for row in conn.execute("""
        SELECT p.review_id, p.phase, s.ontology_version
        FROM sensory_phase p JOIN sensory_record s USING (review_id)
        JOIN active_tasting r USING (review_id) JOIN review_assignment a USING (review_id)
        WHERE r.run_id = ?
    """, (run_id,)):
        if row["review_id"] in grouped:
            profile = grouped[row["review_id"]]
            profile.phases[row["phase"]].add(row["review_id"])
            profile.version_phases[row["ontology_version"], row["phase"]].add(row["review_id"])
            profile.source("sensory_phase", row)
    parents = {(r[0], r[1]): r[2] for r in conn.execute(
        "SELECT ontology_version, concept_id, parent_id FROM sensory_concept"
    )}
    for row in conn.execute("""
        SELECT o.* FROM sensory_observation o JOIN active_tasting r USING (review_id)
        JOIN review_assignment a USING (review_id)
        WHERE r.run_id = ?
    """, (run_id,)):
        if row["review_id"] not in grouped:
            continue
        profile = grouped[row["review_id"]]
        profile.source("observation", row)
        if row["polarity"] not in (None, "positive"):
            continue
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
