#!/usr/bin/env python3
"""Use a cropped Bitwig screenshot as a device project's preview.

Copies the PNG to `presentation/preview.png`, writes its provenance receipt and
declares `kind: screenshot` in bitwig-project.json. Offline preview rendering
preserves screenshots. Crop the capture to the device
or modulator panel first; keep full captures in ignored local storage.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", help="project folder such as devices/multiband-fx-4")
    parser.add_argument("image", type=Path, help="cropped PNG screenshot, at most 2 MiB")
    parser.add_argument("--capture", help="name of the full capture it was cropped from")
    parser.add_argument("--crop", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"),
                        help="crop bounds within the full capture")
    args = parser.parse_args()
    import device_preview

    result = device_preview.set_screenshot(args.project, args.image, capture=args.capture, crop=args.crop)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
