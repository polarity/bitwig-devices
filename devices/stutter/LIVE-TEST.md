# Stutter host test

Use the [controlled host procedure](../../docs/BITWIG-TESTING.md) and the
current artifact identified by [the experiment record](experiment.json). Record the tested
Bitwig build and artifact hash with the results.

1. Insert a fresh Stutter and check repeat, reverse, tape stop, scratch, stutter and mute on a transient-rich stereo input. Verify loop and slice boundaries at different UI scales.
2. Click Dice and verify that it updates slice boundaries, playback modes, rates, levels and tones within the displayed slice range. Test the timeline with transport stopped.
3. Reopen a preset and project with a non-default slice pattern and verify the restored settings and playback against the test input.
