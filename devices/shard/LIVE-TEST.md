# SHARD host test

Use the [controlled host procedure](../../docs/BITWIG-TESTING.md) and the
current artifact identified by [the experiment record](experiment.json). Record the tested
Bitwig build and artifact hash with the results.

1. Insert a fresh SHARD on a stereo track and check signal routing and default response.
2. Sweep the band count, draw a curve, change display mode and check Reset. Confirm that the analyzer follows audio without changing the gain curve.
3. Save a non-flat curve and verify that the curve and control settings are restored after closing and reopening the preset or project.
