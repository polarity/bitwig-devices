# Components

Original Nitro DSP that is shared between workspaces or kept apart from a
panel lives here. A workspace names a component in its manifest, for example
`"nitro": ["../../components/rivet/rivet_v1.nitro"]`, and its builder compiles
that text with the exact-version Bitwig parser.

A component folder holds the readable `.nitro` source and, where useful, a
numerical reference or a generator script. Generated files belong under
`build/`.

Do not store decompiled Bitwig modules here. Record structural findings from
Bitwig as original notes with the module name, Bitwig version, and evidence
level.

For filter and resonator components, see the versioned
filter research note for parameter-contract pitfalls,
original implementation directions, and measurement boundaries.

Available original components:

- [`orbit`](orbit/README.md): host-rate modal and string resonator component
  adapted from the pinned MIT-licensed Rings/stmlib algorithms, with guarded
  delay memory, deterministic excitation and Odd/Even stereo output.

- [`rivet`](rivet/README.md): scalar and Nitro implementations of the Rivet
  mono voice, including PolyBLEP oscillators, calibrated mixer/LOAD, nonlinear
  1+4 ZDF ladder, state-continuous ADS contours, VCA and feedback.

- [`ott`](ott/README.md): stereo-linked three-band upward/downward dynamics,
  classic LR4 crossovers and bounded packed drawing telemetry.

- [`prism`](prism/prism_core.nitro): note generator core for the Prism Note FX
  device. Host-clocked step sequencer with per-degree probability weights,
  host key-signature snapping, rest/swing/velocity/accent control, a looped
  phrase buffer with motif transformation, a bounded release pool, and two
  four-lane UI state vectors for the drawing surface.
