#!/usr/bin/env python3
"""Validate Normalizer's live Short-term meter against the local EBU set.

The copyrighted EBU audio files remain outside the repository. Download the
official v05 archive separately, verify it, extract it under ``build/``, and
pass that directory to this script.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import wave
from pathlib import Path
from typing import Iterator


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_TEST_SET = (
    SCRIPT_DIR.parents[1] / "build" / "test-data" / "ebu-loudness-test-setv05"
)
TOLERANCE_LU = 0.1


def load_reference():
    path = SCRIPT_DIR / "reference.py"
    specification = importlib.util.spec_from_file_location(
        "normalizer_ebu_reference", path
    )
    if specification is None or specification.loader is None:
        raise RuntimeError(f"could not load {path}")
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


reference = load_reference()


def decode_pcm_frames(path: Path) -> tuple[int, int, Iterator[tuple[float, ...]]]:
    """Return sample rate, channel count, and a streaming PCM frame iterator."""
    stream = wave.open(str(path), "rb")
    channels = stream.getnchannels()
    sample_width = stream.getsampwidth()
    sample_rate = stream.getframerate()
    if stream.getcomptype() != "NONE":
        stream.close()
        raise ValueError(f"compressed WAV is unsupported: {path}")
    if channels not in (1, 2):
        stream.close()
        raise ValueError(f"Normalizer supports only mono/stereo: {path}")
    if sample_width not in (2, 3):
        stream.close()
        raise ValueError(f"only 16-bit and 24-bit PCM are supported: {path}")

    def frames() -> Iterator[tuple[float, ...]]:
        scale = float(1 << (sample_width * 8 - 1))
        frame_bytes = channels * sample_width
        try:
            while raw := stream.readframes(4096):
                for offset in range(0, len(raw), frame_bytes):
                    frame: list[float] = []
                    for channel in range(channels):
                        start = offset + channel * sample_width
                        if sample_width == 2:
                            sample = int.from_bytes(
                                raw[start : start + 2], "little", signed=True
                            )
                        else:
                            sample = (
                                raw[start]
                                | raw[start + 1] << 8
                                | raw[start + 2] << 16
                            )
                            if sample & 0x800000:
                                sample -= 1 << 24
                        frame.append(sample / scale)
                    yield tuple(frame)
        finally:
            stream.close()

    return sample_rate, channels, frames()


def assert_close(label: str, actual: float, expected: float) -> None:
    error = abs(actual - expected)
    if error > TOLERANCE_LU + 1e-9:
        raise AssertionError(
            f"{label}: {actual:.6f} LUFS, expected {expected:.1f} "
            f"±{TOLERANCE_LU:.1f} LU"
        )


def run_constant_case(root: Path, filename: str, expected: float) -> dict[str, object]:
    sample_rate, channels, frames = decode_pcm_frames(root / filename)
    meter = reference.LoudnessController(sample_rate, channels)
    meter.process(frames)
    assert_close(f"{filename} Current S", meter.current_lufs, expected)
    assert_close(f"{filename} Max S", meter.held_max_lufs, expected)
    return {
        "file": filename,
        "expected_lufs": expected,
        "current_lufs": meter.current_lufs,
        "max_lufs": meter.held_max_lufs,
        "status": "passed",
    }


def run_case_9(root: Path) -> dict[str, object]:
    filename = "seq-3341-9-24bit.wav"
    sample_rate, channels, frames = decode_pcm_frames(root / filename)
    meter = reference.LoudnessController(sample_rate, channels)
    readings: list[float] = []
    for frame in frames:
        if meter.process_frame(frame) and meter.ready:
            readings.append(meter.current_lufs)
    if not readings:
        raise AssertionError(f"{filename}: no valid Short-term readings")
    for index, reading in enumerate(readings):
        assert_close(f"{filename} reading {index}", reading, -23.0)
    return {
        "file": filename,
        "expected_lufs": -23.0,
        "reading_count": len(readings),
        "maximum_error_lu": max(abs(reading + 23.0) for reading in readings),
        "status": "passed",
    }


def run_case_11(root: Path) -> dict[str, object]:
    filename = "seq-3341-11-24bit.wav"
    sample_rate, channels, frames = decode_pcm_frames(root / filename)
    meter = reference.LoudnessController(sample_rate, channels)
    segment_frames = 6 * sample_rate
    observed: list[float] = []
    for frame_index, frame in enumerate(frames, start=1):
        meter.process_frame(frame)
        if frame_index % segment_frames == 0:
            observed.append(meter.held_max_lufs)
    expected = [float(value) for value in range(-38, -18)]
    if len(observed) != len(expected):
        raise AssertionError(
            f"{filename}: {len(observed)} segments, expected {len(expected)}"
        )
    for index, (actual, wanted) in enumerate(zip(observed, expected)):
        assert_close(f"{filename} segment {index}", actual, wanted)
    return {
        "file": filename,
        "expected_lufs": expected,
        "observed_lufs": observed,
        "maximum_error_lu": max(
            abs(actual - wanted) for actual, wanted in zip(observed, expected)
        ),
        "status": "passed",
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate Normalizer against EBU Tech 3341 Short-term tests."
    )
    parser.add_argument(
        "test_set",
        nargs="?",
        type=Path,
        default=DEFAULT_TEST_SET,
        help="directory containing the extracted EBU Loudness Test Set v05",
    )
    return parser.parse_args()


def main() -> int:
    root = parse_args().test_set.resolve()
    required = {
        "seq-3341-1-16bit.wav",
        "seq-3341-2-16bit.wav",
        "seq-3341-9-24bit.wav",
        "seq-3341-11-24bit.wav",
    }
    missing = sorted(name for name in required if not (root / name).is_file())
    if missing:
        raise FileNotFoundError(f"missing EBU test files: {missing}")

    results = [
        run_constant_case(root, "seq-3341-1-16bit.wav", -23.0),
        run_constant_case(root, "seq-3341-2-16bit.wav", -33.0),
        run_case_9(root),
        run_case_11(root),
    ]
    print(
        json.dumps(
            {
                "schema": 1,
                "standard": "EBU Tech 3341",
                "test_set": "EBU Loudness Test Set v05",
                "scope": "live Short-term and Max S cases supported by mono/stereo V1",
                "tolerance_lu": TOLERANCE_LU,
                "results": results,
                "status": "passed",
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
