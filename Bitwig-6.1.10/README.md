# Bitwig Studio 6.1.10

Select only this folder in Patchbay. See the [installation guide](../README.md#install).
Keep the [resources](resources/) folder beside the Grid modules for localized help.

## Changes and compatibility

- **Botanica** is a spectral delay with a gate and moving frequency masks.
- **SHARD** now compensates for the gain of overlapping FFT windows. With all bands flat, output dropped by about 3.14 dB to match the input. Check levels in existing projects.
- On Apple Silicon with Bitwig Studio 6.1.10 at 48 kHz, the following devices produced audio and were checked after a full restart: Botanica, Chord Arp, FILAR, Halftime, Multiband FX-4, Normalizer, OTT, Orbit, Prism, Rivet, SHARD, Step Sequencer. Note processors were tested through Rivet. These checks cover selected settings only.
- OTT logged a semantic recursion warning on first insertion. The measured output matched the model and was identical after restart. The warning did not recur on reinsertion or project reload.
- The other files are unchanged from the [6.1.7 collection](../Bitwig-6.1.7/README.md) to keep them available in the launcher. Gesture Loop revision 3, Key Quantizer, Spurlauf, Stutter, Audio Buffer, Sonogram and Vectorscope have no confirmed macOS 6.1.10 test here. Windows and Linux 6.1.10 were not tested.

## Downloads

| Name | Type |
| --- | --- |
| [Audio Buffer](Audio%20Buffer.bwmodule) | Grid module (tested on Windows x86-64, 6.1.7) |
| [Botanica](Botanica.bwdevice) | Audio FX |
| [Chord Arp](Chord%20Arp.bwdevice) | Note device |
| [FILAR](FILAR.bwdevice) | Instrument |
| [Gesture Loop](Gesture%20Loop.bwmodulator) | Modulator (revision 3; project and preset recall confirmed on Windows 6.1.7) |
| [Halftime](Halftime.bwdevice) | Audio FX |
| [Key Quantizer](Key%20Quantizer.bwmodulator) | Modulator (Windows x86-64, offline-tested on 6.1.7) |
| [Multiband FX-4](Multiband%20FX-4.bwdevice) | Audio FX |
| [Normalizer](Normalizer.bwdevice) | Audio FX |
| [Orbit](Orbit.bwdevice) | Audio FX |
| [OTT](OTT.bwdevice) | Audio FX |
| [Prism](Prism.bwdevice) | Note device |
| [Rivet](Rivet.bwdevice) | Instrument |
| [SHARD](SHARD.bwdevice) | Audio FX |
| [Spurlauf](Spurlauf.bwdevice) | Audio FX (Windows x86-64, offline-tested on 6.1.7) |
| [Sonogram](Sonogram.bwmodule) | Grid module (Windows x86-64, offline-tested on 6.1.7) |
| [Step Sequencer](Step%20Sequencer.bwdevice) | Note device |
| [Stutter](Stutter.bwdevice) | Audio FX |
| [Vectorscope](Vectorscope.bwmodule) | Grid module (Windows x86-64, offline-tested on 6.1.7) |
