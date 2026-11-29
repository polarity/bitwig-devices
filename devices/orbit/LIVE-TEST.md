# Orbit host test

Use the [controlled host procedure](../../docs/BITWIG-TESTING.md) and the
current artifact identified by [the experiment record](experiment.json). Record the tested
Bitwig build and artifact hash with the results.

1. Insert a fresh Orbit with no input. Verify that Strike produces a decaying signal.
2. Check the three models with an impulse and sustained stereo input. Verify Freeze, mode changes, output trim and bypass without audible discontinuities.
3. Save a non-default patch and confirm the control values and response after reopening.
