# Normalizer

Normalizer measures the loudest ungated three-second LUFS-S window since
Reset. Normalize stores an Auto Gain correction toward the selected target.
Manual Gain and Auto Gain apply before the optional hard clipper.

## Identity and controls

- Device name: `Normalizer`
- Stable UUID: `352e23c1-a182-595f-b474-411560046d37`
- Identity seed:
  `https://github.com/polarity/bitwig.devices/devices/normalizer/v1`
- Surface: audio-to-audio `.bwdevice`
- Current candidate: Bitwig Studio 6.1.3 on Windows x86-64; offline preflight passed, host acceptance pending for this artifact

| Control | Range / default | Behavior |
|---|---|---|
| Gain | -36 to +36 dB / 0 dB | Manual smoothed gain and additional clipper drive |
| Target | -36 to 0 LUFS S / -14 LUFS S | Target used by the next Normalize action |
| Auto Gain | -36 to +36 dB / 0 dB | Read-only, project-persistent one-shot correction |
| Ceiling | -24 to 0 dBFS / -0.1 dBFS | Symmetric PCM sample-clamp threshold |
| Clip | On | Enables only the hard clipper |
| Normalize | Momentary | Writes `Target - Held Max S - Gain` to Auto Gain |
| Reset | Momentary | Clears the measurement window and max hold without changing gain |
| Theme | Graphite / Sage / Amber / Plum | Persistent GUI palette; no audio effect |

The panel also shows Current S, Held Max S, Auto Gain, a stereo post-clip VU
meter, and Ready, Limit, and Clip indicators. Before the first complete
3-second window, both loudness values remain at -100 LUFS and Ready is off.

## DSP behavior

The `loudness_controller` component implements ITU-R BS.1770 K-weighting in
double precision, accumulates 100 ms energy blocks, and maintains a 30-block
sliding window. The window is ungated and updates at 10 Hz as specified for
Short-term loudness by
[EBU Tech 3341](https://tech.ebu.ch/publications/tech3341). Mono and stereo are
supported; the stereo channel weights are 1.0 and 1.0.

Normalize is ignored until Ready is on. Its requested correction is clamped to
plus or minus 36 dB and Limit indicates that the target could not be reached
exactly. The request travels as a typed Nitro event. This is essential for
project persistence: a normal initialized value outport would emit zero while
the graph starts and overwrite the restored Auto Gain value.
Current S and Held Max S deliberately have no preset identifiers, so their
10-Hz display updates remain transient and do not dirty a saved project.

The `gain_clipper` component ramps gain changes over 10 ms. With Clip enabled,
each output sample is clamped independently to
`+/-10^(Ceiling/20)`. There is no oversampling, look-ahead, true-peak
detection, or added latency. Clip activity is held for 500 ms after an
overshoot. Disabling Clip leaves Gain and Auto Gain active but bypasses only
the clamp.

## Panel

The original SkSL panel includes native readouts and a Theme menu with
Graphite, Sage, Amber and Plum. Edit theme colors in `themes.json` and rebuild.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/Normalizer.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
