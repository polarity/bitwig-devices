# Gesture Loop for Bitwig 6.1.3 and 6.1.4

This source snapshot reproduces the published uncompressed Gesture Loop
revision. It captures and plays gestures for the life of the instance.
Recordings are cleared when the instance is reloaded.

Build from the repository root with the Windows 6.1.3 inputs:

```powershell
$inputs = 'local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json'
./.venv/Scripts/python.exe scripts/build-device.py modulators/gesture-loop/legacy-6.1.3 --compiler-inputs $inputs
```

The generated `build/windows-6.1.3/Gesture Loop.bwmodulator` has SHA-256
`6328a94eb15d05b7db2669f75b35ec4586b5c5c870d91906d5125a2442e3e29f`.
For the version with project and preset recall see the
[current workspace](../README.md).
