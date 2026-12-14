"""Pydantic model inspection and subset-schema generation."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional, TypeVar, get_args, get_origin

from pydantic import BaseModel, create_model

from .markers import DecisionSpec


def decision_specs(model: type[BaseModel]) -> dict[str, DecisionSpec]:
    specs: dict[str, DecisionSpec] = {}
    for name, field in model.model_fields.items():
        markers = [metadata for metadata in field.metadata if isinstance(metadata, DecisionSpec)]
        if len(markers) > 1:
            raise ValueError(f"{model.__name__}.{name} has more than one Decision marker")
        if markers:
            specs[name] = markers[0]
    _validate_dependencies(model, specs)
    return specs


def enum_type(annotation: Any) -> type[Enum] | None:
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return annotation
    origin = get_origin(annotation)
    if origin is None:
        return None
    for argument in get_args(annotation):
        if argument is type(None):
            continue
        candidate = enum_type(argument)
        if candidate:
            return candidate
    return None


def is_bool(annotation: Any) -> bool:
    if annotation is bool:
        return True
    return any(argument is bool for argument in get_args(annotation))


def allows_none(annotation: Any) -> bool:
    return any(argument is type(None) for argument in get_args(annotation))


def subset_model(model: type[BaseModel], field_names: set[str], *, suffix: str) -> type[BaseModel] | None:
    if not field_names:
        return None
    fields = {
        name: (field.annotation, field)
        for name, field in model.model_fields.items()
        if name in field_names
    }
    return create_model(f"{model.__name__}{suffix}", **fields)


def enum_values(field_annotation: Any) -> list[Enum]:
    kind = enum_type(field_annotation)
    if kind is None:
        raise ValueError("Decision.choice fields must be typed as an Enum or Optional[Enum]")
    return list(kind)


def _normalise(value: Enum | str) -> str:
    return str(value.value) if isinstance(value, Enum) else str(value)


def allowed_values(spec: DecisionSpec, parent_value: Any) -> list[str]:
    target = _normalise(parent_value)
    for parent, children in spec.allowed_by_parent.items():
        if _normalise(parent) == target:
            return [_normalise(child) for child in children]
    return []


def _validate_dependencies(model: type[BaseModel], specs: dict[str, DecisionSpec]) -> None:
    for name, spec in specs.items():
        field = model.model_fields[name]
        if not allows_none(field.annotation):
            raise ValueError(
                f"{model.__name__}.{name}: decision fields must be nullable so unsupported evidence can become null"
            )
        if spec.answer_type == "choice":
            child_values = {str(member.value) for member in enum_values(field.annotation)}
        elif spec.answer_type == "predicate":
            if not is_bool(field.annotation):
                raise ValueError(f"{model.__name__}.{name}: Decision.predicate fields must be bool or Optional[bool]")
            if spec.depends_on:
                raise ValueError(f"{model.__name__}.{name}: predicates cannot declare dependencies")
        else:
            raise ValueError(f"{model.__name__}.{name}: unknown decision type {spec.answer_type!r}")
        if spec.depends_on:
            if spec.depends_on not in specs:
                raise ValueError(f"{model.__name__}.{name}: depends_on must name another decision field")
            if not spec.allowed_by_parent:
                raise ValueError(f"{model.__name__}.{name}: dependent choices require allowed_by_parent")
            parent_values = {
                str(member.value)
                for member in enum_values(model.model_fields[spec.depends_on].annotation)
            }
            for parent, children in spec.allowed_by_parent.items():
                parent_value = _normalise(parent)
                if parent_value not in parent_values:
                    raise ValueError(f"{model.__name__}.{name}: {parent_value!r} is not a parent enum value")
                invalid_children = {_normalise(child) for child in children} - child_values
                if invalid_children:
                    raise ValueError(f"{model.__name__}.{name}: invalid child enum values {sorted(invalid_children)}")
