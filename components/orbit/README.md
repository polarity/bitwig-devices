# Orbit DSP component

`orbit_v1.nitro` is the authoritative Bitwig-native DSP component for Orbit. It
is an original Nitro adaptation of the MIT-licensed modal resonator, comb-string,
dispersion, plucker, excitation-filter, limiter and random-generator techniques
published in Mutable Instruments Rings and stmlib.

The source checkout is external and remains unmodified:

- Rings repository commit: `08460a69a7e1f7a81c5a2abcc7189c9a6b7208d4`
- stmlib submodule commit: `e3bd7c9cc00e4364166f9905c0509b6ffd0535ec`
- `rings/resources.cc` SHA-256:
  `8520ad2ad382a601f0a5e2383d689848411b688faab05ad98c2cf435cb783c88`

The port includes only the three documented resonator models. It deliberately
omits hidden modes, the alternate synthesis voice, reverb, hardware calibration,
CV normalization and firmware/UI code. The host-native design replaces the
firmware's fixed 48 kHz / 24-sample scheduling with `EC.samplerate` and a 2 kHz
control update cadence.

The five continuous controls compile as audio-rate scalar inputs because that
is the ABI exposed by Bitwig 6.1 decimal parameter atoms. Model, Polyphony and
the Strike counter compile as value inputs. This is an implementation detail;
all seven visible controls remain persistent Bitwig parameters.

See [Third-party notices](THIRD-PARTY-NOTICES.md) for attribution and the
license text.
