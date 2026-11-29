# Controlled Bitwig host testing

Use the exact Bitwig version and platform listed in the workspace manifest.
Run the offline gate and check the artifact hash before starting a live test.

1. Close Bitwig before changing the Patchbay configuration. Save the
   existing folder settings and hashes of any files that will be replaced.
   Register only the candidate folder with Patchbay. Keep other copies of
   the same device UUID out of the scanned folders.
2. Launch Bitwig through Patchbay. Use a disposable project or a copy of a
   test project and insert a fresh device instance. Check the relevant
   workspace procedure for UI, audio and modulation tests.
3. For saved state, use non-default values and a nonzero signal or recording.
   Test a preset and a saved project after a full restart where applicable.
   Confirm the recalled state before touching any controls.
4. Record the artifact SHA-256, Bitwig build and platform, exact actions,
   observed behavior and any relevant log errors. Close Bitwig, restore
   the previous settings and files, and verify the restored hashes.

The first use of a custom Nitro device can exercise a cold compiler path.
Repeat insertion in a fresh session and observe the Bitwig and audio-engine
logs. Keep an isolated test project for diagnostics. Production installation
files stay read-only during routine development.
