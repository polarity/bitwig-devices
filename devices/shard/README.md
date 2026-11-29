# SHARD

SHARD shapes incoming audio with 3 to 63 logarithmically spaced spectral gain bands.

## Controls and recall

- `Split`: discrete 3/7/15/31/63 resolution, default 15.
- `Mix`: latency-aligned spectral dry/wet, default 100%.
- `Reset`: returns all 63 stored gain slots to 0 dB in one action.
- `Gain 01` through `Gain 63`: -infinity to +12 dB, default 0 dB.

Changing Split repartitions the spectrum but never rewrites stored gain slots.
The first N slots become active in an N-band mode and the remaining values stay
available for later recall. The DSP crossfades old and new band mappings over
50 ms. The exact slider minimum is mute; all other values use a standard dB to
linear-amplitude conversion.

## DSP and panel architecture

The stereo processor uses a 2048-point, 75%-overlap STFFT with a
Blackman-Harris window. One gain coefficient is applied to both channels of
each bin, preserving stereo relationships. Mix is calculated inside the same
spectral path, so dry and wet remain aligned. The device reports 2048 samples
of processing latency.

Eight small `shard_gain_pack` components analyze the incoming signal, reduce it
to 63 logarithmic band amplitudes, and pack those meter values together with
the 63 scalar gains into sixteen four-lane vectors. The audio core therefore
stays below the reviewed Bitwig 6.1 30-audio-input JIT limit. The teal meter in
each fader is attack/release smoothed and drawn behind its violet/white gain
position, turning the panel into a live graphic equalizer. A separate
display-only component provides Mix and Split state.

Thirteen conditionally visible bar drawings cover the five Split modes; a
fourteenth drawing owns the charcoal/cyan/violet chassis, controls, native
Reset button, and shader-native SHARD wordmark. Reset uses a trigger/counter
event path so a single click writes 0 dB to every stored gain slot. Native
Bitwig knobs, sliders, and the reset button remain the interaction layer.

The companion GUI Editor contract is intentionally compact. Its preview shows
the two controls and spectral region; the external adapter calls
`build_hybrid.py`, which owns the complete 119-slider conditional panel.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/SHARD.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
See the [host test plan](LIVE-TEST.md) for live checks.
