cmake_minimum_required(VERSION 3.20)
project(orbit_rings_oracle LANGUAGES CXX)

set(RINGS_SOURCE_ROOT "F:/GitHub/3rdParty/Mutable-Instruments-Eurorack" CACHE PATH
    "Path to the pinned Mutable Instruments Eurorack checkout")
if(NOT EXISTS "${RINGS_SOURCE_ROOT}/rings/dsp/part.cc")
  message(FATAL_ERROR "RINGS_SOURCE_ROOT does not contain rings/dsp/part.cc")
endif()

set(RINGS_RESOURCES_SOURCE "${RINGS_SOURCE_ROOT}/rings/resources.cc")
if(MSVC)
  # MSVC rejects the two generated zero-length pointer tables used by GCC.
  # They are unused by Rings. Generate a build-local, one-null-entry equivalent
  # without changing the pinned checkout or any lookup-table sample.
  file(READ "${RINGS_RESOURCES_SOURCE}" RINGS_RESOURCES_TEXT)
  string(REGEX REPLACE
    "const int16_t\\* lookup_table_int16_table\\[\\] = \\{[ \r\n]*\\};"
    "const int16_t* lookup_table_int16_table[1] = { nullptr };"
    RINGS_RESOURCES_TEXT "${RINGS_RESOURCES_TEXT}")
  string(REGEX REPLACE
    "const uint32_t\\* lookup_table_uint32_table\\[\\] = \\{[ \r\n]*\\};"
    "const uint32_t* lookup_table_uint32_table[1] = { nullptr };"
    RINGS_RESOURCES_TEXT "${RINGS_RESOURCES_TEXT}")
  set(RINGS_RESOURCES_SOURCE "${CMAKE_CURRENT_BINARY_DIR}/resources_msvc.cc")
  file(WRITE "${RINGS_RESOURCES_SOURCE}" "${RINGS_RESOURCES_TEXT}")
endif()

add_executable(orbit_rings_oracle
  orbit_rings_oracle.cc
  "${RINGS_SOURCE_ROOT}/rings/dsp/fm_voice.cc"
  "${RINGS_SOURCE_ROOT}/rings/dsp/part.cc"
  "${RINGS_SOURCE_ROOT}/rings/dsp/resonator.cc"
  "${RINGS_SOURCE_ROOT}/rings/dsp/string.cc"
  "${RINGS_RESOURCES_SOURCE}"
  "${RINGS_SOURCE_ROOT}/stmlib/dsp/units.cc"
  "${RINGS_SOURCE_ROOT}/stmlib/utils/random.cc"
)
target_include_directories(orbit_rings_oracle PRIVATE "${RINGS_SOURCE_ROOT}")
target_compile_features(orbit_rings_oracle PRIVATE cxx_std_17)
target_compile_definitions(orbit_rings_oracle PRIVATE TEST _USE_MATH_DEFINES)
if(MSVC)
  target_compile_options(orbit_rings_oracle PRIVATE /W4 /permissive- /arch:SSE2)
else()
  target_compile_options(orbit_rings_oracle PRIVATE -Wall -Wextra -msse2)
endif()
