# Rivet

Rivet is a monophonic instrument with three free-running oscillators, a driven
mixer, a nonlinear ladder filter, two contours, a VCA and a feedback loop.

Behavioral references live in [the Rivet DSP component](../../components/rivet/README.md). Use a fresh instance when comparing oscillator, filter, glide and contour changes.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/Rivet.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
See the [host test plan](LIVE-TEST.md) for live checks.
