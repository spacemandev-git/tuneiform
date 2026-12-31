"""Publish a GitHub release from the files built on each platform.

    python3 scripts/publish.py v0.16 path/to/collected/files

Run from a clone whose `origin` is the GitHub repository (or set GH_REPO),
after pushing the tag. Every platform's archive and .ota files must be
present. The release stays a draft until all files are uploaded.
"""
import hashlib
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
TARGETS = ("windows-x64", "macos-arm64", "linux-x64", "linux-arm64")
NOTES = """Extract the archive for your operating system and CPU. Run `./tuneiform --demo` on macOS or Linux, or `.\\tuneiform.exe --demo` in Windows PowerShell.

The `.ota` and `-macos-arm64-app.zip` files are updates for existing installations. For a new installation, download the `.zip` or `.tar.gz` archive.

For your own workspace, run without `--demo`. Press **c** and paste your T3 Code MCP URL. Selecting a writable T3 project and creating a task queues real work automatically. Pause dispatch in Workspace.

Linux requires glibc 2.34 or newer. The macOS archive includes Tuneiform.app for Apple Silicon on macOS 15 or newer. Windows support is experimental. macOS builds (`Tuneiform.app` and `tuneiform`) are signed with a Developer ID certificate and notarized by Apple; Linux and Windows builds are unsigned.

If you installed `Tuneiform.app` from v0.16 or earlier and want the signed and notarized app, install `Tuneiform.app` from the macOS archive once; future updates replace the whole bundle and keep the signature intact.
"""


def release_files(tag):
    archives = [f"tuneiform-{tag}-{target}.{'zip' if target.startswith('windows') else 'tar.gz'}" for target in TARGETS]
    updates = [
        *[f"tuneiform-{tag}-{target}.ota" for target in TARGETS],
        f"tuneiform-{tag}-macos-arm64-app.ota",
        f"tuneiform-{tag}-macos-arm64-app.zip",
    ]
    return archives + updates


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    tag, folder = sys.argv[1], Path(sys.argv[2]).resolve()
    version = re.search(r'const VERSION: str = "([^"]+)"', (ROOT / "terminal/engine.blood").read_text())[1]
    if tag != "v" + version:
        raise SystemExit(f"The tag must be v{version}")
    names = release_files(tag)
    missing = [name for name in names if not (folder / name).is_file() or (folder / name).stat().st_size == 0]
    if missing:
        raise SystemExit("Missing or empty: " + ", ".join(missing))
    sums = "".join(f"{hashlib.sha256((folder / name).read_bytes()).hexdigest()}  {name}\n" for name in names)
    (folder / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")
    (folder / "notes.md").write_text(NOTES, encoding="utf-8")
    print(sums, end="")
    subprocess.run(["gh", "release", "create", tag, "--verify-tag", "--draft",
                    "--title", f"Tuneiform {tag}", "--notes-file", folder / "notes.md", "--generate-notes",
                    *[folder / name for name in names], folder / "SHA256SUMS.txt"], cwd=ROOT, check=True)
    subprocess.run(["gh", "release", "edit", tag, "--draft=false"], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
