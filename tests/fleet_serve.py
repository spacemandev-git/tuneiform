"""Run with python3 tests/fleet_serve.py [path/to/tuneiform]. No real Tailscale or T3."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import Request, urlopen


# Point TUNEIFORM_TAILSCALE at the interpreter. "status" and "serve" are
# Python script files in the temporary working directory, even on Windows.
CLI = r"""
import json
from pathlib import Path
import sys

args = [Path(__file__).name, *sys.argv[1:]]
with open("calls", "a") as out:
    print(" ".join(args), file=out)
state = Path("routes.json")
routes = json.loads(state.read_text())
port = str(json.loads(Path("config.json").read_text())["fleet"]["port"])
host = "board.example.ts.net"
key = host + ":" + port
base = ["serve", "--yes", "--https=" + port, "--set-path=/mcp"]
target = "http://127.0.0.1:" + port + "/mcp"
if args == ["status", "--json", "--peers=false"]:
    print(json.dumps(dict(BackendState="Running", Self=dict(DNSName=host+"."), CertDomains=[host])))
elif args == ["serve", "status", "--json"]:
    print(json.dumps(routes))
elif args == base + ["--bg", target]:
    assert port not in routes["TCP"] and key not in routes["Web"]
    routes["TCP"][port] = {"HTTPS": True}
    routes["Web"][key] = {"Handlers": {"/mcp": {"Proxy": target}}}
    state.write_text(json.dumps(routes))
elif args == base + ["off"]:
    assert routes["Web"].pop(key) == {"Handlers": {"/mcp": {"Proxy": target}}}
    del routes["TCP"][port]
    state.write_text(json.dumps(routes))
else:
    raise SystemExit("Unexpected CLI call")
"""


class T3(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = request["method"]
        tools = dict(t3_environment_read=dict(environmentId="west", label="Studio", machine={
                         "diskFreeGb": round(shutil.disk_usage(self.server.data).free / 1e9, 1)}),
                     t3_mcp_servers_read=dict(servers=self.server.services),
                     t3_environment_links=dict(links=[]), t3_project_list=dict(projects=[]),
                     t3_thread_list=dict(threads=[]))
        if method == "initialize":
            result = dict(protocolVersion="2025-06-18", capabilities={})
        elif method == "tools/list":
            result = dict(tools=[dict(name=k) for k in tools])
        elif method == "tools/call":
            result = dict(structuredContent=tools[request["params"]["name"]], content=[])
        else:
            assert method == "notifications/initialized"
            result = {}
        data = json.dumps(dict(jsonrpc="2.0", id=request.get("id"), result=result)).encode()
        self.send_response(200 if "id" in request else 202)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def run(binary, home, remote, server):
    with socket.socket() as board, socket.socket() as fleet:
        board.bind(("127.0.0.1", 0))
        fleet.bind(("127.0.0.1", 0))
        local, port = board.getsockname()[1], fleet.getsockname()[1]
    config = home / "config.json"
    config.write_text(json.dumps(dict(fleet=dict(port=port))))
    server.data = home / "t3" / "userdata"
    server.data.mkdir(parents=True)
    (server.data / "environment-id").write_text("west\n")
    server.services = dict(tuneiform=dict(command=str(binary), args=["--mcp"], env={"PORT": str(local)}),
                           docs=dict(url="http://localhost:8300/mcp"),
                           unrelated=dict(url="http://localhost:8301/mcp"))
    env = dict(os.environ, PORT=str(local), TUNEIFORM_HOME=str(home), TUNEIFORM_CONFIG=str(config),
               TUNEIFORM_TAILSCALE=sys.executable, TUNEIFORM_AUTO_UPDATE="0", T3_HOME=str(server.data.parent))
    for script in ("status", "serve"):
        (home / script).write_text(CLI)
    routes = home / "routes.json"
    original = {"TCP": {"443": {"HTTPS": True}}, "Web": {"board.example.ts.net:443": {
        "Handlers": {"/": {"Text": "Keep"}}}}, "AllowFunnel": {"board.example.ts.net:443": True}}
    original["TCP"]["4443"] = {"HTTPS": True}
    original["Web"]["board.example.ts.net:4443"] = {"Handlers": {"/mcp": {"Proxy": "http://127.0.0.1:8300/mcp"}}}
    routes.write_text(json.dumps(original))
    origin = f"http://127.0.0.1:{local}"
    url = f"https://board.example.ts.net:{port}/mcp"

    def api(**command):
        path = "command" if command else "overview"
        headers = {"Content-Type": "application/json", "Origin": origin, "X-Tuneiform": "1"}
        data = json.dumps(command).encode() if command else None
        with urlopen(Request(origin + "/api/v1/" + path, data, headers), timeout=3) as response:
            return json.load(response)

    def wait(check):
        deadline = time.monotonic() + 20
        snapshot = {}
        while time.monotonic() < deadline:
            assert process.poll() is None, "Tuneiform exited"
            try:
                snapshot = api()
                if check(snapshot):
                    return
            except OSError:
                pass
            time.sleep(0.1)
        raise AssertionError((snapshot.get("connection"), snapshot.get("fleetStatus"), snapshot.get("hosts")))

    @contextmanager
    def runtime():
        proc = subprocess.Popen([binary, "--server"], cwd=home, env=env)
        try:
            yield proc
        finally:
            proc.terminate()
            proc.wait(timeout=8)

    def managed():
        return json.loads((home / "fleet.json").read_text()).get("managed", 0)

    def addresses(s):
        return {row["name"]: row["tailscaleUrl"] for row in s["services"] if row.get("tailscaleUrl")}

    docs = "https://board.example.ts.net:4443/mcp"
    with runtime() as process:
        wait(lambda s: s["connection"] == "disconnected")
        assert not (home / "calls").exists()
        api(type="connect", url=remote, shareFleet=True, registerBoard=True)
        wait(lambda s: s.get("fleetUrl") == url)
        wait(lambda s: addresses(s) == {"docs": docs, "tuneiform": url})
        assert "localhost:830" not in json.dumps(api())
        expected = shutil.disk_usage(server.data).total / 1e9
        wait(lambda s: abs(s["hosts"][0]["telemetry"]["diskTotalGb"] - expected) < 0.11)
        assert managed() == port
    with runtime() as process:
        wait(lambda s: s.get("fleetUrl") == url)
        api(type="shareFleet", enabled=False)
        wait(lambda s: not s["fleetSharing"] and managed() == 0)
        wait(lambda s: addresses(s) == {"docs": docs})
        assert json.loads(routes.read_text()) == original

        # A route found after ownership was relinquished belongs to someone else.
        occupied = json.loads(routes.read_text())
        occupied["TCP"][str(port)] = {"TCPForward": "127.0.0.1:1234"}
        routes.write_text(json.dumps(occupied))
        api(type="shareFleet", enabled=True)
        wait(lambda s: "existing Tailscale route" in s["fleetStatus"])
        assert managed() == 0 and not api().get("fleetUrl")
        api(type="shareFleet", enabled=False)
        wait(lambda s: not s["fleetSharing"])
        assert json.loads(routes.read_text()) == occupied
    changes = [line for line in (home / "calls").read_text().splitlines()
               if line not in ("status --json --peers=false", "serve status --json")]
    prefix = f"serve --yes --https={port} --set-path=/mcp"
    assert changes == [prefix + f" --bg http://127.0.0.1:{port}/mcp", prefix + " off"], changes
    print("Passed private Serve setup, restart, cleanup, port conflict and unrelated Funnel preservation")


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "terminal" / ("tuneiform.exe" if os.name == "nt" else "tuneiform")
    binary = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else path
    with tempfile.TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1", 0), T3) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            run(binary, Path(temp), f"http://127.0.0.1:{server.server_port}/fleet", server)
        finally:
            server.shutdown()
