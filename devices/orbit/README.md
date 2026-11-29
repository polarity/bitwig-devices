# Orbit

Orbit turns an input signal or internal strikes into ringing textures with
modal, sympathetic-string and nonlinear-string resonators.

## V1 contract

- Audio FX, UUID `3cc5e900-3141-5709-9c75-d1af75cb9119`.
- Fully wet stereo input, summed internally as `0.5 * (L + R)`.
- Stereo output is always the Odd/Even resonator pair.
- Models: Modal, Sympathetic Strings and Nonlinear String only.
- Polyphony: 1, 2 or 4 rotating voices.
- Frequency is continuous MIDI note 12–72, default 48.
- Structure defaults to 0.25; Brightness, Damping and Position default to 0.5.
- Audio transients rotate the active voice. Strike also rotates the voice and
  adds the model-appropriate internal pulse or noise burst.
- Strike is non-persistent. A counter begins at one in both producer and
  consumers, so initial project load cannot be interpreted as a trigger.

Five continuous controls connect through Bitwig's audio-rate decimal-parameter
ABI. Model, Polyphony and the Strike counter are value ports. All seven visible
controls are persistent parameters; Strike is the only transient UI event.

## DSP and memory

The fixed 48 kHz / 24-sample firmware assumptions were replaced by host-native
`EC.samplerate` and a 2 kHz control cadence. The string delay capacity covers
MIDI note 12 through 192 kHz. Modal state is explicitly cleared. The large
delay store uses `string_filled` as a write-before-read guard and is never bulk
cleared. Model or polyphony changes invalidate all engine state.

The 48 kHz reference tests use the upstream C++ implementation and compare
metrics for long and nonlinear tails. The
[DSP credits and license](../../components/orbit/THIRD-PARTY-NOTICES.md)
identify the adapted algorithms.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/Orbit.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
See the [host test plan](LIVE-TEST.md) for live checks.
