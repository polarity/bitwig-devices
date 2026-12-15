# Polarity Bitwig Devices

## Getting started

- **Use the launcher.** On Windows and macOS, install Patchbay in the
  unofficial Patchbay Launcher, then open **Mods** or **Devices** to pick
  what to add. The launcher handles updates for Patchbay, mods, and devices.
  [Download Patchbay Launcher](https://github.com/arius77R/patchbay-launcher/releases)
- **Install manually.** Patchbay Mod Loader patches Bitwig at startup and
  includes the frameworks that mods and devices use. Pick a release that
  supports your Bitwig version and follow `INSTALL.md` in the ZIP.
  [Download Patchbay](https://github.com/shaboogen-dev/Patchbay/releases)

  - Get mod ZIPs from [Patchbay Mods](https://github.com/shaboogen-dev/Mods/releases).
  - Get Polarity's mod ZIPs from [Bitwig Mods](https://github.com/polarity/bitwig-mods/releases).
  - Get Polarity's devices and modulators from [Bitwig Devices](https://github.com/polarity/bitwig-devices#install).

## What's in this repo

My instruments, effects, note generators, modulators, and Grid modules for Bitwig Studio.
[Join the Discord to discuss the devices](https://discord.gg/Z3fEexCRHg).

## Install

For manual setup, choose the folder for your Bitwig Studio version. Grid modules
are packaged alongside devices and modulators in the version folders.

- [Before 6.1.7](Bitwig-6.1.3-6.1.4/README.md): uncompressed Nitro builds for Bitwig 6.1.3 and 6.1.4.
- [6.1.7 through 6.1.9](Bitwig-6.1.7/README.md): compressed Nitro builds. Starting with 6.1.7, Bitwig requires compressed Nitro code on Windows, macOS and Linux. Check that Patchbay supports your exact Bitwig version.
- [6.1.10](Bitwig-6.1.10/README.md) includes Botanica and a flat-gain correction for SHARD. See the folder for Apple Silicon test results and unverified carryovers.

**Register only one build of each device in Patchbay.** Different builds of a device share the same device ID (UUID). Patchbay scans subfolders recursively, so select the matching version folder directly and remove the old folder from the scan list when switching. Scanning the repository root would pick up multiple builds.

1. Download a [Patchbay Mod Loader release](https://github.com/shaboogen-dev/Patchbay/releases) that supports your Bitwig version and follow `INSTALL.md` in the ZIP.
2. Open a file in the matching version folder and choose **Download raw file**. To get the collection, use **Code → Download ZIP** and extract it to a folder of your choice.
3. Close Bitwig. In Patchbay, enable **Framework: Nitro Devices** (called **Custom Nitro Registration** in older releases), open **Tools → Device Folders**, and select the matching version folder. Click **Load** to launch Bitwig.
4. Find devices by name in Bitwig's device browser. Add Gesture Loop from a device's modulator panel. Place Chord Arp, Prism and Step Sequencer before an instrument.

## Devices

For compressed downloads, select [6.1.7](Bitwig-6.1.7/README.md) or [6.1.10](Bitwig-6.1.10/README.md). Most links below point to the earliest available build.

| Device | Type | What it does | Panel |
| --- | --- | --- | --- |
| [Botanica](Bitwig-6.1.10/Botanica.bwdevice) | Audio FX | Breaks audio into rhythmic fragments with spectral delays, a gate and moving pass or notch masks. | [Preview](previews/botanica.png) |
| [Chord Arp](Bitwig-6.1.3-6.1.4/Chord%20Arp.bwdevice) | Note FX | Turn held chords into song-synced arpeggios with a 16-step rank matrix, bounded randomization, and velocity scaling. | [Preview](previews/chord-arp.png) |
| [FILAR](Bitwig-6.1.3-6.1.4/FILAR.bwdevice) | Instrument | An additive synthesizer with 32 editable sine partials, per-partial attack and decay, and 32 generated upper partials. | [Preview](previews/filar.png) |
| [Halftime](Bitwig-6.1.3-6.1.4/Halftime.bwdevice) | Audio FX | Captures tempo-synced audio loops and changes their tape speed for half-time, pitch-shift and stutter effects. | [Preview](previews/halftime.png) |
| [Multiband FX-4](Bitwig-6.1.3-6.1.4/Multiband%20FX-4.bwdevice) | Audio FX | Splits audio into four adjustable bands, each with its own device chain, and shows the band spectra. Optional linear-phase crossover. | [Preview](previews/multiband-fx-4.png) |
| [Normalizer](Bitwig-6.1.3-6.1.4/Normalizer.bwdevice) | Audio FX | Measures short-term loudness and applies one-shot gain correction to a LUFS target, with an optional hard clipper. | [Preview](previews/normalizer.png) |
| [Orbit](Bitwig-6.1.3-6.1.4/Orbit.bwdevice) | Audio FX | Turns audio or internal strikes into ringing textures with modal, sympathetic-string and nonlinear-string resonators. | [Screenshot](previews/orbit.png) |
| [OTT](Bitwig-6.1.3-6.1.4/OTT.bwdevice) | Audio FX | Three-band upward and downward compression that lifts quiet details and controls peaks for a dense, bright sound. | [Screenshot](previews/ott.png) |
| [Prism](Bitwig-6.1.3-6.1.4/Prism.bwdevice) | Note generator | Generates tempo-synced melodies from weighted scale degrees, with looping patterns, rests, swing and motif variation. Place an instrument after it. | [Screenshot](previews/prism.png) |
| [Rivet](Bitwig-6.1.3-6.1.4/Rivet.bwdevice) | Instrument | A monophonic synthesizer with three oscillators, a driven mixer, ladder filter, envelopes, noise and feedback. | [Preview](previews/rivet.png) |
| [SHARD](Bitwig-6.1.3-6.1.4/SHARD.bwdevice) | Audio FX | Shapes audio with 3 to 63 logarithmically spaced spectral gain bands, from broad tonal changes to detailed sculpting. | [Preview](previews/shard.png) |
| [Step Sequencer](Bitwig-6.1.3-6.1.4/Step%20Sequencer.bwdevice) | Note generator | A tempo-synced 16-step note sequencer with per-step gate, velocity, pressure and note rows. Place an instrument after it. | [Preview](previews/step-sequencer.png) |
| [Spurlauf](Bitwig-6.1.7/Spurlauf.bwdevice) | Audio FX | Records up to 16 seconds of stereo input and plays it with four independent tape or grain loop heads. Takes are not saved with projects or presets. | [Preview](previews/spurlauf.png) |
| [Stutter](Bitwig-6.1.3-6.1.4/Stutter.bwdevice) | Audio FX | Rearranges incoming audio with repeat, reverse, tape stop, scratch, stutter and mute, plus a Dice button for random slice patterns. | [Preview](previews/stutter.png) |

## Modulators

| Modulator | Type | What it does | Panel |
| --- | --- | --- | --- |
| [Gesture Loop](Bitwig-6.1.7/Gesture%20Loop.bwmodulator) | Modulator | Records up to 60 seconds of macro movement and repeats it as a free-running modulation loop. The 6.1.7 build recalls recordings with projects and presets. | [Preview](previews/gesture-loop.png) |
| [Key Quantizer](Bitwig-6.1.7/Key%20Quantizer.bwmodulator) | Modulator | Centers per-voice bipolar modulation on the global or manual root and quantizes it to the chosen scale, with an expanded settings panel. | [Preview](previews/key-quantizer.png) |

Key Quantizer revision 3 targets Windows Bitwig **6.1.7**. Expand it like the
native LFO for scale settings and twelve Custom note switches. **Global (Project)**
and **POLY** are enabled by default. A polyphonic source can drive Input per
voice, with a separately quantized output for each voice. **Input zero plays
the selected tonic**, including the global project's root. Modulate Input by
100%, keep the destination frequency parameter on C3, and map the output by
+60 semitones. The output includes the tonic offset and may exceed +100% to
retain the full pitch span. Offline mono/polyphonic DSP and panel checks pass;
revision 3 still needs live confirmation. After updating, relaunch through Patchbay and
insert a new modulator instance to get the expanded panel and polyphonic graph.

Gesture Loop revision 3 saves recordings with projects and presets. Project
and preset recall after a full restart are confirmed on Windows Bitwig
**6.1.7**. Recording stays at 250 Hz for up to 60 seconds. Update through
Patchbay Launcher, relaunch Bitwig through Patchbay and insert a new Gesture
Loop instance before recording; existing instances can retain the older DSP.
The revision 3 build has not been tested on macOS.

Download [Gesture Loop revision 3 for 6.1.7](Bitwig-6.1.7/Gesture%20Loop.bwmodulator).
The older [6.1.3 and 6.1.4 build](Bitwig-6.1.3-6.1.4/Gesture%20Loop.bwmodulator)
keeps recordings only while the instance is running and does not include
this persistence update.

![Gesture Loop panel from an earlier build](previews/gesture-loop.png)

## Grid modules

| Module | Type | What it does | Panel |
| --- | --- | --- | --- |
| [Audio Buffer](Bitwig-6.1.7/Audio%20Buffer.bwmodule) | Grid module | Records up to 30 seconds of stereo audio with variable-rate playback and loop regions. In a polyphonic Grid, every voice plays the same recording with an independent playhead. | [Preview](previews/audio-buffer.png) |
| [Sonogram](Bitwig-6.1.7/Sonogram.bwmodule) | Grid module | Shows a scrolling stereo spectrogram from 20 Hz to 20 kHz, with a selectable time window and optional time-frequency reassignment. | [Preview](previews/sonogram.png) |
| [Vectorscope](Bitwig-6.1.7/Vectorscope.bwmodule) | Grid module | Draws a glowing XY trace from two Grid signals or a stereo pair, with adjustable persistence, motion blur, and hue. | [Preview](previews/vectorscope.png) |

[Audio Buffer](Bitwig-6.1.7/Audio%20Buffer.bwmodule) records up to 30 seconds
of stereo audio. In a polyphonic Grid, all voices share one recording and
each voice has its own playhead. Hold a note while recording in polyphonic
mode, then use per-voice Phase or Rate to play the take.

Enable **Capture One Cycle** in the Inspector and patch a Phasor or Transport
ramp into Phase. Hold Record through two wraps to capture exactly one cycle.
The captured cycle sets the take length. With **Capture One Cycle** off, you
can use Phase to write directly into the selected region. **Keep Pitch**
compensates for shorter playback regions when using external Phase.

The waveform shows loop boundaries and the current record or playback
position. The recorded audio shapes an abstract background that moves with
playback speed.

![Audio Buffer panel with its waveform display and animated background](previews/audio-buffer.png)

[Sonogram](Bitwig-6.1.7/Sonogram.bwmodule) shows a scrolling stereo
spectrogram from 20 Hz to 20 kHz. The display has 48 time columns and
32 logarithmic frequency bands, with a selectable time window and optional
time-frequency reassignment.

![Offline Sonogram preview showing a rising note sequence](previews/sonogram.png)

[Vectorscope](Bitwig-6.1.7/Vectorscope.bwmodule) draws a glowing XY trace
from two Grid signals or a stereo pair. The display resizes in both directions.
In the Inspector, set Persistence from 2 to 40 ms for the current trace, or
Motion Blur from 0 to 10 seconds to accumulate a fading glow over 12 × 11 cells.
The default view preserves equal axis scales. Enable Stretch in the Inspector
to fill wide or tall panels. Patch Hue to color new phosphor deposits.
Earlier colors decay and mix with new ones.

![Offline Vectorscope preview showing a green XY trace with Motion Blur enabled](previews/vectorscope.png)

Sonogram revision 12 and Vectorscope revision 10 passed offline checks on
Bitwig Studio 6.1.7 for Windows x86-64. Live testing of these revisions is pending.

## Device gallery

### Chord Arp

![Chord Arp panel showing the 16-step note-rank matrix](previews/chord-arp.png)

### FILAR

![FILAR panel showing the additive synthesizer partial editor](previews/filar.png)

### Halftime

![Halftime panel showing the tempo-synced loop and tape-speed controls](previews/halftime.png)

### Multiband FX-4

![Multiband FX-4 panel showing the four band chains, spectra and crossover controls](previews/fx-4.png)

### Normalizer

![Normalizer panel showing the loudness measurement and gain correction controls](previews/normalizer.png)

### Orbit

![Orbit panel showing the resonator controls](previews/orbit.png)

### OTT

![OTT panel showing the three-band compressor controls and meters](previews/ott.png)

### Prism

![Prism panel showing the weighted melody generator controls](previews/prism.png)

### Rivet

![Rivet panel showing the monophonic synthesizer controls](previews/rivet.png)

### SHARD

![SHARD panel showing the spectral gain controls](previews/shard.png)

### Spurlauf

![Spurlauf panel showing the four loop heads and the empty take display](previews/spurlauf.png)

Spurlauf is available for Windows Bitwig **6.1.7** only. Record, then switch to Play to hear four loops of the take.
The take lives in memory: reopening a project or loading a preset starts with an empty buffer.
Print the output to an audio track to keep a take. This build passed offline checks; live testing is pending.

### Step Sequencer

![Step Sequencer panel showing the 16-step note sequencer panel](previews/step-sequencer.png)

### Stutter

![Stutter panel showing the editable audio slice timeline](previews/stutter.png)

Click the pink die below the graph to roll two to eight slices on the current Grid.
Each click sets new slice boundaries, playback modes, rates, levels and tones.
Revision 13 adds the graphical die and passed offline checks for Windows Bitwig 6.1.3, 6.1.4 and 6.1.7.
Live testing of the Dice button is pending.

## Compatibility and updates

The original device builds passed offline checks with Bitwig Studio **6.1.3** on Windows x64. The **Custom Nitro Registration** `1.2.0-dev.5` folder scanner read their UUIDs using Bitwig's document reader. Live insertion, audio and project recall are still unverified for most builds. The current OTT file also loaded in a saved project through Patchbay on Windows 6.1.3. Gesture Loop passed its offline checks and was recognized by the same scanner. Its panel was tested in Bitwig 6.1.3 through Extension Manager; loading that build through Patchbay is unverified. See the [uncompressed builds](Bitwig-6.1.3-6.1.4/README.md) and [compressed builds](Bitwig-6.1.7/README.md) for their reader checks and remaining live tests.

The current **Chord Arp** is revision 4. Its loop endpoints use a different saved-value type from revision 1. A project saved with revision 1 failed to reopen with revision 4. For a project saved with revision 1, use its matching file from your backup or this repository's first commit. Keep a copy of the files used by your saved projects outside the scanned folders, and relaunch Bitwig through Patchbay after replacing a file.

## Development

The source workspaces include the DSP, panel definitions and manifests for
the published devices, modulators and Grid modules. The
[developer documentation](docs/README.md) covers builds, offline validation
and Patchbay release checks.

## Build your own Bitwig device

[Bitwig Device Blueprints](https://github.com/polarity/bitwig-devices-blueprint) includes a working example and a guide to building a native Bitwig device. Point your coding agent at the blueprint repository's `AGENTS.md` to give it the build workflow and starting point for your own device.

Follow the [shared Patchbay Launcher manifest](docs/patchbay-launcher.md#devices-modulators-and-grid-modules)
when publishing device builds or adding a fork to the launcher.
