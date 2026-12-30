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


def fixture(work, version, candidate, native=False):
    target = build.TARGET + ("-app" if native else "")
    source = work / f"source-{target}"
    source.mkdir()
    if native:
        build.stage_window(source, release=True)
    else:
        build.stage_terminal(source)
    # Preserve the production CLI, version check and file swap. Replace the two
    # network operations so this executable can only read a local test payload.
    (source / "release_feed.blood").write_text(f'''namespace tuneiform

priv struct ReleaseAsset {{ tag: str, url: str, size: u64, digest: str }}

priv fn latest_update(target: str, current: str) -> Result<Option<ReleaseAsset>, str> needs {{ http.Client }} {{
    if target != "{target}" || current != "{build.VERSION}" {{ return .Err("Unexpected fixture build.") }}
    .Ok(.Some(ReleaseAsset {{ tag: "v{version}", url: "candidate.ota", size: {len(candidate)},
        digest: "sha256:{hashlib.sha256(candidate).hexdigest()}" }}))
}}

priv fn download_update(asset: ReleaseAsset) -> Result<Vec<u8>, str> needs {{ http.Client, std.sys.Fs }} {{
    let .Ok(data) = try std.sys.Fs.read(asset.url) else {{ return .Err("Missing fixture download.") }}
    .Ok(move data)
}}
''')
    install = work / "installed copy"
    exe = install / (build.APP_EXECUTABLE if native else build.TUI.name)
    exe.parent.mkdir(parents=True, exist_ok=True)
    build.build(source, exe, False)
    return exe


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
        exe = fixture(work, version, candidate, native=True)
        plist = exe.parent.parent / "Info.plist"
        metadata = dict(CFBundleVersion=build.VERSION, CFBundleShortVersionString=build.VERSION,
                        CFBundleExecutable="Tuneiform")
        plist.write_bytes(plistlib.dumps(metadata))
        assert run("--version") == f"Tuneiform {build.VERSION}".encode()
        run("--update")
        assert run("--version") == f"Tuneiform {version}".encode()
        metadata.update(CFBundleVersion=version, CFBundleShortVersionString=version)
        assert plistlib.loads(plist.read_bytes()) == metadata
    print("Passed local update failures, replacement and relaunch", build.TARGET)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="tuneiform-update-") as temp:
        smoke(Path(temp).resolve())
