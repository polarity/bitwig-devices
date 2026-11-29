# Polarity Bitwig Devices

This repository develops, tests and distributes the published Polarity Bitwig
devices, modulators and Grid modules. Private research, unpublished
experiments and historical test records remain in `F:/GitHub/bitwig.devices`.
Keep licensed installation files and generated development output untracked.

Before publishing, run this checkout's `scripts/distribution_catalog.py`
and install its `--install-pre-push-hook` guard in each publishing checkout.
Every published filename needs a matching root README table row with a type,
description and panel column; prose alone does not populate launcher cards.
See the [development guide](docs/development.md#prepare-a-release)
for commands and hook integration.

| Task | Start here |
| --- | --- |
| Add, update or relocate a downloadable build | Follow the [shared packaging manifest](docs/patchbay-launcher.md#devices-modulators-and-grid-modules) and update the matching download links. |
| Install a build or check the supported Bitwig versions | [Installation guide](README.md#install) |
| Develop, build or test a published module | [Developer documentation](docs/README.md) |
| Run an authorized host test | [Controlled Bitwig host testing](docs/BITWIG-TESTING.md) |
| Build your own device | [Bitwig Device Blueprints](https://github.com/polarity/bitwig-devices-blueprint) |

For documentation changes, follow the shared standard at
`F:/GitHub/coding.defaults/documentation-standard.md` when available.

Update the launcher manifest in [bitwig-mods](https://github.com/polarity/bitwig-mods)
first and copy it verbatim to `docs/patchbay-launcher.md` here.
