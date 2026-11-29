# Sonogram

Sonogram is an original Display module for FX Grid in Bitwig Studio 6.1.7
on Windows x86-64. Revision 12 passes offline preflight. See the
[host test plan](LIVE-TEST.md) for the remaining checks.

## Use

Patch stereo audio into the left jack. The right jack passes the input
through with no processing or added latency. The display shows 20 Hz at the
bottom and 20 kHz at the top, with new sound entering at the right. Brighter
colors show stronger signal. Each band uses the stronger of the two
channels, so opposite-polarity stereo material remains visible. Two thin
horizontal reference lines mark 100 Hz and 1 kHz.

The default panel occupies three by two Grid cells. Its plot uses an
expanding layout and both native resize flags are enabled. The header
anchors each jack to its edge and centers the title across the panel.
Live resize behavior is tracked in the host test plan.

| Inspector control | Behavior |
| --- | --- |
| **Time Window** | Shows 0.75 to 6 seconds of history. Defaults to 2 seconds. |
| **High Resolution** | On uses an 8192-point FFT for the lowest 11 bands, up to about 215 Hz. Higher bands use a 2048-point FFT. Off uses 2048 points across the full range. Defaults to on. |
| **Reassignment** | Uses time-frequency reassignment across the full display range. This takes precedence over High Resolution. Defaults to off. |

The display contains 32 logarithmic bands and 48 time columns in all modes.
The shader blends neighboring cell colors along both axes, including across
tile boundaries.
The 0.75-second window advances about every 15.6 ms at 44.1 kHz. The shorter FFT in the
midrange and treble reduces the visible spread of transients. A setting
change clears the visible history. At sample rates below 40 kHz, frequencies
above Nyquist are dark.

## Reassignment

The analyzer uses a 4096-sample Hann window and its time-weighted and
derivative variants on each stereo channel. Complex ratios estimate where
the energy belongs within the window and between FFT bins. Those estimates
move each contribution to its display cell, which can make isolated tones
and short bursts more sharply defined. Cells use peak levels. Weak and
unstable estimates are discarded before binning. The live plot waits one
analysis window, about 93 ms at 44.1 kHz, for contributions to arrive at the
correct time. The Stereo Thru jack has zero added latency.

The 48 × 32 raster limits how closely spaced features can be displayed.
Components that overlap within the analysis window can still produce
scattered estimates. The implementation follows the algorithms in
[Flandrin, Auger and Chassande-Mottin](https://hal.science/hal-00414583v1)
and [Fitz and Fulop, Section 6.2](https://arxiv.org/pdf/0903.3080).

## Build and validate

Stable UUID `39e52c1c-4642-4f1e-9bc5-83b036beb1c1`. Follow the
[developer guide](../../docs/development.md) to set up the compiler,
run the offline checks and build the module.

The build writes `build/windows-6.1.7/Sonogram.bwmodule` in this workspace.
It stages [live-help.properties](live-help.properties) at
`build/windows-6.1.7/resources/Sonogram/resources.properties`.
The analyzer filters and downsamples the four Grid frames to one stereo
frame before analysis. The plot uses eight frequency tiles in each of two time
sections. The older section receives the same packets after a 24-column
delay. Each bank carries two pairs of tile packets. Fixed-lane
splitters unpack each pair into dedicated scalar feeds. Each
history core feeds one drawing within the three-audio-output limit per
Nitro component. The 16 drawings reduce the initialization workload from
revision 11's 48 drawings. First-insertion timing in Bitwig is pending.
See [the experiment record](experiment.json) for validation.
