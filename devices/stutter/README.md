# Stutter

Stutter rearranges audio slices with repeat, reverse, tape stop, scratch,
stutter and mute. The timeline and Dice button control the slice pattern.

## Use

- Set **Length** to 1, 2, 4 or 8 beats. **Grid** snaps the slice starts at
  1/8, 1/16 or 1/32. **Swing** delays alternate grid cells.
- Click the pink die below the graph on the right to create a new slice
  pattern. It chooses between two and eight slices, limited by the available grid positions,
  and gives each active slice a unique, ordered start on the current Grid.
  It rolls playback modes, straight/triplet/dotted rates, Level and Tone.
  The first slice always uses Repeat, Reverse, Tape Stop, Scratch or Stutter.
  Other slices can also use Play or Mute. Randomized gain stays at or below
  unity. Length, Grid, Swing, Trigger and the other global controls retain
  their settings. The generated pattern stays until another click or manual
  edit, and its slice values are ordinary saved parameters.
- Click inside a slice or on its colored header to select it. The row beneath the timeline edits that
  slice's **Type**, **Rate**, **Level**, **Tone** and **Start**.
- Hover anywhere along a movable slice boundary to see Bitwig's horizontal
  drag cursor. Drag there to move the snapped boundary. **Start**
  stays available for precise edits in 1/32-note ticks.
- Double-click inside the graph between slice boundaries to insert and
  select a slice at an unused grid position. Select a slice and click **Remove slice** to release its slot. The
  first slice starts at zero and stays in the pattern. Eight slots are
  available, with six active by default. If two boundaries snap to the
  same point, the higher-numbered slice wins.
- Give each slice a playback mode, rate, level and tone. **Repeat** loops the
  first subdivision of its slice. **Reverse** reads backwards from just
  before the slice boundary. **Tape Stop** slows the read head from full speed
  to a standstill. **Scratch** alternates direction. **Stutter** repeats a
  progressively shorter section and gates each hit. **Play** passes through
  and **Mute** cuts the wet signal. Rate applies to Repeat, Scratch and Stutter.
  It offers straight, triplet (**T**) and dotted (**D**) values from 1/4 to
  1/64. A triplet lasts two thirds of the straight note and a dotted note
  lasts one and a half times as long.
- **Always** follows the song timeline. **Fill** aligns the end of the pattern
  with the end of every 2, 4, 8 or 16 bars. **Note** restarts the pattern on an
  incoming note-on while transport runs. In Bitwig, the Note mode depends on
  note routing to the device.
- **Chance** is evaluated per slice. **Wander** varies the active slice's read
  position and speed. **Declick** smooths transitions, **Bass Bypass** protects
  low frequencies below the selected cutoff, and **Mix** blends dry and wet.
  Bass Bypass at zero applies the effect to the full range.

The timeline visualizes the nominal read-head curve and transport position.
The default pattern follows the six segments visible in the supplied Daybreak
screenshot. The two additional slots have stepped Level and Tone controls.

## Reference and implementation

The [MorningDAW manual](https://edu.morningdewmedia.com/pages/morningdaw/manual/)
documents the effect and trigger modes. The six factory presets bundled with
the local MorningDAW 1.7.2 build 3613707 are JSON with a flat parameter list.
Comparing the presets and screenshot shows the same six configured slices
with variations in trigger mode, swing, chance and wander. The preset data
does not specify read-head mathematics or the audio transition algorithms.

Stutter uses original Nitro DSP, an original SkSL panel, and a causal 16-second
stereo ring buffer. Its reverse source selection, scratch and stutter curves,
declick, tone and crossover are implementation choices. Read requests outside
the recorded window fall back to the dry signal. No comparison render from
MorningDAW is available for measuring equivalence.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/Stutter.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
See the [host test plan](LIVE-TEST.md) for live checks.
