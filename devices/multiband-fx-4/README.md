# Multiband FX-4

Multiband FX-4 splits stereo audio into four device chains with adjustable
crossovers, band spectra and optional linear-phase processing.

## Controls and routing

The panel binds four native device-chain boxes named Low, Low Mid, High Mid
and High. Each box has an independent preset identifier. The split frequencies
default to 120 Hz, 1 kHz and 5 kHz. Their respective ranges are 30–299 Hz,
300–2999 Hz and 3000–16000 Hz so the crossovers remain ordered. The controls
store Hz directly. They feed scalar audio-rate Nitro inputs and are smoothed
inside the crossover. The Inspector switch uses the native typed Boolean
value descriptor.

The native spectrum display overlays four color-matched traces from the
chain returns on the same dark panel background used by FX-3. Three
vertical markers follow the crossover controls. Native panel expressions
convert the stored Hz values to the plot's logarithmic pitch coordinates.

By default the stereo crossover splits at the middle frequency first. The
lower and upper branches then split at the low and high frequencies
respectively. Each split is fourth-order Linkwitz–Riley. Each branch receives
an all-pass at the other branch's crossover frequency before the secondary
split. At steady cutoffs the four unprocessed bands sum to unity magnitude
with all-pass phase rotation.

The Inspector has one **Linear Phase** checkbox, off by default. When
enabled, three symmetric Hann-windowed FIR low-passes share the same
2048-sample center. Adjacent low-pass differences produce the middle bands,
and the highest band is the delayed input minus the highest low-pass.
With empty chains, the outputs reconstruct the input with a common delay
(about 42.7 ms at 48 kHz). The FIR transition widths and CPU cost differ
from the Linkwitz–Riley mode. Change modes during a pause because the
switch changes latency immediately.

The **Mix** knob runs from 0% to 100% and defaults to 100% wet. As in FX-3,
the dry branch is tapped before each chain and goes through a native
delay-compensation component shared by all bands. The dry sum is formed
before compensation so it retains the same crossover phase as the wet
signal. Each chain keeps its fixed zero-delay input boundary. The mixer
blends the dry sum and the chain-return sum with equal gain. One dynamic
marker after that mixer declares the common 0- or 2048-sample crossover
latency. The 6.1.3 placeholder unit 0 reports current-rate samples.

## Live acceptance

Follow [BITWIG-TESTING.md](../../docs/BITWIG-TESTING.md) for an authorized
6.1.3 test with a verified backup and restoration procedure. Insert a fresh
instance and abort on loader, Nitro or graph diagnostics, or a missing slot.
Check cold insertion as well as insertion after Nitro is warmed, since this
device embeds three distinct Nitro components.

With the engine running, insert and remove a native Tool and a native
instrument in Low, then repeat with a latency-producing effect. Verify the engine stays ready and
the log contains no delay-graph abort. Repeat on the other three bands.
Verify all four boxes accept and retain separate effects. Move each split
and verify that its matching vertical marker tracks the new frequency.
With empty chains, measure the recombined magnitude on asymmetric stereo
input. Then put a Tool in each chain and mute one at a time while measuring
the corresponding band. Compare the output at Mix 0%, 50% and 100%.
With empty chains, enable Linear Phase and measure the delayed null against
the source. Verify Bitwig reports 2048 samples when enabled and zero added
samples when disabled. Repeat with a latency-producing effect in one chain
to test alignment. Save with Linear Phase enabled, four populated chains
and non-default split frequencies, reopen from a cold host and repeat the
measurements before adjusting any control. The controlled measurements and
cold recall checks are pending.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/Multiband FX-4.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
