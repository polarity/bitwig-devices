# prism_core

Original Nitro core for the [Prism Note FX device](../../devices/prism/README.md).

## Purpose

`prism_core` is a note-event generator, not an audio processor. It owns no audio
input and no audio output other than the two four-lane UI state vectors that feed
the panel drawing surface.

```text
transport (beat time, beats per frame, playing, key-signature hash)
        |
        v
prism_core: clock -> weighted degree roll -> key-signature snapping
        |                     |
        |                     +-> original phrase -> per-pass variation (develop / repeat)
        v
NoteEvent note_out (NOTE_ON / NOTE_OFF, bounded release pool)
```

## Ports

| Port | Direction | Notes |
| --- | --- | --- |
| `weight0` … `weight7` | audio in (f32) | probability per scale degree, 0..1 from the native faders |
| `rate_type` … `develop` | value in | indexed and boolean controls |
| `rest_chance`, `swing`, `velocity_random`, `accent_chance`, `repeat_chance`, `develop` | audio in (f32) | amount controls, 0..1 (host percent unit), rescaled to 0..100 per block |
| `beat_time`, `beats_per_frame`, `bar_length` | audio in | host transport |
| `is_playing`, `ksig_hash` | value in | host transport |
| `note_thru` | event in | parent note proxy |
| `ui_a`, `ui_b` | audio out (f32×4) | drawing-surface state vectors |
| `note_out` | event out | `NoteEvent`, 44 bytes |

## Contract notes

- Decimal parameter atoms connect to the **audio** port family; indexed and
  boolean atoms connect to the **value** family. Mixing them aborts inside the
  host converter, so the split above is deliberate.
- The phrase buffers are write-before-read and revalidated in `process` through an
  `i32 runtime_magic` canary before the first array access, matching
  `preflight.recallSafety` in `devices/prism/bitwig-project.json`.
- The clock uses the host beat position at the current audio frame, including
  when it computes swung boundaries. Beats per frame is used for note duration
  and for distinguishing a seek from normal transport progress.
- Transport output indices are version-bound observations, not a general format
  guarantee. See the device README for the recorded mapping.

## Single core

Prism keeps exactly one Nitro core. A three-core variant (FILAR-style dice
counter and seed roller) crashed the 6.1.3 audio engine on insertion: Bitwig
analyses a device's cores in parallel, and a cold parallel analysis failed with
`Recursion in semantic analysis`. The regenerate trigger therefore feeds the
`regenerate` void event input of `prism_core` directly.

## Build

Compiled by `devices/prism/build.py` through the exact-version host parser; the
component is not built standalone. The reproducible artifact lives under
`devices/prism/build/windows-6.1.3/`.
