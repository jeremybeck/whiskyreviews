"""Typed access to curated product identities and their aliases."""
from dataclasses import dataclass
import sqlite3
from typing import Literal

from .reviews import normalize_label

AgeStatus = Literal["stated", "nas", "unknown"]
ProducerRole = Literal["distiller", "bottler", "owner"]
Attribute = Literal["country", "region", "designation", "style", "grain", "maturation"]


@dataclass(frozen=True)
class Expression:
    expression_id: str
    display_name: str
    age_status: AgeStatus = "unknown"
    age_years: int | None = None
    is_blend: bool | None = None


@dataclass(frozen=True)
class Release:
    release_id: str
    expression_id: str
    display_name: str | None = None
    batch: str | None = None
    vintage_year: int | None = None
    bottling_year: int | None = None
    cask: str | None = None
    abv: float | None = None


@dataclass(frozen=True)
class Assignment:
    review_id: str
    expression_id: str
    release_id: str | None
    evidence: str


class ProductCatalog:
    """Read and write product records in the caller's SQLite transaction."""

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def add_producer(self, producer_id: str, display_name: str) -> None:
        self.connection.execute("INSERT INTO producer VALUES (?, ?)", (producer_id, display_name))

    def add_producer_alias(self, producer_id: str, alias: str) -> None:
        self.connection.execute("INSERT INTO producer_alias VALUES (?, ?, ?)",
                                (producer_id, alias, normalize_label(alias)))

    def add_expression(self, expression: Expression) -> None:
        self.connection.execute("INSERT INTO expression VALUES (?, ?, ?, ?, ?)", (
            expression.expression_id, expression.display_name, expression.age_status,
            expression.age_years, expression.is_blend,
        ))

    def get_expression(self, expression_id: str) -> Expression | None:
        row = self.connection.execute(
            "SELECT * FROM expression WHERE expression_id = ?", (expression_id,)
        ).fetchone()
        if row is None:
            return None
        blend = bool(row["is_blend"]) if row["is_blend"] is not None else None
        return Expression(row["expression_id"], row["display_name"], row["age_status"], row["age_years"], blend)

    def add_alias(self, expression_id: str, alias: str, producer_id: str | None = None) -> None:
        self.connection.execute("INSERT INTO expression_alias VALUES (?, ?, ?, ?)",
                                (expression_id, producer_id, alias, normalize_label(alias)))

    def lookup_alias(self, alias: str, producer_id: str | None = None) -> tuple[str, ...]:
        return tuple(row[0] for row in self.connection.execute("""
            SELECT DISTINCT expression_id FROM expression_alias
            WHERE alias_key = ? AND (? IS NULL OR scope_producer_id = ?)
            ORDER BY expression_id
        """, (normalize_label(alias), producer_id, producer_id)))

    def add_producer_role(self, expression_id: str, producer_id: str, role: ProducerRole) -> None:
        self.connection.execute("INSERT INTO expression_producer VALUES (?, ?, ?)", (expression_id, producer_id, role))

    def add_attribute(self, expression_id: str, attribute: Attribute, value: str, evidence: str) -> None:
        self.connection.execute("INSERT INTO catalog_attribute VALUES (?, ?, ?, ?)",
                                (expression_id, attribute, value, evidence))

    def add_release(self, release: Release) -> None:
        self.connection.execute("INSERT INTO whiskey_release VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
            release.release_id, release.expression_id, release.display_name, release.batch, release.vintage_year,
            release.bottling_year, release.cask, release.abv,
        ))

    def assign(self, assignment: Assignment) -> None:
        if self.connection.execute("SELECT 1 FROM review_redirect WHERE source_id = ?",
                                   (assignment.review_id,)).fetchone():
            raise ValueError("Use the active tasting ID for new assignments")
        self.connection.execute("""
            INSERT INTO review_assignment VALUES (?, ?, ?, ?)
            ON CONFLICT (review_id) DO UPDATE SET
                expression_id = excluded.expression_id,
                release_id = excluded.release_id,
                evidence = excluded.evidence
        """, (assignment.review_id, assignment.expression_id, assignment.release_id, assignment.evidence))

    def link_legacy(self, whiskey_id: str, expression_id: str, release_id: str | None) -> None:
        self.connection.execute("INSERT INTO legacy_whiskey_crosswalk VALUES (?, ?, ?)",
                                (whiskey_id, expression_id, release_id))
