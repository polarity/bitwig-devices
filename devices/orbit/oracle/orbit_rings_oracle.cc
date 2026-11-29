// Deterministic 48 kHz reference-vector generator for the unmodified Rings DSP.
// Copyright 2026 Robert Agthe. MIT license; see components/orbit/THIRD-PARTY-NOTICES.md.

#include <array>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>

#include "rings/dsp/part.h"
#include "stmlib/utils/random.h"

namespace {

constexpr std::uint32_t kSampleRate = 48000;
constexpr std::size_t kBlockSize = 24;
constexpr std::size_t kFrames = kSampleRate * 2;
std::uint16_t reverb_buffer[32768];

void write_case(const std::filesystem::path& output, int model, int voices,
                bool internal_strike) {
  stmlib::Random::Seed(0x210000u + static_cast<std::uint32_t>(model * 32 + voices * 2 + internal_strike));
  rings::Part part;
  part.Init(reverb_buffer);
  part.set_model(static_cast<rings::ResonatorModel>(model));
  part.set_polyphony(voices);

  rings::Patch patch{};
  patch.structure = 0.25f;
  patch.brightness = 0.5f;
  patch.damping = 0.5f;
  patch.position = 0.5f;
  rings::PerformanceState performance{};
  performance.internal_exciter = internal_strike;
  performance.internal_strum = false;
  performance.internal_note = false;
  performance.tonic = 48.0f;
  performance.note = 0.0f;
  performance.fm = 0.0f;
  performance.chord = 0;

  std::ofstream stream(output, std::ios::binary);
  if (!stream) throw std::runtime_error("cannot open output: " + output.string());
  for (std::size_t frame = 0; frame < kFrames; frame += kBlockSize) {
    std::array<float, kBlockSize> input{};
    std::array<float, kBlockSize> odd{};
    std::array<float, kBlockSize> even{};
    performance.strum = frame == 0;
    if (!internal_strike && frame == 0) input[0] = 1.0f;
    part.Process(performance, patch, input.data(), odd.data(), even.data(), kBlockSize);
    for (std::size_t index = 0; index < kBlockSize; ++index) {
      const std::array<float, 2> sample{odd[index], even[index]};
      stream.write(reinterpret_cast<const char*>(sample.data()), sizeof(sample));
    }
  }
}

}  // namespace

int main(int argc, char** argv) {
  try {
    if (argc != 2) {
      std::cerr << "usage: orbit_rings_oracle <output-directory>\n";
      return 2;
    }
    const std::filesystem::path output = argv[1];
    std::filesystem::create_directories(output);
    const char* models[] = {"modal", "sympathetic", "nonlinear"};
    for (int model = 0; model < 3; ++model) {
      for (int voices : {1, 2, 4}) {
        for (bool internal : {false, true}) {
          const std::string stimulus = internal ? "strike" : "impulse";
          const auto name = std::string(models[model]) + "_p" + std::to_string(voices) +
                            "_" + stimulus + ".f32";
          write_case(output / name, model, voices, internal);
        }
      }
    }
    std::cout << "generated 18 deterministic 48 kHz stereo vectors\n";
    return 0;
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
