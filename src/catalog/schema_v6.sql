CREATE TABLE sensory_concept (
    ontology_version TEXT NOT NULL,
    concept_id TEXT NOT NULL,
    label TEXT NOT NULL,
    parent_id TEXT,
    aliases TEXT NOT NULL,
    definition TEXT NOT NULL,
    PRIMARY KEY (ontology_version, concept_id),
    FOREIGN KEY (ontology_version, parent_id) REFERENCES sensory_concept(ontology_version, concept_id)
);
CREATE TABLE sensory_mapping (
    source_version TEXT NOT NULL,
    source_concept_id TEXT NOT NULL,
    target_version TEXT NOT NULL,
    target_concept_id TEXT NOT NULL,
    PRIMARY KEY (source_version, source_concept_id, target_version),
    FOREIGN KEY (target_version, target_concept_id) REFERENCES sensory_concept(ontology_version, concept_id)
);
CREATE TABLE sensory_record (
    review_id TEXT PRIMARY KEY REFERENCES tasting_review(review_id),
    evidence_id TEXT NOT NULL UNIQUE REFERENCES staged_evidence(evidence_id),
    ontology_version TEXT NOT NULL,
    core_axes TEXT NOT NULL
);
CREATE TABLE sensory_phase (
    review_id TEXT NOT NULL REFERENCES sensory_record(review_id) ON DELETE CASCADE,
    phase TEXT NOT NULL CHECK (phase IN ('nose', 'palate', 'finish')),
    PRIMARY KEY (review_id, phase)
);
CREATE TABLE sensory_observation (
    review_id TEXT NOT NULL,
    observation_index INTEGER NOT NULL,
    phase TEXT NOT NULL,
    original_version TEXT NOT NULL,
    original_concept_id TEXT NOT NULL,
    ontology_version TEXT NOT NULL,
    concept_id TEXT NOT NULL,
    polarity TEXT CHECK (polarity IN ('positive', 'negative', 'uncertain')),
    intensity TEXT,
    phrase_start INTEGER,
    phrase_end INTEGER,
    PRIMARY KEY (review_id, observation_index),
    FOREIGN KEY (review_id, phase) REFERENCES sensory_phase(review_id, phase) ON DELETE CASCADE,
    FOREIGN KEY (ontology_version, concept_id) REFERENCES sensory_concept(ontology_version, concept_id),
    CHECK ((phrase_start IS NULL AND phrase_end IS NULL) OR
        (phrase_start IS NOT NULL AND phrase_end IS NOT NULL AND phrase_start >= 0 AND phrase_end > phrase_start))
);
CREATE TABLE sensory_rejection (
    review_id TEXT NOT NULL REFERENCES tasting_review(review_id),
    evidence_id TEXT REFERENCES staged_evidence(evidence_id),
    observation_index INTEGER NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY (review_id, observation_index, reason)
);
