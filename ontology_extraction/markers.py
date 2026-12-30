"""Pydantic ``Annotated`` markers for fixed-ontology decision fields."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping, Sequence


@dataclass(frozen=True)
class DecisionSpec:
    """Instructions and dependency constraints for one Decisions API field."""

    answer_type: str
    instructions: str
    choice_descriptions: Mapping[Enum | str, str] = field(default_factory=dict)
    depends_on: str | None = None
    allowed_by_parent: Mapping[Enum | str, Sequence[Enum | str]] = field(default_factory=dict)


class Decision:
    """Factory for use in ``typing.Annotated`` model-field metadata."""

    @staticmethod
    def choice(
        instructions: str,
        *,
        choice_descriptions: Mapping[Enum | str, str] | None = None,
        depends_on: str | None = None,
        allowed_by_parent: Mapping[Enum | str, Sequence[Enum | str]] | None = None,
    ) -> DecisionSpec:
        return DecisionSpec(
            answer_type="choice",
            instructions=instructions,
            choice_descriptions=choice_descriptions or {},
            depends_on=depends_on,
            allowed_by_parent=allowed_by_parent or {},
        )

    @staticmethod
    def predicate(instructions: str) -> DecisionSpec:
        return DecisionSpec(answer_type="predicate", instructions=instructions)
