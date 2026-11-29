# Third-party notices

## Mutable Instruments Rings and stmlib

Orbit contains an original Nitro-language adaptation of algorithms from the
Rings and stmlib source trees by Emilie Gillet. Those source files are provided
under the MIT License.

Copyright 2012–2015 Emilie Gillet

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of
the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

### Adapted algorithm families

- `rings/dsp/resonator.cc`: modal filter bank, stiffness, damping and Odd/Even
  partial accumulation.
- `rings/dsp/string.cc`: interpolated comb string, damping, pickup position and
  nonlinear dispersion behavior.
- `rings/dsp/plucker.h`, `rings/dsp/part.cc`: internal excitation, voice
  rotation, model gains and sympathetic-string layout.
- `rings/dsp/limiter.h`, `rings/dsp/onset_detector.h`,
  `rings/dsp/note_filter.h`: bounded output, transient handling and note
  smoothing concepts.
- `stmlib/dsp/filter.h`, `stmlib/dsp/delay_line.h`,
  `stmlib/utils/random.*`: filter, delay interpolation and deterministic RNG
  techniques.

Orbit is not an official Mutable Instruments product. It does not use the
Mutable Instruments name, logo, module name or panel artwork as its product
identity.
