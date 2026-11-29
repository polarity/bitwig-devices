"""Narrow parser and serializer for the reviewed plaintext Bitwig container.

This module intentionally supports only the human-readable ``BtWg00010001``
document shape used by the locally reviewed DISPERSER template. It is not a
general Bitwig document implementation.
"""

from __future__ import annotations

import io
import json
import token
import tokenize
from dataclasses import dataclass, field
from typing import Any, Iterator


HEADER_PREFIX = "BtWg00010001"


@dataclass(frozen=True)
class LegacyDocument:
    """The fixed header and two top-level objects of a plaintext document."""

    header: str
    metadata: dict[str, Any]
    contents: dict[str, Any]
    _source_payload: bytes | None = field(default=None, repr=False, compare=False)
    _source_canonical: bytes | None = field(default=None, repr=False, compare=False)


def _top_level_object_texts(text: str, start: int) -> list[str]:
    """Return top-level object slices while respecting quoted strings."""
    objects: list[str] = []
    depth = 0
    object_start: int | None = None
    in_string = False
    escaped = False

    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char == "{":
            if depth == 0:
                object_start = index
            depth += 1
        elif char == "}":
            if depth == 0:
                raise ValueError("unbalanced closing brace in legacy document")
            depth -= 1
            if depth == 0:
                if object_start is None:
                    raise AssertionError("missing top-level object start")
                objects.append(text[object_start : index + 1])
                object_start = None

    if in_string or depth != 0:
        raise ValueError("unterminated string or object in legacy document")
    return objects


def _normalize_lazy_json(text: str) -> str:
    """Quote the small set of bare JSON identifiers used by legacy files."""
    result: list[tuple[int, str]] = []
    reader = io.StringIO(text).readline
    for token_info in tokenize.generate_tokens(reader):
        token_id, value = token_info.type, token_info.string
        if token_id == token.NAME:
            if value == "true":
                token_id, value = token.NAME, "true"
            elif value == "false":
                token_id, value = token.NAME, "false"
            elif value == "null":
                token_id, value = token.NAME, "null"
            else:
                token_id, value = token.STRING, json.dumps(value)
        result.append((token_id, value))
    return tokenize.untokenize(result)


def parse_legacy_document(payload: bytes) -> LegacyDocument:
    """Parse the reviewed plaintext container without discarding field IDs."""
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("legacy document is not UTF-8 plaintext") from error

    object_start = text.find("{")
    if object_start < 0:
        raise ValueError("legacy document contains no top-level objects")
    header = text[:object_start]
    if not header.startswith(HEADER_PREFIX):
        raise ValueError(f"unsupported legacy header: {header!r}")

    object_texts = _top_level_object_texts(text, object_start)
    if len(object_texts) != 2:
        raise ValueError(f"expected two top-level objects, found {len(object_texts)}")
    objects = [json.loads(_normalize_lazy_json(value)) for value in object_texts]
    metadata, contents = objects
    if metadata.get("class") != "meta":
        raise ValueError("first top-level object is not metadata")
    if contents.get("class") != "float_core.device_contents(151)":
        raise ValueError("second top-level object is not the expected device graph")
    document = LegacyDocument(header, metadata, contents)
    return LegacyDocument(header, metadata, contents, payload, _serialize_canonical(document))


def serialize_legacy_document(document: LegacyDocument) -> bytes:
    """Preserve unchanged input bytes; serialize edits as deterministic strict JSON."""
    canonical = _serialize_canonical(document)
    if document._source_payload is not None and canonical == document._source_canonical:
        return document._source_payload
    return canonical


def _serialize_canonical(document: LegacyDocument) -> bytes:
    text = (
        document.header
        + json.dumps(document.metadata, indent=2, ensure_ascii=True)
        + "\n"
        + json.dumps(document.contents, indent=2, ensure_ascii=True)
        + "\n"
    )
    return text.encode("utf-8")


def walk_values(value: Any) -> Iterator[Any]:
    """Yield every nested value in document order."""
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from walk_values(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_values(child)


def walk_objects(value: Any) -> Iterator[dict[str, Any]]:
    """Yield every serialized object carrying class, object ID, and data."""
    for candidate in walk_values(value):
        if (
            isinstance(candidate, dict)
            and isinstance(candidate.get("class"), str)
            and isinstance(candidate.get("object_id"), int)
            and isinstance(candidate.get("data"), dict)
        ):
            yield candidate


def objects_by_class(value: Any, class_name: str) -> list[dict[str, Any]]:
    """Return all objects whose numbered class name matches exactly."""
    return [item for item in walk_objects(value) if item["class"] == class_name]


def maximum_object_id(value: Any) -> int:
    """Return the greatest explicit object ID in a graph."""
    ids = [item["object_id"] for item in walk_objects(value)]
    if not ids:
        raise ValueError("legacy graph contains no object IDs")
    return max(ids)


def validate_object_references(value: Any) -> None:
    """Reject duplicate IDs and references to objects that do not exist."""
    objects = list(walk_objects(value))
    ids = [item["object_id"] for item in objects]
    if len(ids) != len(set(ids)):
        raise ValueError("legacy graph contains duplicate object IDs")

    references = [
        item["object_ref"]
        for item in walk_values(value)
        if isinstance(item, dict) and set(item) == {"object_ref"}
    ]
    missing = sorted(set(references) - set(ids))
    if missing:
        raise ValueError(f"legacy graph contains missing object references: {missing}")
