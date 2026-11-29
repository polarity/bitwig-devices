# Prism

Prism is a transport-synced melody generator. It rolls weighted scale degrees,
constrains them through the project key, and emits notes into the device chain.

## What it does

- **Clock** — step boundaries use the host's absolute beat position at each
  audio frame. Starting or seeking between boundaries waits for the next
  onset. Swing delays odd steps by up to half a step. A transport jump or stop
  releases pending notes. The revised timing has passed offline simulation;
  onset alignment in Bitwig still needs the [host timing check](LIVE-TEST.md#stage-3--timing).
- **Note thru** — incoming notes and generated notes share the same native
  NoteEvent output.
- **Scale** — the tonic is read from the host key signature
  (`KeySignature._rootKey`). With `Constrain` on, degrees 2–7 walk real scale
  steps of the project key from the tonic (`KeySignature.transpose`); degree 8
  is the octave. With `Constrain` off, or when the project has no scale (all
  chromatic steps), degrees use major-scale intervals above the tonic. The
  chromatic note set adds semitones above the tonic and snaps them with
  `smartQuantize` when constrained.
- **Probabilities** — eight weights: the seven scale degrees plus the octave
  above the root. Selection is a weighted roulette; if every weight is zero the
  root is used instead of producing silence.
- **Phrase and Seed** — a phrase is always 16 rolled steps; `Pattern` (shown
  as **Steps**) only chooses how many of them play, so changing it never
  discards the phrase. The dice button in the wheel hub rolls a new phrase:
  the trigger atom sends a void event straight into `prism_core` (the FILAR
  trigger shape, no extra core), which picks a new internal phrase seed. The
  same seed and settings always roll the same phrase. The seed is component
  state, not a parameter, and Bitwig does **not** restore it on project reload
  (observed 2026-11-10): a reopened project starts from the default phrase.
  Steps store scale steps, not MIDI keys, so key, octave and `Constrain`
  changes apply to a looping phrase immediately.
- **Original and variations** — the dice phrase is the original and is never
  modified. In `Mode` = Phrase, every pass plays a variation of it: at each
  phrase boundary `Develop` is the chance that a sounding step is replaced by a
  fresh roll from the degree faders and octave range; rests, rhythm and
  velocities stay. Each variation starts from the original, so `Develop` 0 %
  plays the original exactly and nothing drifts. `Repeat Chance` keeps the last
  variation for another pass instead of rolling a new one, so a variation can
  settle into a motif for a few passes. `Mode` = Free rolls every step and
  leaves the phrase untouched. Notes use the current `Note Length`.
- **Key display** — the header shows the project key as a dot-matrix text,
  for example `D MINOR`, with the tonic in orange. The scale name is recognised
  from the semitone offsets of the first six scale steps (major, minor, the
  church modes, harmonic and melodic minor); other scales show only the tonic,
  and a project without a scale shows `NO KEY`.
- **Musical shaping** — `Rest Chance`, `Swing`, `Velocity Random`,
  `Accent Chance`, `Note Length` (1/16 … 1/1), `Repeat Chance` (keep the last
  variation) and `Develop` (share of steps varied per pass).
- **Range** — `Octave Base` (0–8), `Octave Offset` (±2 octaves as a chooser) and
  `Octave Range` (1–4 octaves of randomised placement).
- **Interface** — a 120 x 53 panel in four plates. Eight native vertical
  faders set the degree weights; a read-only shader wheel shows the same
  weights as wedges, lights the last rolled degree, and runs a step ring whose
  dot count follows `Pattern` and whose bright dot is the play head. The lower
  row holds eight small knobs in four labelled groups (Rhythm, Dynamics,
  Phrase, Register); the right column holds the indexed choosers grouped as
  Time, Phrase and Pitch. All controls are native widgets drawn over the
  opaque shader surface, so the shader never fakes a control. The wheel data
  comes from the generator (`ui_a` / `ui_b`), not from a copy of panel values.

## Controls

| Control | Range | Purpose |
| --- | --- | --- |
| Root … Octave Up | 0–100 % | probability weight per scale degree and octave |

Percentage controls are stored normalized (0–1) with the host percent unit and
rescaled to 0–100 once per block in the DSP, so the host shows `55.0 %` instead
of a bare `55.00`.

| Rest Chance | 0–100 % | chance that a step stays empty |
| Swing | 0–100 % | delays odd steps by up to half a step |
| Velocity Random | 0–100 % | spreads generated velocity |
| Accent Chance | 0–100 % | raises a step's velocity |
| Repeat Chance | 0–100 % | chance to keep the last variation for another pass |
| Develop | 0–100 % | share of steps replaced from the degree faders each pass; 0 % = original |
| Octave Base | 0–8 | base octave (4 = middle) |
| Octave Offset | −2 … +2 | whole-octave transposition |
| Octave Range | 1–4 | octaves used for random placement |
| Rate | 1/4 … Triplet 1/16 | step length |
| Pattern | 1–16 | phrase length in steps |
| Mode | Phrase / Free | play the dice phrase and its variations, or roll every step |
| Note Length | 1/16 … 1/1 | note duration |
| Note Set | Scale / Chromatic | diatonic degrees, or semitones 0–6 above the tonic (8 stays the octave) |
| Constrain | Off/On | snap to the host key signature |

## Local shell and ABI

| Item | Value |
| --- | --- |
| Root document | `devices/common/source_shell.py` note-effect constructor |
| Drawing and port descriptors | Local structural constructors under `devices/common/` |
| Device type | `note_to_note`, body type byte 1 |
| Outputs | `ui_a` (f32×4), `ui_b` (f32×4), `note_out` (`NoteEvent`, 44 bytes) |
| Transport mapping | out0 playing, out1 beat time (double precision), out2 beats per frame, out9 bar length, out15 key-signature hash |

The source constructor creates the root proxy entries (audio class 242 and
note class 61), note-output proxy, and panel hosts. Node coordinates, panel
layout, parameters, shader, DSP and identity are original work.

The note-output proxy is wired to **output index 2** of the original core. The
local document descriptor is generated from the compiled Nitro port list.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/Prism.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
See the [host test plan](LIVE-TEST.md) for live checks.
