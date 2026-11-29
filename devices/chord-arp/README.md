# Chord Arp

Chord Arp is a Bitwig Note FX that turns held notes into transport-synced arpeggios.

## Pattern and chord ranks

The matrix stores 16 sixteenth-note steps. Each column holds a single rank from
1 to 8 or a rest. Rank 1 is the lowest distinct held pitch. Each column uses
a native vertical slider with click-to-jump and drag. The matrix shows only
whole ranks and hides the native decimal slider popup. A rest consumes a full
step without emitting a note.
Steps outside the loop stay editable.

At each step boundary, select from the distinct pitches currently held, sorted
low to high. With `N` distinct pitches and requested rank `r`, play rank
`1 + ((r - 1) % N)` using the selected pitch's scaled note-on velocity.
For a four-note chord, requested ranks 5, 6 and 8 resolve to 1, 2 and 4. Count
overlapping holds of the same pitch so one release leaves the other holds
active. Use the latest note-on velocity for that pitch while it remains held.
An empty chord produces silence. Incoming audio passes through the device.

The matrix shows the stored rank. When the played rank wraps on the current step,
an amber outline marks the resolved rank and the status strip shows both
values and the triggered pitch. The status strip shows the first four held
pitches, a plus sign if more are held, and the loop length. The playhead
advances through rests and empty chords.

## Loop, gate and velocity

`Start` and `End` are inclusive indices from 1 to 16. The top and bottom halves
of the ruler adjust `Start` and `End`, respectively. Both endpoints use native
integer parameters and typed Nitro value inputs.
If the independent native fields cross, the effective start clamps to `End`
and the loop plays that one step. The start field retains its entered value
until edited. The effective length is `End - Start + 1`.

The matrix rank fields use Bitwig's settable parameter storage for Randomize.
The device quantizes them to whole ranks at the playback boundary. The rank
limit fields use native integer storage and typed Nitro value inputs.

During playback, the absolute sixteenth-note index at song beat zero is zero.
Add its positive remainder modulo loop length to `Start` to select the
current column. Chord changes and gaps preserve the song-relative phase. An
input arriving between steps can affect the next boundary. If the transport
starts or seeks between boundaries, wait for the next boundary to emit a note.
Apply pattern and loop edits at the next boundary during playback.

`Gate` is a global duration of 5–100% of a sixteenth note and defaults to 70%.
Read it at each note-on and time the note-off in beats. End the active output
note immediately on transport stop, seek, or release of the last held pitch.
When retriggering a pitch, emit the old note-off before the new note-on.

`Velocity` scales each outgoing note-on by 0–100% and defaults to 100%.
At 50%, a selected tone with incoming velocity 0.8 produces velocity 0.4.
At 0%, the playhead advances and the device emits no new note-ons. A velocity
change applies to the next onset. A note already playing follows its gate.

## Randomize

The vertical `Range` ruler and its `Min` and `Max` fields set inclusive rank
limits. Both fields accept whole numbers from 0 to 8. Zero is Rest, so `1–4`
chooses four ranks without rests, while `0–3` includes rests and ranks 1 to 3.
The default `0–8` covers all ranks. The bounds enclose the same inclusive
interval if the handles cross. Shading shows the available rows. The bounds
affect future rolls only.

Press the dice button to redraw each column between the effective horizontal
loop endpoints, including both endpoints. Columns outside the loop, both loop
endpoints, the rank limits, Gate and Velocity retain their values. The button
works independently of the transport position. Each selected value is written
to the same persistent rank parameter used by manual edits.

Each roll shuffles the allowed ranks without replacement. A fresh set starts
after all allowed ranks have appeared. At the boundary between sets, the next
rank differs from the previous one if the range contains more than one rank.
For a six-step loop with ranks 1–4, the first four steps cover all four ranks.
Different ranks may still resolve to the same pitch on a short chord.

## Recall

A new instance starts with `1 3 1 4` repeated four times and a 16-step loop.
Save and restore the ranks, loop endpoints, rank limits, Gate and Velocity with
the device instance. Verify the first note sequence after a cold reopen before
touching a control. Check recall from earlier Chord Arp revisions because the
serialized type of the loop endpoints changed to integer.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/Chord Arp.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
