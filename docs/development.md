# Build and release Bitwig devices

The published devices, modulators and Grid modules have source workspaces in
this checkout. Run the PowerShell commands below from the repository root.

## Set up the toolchain

Use 64-bit Python with wheels for the pinned preflight packages, Rust with
Cargo and a Windows linker, a JDK with `javac`, Git, and local Bitwig Studio
inputs for the exact target. The Windows workflow was verified with Python 3.12.

```powershell
python -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install --no-deps -e tools/nitro_ast
& $python -m pip install -r scripts/requirements-preflight.txt

$bitwig = 'C:\Program Files\Bitwig Studio'
& $python scripts/build-local-host-tools.py `
  --profile-id windows-x86_64-bitwig-6.1.7 `
  --jar (Join-Path $bitwig 'bin\bitwig.jar') `
  --libs (Join-Path $bitwig 'bin\libs.jar') `
  --java (Join-Path $bitwig 'jre\bin\java.exe')
```

Set `$bitwig` to the installation directory for the profile. Repeat setup
with `windows-x86_64-bitwig-6.1.3` and the 6.1.3 installation for the
uncompressed builds. For the optional 6.1.4 reader check, use
`windows-x86_64-bitwig-6.1.4`. The 6.1.3 semantic compiler also needs
`Library/nitro-std` and `Library/nitro-image` alongside its `bin` directory.
Setup checks both JAR hashes, builds the document codec and Java compiler
bridge here, and writes the compiler profile under ignored `local/host-tools/`.
Keep licensed Bitwig files in their installation or in ignored local storage.

The checked-in [compiler profiles](../scripts/compiler_profiles.py) include
macOS profiles. On macOS use `.venv/bin/python` and pass the exact Bitwig JAR
paths and compatible Java executable to `build-local-host-tools.py`.
Workspaces with a macOS 6.1.3 overlay declare it next to their main manifest.
The shared offline LLVM recall harness currently uses Windows.

## Run the offline checks and build

```powershell
$python = '.\.venv\Scripts\python.exe'
$inputs613 = 'local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json'
$inputs617 = 'local/host-tools/windows-x86_64-bitwig-6.1.7/compiler-inputs.json'
& $python scripts/offline-device-matrix.py --compiler-inputs $inputs613
& $python scripts/offline-device-matrix.py --compiler-inputs $inputs617
& $python scripts/build-device.py grid-modules/sonogram --compiler-inputs $inputs617
& $python -m unittest discover -s tests
```

The matrix selects the workspaces for each exact profile. Omit `--only` for
the full matrix or pass the workspace slug to check one module.
The gate checks deterministic output, the document roundtrip, the exact
Nitro compiler, and the workspace's applicable DSP and shader checks.
Continue once the applicable gate reports `PASS (ready-for-controlled-host-test)`.
The matching artifact SHA-256 is recorded under `build/offline-device-matrix/`.

Build each workspace with its named profile. `build-device.py` accepts
multiple workspace paths and writes to each manifest's `output.path`.
`workspace_status.py --require-builds` checks the built artifacts against the
matrix and each workspace's `experiment.json`. Use `--version 6.1.7` to
select the 6.1.7 contracts, including Gesture Loop's version overlay.
Update the experiment record when the intended artifact changes.
The manifest can also declare a help sidecar such as
`resources/Sonogram/resources.properties` next to the built module.

See the [controlled host procedure](BITWIG-TESTING.md) and each workspace's
test plan for live insertion, audio, panel interaction and project or preset recall.

## Reproduce the release variants

| Download | Build route |
| --- | --- |
| 6.1.3–6.1.4 devices | Build the corresponding `devices/` workspace with the Windows 6.1.3 profile. The folder contains uncompressed Nitro. |
| 6.1.3–6.1.4 Gesture Loop | Build the [legacy source snapshot](../modulators/gesture-loop/legacy-6.1.3/README.md) with the Windows 6.1.3 profile. |
| 6.1.7 variants of the older devices | Build and preflight the Windows 6.1.3 devices first, then run `scripts/build-617-collection.py --compiler-inputs $inputs617`. |
| 6.1.7 Gesture Loop, Key Quantizer, Spurlauf and Grid modules | Build the corresponding workspace with the Windows 6.1.7 profile. |

The collection tool checks each baseline build hash against the 6.1.3
matrix. It recompiles the original sources with the 6.1.7 profile, checks
the exact payloads with that version's reader, and writes the variants and
their hashes to `build/bitwig-6.1.7-collection/`. An exact macOS 6.1.7 profile
can also be used for the collection conversion and reader check.

## Prepare a release

1. Copy the verified artifact directly to its top-level `Bitwig-*` release
   directory. Preserve its filename and UUID. Copy any generated resources
   using their paths relative to the artifact directory. Use
   `Get-FileHash -Algorithm SHA256` to verify that each destination matches
   its build output and that the artifact hash matches the offline gate or
   collection receipt.
2. Update the compatibility notes, root README table and preview as needed.
   Run `scripts/device_preview.py <workspace>` to render a new offline preview
   or `scripts/set-device-preview.py <workspace> <png>` to store a cropped
   screenshot. Copy the workspace preview to its existing path under `previews/`.
   Follow the [launcher packaging contract](patchbay-launcher.md#devices-modulators-and-grid-modules).
3. Run the catalog check from this checkout. Use `--revision HEAD` to check
   the files in the current commit. Install the local guard once per
   publishing checkout to validate each outgoing commit.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python scripts/distribution_catalog.py
& $python scripts/distribution_catalog.py --revision HEAD
& $python scripts/distribution_catalog.py --install-pre-push-hook
```

The hook installer updates a previously installed Polarity catalog guard.
For an unrelated pre-push hook or a configured `core.hooksPath`, integrate
`scripts/distribution_catalog.py --pre-push` with the existing hook.
