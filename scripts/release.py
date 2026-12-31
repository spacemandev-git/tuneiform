"""Build, verify and test this platform's release archive and .ota updates.

Run from the repository root on each release machine. Linux targets must
build inside Debian 12 (see scripts/linux-release.sh) so the executables run
with glibc 2.34. Publish the collected files with scripts/publish.py.
"""
import hashlib
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = platform.system()
GLIBC_LIMIT = (2, 34)


def run(*args):
    print("+", " ".join(str(arg) for arg in args), flush=True)
    subprocess.run([str(arg) for arg in args], cwd=ROOT, check=True)


def check_glibc(binary):
    """Refuse Linux executables that need a newer glibc than Debian 12 ships."""
    symbols = subprocess.run(["readelf", "--version-info", binary], check=True,
                             capture_output=True, text=True).stdout
    if "GLIBC_ABI_DT_RELR" in symbols:
        raise SystemExit("The executable needs GLIBC_ABI_DT_RELR. Build with BLOOD_NO_RELR=1 inside Debian 12.")
    versions = {tuple(int(part) for part in found.rstrip(".").split("."))
                for found in re.findall(r"GLIBC_([0-9][0-9.]*)", symbols)}
    if not versions:
        raise SystemExit("No glibc version references found")
    newest = max(versions)
    if newest > GLIBC_LIMIT:
        raise SystemExit(f"The executable needs glibc {'.'.join(map(str, newest))}. Build inside Debian 12.")
    print("glibc requirement:", ".".join(map(str, newest)))


def check_macos():
    """Confirm the macOS release is signed, notarized and complete."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import build

    _, team_id = build.find_developer_id()
    name = f"tuneiform-v{build.VERSION}-{build.TARGET}"
    release = ROOT / "release"
    expected = [f"{name}.tar.gz", f"{name}.ota", f"{name}-app.ota", f"{name}-app.zip"]
    missing = [item for item in expected if not (release / item).is_file() or (release / item).stat().st_size == 0]
    if missing:
        raise SystemExit("Missing or empty macOS release files: " + ", ".join(missing))

    tui = ROOT / "terminal" / "tuneiform"
    gui = ROOT / "terminal" / "tuneiform-mac"
    build.verify_macos_signature(tui, team_id, bundle=False, notarized=False)
    if (release / f"{name}.ota").read_bytes() != tui.read_bytes():
        raise SystemExit(f"release/{name}.ota does not match terminal/tuneiform")
    if (release / f"{name}-app.ota").read_bytes() != gui.read_bytes():
        raise SystemExit(f"release/{name}-app.ota does not match terminal/tuneiform-mac")

    for label, binary in (("terminal/tuneiform", tui), ("terminal/tuneiform-mac", gui)):
        display = subprocess.run(
            ["/usr/bin/codesign", "--display", "--verbose=2", "--", str(binary)],
            check=True, capture_output=True, text=True,
        )
        info = (display.stdout or "") + (display.stderr or "")
        if f"TeamIdentifier={team_id}" not in info or not re.search(r"^CodeDirectory .*\(runtime\)", info, re.M):
            raise SystemExit(f"{label} is missing Developer ID or Hardened Runtime flags:\n{info}")

    # Verify the signed and notarized Tuneiform.app from the -app.zip update
    # archive, then confirm terminal/tuneiform-mac matches its sealed executable
    # (codesign --verify on a bare Mach-O copied out of a bundle fails because
    # its CodeDirectory seals Info.plist and _CodeSignature/CodeResources).
    with tempfile.TemporaryDirectory(prefix="tuneiform-release-verify-") as temp:
        unpacked = Path(temp)
        run("/usr/bin/ditto", "-x", "-k", release / f"{name}-app.zip", unpacked)
        app = unpacked / "Tuneiform.app"
        build.verify_macos_signature(app, team_id, bundle=True, notarized=True)
        if gui.read_bytes() != (unpacked / build.APP_EXECUTABLE).read_bytes():
            raise SystemExit("terminal/tuneiform-mac does not match the signed Tuneiform.app executable")


def main():
    env = os.environ
    # Portable code for every CPU of the target, and no updates against the
    # real release feed while the archives are tested.
    env.setdefault("BLOOD_CPU", "x86-64" if SYSTEM == "Windows" else "generic")
    env.setdefault("TUNEIFORM_AUTO_UPDATE", "0")
    if SYSTEM == "Linux":
        env.setdefault("BLOOD_NO_RELR", "1")
    python = sys.executable
    # On macOS, never pass --unsigned or --skip-notarize; releases must be
    # signed with Developer ID and notarized by Apple.
    run(python, "scripts/build.py", "--package")
    if SYSTEM == "Linux":
        check_glibc(ROOT / "terminal" / "tuneiform")
    if SYSTEM == "Darwin":
        check_macos()
    run(python, "tests/integration.py")
    run(python, "tests/fleet_serve.py")
    run(python, "tests/update_smoke.py")
    if SYSTEM != "Windows":
        run(python, "tests/terminal_smoke.py")
    release = ROOT / "release"
    print("Release files:")
    for path in sorted(release.glob("tuneiform-*")):
        print(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}")


if __name__ == "__main__":
    main()
