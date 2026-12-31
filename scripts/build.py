"""Build-time tooling only. Archives contain native executables with no interpreter."""
import argparse
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import socket
import subprocess
import sys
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


def set_update_target(folder, target, team_id=""):
    source = folder / "update_target.blood"
    text = source.read_text(encoding="utf-8")
    marker = 'priv const UPDATE_TARGET: str = ""'
    if text.count(marker) != 1:
        raise RuntimeError("Expected an empty update target in the development source")
    text = text.replace(marker, f'priv const UPDATE_TARGET: str = "{target}"')
    if team_id:
        if not re.fullmatch(r"[A-Z0-9]{10}", team_id):
            raise RuntimeError(f"Invalid Apple Team ID: {team_id!r}")
        team_marker = 'priv const UPDATE_TEAM_ID: str = ""'
        if text.count(team_marker) != 1:
            raise RuntimeError("Expected an empty update team ID in the development source")
        text = text.replace(team_marker, f'priv const UPDATE_TEAM_ID: str = "{team_id}"')
    source.write_text(text, encoding="utf-8")


def _team_id_from_identity(identity):
    match = re.search(r"\(([A-Z0-9]{10})\)\s*$", identity)
    if not match:
        raise RuntimeError(
            f"Could not extract a 10-character Apple Team ID from signing identity {identity!r}. "
            'Expected a "Developer ID Application: ... (<TEAM_ID>)" identity.'
        )
    return match.group(1)


def find_developer_id():
    env_identity = os.environ.get("TUNEIFORM_SIGN_IDENTITY", "").strip()
    is_sha1 = bool(env_identity and re.fullmatch(r"[0-9A-Fa-f]{40}", env_identity))
    if env_identity and not is_sha1 and not env_identity.startswith("Developer ID Application: "):
        raise RuntimeError(
            f'TUNEIFORM_SIGN_IDENTITY {env_identity!r} must be a 40-hex SHA-1 fingerprint or start with '
            '"Developer ID Application: ".'
        )

    output = subprocess.check_output(["security", "find-identity", "-v", "-p", "codesigning"], text=True)
    entries = []
    for line in output.splitlines():
        match = re.match(
            r'^\s*\d+\)\s+([0-9A-Fa-f]{40})\s+"(Developer ID Application: [^"]+)"\s*$', line
        )
        if match:
            entries.append((match.group(1), match.group(2)))

    if env_identity:
        if is_sha1:
            for sha1, name in entries:
                if sha1.lower() == env_identity.lower():
                    return env_identity, _team_id_from_identity(name)
            raise RuntimeError(
                f"TUNEIFORM_SIGN_IDENTITY {env_identity!r} did not match a valid Developer ID Application identity."
            )
        matches = [name for _, name in entries if name == env_identity]
        if not matches:
            raise RuntimeError(
                f"TUNEIFORM_SIGN_IDENTITY {env_identity!r} did not match a valid Developer ID Application identity "
                "in the keychain."
            )
        if len(matches) > 1:
            raise RuntimeError(
                f"TUNEIFORM_SIGN_IDENTITY {env_identity!r} matched multiple Developer ID Application identities; "
                "set TUNEIFORM_SIGN_IDENTITY to the 40-hex SHA-1 fingerprint instead."
            )
        return env_identity, _team_id_from_identity(env_identity)

    identities = [name for _, name in entries]
    if not identities:
        raise RuntimeError(
            'No valid "Developer ID Application" signing identity found in the keychain. '
            "Install a Developer ID Application certificate, or pass --unsigned for an unsigned local dev package."
        )
    if len(identities) > 1:
        found = ", ".join(repr(item) for item in identities)
        raise RuntimeError(
            f"Multiple Developer ID Application identities found ({found}). "
            "Set TUNEIFORM_SIGN_IDENTITY to choose one."
        )
    identity = identities[0]
    return identity, _team_id_from_identity(identity)


def codesign_requirement(team_id, bundle=True):
    if not re.fullmatch(r"[A-Z0-9]{10}", team_id):
        raise RuntimeError(f"Invalid Apple Team ID: {team_id!r}")
    identifier = "com.github.spacemandev-git.tuneiform" if bundle else "com.github.spacemandev-git.tuneiform.cli"
    return (
        f'=anchor apple generic and identifier "{identifier}" and '
        "certificate 1[field.1.2.840.113635.100.6.2.6] and "
        "certificate leaf[field.1.2.840.113635.100.6.1.13] and "
        f'certificate leaf[subject.OU] = "{team_id}"'
    )


def check_macos_dylibs(path):
    output = subprocess.check_output(["otool", "-L", str(path)], text=True)
    deps = []
    for line in output.splitlines()[1:]:
        stripped = line.strip()
        if not stripped or stripped.endswith(":"):
            continue
        dep = stripped.split(" (", 1)[0]
        deps.append(dep)
        if not (dep.startswith("/usr/lib/") or dep.startswith("/System/Library/Frameworks/")):
            raise RuntimeError(f"Unexpected non-system dylib linked in {path}: {dep}")
    if not deps:
        raise RuntimeError(f"No linked libraries reported by otool -L for {path}")


def verify_macos_signature(path, team_id, bundle=True, notarized=False):
    cmd = ["/usr/bin/codesign", "--verify"]
    if bundle:
        cmd.append("--deep")
    cmd.extend(["--strict", "--verbose=2"])
    if team_id:
        cmd.extend(["-R", codesign_requirement(team_id, bundle=bundle)])
    cmd.extend(["--", str(path)])
    subprocess.run(cmd, check=True)
    if bundle and notarized:
        subprocess.run(["xcrun", "stapler", "validate", str(path)], check=True)
        assess = subprocess.run(
            ["/usr/sbin/spctl", "--assess", "--type", "execute", "--verbose=4", str(path)],
            capture_output=True, text=True,
        )
        combined = (assess.stdout or "") + (assess.stderr or "")
        if assess.returncode != 0 or "Notarized Developer ID" not in combined:
            raise RuntimeError(
                f"spctl assessment failed for {path} (exit {assess.returncode}):\n{combined.strip()}"
            )


def sign_macos(folder, identity, team_id):
    app = folder / "Tuneiform.app"
    cli = folder / TUI.name
    subprocess.run(["xattr", "-cr", str(app)], check=True)
    subprocess.run(["xattr", "-c", str(cli)], check=True)
    subprocess.run([
        "/usr/bin/codesign", "--force", "--options", "runtime", "--timestamp",
        "--identifier", "com.github.spacemandev-git.tuneiform.cli",
        "--sign", identity, str(cli),
    ], check=True)
    subprocess.run([
        "/usr/bin/codesign", "--force", "--options", "runtime", "--timestamp",
        "--sign", identity, str(app),
    ], check=True)
    verify_macos_signature(cli, team_id, bundle=False, notarized=False)
    verify_macos_signature(app, team_id, bundle=True, notarized=False)


def notarize_macos(work, folder, profile):
    stage = work / "notary_stage"
    stage.mkdir()
    subprocess.run(["/usr/bin/ditto", str(folder / "Tuneiform.app"), str(stage / "Tuneiform.app")], check=True)
    subprocess.run(["/usr/bin/ditto", str(folder / TUI.name), str(stage / TUI.name)], check=True)
    submit_zip = work / "notary-submit.zip"
    subprocess.run(["/usr/bin/ditto", "-c", "-k", str(stage), str(submit_zip)], check=True)
    result = subprocess.run([
        "xcrun", "notarytool", "submit", str(submit_zip),
        "--keychain-profile", profile, "--wait", "--output-format", "json",
    ], capture_output=True, text=True)
    try:
        payload = json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"notarytool submit returned non-JSON output (exit {result.returncode}):\n"
            f"{result.stdout}\n{result.stderr}"
        ) from exc
    status = payload.get("status")
    submission_id = payload.get("id")
    if result.returncode != 0 or status != "Accepted":
        details = [f"Apple notarization failed (status={status!r}, id={submission_id!r}, exit={result.returncode})."]
        if result.stdout.strip():
            details.append(result.stdout.strip())
        if result.stderr.strip():
            details.append(result.stderr.strip())
        if submission_id:
            log = subprocess.run(
                ["xcrun", "notarytool", "log", str(submission_id), "--keychain-profile", profile],
                capture_output=True, text=True,
            )
            log_text = ((log.stdout or "") + "\n" + (log.stderr or "")).strip()
            if log_text:
                details.append("notarytool log:\n" + log_text)
        raise RuntimeError("\n".join(details))
    subprocess.run(["xcrun", "stapler", "staple", str(folder / "Tuneiform.app")], check=True)
    subprocess.run(["xcrun", "stapler", "validate", str(folder / "Tuneiform.app")], check=True)


def stage_terminal(folder, team_id=""):
    for path in [*TERMINAL.glob("*.blood"), TERMINAL / "package.lock"]:
        shutil.copy2(path, folder)
    set_update_target(folder, TARGET, team_id)


def build_terminal(tests, release, team_id=""):
    if not release:
        build(TERMINAL, TUI, tests)
        return
    with tempfile.TemporaryDirectory(prefix="tuneiform-terminal-") as temp:
        folder = Path(temp)
        stage_terminal(folder, team_id)
        build(folder, TUI, tests)


def stage_window(folder, release, team_id=""):
    for path in TERMINAL.glob("*.blood"):
        if path.name not in ("package.blood", "main.blood"):
            shutil.copy2(path, folder)
    for path in [*MACOS.glob("*.blood"), MACOS / "package.lock"]:
        if (folder / path.name).exists():
            raise RuntimeError(f"Native file would overwrite shared source: {path.name}")
        shutil.copy2(path, folder)
    if release:
        set_update_target(folder, TARGET + "-app", team_id)
    # Embed the mark so the standalone executable needs no resource path.
    png = folder / "mark.png"
    rasterize(MARK, 96, png)
    data = "".join(f"\\x{byte:02x}" for byte in png.read_bytes())
    (folder / "mark.blood").write_text(
        'namespace tuneiform\n\npriv fn brand_image() -> Option<image.Image> {\n'
        '    (try image.decode(b"' + data + '", image.Caps { max_pixels: 96 * 96 })).ok()\n}\n')


def build_window(tests, release, team_id=""):
    # The terminal build never links the macOS GUI libraries.
    with tempfile.TemporaryDirectory(prefix="tuneiform-window-") as temp:
        folder = Path(temp)
        stage_window(folder, release, team_id)
        build(folder, GUI, tests)


def verify(directory, team_id="", notarized=False):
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
        if team_id:
            verify_macos_signature(binary, team_id, bundle=False, notarized=False)
            verify_macos_signature(directory / "Tuneiform.app", team_id, bundle=True, notarized=notarized)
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


def _copy_fresh_inode(src, dst):
    """Copy src to dst via a sibling temp file + atomic replace so Apple Silicon's
    vnode code-signature cache never sees an in-place overwrite of an existing Mach-O."""
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dst.name}.", dir=dst.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def package(identity="", team_id="", notarize=False, notary_profile=""):
    if TARGET != os.environ.get("TARGET", TARGET):
        raise RuntimeError("Runner architecture differs from release target")
    if os.environ.get("GITHUB_REF_TYPE") == "tag" and os.environ["GITHUB_REF_NAME"] != "v" + VERSION:
        raise RuntimeError("The tag must match the Tuneiform release version")
    name = f"tuneiform-v{VERSION}-{TARGET}"
    tools = Path(os.environ.get("BLOOD_ROOT", HOME / "toolchains" / ("v" + TOOLCHAIN)))
    notarized = bool(SYSTEM == "macos" and identity and notarize)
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
                        CFBundleShortVersionString=VERSION,
                        LSMinimumSystemVersion="15.0",
                        NSHighResolutionCapable=True)
            (contents / "Info.plist").write_bytes(plistlib.dumps(info))
            subprocess.run(["plutil", "-lint", contents / "Info.plist"], check=True)
            check_macos_dylibs(folder / TUI.name)
            check_macos_dylibs(folder / APP_EXECUTABLE)
            if identity:
                sign_macos(folder, identity, team_id)
                if notarize:
                    profile = notary_profile or os.environ.get("TUNEIFORM_NOTARY_PROFILE") or "tuneiform-notary"
                    notarize_macos(work, folder, profile)
        archive = Path(shutil.make_archive(str(folder), "zip" if SUFFIX else "gztar", work, name))
        app_zip = None
        if SYSTEM == "macos":
            app_zip = work / f"{name}-app.zip"
            subprocess.run([
                "/usr/bin/ditto", "-c", "-k", "--keepParent",
                str(folder / "Tuneiform.app"), str(app_zip),
            ], check=True)
        install = work / "installed copy"
        shutil.unpack_archive(archive, install)
        installed = install / name
        verify(installed, team_id=team_id, notarized=notarized)
        if SYSTEM == "macos":
            app_ota_dir = work / "installed-app-ota"
            app_ota_dir.mkdir()
            subprocess.run(["/usr/bin/ditto", "-x", "-k", str(app_zip), str(app_ota_dir)], check=True)
            app_ota_bundle = app_ota_dir / "Tuneiform.app"
            ota_env = dict(os.environ, PATH="/usr/bin:/bin", TUNEIFORM_AUTO_UPDATE="0")
            ota_version = subprocess.check_output(
                [app_ota_dir / APP_EXECUTABLE, "--version"], cwd=app_ota_dir, env=ota_env, timeout=20
            )
            if ota_version.decode().strip() != "Tuneiform " + VERSION:
                raise RuntimeError("Unexpected macOS app zip executable version")
            if team_id:
                verify_macos_signature(app_ota_bundle, team_id, bundle=True, notarized=notarized)
        release = ROOT / "release"
        release.mkdir(exist_ok=True)
        shutil.copy2(archive, release / archive.name)
        # Ship the exact executables verified after extracting the archive.
        shutil.copy2(installed / TUI.name, release / f"{name}.ota")
        if SYSTEM == "macos":
            shutil.copy2(app_zip, release / app_zip.name)
            if identity:
                # Copy the verified standalone-signed CLI binary back via a fresh inode
                # so downstream test suites exercise the Hardened Runtime executable.
                # Do not overwrite bare terminal/tuneiform-mac with the bundle-signed
                # Mach-O: AMFI SIGKILLs bundle-signed executables run outside their .app.
                _copy_fresh_inode(installed / TUI.name, TUI)
        print("Verified", archive.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--mac", action="store_true", help="Build only the native macOS app executable")
    parser.add_argument("--package", action="store_true", help="Build and verify the release archive and .ota updates")
    parser.add_argument("--unsigned", action="store_true", help="Allow an unsigned local dev --package build on macOS")
    parser.add_argument("--skip-notarize", action="store_true", help="Sign on macOS without submitting to Apple notarization")
    options = parser.parse_args()
    if options.mac and (SYSTEM != "macos" or options.package):
        parser.error("--mac requires macOS and cannot be combined with --package")
    if (options.unsigned or options.skip_notarize) and (SYSTEM != "macos" or not options.package):
        parser.error("--unsigned and --skip-notarize require macOS and --package")
    identity = ""
    team_id = ""
    notarize = False
    notary_profile = os.environ.get("TUNEIFORM_NOTARY_PROFILE") or "tuneiform-notary"
    if options.package and SYSTEM == "macos":
        if options.unsigned:
            print(
                "WARNING: Building an UNSIGNED macOS package (--unsigned). For local development only; do not publish.",
                file=sys.stderr, flush=True,
            )
        else:
            identity, team_id = find_developer_id()
            notarize = not options.skip_notarize
            if options.skip_notarize:
                print(
                    "WARNING: Skipping Apple notarization (--skip-notarize). For local development only; do not publish.",
                    file=sys.stderr, flush=True,
                )
    tests = options.test or options.package
    if not options.mac:
        build_terminal(tests, options.package, team_id=team_id)
    if SYSTEM == "macos" and (options.mac or tests):
        build_window(tests, options.package, team_id=team_id)
    if options.package:
        package(identity=identity, team_id=team_id, notarize=notarize, notary_profile=notary_profile)
