# Step Sequencer

Step Sequencer generates a transport-synced pattern of 16 steps. Place it
before an instrument. Every step has a gate, velocity, pressure and note.

## Playback and controls

- The candidate has 16 native Boolean gates, 32 native velocity and pressure
  faders, 16 editable pitch fields, an indexed rate selector and native
  integer Loop Start and Length fields. The 160 × 53 panel draws the gate and
  fader faces, loop region and playhead through SkSL. A second drawing shows
  the pitch and octave from the same packed MIDI key used for playback.
- The Nitro core derives each step boundary from Bitwig's absolute beat
  position at the current audio frame. Loop Start plays at host beat zero,
  and the selected range wraps by its length. Starting or seeking between
  boundaries waits for the next boundary before emitting a note. Range
  edits take effect at the next step
  boundary during continuous playback. The core releases the old note before
  starting the next and sends a `PARAMETER_PRESSURE` event after each enabled
  note-on. Incoming notes share the device's native NoteEvent route and pass
  through to the output.
- Four native triggers roll Gate, Velocity, Pressure and Note independently.
  The dice core writes through settable decimal atoms for the three numeric
  lanes. The Gate dice store a mask over the manual Boolean toggles. A manual
  click flips the corresponding audible and visible gate, while gate
  automation still addresses the underlying Boolean. The writer reads only
  the gates and loop fields, which keeps the graph acyclic.
- Draggable loop handles remain open. The integer fields retain the stable
  parameter IDs. Recall of non-default loop settings saved by the prior
  decimal-field revision still needs a host check.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/Step Sequencer.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
