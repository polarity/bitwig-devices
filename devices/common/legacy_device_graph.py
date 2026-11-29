"""Shared constructors and validators for reviewed legacy device graphs."""

from __future__ import annotations

from typing import Any

from .legacy_document import walk_objects, walk_values


CONNECTION_CLASS = "float_core.inport_connection(105)"
NITRO_PORT_INFO_CLASS = "nitro.nitro_port_info(2428)"
NITRO_COMPRESSED_MASK = 0xFFFFFF


class ObjectIds:
    """Allocate graph object IDs after an existing object table."""

    def __init__(self, start: int) -> None:
        self._next = start

    def take(self) -> int:
        value = self._next
        self._next += 1
        return value


def one_object(value: Any, class_name: str) -> dict[str, Any]:
    """Return the sole object of a class or fail closed."""
    matches = [item for item in walk_objects(value) if item["class"] == class_name]
    if len(matches) != 1:
        raise ValueError(f"expected one {class_name}, found {len(matches)}")
    return matches[0]


def component_settings(
    ids: ObjectIds,
    *,
    x: int,
    y: int,
    connections: list[dict[str, Any]] | None = None,
    is_polyphonic: bool = False,
) -> dict[str, Any]:
    """Create the common legacy component settings object."""
    return {
        "class": "float_core.component_settings(236)",
        "object_id": ids.take(),
        "data": {
            "desktop_settings(612)": {
                "class": "float_core.desktop_settings(17)",
                "object_id": ids.take(),
                "data": {
                    "x(17)": x,
                    "y(18)": y,
                    "color(19)": {"type": "color", "data": [0.5, 0.5, 0.5]},
                },
            },
            "inport_connections(614)": connections or [],
            "is_polyphonic(615)": is_polyphonic,
        },
    }


def connection(
    ids: ObjectIds,
    source: dict[str, Any] | None,
    outport_index: int,
) -> dict[str, Any]:
    """Create one high-quality legacy graph connection."""
    return {
        "class": CONNECTION_CLASS,
        "object_id": ids.take(),
        "data": {
            "source_component(248)": source,
            "outport_index(249)": outport_index,
            "high_quality(1943)": True,
            "unconnected_value(6443)": 0.0,
        },
    }


def renumber_objects_in_stream_order(contents: dict[str, Any]) -> dict[int, int]:
    """Make object IDs match the legacy reader's depth-first object table."""
    objects = list(walk_objects(contents))
    old_ids = [item["object_id"] for item in objects]
    if len(old_ids) != len(set(old_ids)):
        raise ValueError("cannot renumber a graph with duplicate object IDs")

    mapping = {old_id: new_id for new_id, old_id in enumerate(old_ids, start=1)}
    for item in objects:
        item["object_id"] = mapping[item["object_id"]]
    for item in walk_values(contents):
        if isinstance(item, dict) and set(item) == {"object_ref"}:
            old_reference = item["object_ref"]
            if old_reference not in mapping:
                raise ValueError(f"cannot renumber missing object reference {old_reference}")
            item["object_ref"] = mapping[old_reference]

    observed = [item["object_id"] for item in walk_objects(contents)]
    expected = list(range(1, len(objects) + 1))
    if observed != expected:
        raise AssertionError("legacy graph object table is not stream-sequential")
    return mapping


def validate_no_forward_object_references(value: Any) -> None:
    """Reject references that precede their object definition in stream order."""
    seen: set[int] = set()

    def visit(item: Any, path: str) -> None:
        if isinstance(item, dict):
            if set(item) == {"object_ref"}:
                reference = item["object_ref"]
                if reference not in seen:
                    raise ValueError(
                        f"forward object reference {reference} at {path} "
                        f"after {len(seen)} definitions"
                    )
                return
            object_id = item.get("object_id")
            if isinstance(object_id, int):
                if object_id in seen:
                    return
                seen.add(object_id)
            for key, nested in item.items():
                if key != "object_id":
                    visit(nested, f"{path}/{key}")
        elif isinstance(item, list):
            for index, nested in enumerate(item):
                visit(nested, f"{path}[{index}]")

    visit(value, "")


def nitro_port_info(
    ids: ObjectIds,
    *,
    name: str,
    channel_count: int,
    index: int,
    kind: int,
    is_input: bool,
    is_double_precision: bool = False,
    event_size: int = 0,
    event_type: str = "",
) -> dict[str, Any]:
    """Create one Bitwig 6.1 Nitro compiler port descriptor."""
    return {
        "class": NITRO_PORT_INFO_CLASS,
        "object_id": ids.take(),
        "data": {
            "name(8557)": name,
            "desc(8558)": "",
            "channel_count(8559)": channel_count,
            "index(8560)": index,
            "kind(8561)": kind,
            "is_input(8562)": is_input,
            "is_double_precision(10071)": is_double_precision,
            "is_compressed_mask(8563)": NITRO_COMPRESSED_MASK,
            "is_compressable(8564)": False,
            "event_size(8565)": event_size,
            "event_type(8566)": event_type,
        },
    }
