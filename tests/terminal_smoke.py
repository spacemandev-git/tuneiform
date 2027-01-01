"""Exercise the native terminal and its local server in a Unix pseudo-terminal."""

import base64
import fcntl
from http.client import parse_headers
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
import sys
import tempfile
import termios
import threading
import time
import urllib.request


ROOT = Path(__file__).resolve().parent.parent

# Both instants are 01:15 UTC. Chicago changes offset and crosses midnight.
LOCAL_TIMES = {
    "America/Chicago": (b"2026-01-07 19:15 local", b"2026-07-07 20:15 local"),
    "Asia/Kathmandu": (b"2026-01-08 07:00 local", b"2026-07-08 07:00 local"),
}


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def expect_stopped(port):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                pass
        except ConnectionRefusedError:
            return
        time.sleep(0.05)
    raise AssertionError("An orphaned scheduler kept running after its owner exited")


def smoke_env(port, data):
    return dict(os.environ, PORT=str(port), TUNEIFORM_HOME=data, TERM="xterm-256color",
                TUNEIFORM_CONFIG="tuneiform.example.json", TUNEIFORM_AUTO_UPDATE="0")


def quit_during_connect(send, expect, proc, port):
    # Leave a genuine MCP handshake unanswered until the owning UI quits.
    with socket.socket() as upstream:
        upstream.bind(("127.0.0.1", 0))
        upstream.listen()
        upstream.settimeout(5)
        send(f"chttp://127.0.0.1:{upstream.getsockname()[1]}/mcp\r")
        expect(b"y enable")
        send("n")
        with upstream.accept()[0] as peer, peer.makefile("rb") as request:
            peer.settimeout(3)
            assert request.readline().startswith(b"POST /mcp ")
            size = int(parse_headers(request)["Content-Length"])
            assert json.loads(request.read(size))["method"] == "initialize"
            send("\x1b")
            expect(b"q quit")
            send("q")
            assert proc.wait(timeout=5) == 0
            expect_stopped(port)
            # The server must release the blocked outbound socket as well.
            try:
                assert not request.read(1)
            except ConnectionResetError:
                pass  # The OS can signal a closed socket with either EOF or reset.


def smoke_native_shutdown():
    mac_app = (
        Path(os.environ["TUNEIFORM_MAC_APP"])
        if os.environ.get("TUNEIFORM_MAC_APP")
        else ROOT / "terminal" / "tuneiform-mac"
    )
    port = free_port()
    with tempfile.TemporaryDirectory() as data:
        capture = Path(data) / "task.png"
        env = dict(smoke_env(port, data), TUNEIFORM_DEMO_SCREENSHOT=str(capture),
                   TUNEIFORM_DEMO_PAGE="new", TUNEIFORM_DEMO_CARD="", TUNEIFORM_DEMO_SEARCH="")
        subprocess.run([str(mac_app), "--demo"], env=env, check=True, capture_output=True, timeout=45)
        assert capture.stat().st_size > 10_000 and capture.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        expect_stopped(port)


def smoke(demo, shutdown=None, stall=False, zone=None):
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
        env = smoke_env(port, data)
        command = ["terminal/tuneiform"] + (["--demo"] if demo else [])
        if zone:
            env["TZ"] = zone  # Only the terminal client changes time zone.
        if stall:
            # A periodic overview can arrive between any two keystrokes. Only
            # a POST can prove the command was delivered to the blocked writer.
            read_started = threading.Event()
            resume_reads = threading.Event()
            write_started = threading.Event()
            resume_writes = threading.Event()
        if stall or zone:
            writes = []

            class FixtureServer(BaseHTTPRequestHandler):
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
                    if zone:
                        card = dict(id="clock", version="1", link="", project="demo", group="Demo",
                                    title="Check timestamps", lane="Running", inbox="", reason="",
                                    urgent=False, host="Demo", agent="", branch="", parent="", detail="",
                                    age=1, machine="demo", kind="thread", linked="", threadId="clock")
                        self.send_json(dict(cards=[card]))
                        return
                    if self.server.loaded:
                        read_started.set()
                        resume_reads.wait(10)
                    self.server.loaded = True
                    self.send_json(dict(demo=False, refreshing=False, connection="connected",
                                        swarm=True, error="", projects=[], hosts=[], cards=[],
                                        services=[], notes=[], queued=0, slots=0, loadedThreads=37))

                def do_POST(self):
                    writes.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                    if zone:
                        self.send_json(dict(items=[
                            dict(author="Subagent", senderTitle="Iris", time="2026-07-08T03:15:00.123+02:00",
                                 text="Summer [review complete](https://docs.example/review) today."),
                            dict(author="You", time="2026-01-08T01:15:00Z", text="Start the review"),
                        ]))
                        return
                    write_started.set()
                    resume_writes.wait(10)
                    self.send_json({"ok": True})

            server = ThreadingHTTPServer(("127.0.0.1", port), FixtureServer)
            server.loaded = False
            threading.Thread(target=server.serve_forever, daemon=True).start()
        proc = subprocess.Popen(
            command, stdin=slave, stdout=slave, stderr=slave, start_new_session=True, env=env
        )
        try:
            frame = expect(b"q quit", timeout=90)
            assert "π".encode() in frame and b"TUNEIFORM" in frame
            if zone:
                send("\r")
                thread = expect(b"today.")
                assert writes[0]["type"] == "thread" and writes[0]["id"] == "clock", writes
                winter, summer = LOCAL_TIMES[zone]
                first, latest = thread.split(b"Start the review", 1)
                assert b"Thread  /  Demo" in first and b"Check timestamps" in first
                assert b"First" in first and b"Latest" in latest
                assert winter in first and b"You" in first, (zone, first)
                assert summer in latest and "Subagent · Iris".encode() in latest, (zone, latest)
                assert b"review complete" in latest and b"docs.example" not in thread

                assert b"[ ] pages" in thread and b"Esc back" in thread

                # At 145 x 34 the agent text starts at column 9 (four viewport cells,
                # two margin cells, two speaker cells, then one-based mouse coordinates).
                # The thinking row of this Running thread and two gaps follow it, so this also selects while it animates.
                # Hold the button through the link and check the highlight before release.
                send("\x1b[<0;9;27M\x1b[<32;30;27M")
                drag = expect(b"review complete")
                # Graphite uses its primary blue for the selected range.
                assert b"48;2;33;95;203" in drag and b"Summer " in drag, drag
                send("\x1b[<0;30;27my")
                # Capture the OSC 52 write at the PTY, never forwarding it to a real terminal.
                expect(b"\x1b]52;c;" + base64.b64encode(b"Summer review complete") + b"\x07")
                send("q")
                assert proc.wait(timeout=5) == 0
                return
            if stall:
                assert b"37 threads loaded" in frame
                assert read_started.wait(5)
                send("f")
                assert b"OFFLINE" not in expect(b"Fleet capacity", timeout=1)
                resume_reads.set()
                send("wyy")
                assert write_started.wait(2), writes
                send("i")
                expect(b"Open inbox", timeout=1)
                assert writes == [dict(type="swarm", enabled=False)], writes
                send("q")
                assert proc.wait(timeout=2) == 0
                return
            model = snapshot()
            assert model["demo"] == demo
            if shutdown == "connect":
                quit_during_connect(send, expect, proc, port)
                return
            if shutdown == "forced":
                proc.kill()
                # The server must notice the closed pipe even while the
                # owner is a zombie and signal zero still reports it alive.
                expect_stopped(port)
                proc.wait(timeout=5)
                return
            if demo:
                assert model["hosts"] and model["cards"]
                # A second client may attach without taking ownership.
                subprocess.run(["terminal/tuneiform", "--check"], env=env, check=True, capture_output=True, timeout=6)
                assert snapshot()["demo"]
                assert b"Waiting" in frame and b"Running" in frame
                # Top bar tabs, 1-line contextual footer, urgent lane order, folded Backlog/Done, collapsed compute bar.
                assert b"b  Board" in frame and b"i  Inbox" in frame and b"f  Fleet" in frame and b"w  Workspace" in frame
                assert b"s  Services" not in frame
                assert b"Enter open" in frame and b"? keys" in frame and b"b board" not in frame
                assert frame.index(b"1  Waiting") < frame.index(b"2  Running") < frame.index(b"3  Review")
                assert "▸ 5  Backlog".encode() in frame and "▸ 6  Done".encode() in frame
                assert b"Free" in frame and b"Apple M4 Pro" not in frame

                # Toggle the Kanban compute bar open and closed with H.
                send("H")
                expanded = expect(b"Intel Core i7")
                assert "▾".encode() in expanded and b"Apple M4 Pro" in expanded and b"forge-01" in expanded
                send("H")
                expect("▸".encode())

                # Open and close the grouped keymap help overlay with ? and Esc.
                send("?")
                help_view = expect(b"Esc / ? / q / Enter close")
                assert b"Keyboard shortcuts" in help_view and b"Navigation" in help_view
                assert b"Board & Views" in help_view and b"Cards & Tasks" in help_view
                send("\x1b")
                expect(b"? keys")
                first = next(t["id"] for t in model["cards"] if t["inbox"] == "Open")

                # Find a nested helper by role and follow its two parent links.
                send("G")
                expect(b"Swarm map")
                send("/helper\r")
                expect(b"helper")
                send("ll\r")
                expect(b"Esc Back")
                send("\x1b")
                expect(b"3 / 3")
                send("\x1b")
                expect(b"Set retention limits")
                send("G")
                expect(b"m layout")

                # Enter Machines, preview the theme picker, open a thread,
                # then return through the compact list to the original board.
                send("V")
                live = expect(b"J jump")
                assert b"Machines  /" in live
                assert b"Show Done" in live and b"Needs you:" in live
                assert b"studio" in live and b"forge-01" in live and b"nova" in live
                assert b"slots" in live and b"CPU" in live and b"RAM" in live
                send("Y")
                expect(b"Appearance")
                send("Yj\r")
                expect(b"Esc Back")
                send("\x1b")
                returned = expect(b"J jump")
                assert b"Machines  /" in returned
                send("m")
                expect(b"m layout")
                send("m")
                expect("▾".encode())

                # Exercise the real panel worker and return to the same board.
                send("Jproject orchestrator\r")
                expect(b"Q Queue")
                send("F")
                expect(b"Benchmark index writes")
                send("\x1b")
                expect(b"Q Queue")
                send("Q")
                expect(b"Compare the new index")
                send("x")
                expect(b"Cancel this queued message?")
                send("\x1b")
                expect(b"x Cancel")
                send("Q")
                expect(b"Q Queue")
                # Rename the demo project thread without sending a turn.
                send("N")
                expect(b"Rename thread")
                send("\x15Atlas strategy\r")
                expect(b"Thread renamed in demo")
                cards = snapshot()["cards"]
                lead = next(c for c in cards if c.get("orchestrator") and c["kind"] == "thread")
                assert lead["title"] == "Atlas strategy", lead
                children = [c for c in cards if c["parent"] == lead["id"]]
                assert children and all(c["parentTitle"] == lead["title"] for c in children)
                send("Jverify the new session\r")
                expect(b"V PR review")
                send("V")
                expect(b"Rotate sessions on refresh")
                send(" \r")
                expect(b"Preview before editing")
                send("e")
                expect(b"Edit before sending")
                send("\x1b")
                expect(b"Esc back")
                send("\x1b")
                expect(b"q quit")

                # Click the first card (SGR mouse coordinates are one-based).
                # Waiting is the first stage; its first card opens with its decision prompt.
                send("\x1b[<0;10;9M\x1b[<0;10;9m")
                expect(b"Five attempts")
                send("\x1b")
                expect(b"Esc back")
                send("\x1b")
                expect(b"q quit")
                send("ij\r")
                thread = expect(b"Both policies passed")
                assert b"Recommended policy" in thread and b"### Recommended policy" not in thread
                assert b"Full logs" in thread and b"**Full logs**" not in thread
                assert thread.index(b"Set a default retention") < thread.index(b"Recommended policy")
                send("s")
                reverse = expect(b"Set a default retention")
                assert reverse.index(b"Can we keep summaries") < reverse.index(b"Set a default retention")
                send("s")
                expect(b"Can we keep summaries")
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
                expect(b"Oldest first")
                send("\x1b")
                expect(b"Open inbox")
                send("b")
                expect(b"All projects")

                # Project search and paste apply only to the dropdown.
                send("n")
                expect(b"Ctrl+P project")
                send("\x1b[<0;24;28M\x1b[<0;24;28m")
                expect(b"Search projects")
                send("missing-project")
                expect(b"No matching projects")
                send("\x15\x1b[200~orbi\x1b[201~\r")
                expect(b"Orbit")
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
                # Cycle from snoozed through handled and back to the live inbox.
                send("aa")
                expect(b"Open inbox")
                send("e")
                expect(b"Five attempts")
                send("1\r")
                expect(b"Saved")
                assert not current_mark()
                notes_after_answer = snapshot()["notes"]
                assert len(notes_after_answer) == 1 and notes_after_answer[0]["id"] == "guide", notes_after_answer
                send("\x1b")
                expect(b"Open inbox")
                send("ijj\r")
                expect(b"d Settle")
                send("d")
                expect(b"settled")
                review = next(t for t in snapshot()["cards"] if t["id"] == "t3:studio:review")
                assert review["settled"] and not review["inbox"] and review["lane"] == "Done"
                # The settled review is still searchable under Open → Done.
                send("4/session refresh\r\r")
                expect(b"Z Archive")
                send("Z")
                expect(b"ived in T3")
                assert not any(t["id"] == review["id"] for t in snapshot()["cards"])
                send("\x1b")
                send("wpdUse the queue é\x7fonly\r")
                expect(b"Use the queue only")
                notes_after_add = snapshot()["notes"]
                assert len(notes_after_add) == 2
                note = notes_after_add[1]
                assert note["text"] == "Use the queue only"
                assert note["project"] == model["projects"][0]["name"]
                # Agent instructions are protected; recorded decisions can be removed with x.
                send("x")
                expect(b"cannot be removed")
                assert len(snapshot()["notes"]) == 2
                send("j")
                expect(b"x Remove")
                send("x")
                expect(b"Saved")
                notes_after_delete = snapshot()["notes"]
                assert len(notes_after_delete) == 1 and notes_after_delete[0]["id"] == "guide", notes_after_delete
                send("\x1b")
                expect(b"All projects")
                send("/color picker\r")
                expect(b"color picker")
                resize(16, 68)
                os.killpg(proc.pid, signal.SIGWINCH)
                send("f")
                expect(b"Fleet capacity")
                send("s")
                svc = expect(b"T3 MCP servers")
                assert b"Services & MCP" in svc
                send("y")
                expect(b"\x1b]52;c;" + base64.b64encode(b"https://studio.example.ts.net:17401/mcp") + b"\x07")
                send("\x1b")
                expect(b"Fleet capacity")
                assert not list(Path(data).iterdir())
            else:
                assert model["connection"] == "disconnected"
                assert not any(model[k] for k in ["hosts", "cards", "projects", "services"])
                assert b"Connect T3" in frame
                send(",")
                expect(b"No URL configured")
                assert snapshot()["doneDays"] == 30
                send("1")
                expect(b"7 days")
                assert snapshot()["doneDays"] == 7
                send("0")
                expect(b"Show all Done")
                assert snapshot()["doneDays"] == 0
                send("Y")
                expect(b"Appearance")
                # Close the theme overlay and open the board bridge from Settings.
                send("YM")
                expect(b"j Copy JSON")
                send("\x1b")
                expect(b"Show all Done")
                send("\x1b")
                expect(b"q quit")
                # Operators can inspect and copy their own local bridge
                # before sign-in. Keep both OSC 52 writes in the test PTY.
                executable = Path("terminal/tuneiform").resolve()
                config = subprocess.check_output([executable, "--mcp-config"], env=env, timeout=5).strip()
                send("s")
                svc = expect(b"M Board MCP")
                assert b"Services & MCP" in svc
                send("M")
                expect(b"j Copy JSON")
                send("y")
                expect(b"\x1b]52;c;" + base64.b64encode(os.fsencode(executable)) + b"\x07")
                send("j")
                expect(b"\x1b]52;c;" + base64.b64encode(config) + b"\x07")
                send("\x1b")
                expect(b"M Board MCP")
                send("\x1b")
                expect(b"? keys")
                send("chttps://local.example/mcp\r")
                expect(b"y enable")
                send("\x1b")
                expect(b"q quit")
                assert snapshot()["connection"] == "disconnected"
                send("wdLocal test only\r")
                expect(b"Saved")
                assert snapshot()["notes"][1]["text"] == "Local test only"
                assert not (Path(data) / "connection.json").exists()
                send("bn")
                expect(b"Enter submit")
                send("\x1b[200~Check the output\r\nSecond line\x1b[201~")
                expect(b"Second line")
                send("\x0eLast line")
                expect(b"Last line")
                send("\x07")
                expect(b"Enter Apply")
                send("\x1b")
                expect(b"Last line")
                # Ctrl+T edits the optional title without replacing the brief.
                send("\x14\x15Prepare export")
                expect(b"Prepare export")
                send("\r")
                expect(b"Last line")
                send("\x14\x15Discard this title")
                expect(b"Discard this title")
                send("\x1b")
                expect(b"Last line")
                send("\r")
                expect(b"Task saved")
                task, = snapshot()["cards"]
                assert task["title"] == "Prepare export"
                assert task["brief"] == "Check the output\nSecond line\nLast line"
                assert task["lane"] == "Backlog"
                # The Backlog header starts folded and remains clickable with no expanded cards.
                send("\x1b[<0;8;8M\x1b[<0;8;8m")
                unfolded = expect(b"Prepare export")
                assert b"Check the output" not in unfolded
                send("5")
                expect("▸".encode())
                send("5")
                expect(b"Prepare export")
                send("eReady for review\r")
                expect(b"Saved")
                send("v")
                expect(b"5 Done")
                send("5")
                expect(b"Saved")
                assert snapshot()["cards"][0]["lane"] == "Done"
                send("a")
                expect(b"Prepare export")
                send("m")
                expect(b"Stage changed to done")
                send("Y")
                expect(b"Appearance")
                send("6\r")
                expect(b"q quit")
                assert json.loads((Path(data) / "appearance.json").read_text()) == {"theme": "Paper"}

            send("q")
            expect(b"\x1b[?1049l")
            assert proc.wait(timeout=6) == 0
            expect_stopped(port)
            after = termios.tcgetattr(slave)
            # macOS sets PENDIN until the first read after leaving raw mode.
            pending = getattr(termios, "PENDIN", 0)
            assert (after[3] & ~pending) == (before[3] & ~pending)
            assert after[:3] == before[:3] and after[4:] == before[4:]
        finally:
            if stall:
                resume_reads.set()
                resume_writes.set()
            if stall or zone:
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
    smoke(False, shutdown="connect")
    print("Passed normal quit and server shutdown during a stalled MCP connection")
    smoke(False, shutdown="forced")
    print("Passed scheduler shutdown after forced exit")
    if sys.platform == "darwin" and (
        os.environ.get("TUNEIFORM_MAC_APP") or (ROOT / "terminal" / "tuneiform-mac").is_file()
    ):
        smoke_native_shutdown()
        print("Passed native New Task capture and server shutdown")
    smoke(False, stall=True)
    print("Passed navigation, duplicate-submit protection and quit during blocked HTTP")
    for zone in LOCAL_TIMES:
        smoke(False, zone=zone)
        print("Passed local timestamps, Markdown labels and drag-to-copy in", zone)
