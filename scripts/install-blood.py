"""Install the pinned upstream compiler on a clean machine or container after checking its digest.

Prints `BLOOD=…` and `BLOOD_ROOT=…` for `eval "$(python3 scripts/install-blood.py)"`.
"""
import hashlib
import os
from pathlib import Path
import platform
import shlex
import subprocess
import sys
import tempfile

VERSION = "0.0.26"
FILES = {
    "macos-arm64": ("macos-arm64.tar.gz", "d057a989731a975d68da322a5cee546b72dff5a0553ae9a7df0bf3cdbe2bf028"),
    "linux-x64": ("linux-x86_64.tar.gz", "48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6"),
    "linux-arm64": ("linux-arm64.tar.gz", "5dfb7513c951b806aa32caf6c2bfedefd07e509571634624f5f27062ad219870"),
    "windows-x64": ("windows-x86_64.zip", "99ce754484151e748bb0a02d67c5e2889c25ba56f1b1a805a28bc4d96d3f3cbb"),
}

system = {"Darwin": "macos", "Windows": "windows", "Linux": "linux"}[platform.system()]
arch = {"arm64": "arm64", "aarch64": "arm64", "amd64": "x64", "x86_64": "x64"}[platform.machine().lower()]
target = os.environ.get("TARGET") or f"{system}-{arch}"
suffix, digest = FILES[target]
for folder in ("terminal", "macos"):
    if f'toolchain: "{VERSION}"' not in Path(folder, "package.blood").read_text():
        raise ValueError("Update the pinned toolchain and digests together")
root = Path(tempfile.mkdtemp(prefix="blood-", dir=os.environ.get("RUNNER_TEMP")))
archive = root / f"blood-{VERSION}-{suffix}"
url = f"https://github.com/anomalyco/blood/releases/download/v{VERSION}/{archive.name}"
subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", archive, url], check=True)
if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
    raise ValueError("Compiler checksum mismatch")
subprocess.run(["tar", "-xf", archive, "-C", root], check=True)
archive.unlink()
compiler = root / ("bin/blood.exe" if platform.system() == "Windows" else "blood")
subprocess.run([compiler, "--version"], check=True, stdout=sys.stderr)
lines = f"BLOOD={shlex.quote(str(compiler))}\nBLOOD_ROOT={shlex.quote(str(root))}\n"
if os.environ.get("GITHUB_ENV"):
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env:
        env.write(f"BLOOD={compiler}\nBLOOD_ROOT={root}\n")
else:
    print(lines, end="")
