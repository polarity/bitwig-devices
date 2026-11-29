# Development notes

## Sonogram build dependencies — 2026-11-30

- The Sonogram builder imported its Nitro port constructor through
  `devices/common/source_shell.py`. Importing that module loaded the Halftime
  and Normalizer workspace builders.
- The port constructor now lives alongside the shared port handling in
  `devices/common/hybrid_controls.py`. Sonogram's layout test also uses
  `scripts/device_preview.py` for panel geometry.
- The Windows 6.1.7 offline matrix and all 22 tests passed. The rebuilt module
  and generated help resource matched the respective published files by SHA-256.

## Versioned release reproduction — 2026-11-30

- The Windows 6.1.3 semantic compiler requires the licensed
  `Library/nitro-std` and `Library/nitro-image` beside its `bin` directory.
  With only the two JARs present, its semantic class initialization fails.
  Point the profile at the matching installation or complete local extraction.
- The 6.1.7 collection builder uses the verified 6.1.3 device builds as its
  baseline. Its exact 6.1.7 compiler must reproduce each expanded AST before
  the tool embeds the compressed bytes and checks them with the native reader.
- Gesture Loop's persistence build has a dedicated Windows 6.1.7 contract.
  AST parity checks expand the 6.1.7 bytes before comparison, and the exact
  payload and the native array-port regressions run in the source-document gate.
  The original volatile build is reproduced from `modulators/gesture-loop/legacy-6.1.3/`.
- All 31 release files and both help sidecars matched their rebuilt hashes.
  The twelve compressed device variants also matched when built with the
  macOS 6.1.7 compiler JARs running under Windows Java.
