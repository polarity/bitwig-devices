# Sonogram host test

Status: revision 12 pending. Target Windows x86-64 Bitwig Studio 6.1.7. The exact
candidate hash is recorded in [experiment.json](experiment.json).

Use a disposable monophonic FX Grid project and register only the matching
candidate folder through [Patchbay](../../README.md#install). Keep any
existing release copy out of the scanned folders for the test. Insert a
fresh revision 12 or use Bitwig's update control if the existing module
offers it.

1. In a fresh Bitwig session, time the first Sonogram insertion from Display
   through to a responsive plot. Compare with revision 11 in a separate fresh
   session if available.
   Check the engine log. Route Sine through Sonogram to Audio Out and
   compare against the direct route. Also confirm the display runs with
   only its input wired.
2. Set the sine to 100 Hz, 270 Hz, 1 kHz and 13 kHz in sequence. Check that each
   tone lights one cluster of adjacent bands progressively higher up, and its trail moves
   left. Repeat with opposite polarities on the stereo lanes and then
   with only the right lane fed. With silence at the input, check that the
   only visible guides are the horizontal 100 Hz and 1 kHz lines.
3. Select the module and check **Time Window** and **High Resolution** in
   the Inspector. At 0.75 and 6 seconds, compare how long a short burst
   takes to leave the plot. Toggle resolution and confirm that closely
   spaced bass tones produce clearer separation in the high mode. At
   0.75 seconds, feed two short midrange bursts 75 ms apart. Check that
   the bursts remain separate as they scroll across the midpoint. Check
   that the color gradients are continuous across the midpoint and the
   boundaries between frequency tiles. Confirm that 48 columns scroll
   through the selected window and that the 32 bands remain in order.
4. Enable **Reassignment** at 0.75 seconds. Compare a 214 Hz sine and an
   isolated 5 ms, 1 kHz burst with the conventional view. Check for a
   narrower line and burst in Reassignment, a display delay of about 93 ms
   at 44.1 kHz, and identical audio timing through the Thru jack.
5. Check the default three-by-two footprint. Drag the width and height
   independently, then confirm the heatmap fills the resized panel and
   the jacks remain usable. At several widths, check that the jacks
   keep equal edge insets and the title stays centered.
6. Set Time Window to 6 seconds, High Resolution off and Reassignment on, resize the
   module, save, close Bitwig and reopen. Check the recalled settings,
   panel size and measured history before touching the controls.
7. Select Sonogram and factory ADSR alternately. Confirm the Inspector width
   stays fixed. Open Show Help with the resources present and check the plot,
   ports and Inspector help annotations.
8. Close the disposable project. Restore any changed Patchbay
   configuration with the verified backup and record the restored hashes.
