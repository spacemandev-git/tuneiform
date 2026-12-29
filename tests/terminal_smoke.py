"""Exercise the native terminal and its local server in a Unix pseudo-terminal."""

import fcntl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import pty
import select
import signal
import socket
import struct
import subprocess
import tempfile
import termios
import threading
import time
import urllib.request


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def smoke(demo, interrupt=False, stall=False):
    port = free_port()

    def snapshot():
        url = f"http://127.0.0.1:{port}/api/v1/overview"
        with urllib.request.urlopen(url, timeout=2) as response:
            return json.load(response)

    master, slave = pty.openpty()

    def resize(rows, cols):
        size = struct.pack("HHHH", rows, cols, 0, 0)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, size)

    def expect(text, timeout=5):
        output = b""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if select.select([master], [], [], 0.05)[0]:
                output += os.read(master, 65536)
                if text in output:
                    return output
        raise AssertionError(f"Missing {text!r} in terminal output. Last bytes {output[-350:]!r}")

    def send(keys):
        os.write(master, keys.encode("utf-8"))

    resize(34, 145)
    before = termios.tcgetattr(slave)
    with tempfile.TemporaryDirectory() as data:
        env = dict(os.environ, PORT=str(port), TUNEIFORM_HOME=data, TERM="xterm-256color")
        env["TUNEIFORM_CONFIG"] = "tuneiform.example.json"
        command = ["terminal/tuneiform"] + (["--demo"] if demo else [])
        if stall:
            # A periodic overview can arrive between any two keystrokes. Only
            # a POST can prove the command was delivered to the blocked writer.
            read_started = threading.Event()
            resume_reads = threading.Event()
            write_started = threading.Event()
            resume_writes = threading.Event()
            writes = []

            class SlowServer(BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def send_json(self, value):
                    data = json.dumps(value).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    try:
                        self.wfile.write(data)
                    except OSError:
                        pass  # The terminal can quit with a request in flight.

                def do_GET(self):
                    if self.server.loaded:
                        read_started.set()
                        resume_reads.wait(10)
                    self.server.loaded = True
                    self.send_json(dict(demo=False, refreshing=False, connection="connected",
                                        swarm=True, error="", projects=[], hosts=[], cards=[],
                                        services=[], notes=[], queued=0, slots=0, loadedThreads=37))

                def do_POST(self):
                    writes.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                    write_started.set()
                    resume_writes.wait(10)
                    self.send_json({"ok": True})

            server = ThreadingHTTPServer(("127.0.0.1", port), SlowServer)
            server.loaded = False
            threading.Thread(target=server.serve_forever, daemon=True).start()
        proc = subprocess.Popen(
            command, stdin=slave, stdout=slave, stderr=slave, start_new_session=True, env=env
        )
        try:
            frame = expect(b"q quit", timeout=90)
            assert "π".encode() in frame and b"TUNEIFORM" in frame
            if stall:
                assert b"37 threads loaded" in frame
                assert read_started.wait(5)
                send("f")
                assert b"OFFLINE" not in expect(b"min history", timeout=1)
                resume_reads.set()
                send("wyy")
                assert write_started.wait(2), writes
                send("s")
                expect(b"T3 MCP servers", timeout=1)
                assert writes == [dict(type="swarm", enabled=False)], writes
                send("q")
                assert proc.wait(timeout=2) == 0
                return
            model = snapshot()
            assert model["demo"] == demo
            if interrupt:
                proc.kill()
                proc.wait(timeout=5)
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    time.sleep(0.05)
                    try:
                        snapshot()
                    except OSError:
                        return
                raise AssertionError("An orphaned scheduler kept running after its owner exited")
            if demo:
                assert model["hosts"] and model["cards"]
                assert b"Waiting" in frame and b"Running" in frame
                first = next(t["id"] for t in model["cards"] if t["inbox"] == "Open")

                # Click the first card (SGR mouse coordinates are one-based).
                send("\x1b[<0;6;11M\x1b[<0;6;11m")
                expect(b"Esc Back")
                send("\x1b")
                expect(b"q quit")
                send("ij\r")
                thread = expect(b"Both policies passed")
                assert b"Recommended policy" in thread and b"### Recommended policy" not in thread
                assert b"Full logs" in thread and b"**Full logs**" not in thread
                send("c")
                expect(b"Local summary")
                send("eKeep summaries for 90 days\r")
                expect(b"Saved in demo only")
                send("p" + str(Path("docs/terminal.png").resolve()) + "\r")
                expect(b"optional caption")
                send("Screen capture\r")
                expect(b"Saved in demo only")
                send("m")
                expect(b"Image preview", timeout=12)
                send("\x1b")
                expect(b"newest first")
                send("\x1b")
                expect(b"Open inbox")
                send("b")
                expect(b"All projects")

                # The project control opens by click or keyboard. Search and
                # paste apply only to the dropdown, never to the task title.
                send("n")
                # The preceding board frame also contains "p project". Wait
                # for the editor to draw its click target before sending input.
                expect(b"p project  Enter continue")
                send("\x1b[<0;13;33M\x1b[<0;13;33m")
                expect(b"Search projects")
                send("missing-project")
                expect(b"No matching projects")
                send("\x15\x1b[200~orbi\x1b[201~\r\r")
                expect(b"in Orbit")
                send("\x1b")
                expect(b"q quit")

                def current_mark():
                    return next(t["inbox"] for t in snapshot()["cards"] if t["id"] == first)

                send("iz")
                expect(b"Saved")
                assert current_mark() == "Snoozed"
                send("a")
                expect(b"Snoozed")
                send("r")
                expect(b"Saved")
                assert current_mark() == "Open"
                send("wpdUse the queue é\x7fonly\r")
                expect(b"Use the queue only")
                note = snapshot()["notes"][1]
                assert note["text"] == "Use the queue only"
                assert note["project"] == model["projects"][0]["name"]
                send("\x1b")
                expect(b"All projects")
                send("/color picker\r")
                expect(b"color picker")
                resize(16, 68)
                os.killpg(proc.pid, signal.SIGWINCH)
                send("f")
                expect(b"min history")
                send("s")
                expect(b"Services")
                assert not list(Path(data).iterdir())
            else:
                assert model["connection"] == "disconnected"
                assert not any(model[k] for k in ["hosts", "cards", "projects", "services"])
                assert b"Connect T3" in frame
                send("chttps://local.example/mcp\r")
                expect(b"y enable")
                send("\x1b")
                expect(b"q quit")
                assert snapshot()["connection"] == "disconnected"
                send("wdLocal test only\r")
                expect(b"Saved")
                assert snapshot()["notes"][1]["text"] == "Local test only"
                assert not (Path(data) / "connection.json").exists()
                send("bnPrepare export\r")
                expect(b"Brief for")
                send("\x1b[200~Check the output\x1b[201~\r")
                expect(b"Check the output")
                assert snapshot()["cards"][0]["title"] == "Prepare export"
                assert snapshot()["cards"][0]["lane"] == "Backlog"
                # The Backlog header remains clickable with no expanded cards.
                send("\x1b[<0;4;4M\x1b[<0;4;4m")
                expect("▸".encode())
                send("1")
                expect(b"Check the output")
                send("eReady for review\r")
                expect(b"Ready for review")
                send("vdone\r")
                expect(b"Done")
                assert snapshot()["cards"][0]["lane"] == "Done"
                send("a")
                expect(b"Stage changed to done")

            send("q")
            expect(b"\x1b[?1049l")
            assert proc.wait(timeout=6) == 0
            after = termios.tcgetattr(slave)
            # macOS sets PENDIN until the first read after leaving raw mode.
            pending = getattr(termios, "PENDIN", 0)
            assert (after[3] & ~pending) == (before[3] & ~pending)
            assert after[:3] == before[:3] and after[4:] == before[4:]
        finally:
            if stall:
                resume_reads.set()
                resume_writes.set()
                server.shutdown()
                server.server_close()
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=5)
            os.close(master)
            os.close(slave)


if __name__ == "__main__":
    for sample in (True, False):
        smoke(sample)
        print("Passed", "isolated demo" if sample else "empty workspace")
    smoke(False, interrupt=True)
    print("Passed scheduler shutdown after forced exit")
    smoke(False, stall=True)
    print("Passed navigation, duplicate-submit protection and quit during blocked HTTP")
