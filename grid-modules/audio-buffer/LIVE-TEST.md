# Audio Buffer host test

Use the [controlled host procedure](../../docs/BITWIG-TESTING.md) and the
current artifact identified by [the experiment record](experiment.json). Record the tested
Bitwig build and artifact hash with the results.

1. Use disposable monophonic and polyphonic FX Grid patches. Verify stereo recording, independent playheads for a shared take, and clear, retrigger and playback at different rates.
2. Test phase-addressed recording and playback, Capture One Cycle through two phase wraps, and Keep Pitch with a shortened playback region.
3. Check the stereo output, loop markers and live waveform. Restart Bitwig and verify the expected behavior for an empty recording buffer.
