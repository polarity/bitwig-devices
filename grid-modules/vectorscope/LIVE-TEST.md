# Vectorscope host test

Status: revision 10 pending on Windows x86-64 Bitwig Studio 6.1.7. The candidate
SHA-256 is in [experiment.json](experiment.json).

Robert's screenshot of the earlier build shows a green vertical trace and
the tall header. The running artifact hash was unavailable.
His revision 2 feedback confirms the compact header and the glowing trace.
The screenshot shows coarse phosphor blocks at the old 12 × 11 resolution.
Robert's revision 3 screenshot shows the same phosphor pattern repeated in
all four quadrants. Revision 4 routes a distinct signal to each quadrant.
His follow-up screenshot shows a continuous trace in revision 4, with the
coarse 24 × 22 phosphor cells still visible. Robert confirmed the sidebar
width in revision 7 and reported that the knob labels were visibly lower
than the knobs and the rows too widely spaced. Robert reported a long wait
when first inserting the 128 × 128 version.

Use the [controlled host procedure](../../docs/BITWIG-TESTING.md) and the
[Audio Buffer Patchbay registration route](../audio-buffer/LIVE-TEST.md) in a
disposable monophonic FX Grid patch.

1. On a fresh Bitwig session, time the first Vectorscope insertion from
   Display through to a responsive plot. Compare against revision 9 in a
   separate fresh session if available. Check the engine log. With Thru
   unpatched, feed X alone and confirm a horizontal trace. Move the cable to
   Y and confirm a vertical trace. Check the green default and legibility at
   normal and enlarged Grid zoom.
2. Feed two equal sines in phase, then reverse the polarity of Y, then offset Y
   by a quarter cycle. Look for a rising diagonal, a falling diagonal, and a
   circle. Compare the Thru channels with the original X and Y signals.
3. Enable Stereo Input, patch a stereo signal into X, and compare both Thru
   lanes against a direct cable. Confirm that changes at Y leave the display
   and Thru unaffected.
4. Patch a Value into Hue and sweep 0–1. Check green at 0, blue at 1/3, and red
   at 2/3. With Motion Blur on, draw at a fixed Hue, move to a different
   position and change Hue. Confirm that the earlier glow retains its color.
   Repeat at one position and check that the old and new colors blend.
5. Try 2 and 40 ms Persistence with a 100 Hz signal. Verify that the longer
   span traces more of the cycle and the audio is unchanged. Resize the module
   in both directions and check that the header stays one row high and the
   title and Hue have a visible gap at minimum width. With Stretch off, a
   reference circle stays round. Full-scale XY reaches near the corners of the
   largest centered square. With Stretch on, the circle becomes an ellipse
   in a wide panel, and full-scale XY reaches near the panel corners.
6. Move a signal between two separated XY positions. Compare Motion Blur at
   30 ms, 2 seconds, and 10 seconds. The old and new positions should coexist at the long
   setting. Set Motion Blur to zero and check that the history clears
   immediately. Try a changing Lissajous figure at 10 seconds and check that
   the accumulated glow blends behind the current trace. Sweep a point
   through the center and all corners and check that the glow follows it
   across the single 12 × 11 history field. Resize and repeat with Stretch.
7. Save a resized module with Stereo Input and Stretch enabled, Persistence away from
   8 ms and Motion Blur above zero. Close Bitwig completely and reopen the
   patch. Check the saved size and the visual effect of both time controls
   before touching them.
8. Select Vectorscope and factory ADSR alternately. Confirm the Inspector
   width stays fixed. Check the compact rows and knob/label alignment.
   Open Show Help with the resource folder in place and
   check the plot, ports and Inspector help annotations.
9. Close the project and restore any changed Patchbay configuration from the
   verified backup. Record the host observations and restored hashes.
