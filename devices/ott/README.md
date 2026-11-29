# OTT

OTT is a three-band upward and downward compressor with linked Depth and Time,
band trims and thresholds. The original panel uses a [small portrait asset](CLAES-PORTRAIT.md).

## Controls and display

- Depth: 0–100%, default **20%**. Scales all six dynamics slopes and the
  measured internal gain stages. It is not a dry/wet crossfade.
- Time: 1–1000%, default 100%. Scales every band's attack and release together.
- Input/Output: −48 to +20 dB, default 0 dB.
- Upward/Downward: 0–200%, default 100%.
- Select LOW, MID or HIGH by clicking its heading or using the Band menu.
  Each band retains Gain (−60 to +6 dB), Threshold (0–200%, default 100%) and
  separate Up/Down switches. Threshold shifts both knees by ±24 dB.
- White bars show pre-dynamics band peak level (−100 to 0 dBFS), green bars
  show applied upward gain (0–36 dB), amber bars show downward gain (0–40 dB).
  Silence can show upward gain without generating an output signal.
- The selected-band graph shows the actual dynamics transfer, before band
  trim/makeup; it reflects Depth, strengths, thresholds and switches. Its
  axes cover −100 to 0 dB. Meter telemetry is transient, not stored automation.

The fixed fourth-order Linkwitz–Riley crossovers are 88.3 Hz and 2.5 kHz.
At 0% Depth, dynamics are disabled and the crossover phase response remains.
No limiter, clipping stage, oversampling or lookahead is added.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/OTT.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
See the [host test plan](LIVE-TEST.md) for live checks.
