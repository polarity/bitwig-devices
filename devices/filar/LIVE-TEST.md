# FILAR host test

Use the [controlled host procedure](../../docs/BITWIG-TESTING.md) and the
current artifact identified by [the experiment record](experiment.json). Record the tested
Bitwig build and artifact hash with the results.

1. Insert a fresh FILAR, set Voices to eight, and check polyphonic allocation, per-partial Level, Attack and Decay, and Expressions → Velocity modulation.
2. Verify that Dice changes only the active bank for H02–H32 and that the sonogram follows active notes. Check the fader and trigger hit areas at the intended scale.
3. Save and reload a preset and project with distinct non-default envelope and partial settings. Check fresh insertion with the matching Init preset.
