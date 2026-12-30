"""Build-time tooling only. Archives contain native executables with no interpreter."""
import argparse
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import socket
import subprocess
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
TERMINAL = ROOT / "terminal"
MACOS = ROOT / "macos"
MARK = ROOT / "docs/tuneiform.svg"
SYSTEM = {"Darwin": "macos", "Windows": "windows", "Linux": "linux"}[platform.system()]
ARCH = {"arm64": "arm64", "aarch64": "arm64", "amd64": "x64", "x86_64": "x64"}[platform.machine().lower()]
TARGET = f"{SYSTEM}-{ARCH}"
SUFFIX = ".exe" if SYSTEM == "windows" else ""
TUI = TERMINAL / ("tuneiform" + SUFFIX)
GUI = TERMINAL / "tuneiform-mac"
APP_EXECUTABLE = Path("Tuneiform.app/Contents/MacOS/Tuneiform")
HOME = Path.home() / ".blood"
VERSION = re.search(r'const VERSION: str = "([^"]+)"', (TERMINAL / "engine.blood").read_text())[1]
# Blood requires three fields in the Windows VERSIONINFO resource. Keep
# the release label (including a two-field label like 0.12) on downloads.
PACKAGE_VERSION = VERSION + ".0" if VERSION.count(".") == 1 else VERSION
for folder in (TERMINAL, MACOS):
    if re.search(r'version: "([^"]+)"', (folder / "package.blood").read_text())[1] != PACKAGE_VERSION:
        raise RuntimeError(f"{folder.name}/package.blood must use version {PACKAGE_VERSION}")
TOOLCHAIN = re.search(r'toolchain: "([^"]+)"', (TERMINAL / "package.blood").read_text())[1]
BLOOD = os.environ.get("BLOOD") or shutil.which("blood") or HOME / "bin" / ("blood" + SUFFIX)


def build(folder, binary, tests):
    def blood(*args):
        subprocess.run([BLOOD, *args], cwd=folder, check=True)

    lock = folder / "package.lock"
    original = lock.read_bytes()
    blood("pkg", "fetch")
    if lock.read_bytes() != original:
        raise RuntimeError("Dependency lock changed during fetch")
    if tests:
        for action in ("test", "check", "lint"):
            blood(action, "--frozen")
    blood("build", "--frozen", "-o", binary)


def rasterize(source, size, output):
    subprocess.run(["sips", "-s", "format", "png", "-z", str(size), str(size), source,
                    "--out", output], check=True, stdout=subprocess.DEVNULL)


def app_icon(work, resources):
    # Frame the same transparent toolbar mark for Finder and the Dock.
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    svg = ET.fromstring('''<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 160 160">
        <defs><linearGradient id="tile" x2="0" y2="1">
            <stop stop-color="#24262e"/><stop offset="1" stop-color="#080809"/>
        </linearGradient></defs>
        <rect x="14" y="14" width="132" height="132" rx="30" fill="url(#tile)" stroke="#383a43"/>
        <g transform="translate(30 30)"/>
    </svg>''')
    svg[-1].extend(ET.parse(MARK).getroot())
    source = work / "icon.svg"
    ET.ElementTree(svg).write(source, encoding="utf-8")
    icons = work / "Tuneiform.iconset"
    icons.mkdir()
    for size in (16, 32, 128, 256, 512):
        for scale, suffix in ((1, ""), (2, "@2x")):
            rasterize(source, size * scale, icons / f"icon_{size}x{size}{suffix}.png")
    resources.mkdir()
    subprocess.run(["iconutil", "-c", "icns", icons, "-o", resources / "Tuneiform.icns"], check=True)


def set_update_target(folder, target):
    source = folder / "update_target.blood"
    text = source.read_text(encoding="utf-8")
    marker = 'priv const UPDATE_TARGET: str = ""'
    if text.count(marker) != 1:
        raise RuntimeError("Expected an empty update target in the development source")
    source.write_text(text.replace(marker, f'priv const UPDATE_TARGET: str = "{target}"'), encoding="utf-8")


def stage_terminal(folder):
    for path in [*TERMINAL.glob("*.blood"), TERMINAL / "package.lock"]:
        shutil.copy2(path, folder)
    set_update_target(folder, TARGET)


def build_terminal(tests, release):
    if not release:
        build(TERMINAL, TUI, tests)
        return
    with tempfile.TemporaryDirectory(prefix="tuneiform-terminal-") as temp:
        folder = Path(temp)
        stage_terminal(folder)
        build(folder, TUI, tests)


def stage_window(folder, release):
    for path in TERMINAL.glob("*.blood"):
        if path.name not in ("package.blood", "main.blood"):
            shutil.copy2(path, folder)
    for path in [*MACOS.glob("*.blood"), MACOS / "package.lock"]:
        if (folder / path.name).exists():
            raise RuntimeError(f"Native file would overwrite shared source: {path.name}")
        shutil.copy2(path, folder)
    if release:
        set_update_target(folder, TARGET + "-app")
    # Embed the mark so the standalone executable needs no resource path.
    png = folder / "mark.png"
    rasterize(MARK, 96, png)
    data = "".join(f"\\x{byte:02x}" for byte in png.read_bytes())
    (folder / "mark.blood").write_text(
        'namespace tuneiform\n\npriv fn brand_image() -> Option<image.Image> {\n'
        '    (try image.decode(b"' + data + '", image.Caps { max_pixels: 96 * 96 })).ok()\n}\n')


def build_window(tests, release):
    # The terminal build never links the macOS GUI libraries.
    with tempfile.TemporaryDirectory(prefix="tuneiform-window-") as temp:
        folder = Path(temp)
        stage_window(folder, release)
        build(folder, GUI, tests)


def verify(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    env = dict(os.environ, PORT=port, TUNEIFORM_AUTO_UPDATE="0", TUNEIFORM_HOME=str(directory.parent / "data"))
    env["PATH"] = os.path.join(os.environ["SystemRoot"], "System32") if SUFFIX else "/usr/bin:/bin"
    binary = directory / TUI.name
    version = subprocess.check_output([binary, "--version"], cwd=directory, env=env, timeout=20)
    if version.decode().strip() != "Tuneiform " + VERSION:
        raise RuntimeError("Unexpected executable version")
    subprocess.run([binary, "--check"], cwd=directory, env=env, check=True, timeout=45)
    if SYSTEM == "macos":
        exe = directory / APP_EXECUTABLE
        sizes = []
        for screen, card, compact in [("board", "", "0"), ("narrow", "", "1"),
                                      ("thread", "t3:studio:run-0-1", "0"),
                                      ("live", "", "0"), ("fleet", "", "0"),
                                      ("fleet", "", "1"), ("services", "", "1"), ("themes", "", "1"),
                                      ("new", "", "0"), ("new", "", "1"),
                                      ("map-done", "", "0"), ("map", "", "1")]:
            capture = directory.parent / f"{screen}-{compact}.png"
            demo = dict(env, TUNEIFORM_DEMO_SCREENSHOT=str(capture), TUNEIFORM_DEMO_COMPACT=compact,
                        TUNEIFORM_DEMO_CARD=card, TUNEIFORM_DEMO_PAGE=screen, TUNEIFORM_DEMO_SEARCH="")
            subprocess.run([exe, "--demo"], env=demo, cwd=directory, timeout=45, check=True)
            if capture.stat().st_size < 10000:
                raise RuntimeError(f"Native window did not render {screen}")
            sizes.append(int.from_bytes(capture.read_bytes()[16:20], "big"))
        if sizes[0] <= sizes[1] or sizes[0] != sizes[2]:
            raise RuntimeError("Native window did not change width")


def package():
    if TARGET != os.environ.get("TARGET", TARGET):
        raise RuntimeError("Runner architecture differs from release target")
    if os.environ.get("GITHUB_REF_TYPE") == "tag" and os.environ["GITHUB_REF_NAME"] != "v" + VERSION:
        raise RuntimeError("The tag must match the Tuneiform release version")
    name = f"tuneiform-v{VERSION}-{TARGET}"
    tools = Path(os.environ.get("BLOOD_ROOT", HOME / "toolchains" / ("v" + TOOLCHAIN)))
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        folder = work / name
        folder.mkdir()
        for path in (TUI, ROOT / "README.md", ROOT / "tuneiform.example.json"):
            shutil.copy2(path, folder)
        shutil.copytree(ROOT / "docs", folder / "docs", ignore=shutil.ignore_patterns(".*"))
        for notice in ("LICENSE", "THIRD-PARTY-NOTICES.md", "UNICODE-LICENSE.txt"):
            shutil.copy2(tools / notice, folder / ("Blood-" + notice))
        if SYSTEM == "macos":
            contents = folder / "Tuneiform.app/Contents"
            (contents / "MacOS").mkdir(parents=True)
            shutil.copy2(GUI, folder / APP_EXECUTABLE)
            app_icon(work, contents / "Resources")
            info = dict(CFBundleIdentifier="com.github.spacemandev-git.tuneiform",
                        CFBundleExecutable="Tuneiform", CFBundleName="Tuneiform",
                        CFBundleIconFile="Tuneiform.icns",
                        CFBundlePackageType="APPL", CFBundleVersion=VERSION,
                        CFBundleShortVersionString=VERSION, NSHighResolutionCapable=True)
            (contents / "Info.plist").write_bytes(plistlib.dumps(info))
            subprocess.run(["plutil", "-lint", contents / "Info.plist"], check=True)
        archive = Path(shutil.make_archive(str(folder), "zip" if SUFFIX else "gztar", work, name))
        install = work / "installed copy"
        shutil.unpack_archive(archive, install)
        installed = install / name
        verify(installed)
        release = ROOT / "release"
        release.mkdir(exist_ok=True)
        shutil.copy2(archive, release / archive.name)
        # Ship the exact executables verified after extracting the archive.
        shutil.copy2(installed / TUI.name, release / f"{name}.ota")
        if SYSTEM == "macos":
            shutil.copy2(installed / APP_EXECUTABLE, release / f"{name}-app.ota")
        print("Verified", archive.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--mac", action="store_true", help="Build only the native macOS app executable")
    parser.add_argument("--package", action="store_true", help="Build and verify the release archive and .ota updates")
    options = parser.parse_args()
    if options.mac and (SYSTEM != "macos" or options.package):
        parser.error("--mac requires macOS and cannot be combined with --package")
    tests = options.test or options.package
    if not options.mac:
        build_terminal(tests, options.package)
    if SYSTEM == "macos" and (options.mac or tests):
        build_window(tests, options.package)
    if options.package:
        package()
