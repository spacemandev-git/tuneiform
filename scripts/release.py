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


def main():
    env = os.environ
    # Portable code for every CPU of the target, and no updates against the
    # real release feed while the archives are tested.
    env.setdefault("BLOOD_CPU", "x86-64" if SYSTEM == "Windows" else "generic")
    env.setdefault("TUNEIFORM_AUTO_UPDATE", "0")
    if SYSTEM == "Linux":
        env.setdefault("BLOOD_NO_RELR", "1")
    python = sys.executable
    run(python, "scripts/build.py", "--package")
    if SYSTEM == "Linux":
        check_glibc(ROOT / "terminal" / "tuneiform")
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
