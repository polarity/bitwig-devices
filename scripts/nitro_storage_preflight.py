"""Match serialized Nitro atoms to the original sources declared by a workspace."""
from pathlib import Path
import sys

import document_lints

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from devices.common.nitro_storage import source_payload


def match_embedded_sources(document: dict, paths: dict[str, Path]) -> tuple[dict[int, str], list[str]]:
    """Allow repeated source instances and stock code paths, and require every declared source."""
    expected = {}
    for relative, path in paths.items():
        try:
            payload = source_payload(path)
        except (OSError, ValueError) as error:
            return {}, [str(error)]
        if payload in expected:
            return {}, [f"{relative} and {expected[payload]} have identical embedded source bytes."]
        expected[payload] = relative

    if not expected:
        return {}, ["Embedded source storage requires at least one declared Nitro source."]

    value = document_lints._value
    matches = {}
    errors = []
    for index, atom in enumerate(document_lints.owned_objects(document["body"]), 1):
        if atom.get("class_id") != document_lints.NITRO_CLASS:
            continue
        path_flag = value(atom, "#11360")
        path = value(atom, "#11357", "")
        storage = value(atom, "#10421", [])
        if path_flag is True and path and not storage:
            continue
        if path_flag is not False or path or value(atom, "#14616") is not False:
            errors.append(f"Nitro object {index} must use embedded source text or a stock code path.")
            continue
        relative = expected.get(bytes(storage))
        if relative is None:
            errors.append(f"Nitro object {index} does not contain the zero prefix and exact declared UTF-8 source.")
        else:
            matches[id(atom)] = relative
    for missing in sorted(paths.keys() - matches.values()):
        errors.append(f"{missing} is declared but absent from embedded Nitro storage.")
    return matches, errors
