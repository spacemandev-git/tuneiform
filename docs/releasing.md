# Releasing

Tuneiform releases are built on the maintainers' own machines instead of hosted CI: one machine per target, all from the same tagged commit. Every machine builds, extracts and tests its own archive. The files are then collected in one folder and published together, so the update feed never sees a partial release.

| Target | Build on | Command, from the repository root |
| --- | --- | --- |
| `macos-arm64` | macOS 15+ on Apple Silicon | `python3 scripts/release.py` |
| `windows-x64` | Windows on x64 with Blood's Windows setup | `python scripts/release.py` |
| `linux-x64` | Linux on x64 with podman or docker | `sh scripts/linux-release.sh` |
| `linux-arm64` | Linux on Arm64 with podman or docker | `sh scripts/linux-release.sh` |

1. Set `VERSION` in `terminal/engine.blood` and the matching `version` in `terminal/package.blood` and `macos/package.blood`. Update the README download links, then commit and tag the commit `v<VERSION>`.
2. On each build machine, check out the tag and run the command for its target. `scripts/release.py` builds with `BLOOD_CPU=generic` (`x86-64` on Windows) so the executables run on every CPU of the target, then runs the integration, fleet sharing, update and terminal tests against the extracted archive. On Linux it also refuses executables that need a glibc newer than 2.34. `scripts/linux-release.sh` runs it inside `debian:bookworm-slim` with clang 16 and installs the pinned Blood compiler after checking its SHA-256 digest.
3. Collect the files from each machine's `release/` folder in one place. The full set is four archives (`.zip` for Windows, `.tar.gz` otherwise), four `.ota` executables and `tuneiform-v<VERSION>-macos-arm64-app.ota`. Compare their SHA-256 digests with the ones each build printed.
4. Push the commit and the tag. In a clone whose `origin` is the GitHub repository, run `python3 scripts/publish.py v<VERSION> <folder>`. It checks that every file is present, writes `SHA256SUMS.txt` and creates the release as a draft. It makes the release public only after every file has been uploaded.

Installed copies update from the latest release. Keep the file names unchanged, because the updater looks for `tuneiform-<tag>-<target>.ota`.
