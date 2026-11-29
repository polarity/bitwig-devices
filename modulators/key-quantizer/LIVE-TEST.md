# Key Quantizer host acceptance

Status: Revision 3 not run. Robert reported basic operation and GUI overlap in
revision 1; the exact loaded hash was not independently verified. A verified
binary is staged in the sibling distribution
checkout's `Bitwig-6.1.7` folder for manual testing. No installation,
registration or host session was performed for this candidate.
Purpose: Record acceptance of a specific artifact in Windows Bitwig 6.1.7.

## Required session

Follow [BITWIG-TESTING.md](../../docs/BITWIG-TESTING.md) only after an explicit
live-test request, a passing offline gate and matching workspace status.
Use the controller bridge first for supported operations. Record the exact
host build, artifact SHA-256, verified backup, logs and restoration procedure.

1. Insert a fresh instance and check browser identity, registration and JIT log.
2. Insert a new instance. Verify the small Input panel expands into the separate
   Detail panel, with no clipped labels or overlapping controls at normal and
   enlarged UI scale. Check both Input controls, selectors, twelve custom
   switches, Root-transposed labels and the native POLY button.
3. Confirm Global (Project) and POLY are enabled by default. With the target
   centered on C3 and depth +60 semitones, confirm zero input plays the project
   tonic: C3 in C Major, E-flat3 in E-flat Minor and A3 in A Minor. Change between
   relative major/minor keys with identical pitch classes and verify zero moves.
   Keep the target on C3; the modulator supplies the tonic offset.
4. Verify that the full -100%..+100% input sweep retains five octaves either
   side of the tonic, including positive output above +100% when needed.
   Account for the destination frequency parameter's own range limits.
5. Confirm per-voice operation. In an instrument,
   map a polyphonic LFO to Input and hold several notes with different LFO
   phases. Verify independent quantized modulation per voice, including the
   negative range. Switch POLY off and on and check the resulting voice behavior.
6. Map a bipolar LFO to Input at 100%. Set a suitable frequency parameter to C3
   and map the quantized output by +60 semitones. Check positive and negative
   output and known note plateaus, including EQ and filter frequency controls.
7. Change project key while stopped and playing. Confirm Project follows it;
   manual scales and Custom remain independent of the project key.
8. Check C Major, D Major with input zero producing D3, sparse single-note Custom scales,
   empty Custom fallback, ties and both range endpoints.
9. Save nondefault Root, scale, custom selection, input value, POLY state and modulation
   mappings. Fully close Bitwig, reopen and measure the output before touching
   any control. UI/parameter readback alone is insufficient evidence.
10. Restore the session/environment as required and record the result here and
   in `experiment.json`, naming the exact tested artifact hash.

macOS and other Bitwig versions have not been tested.
