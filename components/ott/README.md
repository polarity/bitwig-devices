# OTT dynamics component

Original stereo Nitro DSP for the [OTT device](../../devices/ott/README.md).
The component combines a cascaded three-band LR4 crossover, linked power
detectors, six gain laws and two drawing vectors. Fixed scalar/vector states
avoid state-array initialization and Windows pointer-table alignment hazards.

Regenerate `ott_v1.nitro` with `devices/ott/generate_source.py`; build and
validate through the device's external builder and version-bound preflight.
`tests/test_ott.py` checks source reproducibility, numeric behavior and the
actual SkSL transfer. The full port order comes from `devices/ott/build.py`
and is asserted against the compiled AST before document serialization.
