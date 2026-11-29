"""Inline Nitro source storage used by Bitwig device documents."""
from pathlib import Path


def source_payload(path: Path) -> bytes:
    """Encode UTF-8 source with stable LF line endings across checkouts."""
    source = path.read_text(encoding="utf-8")
    if not source.strip() or "\0" in source or source.startswith("\ufeff"):
        raise ValueError(f"{path}: expected nonempty UTF-8 Nitro without a BOM or NUL")
    return b"\0" + source.encode("utf-8")


def source_fields(path: Path) -> dict:
    return {
        "code_storage#10421": {"type": "ByteArray", "value": list(source_payload(path))},
        "is_code_storage_binary_ast#14616": {"type": "Bool", "value": False},
        "use_code_path#11360": {"type": "Bool", "value": False},
        "code_path#11357": {"type": "String", "value": ""},
    }
