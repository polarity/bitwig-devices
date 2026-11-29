"""Verify Orbit's build-local deterministic Rings oracle vectors."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess

RINGS_COMMIT = "08460a69a7e1f7a81c5a2abcc7189c9a6b7208d4"
STMLIB_COMMIT = "e3bd7c9cc00e4364166f9905c0509b6ffd0535ec"
RESOURCES_SHA256 = "8520ad2ad382a601f0a5e2383d689848411b688faab05ad98c2cf435cb783c88"
FRAMES = 96000


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_head(path: Path) -> str:
    return subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()


def verify(source_root: Path, vectors: Path) -> dict:
    if git_head(source_root) != RINGS_COMMIT or git_head(source_root / "stmlib") != STMLIB_COMMIT:
        raise RuntimeError("Rings or stmlib checkout is not at the pinned commit")
    resources = source_root / "rings/resources.cc"
    if digest(resources) != RESOURCES_SHA256:
        raise RuntimeError("Rings lookup-table source hash changed")
    expected = {
        f"{model}_p{voices}_{stimulus}.f32"
        for model in ("modal", "sympathetic", "nonlinear")
        for voices in (1, 2, 4)
        for stimulus in ("impulse", "strike")
    }
    actual = {path.name for path in vectors.glob("*.f32")}
    if actual != expected:
        raise RuntimeError(f"oracle vector set changed: missing={expected-actual}, extra={actual-expected}")
    entries = []
    for path in sorted(vectors.glob("*.f32")):
        payload = path.read_bytes()
        if len(payload) != FRAMES * 2 * 4:
            raise RuntimeError(f"unexpected vector size: {path}")
        peak = 0.0
        square_sum = 0.0
        for (value,) in struct.iter_unpack("<f", payload):
            if not math.isfinite(value):
                raise RuntimeError(f"non-finite sample in {path}")
            peak = max(peak, abs(value))
            square_sum += value * value
        entries.append({
            "name": path.name,
            "sha256": hashlib.sha256(payload).hexdigest(),
            "frames": FRAMES,
            "peak": peak,
            "rms": math.sqrt(square_sum / (FRAMES * 2)),
        })
    return {
        "schema": 1,
        "sampleRate": 48000,
        "channels": ["Odd", "Even"],
        "ringsCommit": RINGS_COMMIT,
        "stmlibCommit": STMLIB_COMMIT,
        "resourcesSha256": RESOURCES_SHA256,
        "vectors": entries,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(r"F:\GitHub\3rdParty\Mutable-Instruments-Eurorack"))
    parser.add_argument("--vectors", type=Path, required=True)
    parser.add_argument("--manifest", type=Path)
    arguments = parser.parse_args()
    report = verify(arguments.source_root, arguments.vectors)
    text = json.dumps(report, indent=2) + "\n"
    if arguments.manifest:
        arguments.manifest.parent.mkdir(parents=True, exist_ok=True)
        arguments.manifest.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
