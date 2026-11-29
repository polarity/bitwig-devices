# Spurlauf

Spurlauf records a stereo take and plays it with four independent tape or
granular loop heads. The current Windows 6.1.7 build embeds the original Nitro text.

## Record and play

1. Place Spurlauf after an instrument or on a track receiving audio. **Monitor** passes the stereo input through.
2. Choose **Record** to replace the previous take. The device monitors the input while storing the first 16 seconds at the current sample rate. The take remains in RAM. If the buffer fills, the incoming audio remains audible and writing stops.
3. Choose **Play** to hear four independent loops. Monitor stops playback and preserves the take. Returning to Play retriggers the heads. Recording again replaces the take.
4. Click A–D on the left to choose the head being edited. The device chain uses a 112 × 53 grid, with 64 columns for the waveform and a two-unit gap on either side of the Direction menus. Each row has its own Level, Pan and Pitch knobs. The arrow opens the three direction options for that row. The strip below edits the selected head's Fade, Start, End and Engine. Speed, Stretch and Grain Size in that strip are enabled in Grain mode.
5. Open the maximized view for the full-width waveform and the selected head's Playback, Grain Engine and Mix groups. The default layout is 240 × 132 grid units. The panel grows the wave lanes between the fixed header and detail controls. The expanded Direction menu selects Forward (signed Speed), Backward (inverted signed Speed) or Ping-pong (reflecting at both boundaries). The expanded Speed control remains available for Tape.

Each head has its own native automation parameters. **Engine** switches between Tape and Grain. Tape bypasses Stretch and Grain Size. Grain separates pitch from cursor speed and stretches from 0.5× to 16×. Stored stretch values below 0.5 use 0.5× while Grain is enabled. At zero speed grains keep reading around a fixed point. **Pan** balances the stereo signal from -100 (left) through 0 (unchanged) to +100 (right). **Fade %** applies the same raised-cosine fade at both loop edges, up to 50% per edge. Zero disables the envelope.

The amber strip shows recording progress toward the 16-second limit. The display interpolates 256 measured envelope columns and a signed trace of the dominant stereo channel at each sampled instant. Both panels read the same display data from connected native tile addresses. Original shaders draw the case, condensed wordmark, cassette, button faces, compact dials and waveform. Fixed waveform tiles keep Main inside its grid. The compact Direction faces cover plain icon-only menu targets. The compact dials use relative vertical drag targets with Bitwig's value popup disabled. Each dial reads the same parameter as its drag target. The rest of the text, value fields, maximized knobs and popup menus use Bitwig's host styling. Actual control rendering and window resizing still need a host check. All four heads sum to stereo with an initial gain of 25% each. Projects and presets save the head settings but not the take: reopening starts with an empty buffer. Print the output to an audio track to keep a take before replacing it or closing the project. Nitro offers no file or bulk-memory interface, so file import and take recall need a native engine extension. File import, WAV export, dedicated buses, MIDI/transport triggering and the full concept mixer remain future work.

## Dragging loop regions

In either view, drag a loop's left or right vertical boundary to trim it.
Drag the small diamond at its centre to move the whole region while preserving
its length. The region stops at 0% and 100%. Pressing a handle selects that head.
The percentage fields remain available for precise edits. A move previews
through a transient offset and commits both native Start/End values on release.
The recording mode's progress display hides loop grips until Monitor or Play.

This interaction build passed offline geometry, script-parser and DSP checks.
Mouse interaction and hit target alignment at host scaling remain unverified
until tested in Bitwig 6.1.7.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.7 on Windows x86-64. The build writes
`build/windows-6.1.7/Spurlauf.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
