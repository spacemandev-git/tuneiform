"""Exercise --update only on a disposable build with a local release feed."""
import hashlib
import os
import plistlib
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build


def replacement(work, version):
    """Compile a tiny native program so the test works without a shell on Windows."""
    folder = work / "replacement"
    folder.mkdir()
    (folder / "package.blood").write_text(f'''Package {{
    name: "candidate"
    version: "{version}.0"
    entry: "candidate.main"
    toolchain: "{build.TOOLCHAIN}"
}}
''')
    (folder / "main.blood").write_text(f'''namespace candidate

pub fn main() -> u8 {{
    provide {{ std.sys.Host }} {{
        let line = if std.os.args().contains("--version") {{ "Tuneiform {version}\\n" }} else {{ "Updated fixture\\n" }}
        if (try std.sys.Stdio.write_out(std.bytes.of_str(line))).is_err() {{ return 1 }}
    }}
    0
}}
''')
    exe = folder / ("candidate" + build.SUFFIX)
    subprocess.run([build.BLOOD, "build", "--frozen", "-o", exe], cwd=folder, check=True)
    return exe.read_bytes()


def fixture(work, version, candidate, native=False, team_id="", payload_name=None, install_dir=None, name=None):
    target = build.TARGET + ("-app" if native else "")
    source = work / f"source-{name or target}"
    source.mkdir()
    if native:
        build.stage_window(source, release=True, team_id=team_id)
    else:
        build.stage_terminal(source, team_id=team_id)
    asset_name = payload_name or ("candidate.zip" if native else "candidate.ota")
    # Preserve the production CLI, version check and file swap. Replace the two
    # network operations so this executable can only read a local test payload.
    (source / "release_feed.blood").write_text(f'''namespace tuneiform

priv struct ReleaseAsset {{ tag: str, url: str, size: u64, digest: str }}

priv fn latest_update(target: str, current: str) -> Result<Option<ReleaseAsset>, str> needs {{ http.Client }} {{
    if target != "{target}" || current != "{build.VERSION}" {{ return .Err("Unexpected fixture build.") }}
    .Ok(.Some(ReleaseAsset {{ tag: "v{version}", url: "{asset_name}", size: {len(candidate)},
        digest: "sha256:{hashlib.sha256(candidate).hexdigest()}" }}))
}}

priv fn download_update(asset: ReleaseAsset) -> Result<Vec<u8>, str> needs {{ http.Client, std.sys.Fs }} {{
    let .Ok(data) = try std.sys.Fs.read(asset.url) else {{ return .Err("Missing fixture download.") }}
    .Ok(move data)
}}
''')
    install = install_dir or (work / "installed copy")
    exe = install / (build.APP_EXECUTABLE if native else build.TUI.name)
    exe.parent.mkdir(parents=True, exist_ok=True)
    build.build(source, exe, False)
    return exe


def make_app_bundle(bundle_dir, binary_bytes, version, marker_text=None):
    contents = bundle_dir / "Contents"
    macos_dir = contents / "MacOS"
    resources = contents / "Resources"
    macos_dir.mkdir(parents=True, exist_ok=True)
    resources.mkdir(parents=True, exist_ok=True)
    exe = macos_dir / "Tuneiform"
    exe.write_bytes(binary_bytes)
    exe.chmod(0o755)
    info = dict(
        CFBundleIdentifier="com.github.spacemandev-git.tuneiform",
        CFBundleExecutable="Tuneiform",
        CFBundleName="Tuneiform",
        CFBundlePackageType="APPL",
        CFBundleVersion=version,
        CFBundleShortVersionString=version,
        LSMinimumSystemVersion="15.0",
        NSHighResolutionCapable=True,
    )
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    if marker_text is not None:
        (resources / "marker.txt").write_text(marker_text, encoding="utf-8")
    return bundle_dir


def sign_app_bundle(bundle_dir, identity=""):
    subprocess.run(["xattr", "-cr", str(bundle_dir)], check=True)
    if identity:
        subprocess.run([
            "/usr/bin/codesign", "--force", "--options", "runtime", "--timestamp=none",
            "--sign", identity, "--", str(bundle_dir),
        ], check=True)
    else:
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", "--", str(bundle_dir)], check=True)


def sign_cli_binary(binary_path, identity=""):
    subprocess.run(["xattr", "-c", str(binary_path)], check=True)
    if identity:
        subprocess.run([
            "/usr/bin/codesign", "--force", "--options", "runtime", "--timestamp=none",
            "--identifier", "com.github.spacemandev-git.tuneiform.cli",
            "--sign", identity, "--", str(binary_path),
        ], check=True)
    else:
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", "--", str(binary_path)], check=True)


def pack_app_zip(target_path, zip_path):
    if zip_path.exists():
        zip_path.unlink()
    subprocess.run(["/usr/bin/ditto", "-c", "-k", "--keepParent", str(target_path), str(zip_path)], check=True)
    return zip_path.read_bytes()


def interactive_update(work, exe, env, version, candidate, stalled=False):
    """A real PTY, real owner/server shutdown and an offline future release."""
    import fcntl
    import pty
    import select
    import struct
    import termios
    import time
    from terminal_smoke import free_port, expect_stopped

    ui = exe.with_name("interrupted" if stalled else "interactive")
    ui.write_bytes(exe.read_bytes())
    ui.chmod(0o755)
    port = free_port()
    tty_env = dict(env, PORT=str(port), TERM="xterm-256color", TUNEIFORM_AUTO_UPDATE="1")
    master, slave = pty.openpty()
    log = bytearray()
    writer = None

    def expect(label):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.05)[0]:
                log.extend(os.read(master, 65536))
                if label in log:
                    return
        raise AssertionError((label, log[-300:]))

    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 120, 0, 0))
        with subprocess.Popen([ui], cwd=work, env=tty_env, stdin=slave, stdout=slave, stderr=slave) as proc:
            try:
                expect(b"q quit")
                if stalled:
                    # Wait for the update worker to start a read, but never
                    # send bytes. Quitting must still release the server.
                    import errno
                    deadline = time.monotonic() + 5
                    while True:
                        try:
                            writer = os.open(work / "candidate.ota", os.O_NONBLOCK | os.O_WRONLY)
                            break
                        except OSError as exc:
                            if exc.errno != errno.ENXIO or time.monotonic() >= deadline:
                                raise
                            time.sleep(0.05)
                else:
                    os.write(master, b",")
                    expect(f"Installed v{version}".encode())
                    assert ui.read_bytes() == candidate
                    assert proc.poll() is None
                    os.write(master, b",")
                os.write(master, b"q")
                assert proc.wait(timeout=5) == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
        expect_stopped(port)
        if stalled:
            assert ui.read_bytes() == exe.read_bytes()
        else:
            assert subprocess.check_output([ui, "--probe"], env=env, timeout=5).strip() == b"Updated fixture"
    finally:
        if writer is not None:
            os.close(writer)
        os.close(master)
        os.close(slave)


def smoke(work):
    major, minor, *_ = build.VERSION.split(".")
    version = f"{major}.{int(minor) + 1}"
    candidate = replacement(work, version)
    exe = fixture(work, version, candidate)
    original = exe.read_bytes()
    payload = work / "candidate.ota"
    home = work / "home"
    home.mkdir()
    config = home / "config.json"
    config.write_bytes(b"{}")
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), TUNEIFORM_HOME=str(home),
               TUNEIFORM_CONFIG=str(config), TUNEIFORM_AUTO_UPDATE="0")

    def run(arg, *, success=True):
        result = subprocess.run([exe, arg], cwd=work, env=env, capture_output=True, timeout=30)
        if success:
            assert result.returncode == 0, result
        else:
            assert result.returncode > 0, result
        return result.stdout.strip()

    assert run("--version") == f"Tuneiform {build.VERSION}".encode()
    assert f"v{version}".encode() in run("--check-updates")
    assert exe.read_bytes() == original
    for label, data in [("missing", None), ("invalid", b"\x00invalid executable"), ("old version", original)]:
        if data is not None:
            payload.write_bytes(data)
        run("--update", success=False)
        assert exe.read_bytes() == original, label
        assert run("--version") == f"Tuneiform {build.VERSION}".encode(), label
    if os.name == "posix":
        payload.unlink()
        os.mkfifo(payload)
        interactive_update(work, exe, env, version, candidate, stalled=True)
        payload.unlink()
    payload.write_bytes(candidate)
    if os.name == "posix":
        interactive_update(work, exe, env, version, candidate)
    run("--update")
    assert exe.read_bytes() == candidate
    assert run("--version") == f"Tuneiform {version}".encode()
    assert run("--probe") == b"Updated fixture"
    assert config.read_bytes() == b"{}"
    if build.SYSTEM == "macos":
        smoke_macos_app(work, version, candidate, env)
    print("Passed local update failures, replacement and relaunch", build.TARGET)


def smoke_macos_app(work, version, candidate, env):
    try:
        dev_identity, dev_team_id = build.find_developer_id()
    except RuntimeError:
        dev_identity, dev_team_id = "", ""

    marker_value = f"tuneiform-whole-bundle-{version}\n"

    # Build the valid signed candidate Tuneiform.app archive.
    valid_bundle = make_app_bundle(work / "candidate-valid" / "Tuneiform.app", candidate, version, marker_value)
    sign_app_bundle(valid_bundle, dev_identity)
    valid_zip = pack_app_zip(valid_bundle, work / "valid-app.zip")

    # Build an ad-hoc-signed candidate bundle (always rejected when UPDATE_TEAM_ID is pinned).
    adhoc_bundle = make_app_bundle(work / "candidate-adhoc" / "Tuneiform.app", candidate, version, marker_value)
    sign_app_bundle(adhoc_bundle, "")
    adhoc_zip = pack_app_zip(adhoc_bundle, work / "adhoc-app.zip")

    # Build a tampered-signature candidate bundle (modify a resource after signing).
    tampered_bundle = make_app_bundle(work / "candidate-tampered" / "Tuneiform.app", candidate, version, marker_value)
    sign_app_bundle(tampered_bundle, dev_identity)
    (tampered_bundle / "Contents/Resources/marker.txt").write_text("tampered\n", encoding="utf-8")
    tampered_zip = pack_app_zip(tampered_bundle, work / "tampered-app.zip")

    # Build a valid zip that does not contain Tuneiform.app.
    wrong_dir = work / "candidate-missing-app" / "Other.app"
    wrong_dir.mkdir(parents=True)
    (wrong_dir / "placeholder.txt").write_text("not Tuneiform.app\n", encoding="utf-8")
    missing_app_zip = pack_app_zip(wrong_dir, work / "missing-app.zip")

    def prepare_installed_bundle(bundle_dir):
        contents = bundle_dir / "Contents"
        resources = contents / "Resources"
        resources.mkdir(parents=True, exist_ok=True)
        metadata = dict(
            CFBundleIdentifier="com.github.spacemandev-git.tuneiform",
            CFBundleExecutable="Tuneiform",
            CFBundleName="Tuneiform",
            CFBundlePackageType="APPL",
            CFBundleVersion=build.VERSION,
            CFBundleShortVersionString=build.VERSION,
            LSMinimumSystemVersion="15.0",
            NSHighResolutionCapable=True,
        )
        plist = contents / "Info.plist"
        plist.write_bytes(plistlib.dumps(metadata))
        (resources / "original.txt").write_text("original\n", encoding="utf-8")
        return plist

    def run_app(binary, arg, *, success=True):
        result = subprocess.run([binary, arg], cwd=work, env=env, capture_output=True, timeout=30)
        if success:
            assert result.returncode == 0, result
        else:
            assert result.returncode > 0, result
        return result

    app_parent = work / "mac-app-install"
    app_parent.mkdir()
    app_exe = fixture(
        work, version, valid_zip, native=True, team_id=dev_team_id,
        payload_name="candidate.zip", install_dir=app_parent, name="macos-app",
    )
    app_bundle = app_parent / "Tuneiform.app"
    app_plist = prepare_installed_bundle(app_bundle)
    original_exe = app_exe.read_bytes()
    original_plist = app_plist.read_bytes()
    app_payload = work / "candidate.zip"

    def assert_untouched(binary, bundle, plist_path, expected_exe, expected_plist, label):
        assert list(bundle.parent.iterdir()) == [bundle], (label, list(bundle.parent.iterdir()))
        assert binary.read_bytes() == expected_exe, label
        assert plist_path.read_bytes() == expected_plist, label
        assert (bundle / "Contents/Resources/original.txt").read_text(encoding="utf-8") == "original\n", label
        assert not (bundle / "Contents/Resources/marker.txt").exists(), label
        assert run_app(binary, "--version").stdout.strip() == f"Tuneiform {build.VERSION}".encode(), label

    assert run_app(app_exe, "--version").stdout.strip() == f"Tuneiform {build.VERSION}".encode()

    # 1. Corrupt/non-zip bytes, 2. Zip missing Tuneiform.app, 3. Tampered signature.
    for label, data, expected_err in [
        ("corrupt zip", b"\x00not a valid zip archive", "unpack"),
        ("missing Tuneiform.app", missing_app_zip, "missing Tuneiform.app"),
        ("tampered signature", tampered_zip, "code signature verification"),
    ]:
        app_payload.write_bytes(data)
        failed = run_app(app_exe, "--update", success=False)
        stderr = failed.stderr.decode(errors="replace")
        assert expected_err in stderr, (label, stderr)
        assert_untouched(app_exe, app_bundle, app_plist, original_exe, original_plist, label)

    # 4. Ad-hoc-signed bundle rejected when UPDATE_TEAM_ID is pinned.
    if dev_team_id:
        app_payload.write_bytes(adhoc_zip)
        failed = run_app(app_exe, "--update", success=False)
        stderr = failed.stderr.decode(errors="replace")
        assert "code signature verification" in stderr, ("team id mismatch", stderr)
        assert_untouched(app_exe, app_bundle, app_plist, original_exe, original_plist, "team id mismatch")
    else:
        pinned_parent = work / "mac-app-pinned"
        pinned_parent.mkdir()
        pinned_exe = fixture(
            work, version, adhoc_zip, native=True, team_id="TESTTEAM01",
            payload_name="candidate.zip", install_dir=pinned_parent, name="macos-app-pinned",
        )
        pinned_bundle = pinned_parent / "Tuneiform.app"
        pinned_plist = prepare_installed_bundle(pinned_bundle)
        pinned_orig_exe = pinned_exe.read_bytes()
        pinned_orig_plist = pinned_plist.read_bytes()
        app_payload.write_bytes(adhoc_zip)
        failed = run_app(pinned_exe, "--update", success=False)
        stderr = failed.stderr.decode(errors="replace")
        assert "code signature verification" in stderr, ("team id mismatch", stderr)
        assert_untouched(
            pinned_exe, pinned_bundle, pinned_plist, pinned_orig_exe, pinned_orig_plist, "team id mismatch"
        )

    # 5. Read-only parent directory must fail cleanly and leave the original bundle intact.
    app_payload.write_bytes(valid_zip)
    app_parent.chmod(0o555)
    try:
        readonly_result = run_app(app_exe, "--update", success=False)
        stderr = readonly_result.stderr.decode(errors="replace")
        assert "Cannot write" in stderr or "writable" in stderr, stderr
        assert_untouched(app_exe, app_bundle, app_plist, original_exe, original_plist, "read-only parent")
    finally:
        app_parent.chmod(0o755)

    # 6. Valid whole-bundle replacement (Developer ID + Team ID if available, else ad-hoc).
    app_payload.write_bytes(valid_zip)
    run_app(app_exe, "--update", success=True)
    assert list(app_parent.iterdir()) == [app_bundle], list(app_parent.iterdir())
    assert run_app(app_exe, "--version").stdout.strip() == f"Tuneiform {version}".encode()
    updated_plist = plistlib.loads(app_plist.read_bytes())
    assert updated_plist["CFBundleVersion"] == version
    assert updated_plist["CFBundleShortVersionString"] == version
    assert updated_plist["CFBundleIdentifier"] == "com.github.spacemandev-git.tuneiform"
    assert (app_bundle / "Contents/Resources/marker.txt").read_text(encoding="utf-8") == marker_value
    assert not (app_bundle / "Contents/Resources/original.txt").exists()
    build.verify_macos_signature(app_bundle, dev_team_id, bundle=True, notarized=False)

    # 7. macOS CLI signature verification with UPDATE_TEAM_ID pinned.
    adhoc_cli_path = work / "candidate-cli-adhoc"
    adhoc_cli_path.write_bytes(candidate)
    adhoc_cli_path.chmod(0o755)
    sign_cli_binary(adhoc_cli_path, "")
    adhoc_cli = adhoc_cli_path.read_bytes()

    if dev_identity:
        signed_cli_path = work / "candidate-cli-signed"
        signed_cli_path.write_bytes(candidate)
        signed_cli_path.chmod(0o755)
        sign_cli_binary(signed_cli_path, dev_identity)
        signed_cli = signed_cli_path.read_bytes()
        cli_team_id = dev_team_id
        cli_fixture_payload = signed_cli
    else:
        signed_cli = None
        cli_team_id = "TESTTEAM01"
        cli_fixture_payload = adhoc_cli

    cli_parent = work / "mac-cli-pinned"
    cli_parent.mkdir()
    cli_exe = fixture(
        work, version, cli_fixture_payload, native=False, team_id=cli_team_id,
        payload_name="candidate-cli.ota", install_dir=cli_parent, name="macos-cli-pinned",
    )
    cli_orig = cli_exe.read_bytes()
    cli_payload = work / "candidate-cli.ota"

    cli_payload.write_bytes(adhoc_cli)
    cli_failed = run_app(cli_exe, "--update", success=False)
    cli_stderr = cli_failed.stderr.decode(errors="replace")
    assert "code signature verification" in cli_stderr, ("cli ad-hoc rejected", cli_stderr)
    assert cli_exe.read_bytes() == cli_orig
    assert list(cli_parent.iterdir()) == [cli_exe], list(cli_parent.iterdir())

    if signed_cli is not None:
        cli_payload.write_bytes(signed_cli)
        run_app(cli_exe, "--update", success=True)
        assert cli_exe.read_bytes() == signed_cli
        assert list(cli_parent.iterdir()) == [cli_exe], list(cli_parent.iterdir())
        assert run_app(cli_exe, "--version").stdout.strip() == f"Tuneiform {version}".encode()
        assert run_app(cli_exe, "--probe").stdout.strip() == b"Updated fixture"
        build.verify_macos_signature(cli_exe, dev_team_id, bundle=False, notarized=False)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="tuneiform-update-") as temp:
        smoke(Path(temp).resolve())
