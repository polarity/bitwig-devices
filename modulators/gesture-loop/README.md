# Gesture Loop

Gesture Loop records a macro movement and repeats it as a free-running loop. Revision 3
uses native Bitwig arrays to persist recordings in projects and presets.

## Interaction

- With no recording, the native Macro control directly drives the modulation
  source. The native unipolar/bipolar switch remains available at all times.
- The ring button is `REC` and fills red while armed or recording, the bin is
  `CLR`, and the plus-minus button switches between unipolar and bipolar
  output. The display above shows the current output.
- `REC` arms a new recording and discards the previous loop. Capture starts
  only when the Macro first moves, so moving the mouse from `REC` to the knob
  does not add leading silence. Pressing `REC` again stops capture and starts
  playback immediately. Pressing it again before any movement cancels the
  armed capture.
- `CLR` aborts capture, clears the loop, resets its phase, and restores manual
  Macro operation.
- Recording stops automatically after 60 seconds.

The normalized gesture is captured at 250 Hz in a fixed 15,000-value `f32`
buffer. Leading idle time is omitted, and trailing idle time is trimmed to a
10 ms release tail. Pauses inside a gesture remain part of the loop. Playback
linearly interpolates between points at audio rate. The loop boundary
crossfades over the shorter of 10 ms and half the loop duration; extremely
short captures become constant loops.

## Saved recordings

The suite is the reference adapter for the
[shared offline cold-recall scenarios](../../docs/COLD-RECALL-TESTING.md).
Its `coldRecallTest` runs the common lifetime/startup checks together with
the Gesture Loop-specific page, duration and document regressions.

The persistent recording stores all 15,000 available points and the loop
duration in sixty native `data_array_component` pages with stable preset
identifiers. REC and CLR publish their state immediately. During capture a
playable, trimmed snapshot is published every 250 ms, so a save made during
recording retains the last published snapshot. An armed recording with no
movement saves an empty loop. A restored recording starts playback at its
beginning, with REC off. Duration is stored in seconds and converted to the
current sample rate on restore.

Restore uses handler-free array value inputs and process-time change detection,
so cold-start values are retained even when Bitwig supplies them with a negative
initialization timestamp. The value input descriptors let Bitwig derive the
array payload type. All pages must belong to one complete snapshot before it replaces the running
loop. Matching state echoes preserve playback phase. Empty legacy states
remain in manual Macro mode. Earlier volatile builds never stored their
captured samples, so their old project and preset files contain no curve to
recover.

Project and preset recall after a full restart was confirmed for revision 3 on
Windows Bitwig 6.1.7. Refer to the [published compatibility notes](../../README.md#modulators).

## Build and validate

Build the [6.1.7 contract](bitwig-project.windows-6.1.7.json) with the Windows 6.1.7
profile. The [build guide](../../docs/development.md) covers the offline gate and
release checks. The primary 6.1.3 contract also builds the persistence revision
for offline testing. To reproduce the separate uncompressed download, build the
[legacy source snapshot](legacy-6.1.3/README.md).
