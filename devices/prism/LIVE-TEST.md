# Prism live test plan

Prism is not live-tested. Everything below is the staged procedure required
before any acceptance claim. Do not shorten it: a successful offline preflight
says nothing about loader, JIT, note timing, panel rendering or cold recall.

## Preconditions

1. Closed Bitwig process, verified backup of the target installation, and the
   isolated test copy described in [`docs/BITWIG-TESTING.md`](../../docs/BITWIG-TESTING.md).
2. Fresh offline gate on the exact artifact:

   ```powershell
   .\.venv\Scripts\python.exe devices/prism/build.py
   .\scripts\preflight-device.ps1 devices\prism
   ```

   Record the artifact hash printed by the build (`artifact_sha256`) and bind every
   observation below to that hash.
3. Registration through the reviewed UUID path. Prism uses the stable UUID
   `a3e13c7f-2d34-560d-855b-a4472c9a894b`; it is not registered anywhere yet.

## Stage 1 — loader and processor

- Insert Prism into a note track's device chain above an instrument.
- Confirm the device appears as **Note FX** and reads `Prism`.
- Check the application log for Nitro semantic/JIT errors and for invalid
  connection warnings. Record the log excerpt verbatim.

Abort condition: any JIT/semantic error, any invalid-connection warning, or a
non-empty device that produces no notes at all.

## Stage 2 — generator behaviour

With the transport running and a scale set in the project:

- Confirm note events reach the instrument below (audible or visible in the
  instrument's note display).
- Confirm notes follow the project scale, and that turning `Constrain` off
  produces chromatic material.
- Confirm `Root` alone at 100 % and every other weight at 0 produces only the
  tonic, and that all weights at 0 still produces the tonic rather than silence.
- Confirm `Rate` changes step length and `Pattern` changes the repeating phrase
  length.
- With `Develop` 0 %, confirm the dice phrase repeats identically. Raise
  `Develop` and confirm single notes change per pass while rhythm and rests
  stay; return it to 0 % and confirm the original returns at the next pass.
- With `Develop` above 0 %, confirm `Repeat Chance` 100 % holds one variation
  and 0 % changes it every pass.
- Confirm `Mode` = Free rolls every step and that switching back to Phrase
  plays the dice phrase again; changing `Pattern` keeps the phrase.
- Set the project key to D minor and confirm the root weight alone plays D and
  that degrees 2–7 stay inside D minor; with no project scale, confirm major
  intervals above the tonic.
- Insert Prism into a fresh session first (cold compiler) and confirm the
  application log shows no Nitro error and the engine stays up.
- Click the hub dice button and confirm a new phrase starts and stays fixed
  afterwards with `Develop` 0 %.
- Known (2026-11-10): after a full reopen the default phrase plays; component
  state such as the rolled seed is not restored. Save, close and
  reopen Bitwig and confirm the same phrase plays before any control is touched.
- Change Steps 16 → 4 → 16 and confirm the first four steps stay identical and
  the full phrase returns.
- Set several project keys (D minor, E major, F# dorian, none) and confirm the
  header shows `D MINOR`, `E MAJOR`, `F# DORIAN` and `NO KEY`.
- Run the transport for at least 128 steps and confirm there is no note burst
  after step 64 (the previous absolute-index slot guard defect).
- Confirm `Rest Chance`, `Accent Chance`, `Velocity Random`, `Repeat Chance` and
  `Develop` audibly change the result.
- Confirm stopping the transport releases every sounding note (no hanging note).

## Stage 3 — timing

Compare recorded onsets against a kick on the arrangement grid for `Rate` =
1/16 and 1/4. Set `Rest Chance` to 0 and use a fast-attack instrument.

- Start at a grid boundary and between boundaries. Seek forward and backward
  during playback. Check that a jump releases the held note and that an
  off-grid destination waits for the next boundary without replaying missed steps.
- Check `Swing` at 0 % and 50 %. At 50 %, odd steps should be delayed by a
  quarter of a step, with even steps still on the straight grid.
- Change the project BPM during playback. Check that onsets stay on the grid
  and that a fixed beat-based `Length` scales with BPM.
- Run an arrangement loop over the pattern for several minutes. Compare the
  onsets after each wrap against the same reference positions.

## Stage 4 — GUI

- Visual review at 100 %, 125 % and 150 % display scaling.
- Confirm the wheel segments follow the eight probability knobs live, that the
  play head advances with the audible step, and that the root readout matches the
  project key.
- Interact with every control and verify parameter readback, not only selection
  paint.
- Record any clipped label, unreachable hit area or overlap.

## Stage 5 — cold recall and state

- Save a project with non-default weights, a non-default pattern length and
  `Mode` = Phrase.
- Close Bitwig completely, reopen the project, and measure behaviour **before**
  touching any control.
- Confirm the recall canary guard works: after recall the phrase must be
  regenerated rather than replayed from stale memory.

Abort condition: notes that do not follow the recalled weights, a silent
generator after recall, or a stuck note.

## Stage 6 — restoration

- Restore the verified installation backup, record the restored SHA-256, and
  attach the log and measurement files to this experiment.
- Update [`experiment.json`](experiment.json) with the artifact hash, the result,
  and an honest scope statement.
