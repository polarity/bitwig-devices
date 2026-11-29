# FILAR

FILAR is an original Bitwig additive instrument with 32 editable sine partials,
32 generated partials, native voice allocation and an original SkSL panel.

## Play and edit

- **Level** exposes H01 through H32 as separate Bitwig automation and modulation
  targets. H01 is the fundamental. The initial spectrum is a single sine.
- **Attack** and **Decay** give H01 through H32 independent timing. At 100%,
  a fader uses the matching global time. At 50%, it uses one quarter of that
  time, and at 0%, one sixteenth, subject to the 16-sample envelope interval.
  Each partial decays from its own attack peak to its Level multiplied by
  global Sustain. Attack defaults to 100%. Existing Decay values and
  modulation assignments carry over, with Decay now interpreted as a time
  multiplier. At the default global Attack, the full partial Attack range is
  approximately 0.38–6 ms. Use a longer global Attack and play a new note to
  hear the differences more clearly.
- **Dice** randomizes only the active fader bank for H02 through H32.
  H01 and its timing settings keep their current values. Level draws range
  from 0 to 98%. The new settings can be edited and saved with the sound.
  An inline SVG dice icon sits over the native trigger. Their matching bounds
  are intentional.
- **Spread** runs from −3 to +3 and scales the spacing above the fixed
  fundamental from ⅛× to 8×. **Bend** curves the spacing toward the upper
  partials. The spectrum plots levels after Roll-off against frequency ratios
  up to 1024× the fundamental on a logarithmic axis. Orange bars represent
  the editable partials.
- The **output sonogram** scrolls behind the partial bars. New sound enters
  at the bottom. Dark violet marks quiet energy, and brighter green, yellow
  and red mark stronger energy. The colors use the second tick label in Hz
  and reflect played notes, envelopes and the Output setting. The bars use the
  first tick label, a ratio to the fundamental.
- **Roll-off** reduces the level ceiling of higher partials, including
  H33–64. H01 stays at its set level. Every equal knob increment applies the
  same additional dB cut for a given partial. The existing 0% and 100%
  endpoints are retained. At the Init preset's 50%, fully raised H02 and H03
  contribute about 25.8% and 21.8% amplitude, respectively. Intermediate
  values in older presets use the revised curve.
- **H33–64** (High Partials) adds the turquoise partials with amplitude
  `0.12 × Tail × (32 / n)²` before Roll-off. It starts at zero and uses the global envelope.
  The saved parameter ID remains `TAIL`.
- **Attack, Decay, Sustain and Release** set the shared envelope values.
  Attack maps 0–100% to 0.5 ms–2 s. Decay and Release map 0–100% to 5 ms–10 s.
  Sustain sets the held gain and Release starts from the current level on
  note-off. With Sustain at zero, each held partial decays to silence.
- **Output** trims the summed contributions from −36 to +6 dB. It starts at
  −6 dB with fixed headroom per voice.

At neutral settings the ratio of partial `n` is `n`. The general ratio is
`1 + 2^Spread × (n − 1)^(1 + 0.15 × Bend)`. The bank fades between 45% and 49%
of the sample rate. Gain and tuning changes ramp across 16 samples. The
native voice router provides per-note state and the engine sums the active
voices after DSP. The synth sends the same signal to both stereo channels.

In Bitwig, route **Expressions → Velocity** to a Level fader with Per-voice
enabled. The native **Voices** setting is in the device Inspector.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/FILAR.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
The builder can also generate the eight-voice Init preset. Open it for the
registered FILAR UUID or set **Voices** in Bitwig's Inspector.
See the [host test plan](LIVE-TEST.md) for live checks.
