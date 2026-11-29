# Rivet DSP

Rivet is an original monophonic subtractive synthesizer. Its Nitro source
and Python reference model document the DSP constants and numeric checks.

`reference.py` is the scalar executable specification. `rivet_v1.nitro` is the
production implementation and `rivet_probe.nitro` is the first-stage
note-to-sine integration probe. The probe and production components expose the
same `NoteEvent note_in` port followed by the 43 user controls. The production
source stores last-note priority locally and outputs stereo audio. The older
host-vector implementation was tested in Bitwig 6.1, but that evidence does
not validate this 6.1.3 event-driven revision. See `devices/rivet/LIVE-TEST.md`
for historical scope and the next host gate.

Measured constants are labelled in code. Oscillator calibration, drift depth,
feedback shaping and any other areas still marked `TBD-MEASURE` use
conservative original Rivet defaults. They are not parity claims.

## Signal path

- Three free-running oscillators: naive triangle, PolyBLEP saw and pulse.
  Pulses have their analytic mean removed, as an AC-coupled mixer input would.
  Each oscillator has its own slow drift; full drift is 0.05 semitones RMS.
- Mixer with measured taper and switch bleed, LOAD drive, white or
  three-pole pink noise, and a post-VCA feedback path.
- Nonlinear ladder, VCA saturation, then a 5 Hz output DC blocker.
- The core runs at 176.4 or 192 kHz for host rates up to 96 kHz (4x below
  88.2 kHz, 2x below 176.4 kHz). An eighth-order elliptic low-pass at 0.45 x
  host rate precedes decimation; its stopband starts near 0.55 x host rate.
- Contour times are 0..10 dials: `0.001 * 10000^(dial / 10)` seconds. The
  filter contour amount spans 96 semitones.
- Contours run at host rate. The attack charges toward 1.25 and is cut at
  1.0, so the control is the time to the peak. Decay and release share one
  time constant; a disabled release discharges in about 4 ms.
- Glide slews every pitch change. Legato only selects single triggering.
- Modulation bus: oscillator 3 (taken before its mixer switch) crossfaded with
  pink noise, scaled by a squared amount to at most 12 semitones of pitch on
  oscillators 1 and 2 and 36 semitones of cutoff. LFO mode detaches
  oscillator 3 from the keyboard (reference MIDI 36, so `Lo` is about 4.1 Hz)
  and widens its tune control by 4.8.

The cutoff control names the -3 dB point of the complete four-pole response
at zero resonance. The resonance peak therefore sits about 2.3 times higher.
This is a labelling convention, not a tuning error, and is kept from the
earlier revision.

`reference.py` follows the Nitro source statement by statement but does not
smooth controls. Nitro itself cannot be executed offline here, so agreement
between the two is by review, not by measurement.

The ladder uses a warm-started five-variable Newton solve: one nonlinear input
differential pair plus four nonlinear TPT stages. A failed or non-finite solve
falls back to the last stable state. Only the fourth low-pass tap is public in
v1; all stage taps remain internal for tests.
