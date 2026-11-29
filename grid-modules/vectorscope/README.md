# Vectorscope

Status: Windows Bitwig Studio 6.1.7 offline candidate. Revision 10 host
acceptance is pending.

Vectorscope is a Display module for FX Grid. It connects consecutive XY
samples into a glowing green trace that fades with age. Use two related signals
to draw Lissajous figures or switch to stereo input to see how the channels
relate. Equal channels draw a rising diagonal, opposite polarity draws a falling
diagonal, and sine waves a quarter cycle apart draw a circle at equal levels.

| Connection | Behavior |
| --- | --- |
| X | Horizontal axis. In Stereo Input mode, receives the entire stereo pair. |
| Y | Vertical axis in XY mode. Ignored in Stereo Input mode. |
| Hue | Optional 0–1 color cycle for the whole trace. An unpatched jack is green. Patch a Value or LFO to change it. |
| Thru | Stereo pair with the displayed X and Y signals on left and right. In Stereo Input mode, passes the stereo input through. |

Resize the display horizontally or vertically. The header stays one row
high with space between the title and Hue. The default view uses the largest
centered square with a small inset so full-scale XY reaches near its corners.

The Inspector offers these controls.

- **Persistence** sets the sharp trace's history span from 2 to 40 ms
  (default 8 ms). Shorten the span for fast signals or lengthen it to include
  more of a bass cycle.
- **Motion Blur** sets the decay time of a separate phosphor layer from 0 to
  10 seconds. At 0, the layer is off. At longer settings, older XY positions
  stay visible and blend together behind the current trace. Hue is sampled
  when the beam paints, so existing phosphor colors persist and mix.
- **Stretch** fills wide or tall panels by scaling the two axes independently.
  It applies to the sharp trace, phosphor, and guide rings.
- **Stereo Input** maps X's left channel to the horizontal axis and its
  right channel to the vertical axis. In XY mode, the module reads the
  left lane of each cable. Hue always reads its cable's left lane.

Both time controls affect the drawing only. The sharp trace keeps 22 evenly
spaced points with 6-bit coordinates. The phosphor layer accumulates XY
energy over 12 × 11 cells and decays it over time. Each cell is sent
with two bits of brightness. The shader reconstructs light from 3 × 3
neighbors with a quadratic filter.
The DSP collects XY and Hue around 8,000 times per second at common rates
with a varied interval and publishes phosphor state near 200 Hz. The
host controls visible redraw cadence. Internally the phosphor accumulates
RGB energy per cell. The drawing transport carries intensity at full
raster resolution and interpolated color from four regions. One blur
core feeds one phosphor drawing directly. The plot has two drawings in
total, including the sharp trace. Revision 10 reduces the number of
drawings to initialize from 65 to two after Robert reported a long wait
on first insertion. The insertion time remains to be measured in Bitwig.
Over-range coordinates clip in the display while Thru preserves their original
levels. Fast signals can appear undersampled at longer Persistence settings.

## Build and evidence

- Surface and identity: `grid-module`, Display category,
  `6e988a57-2a23-4283-b1a8-39768b391545`.
- Target: Bitwig Studio 6.1.7 on Windows x86-64.
- Builder: `build.py` through the [workspace workflow](../../docs/development.md).
- Output: `build/windows-6.1.7/Vectorscope.bwmodule`.
- Live help: [live-help.properties](live-help.properties) is staged at
  `build/windows-6.1.7/resources/Vectorscope/resources.properties`.
- Offline checks: exact-version Nitro analysis and LLVM tests, deterministic
  document roundtrip, Grid wiring, resized layout and Skia raster tests.
- Live result and restoration: pending. Use [LIVE-TEST.md](LIVE-TEST.md) for
  the controlled test and [experiment.json](experiment.json) for the hash.
