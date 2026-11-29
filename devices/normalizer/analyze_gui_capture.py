"""Measure an existing GUI/cold-recall host export; never generate audio evidence."""
import argparse
from array import array
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def read_audio(path):
    """Read Bitwig's stereo PCM32 or IEEE-float32 RIFF/WAVE files."""
    raw = Path(path).read_bytes()
    if raw[:4] != b'RIFF' or raw[8:12] != b'WAVE':
        raise ValueError('expected RIFF/WAVE')
    fmt, data, pos = None, None, 12
    while pos + 8 <= len(raw):
        tag, size = struct.unpack_from('<4sI', raw, pos)
        chunk = raw[pos + 8:pos + 8 + size]
        if len(chunk) != size:
            raise ValueError('truncated WAV chunk')
        if tag == b'fmt ':
            fmt = struct.unpack_from('<HHIIHH', chunk)
        elif tag == b'data':
            data = chunk
        pos += 8 + size + (size & 1)
    if fmt is None or data is None or fmt[0] not in (1, 3) or fmt[1] != 2 or fmt[5] != 32:
        raise ValueError('expected stereo PCM32 or float32')
    if len(data) % 8:
        raise ValueError('incomplete stereo frame')
    values = array('f' if fmt[0] == 3 else 'i')
    values.frombytes(data)
    if sys.byteorder != 'little':
        values.byteswap()
    scale = 1 if fmt[0] == 3 else 2147483648
    channels = [array('d', (v / scale for v in values[c::2])) for c in range(2)]
    if not all(math.isfinite(v) for channel in channels for v in channel):
        raise ValueError('nonfinite host audio')
    return fmt[2], channels, {
        'file': Path(path).name, 'sha256': hashlib.sha256(raw).hexdigest(),
        'wav_rate': fmt[2], 'frames': len(channels[0]),
        'peak': max(abs(v) for channel in channels for v in channel),
        'format': 'float32' if fmt[0] == 3 else 'pcm32',
    }


def analyze(path, target=-12.0):
    reference = load('normalizer_capture_reference', HERE/'reference.py')
    rate, channels, report = read_audio(path)
    if len(channels[0]) < 4 * rate:
        raise ValueError('Need at least four seconds of real host audio')
    meter = reference.LoudnessController(rate)
    meter.process(zip(*channels))
    report.update({'current_lufs': meter.current_lufs, 'held_max_lufs': meter.held_max_lufs,
                   'target_lufs': target, 'tolerance_lu': 0.001,
                   'passed': abs(meter.current_lufs - target) <= 0.001})
    if not report['passed']:
        raise ValueError(json.dumps(report))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wav', type=Path)
    parser.add_argument('--target', type=float, default=-12.0)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    text = json.dumps(analyze(args.wav, args.target), indent=2) + '\n'
    if args.json:
        args.json.write_text(text, encoding='utf-8')
    print(text, end='')
