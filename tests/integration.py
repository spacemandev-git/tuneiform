"""Black-box native runtime test. Only synthetic loopback data, no T3 account."""
import base64
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

BINARY = Path("terminal", "tuneiform.exe" if os.name == "nt" else "tuneiform").resolve()
TOOLS = ["t3_environment_read", "t3_environment_links", "t3_project_list", "t3_thread_list",
         "t3_pending_request", "t3_thread_launch", "t3_thread_read", "t3_thread_send",
         "t3_mcp_servers_read", "t3_mcp_server_update", "task_say", "t3_attachment_prepare_upload", "t3_attachment_discard",
         "t3_thread_send_attachments", "t3_thread_organize", "t3_thread_update", "t3_queue", "pull_request_read"]
calls = []
uploads = []
runs = {}
launch_options = threading.Event()
reasoning_options = threading.Event()
titles = {}
primary_servers = {}
fleet_servers = {}
fleet_links = {}
folder_projects = {}
challenge = ""
answered = False
blocked_call = ""
blocked_args = {}
started = threading.Event()
release = threading.Event()
fail_read = threading.Event()
board_fetched = threading.Event()
sender_fixture = threading.Event()
media_fixture = threading.Event()
media_cited_path = ""
media_doc_path = ""
media_extra_doc_text = ""
secret_fixture = threading.Event()
fail_organize = threading.Event()
archive_fixture = threading.Event()
archive_read = threading.Event()
fail_queue = threading.Event()
fail_review = threading.Event()
queues = {machine: [dict(queuedRunId="q1", text="queue-only-" + "x" * 1000 + " original"),
                    dict(queuedRunId="q2", text="Queued second")] for machine in ("east", "west")}
reviews = [dict(host="github.com", repository="demo/app", number=n, url=f"https://github.com/demo/app/pull/{n}",
                state="open", source="agent", watching=False, watchStartedAt=None) for n in (41, 42)]
child_phase = ""
attention_phase = ""
completion_rows = ()


def hold(name, **args):
    global blocked_call, blocked_args
    started.clear()
    release.clear()
    blocked_call = name
    blocked_args = args


def while_blocked(check):
    global blocked_call
    try:
        assert started.wait(10), f"Missing {blocked_call}"
        before = time.monotonic()
        check()
        elapsed = time.monotonic() - before
        assert elapsed < 1.5, f"Local API blocked for {elapsed:.2f}s on {blocked_call}"
        print(f"Local API responded in {elapsed:.3f}s during {blocked_call}")
    finally:
        blocked_call = ""
        release.set()


class T3(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, data, status=200, headers=None, event=False):
        raw = json.dumps(data)
        body = (f"data: {raw}\n\n" if event else raw).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/event-stream" if event else "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        global challenge
        route = urlparse(self.path)
        if route.path.startswith("/.well-known/oauth-protected-resource"):
            return self.send(dict(resource=remote + "/mcp", authorization_servers=[remote]))
        if route.path == "/.well-known/oauth-authorization-server":
            return self.send(dict(issuer=remote, authorization_endpoint=remote + "/authorize",
                                  registration_endpoint=remote + "/register", token_endpoint=remote + "/token"))
        if route.path == "/authorize":
            params = parse_qs(route.query)
            challenge = params["code_challenge"][0]
            target = params["redirect_uri"][0] + "?" + urlencode({"state": params["state"][0], "code": "code"})
            return self.send({}, 302, {"Location": target})
        if route.path == "/board/data.json":
            board_fetched.set()
            return self.send(dict(projects=[dict(name="board", title="Imported")],
                                  tasks=[dict(id="abc", title="Import", project="board",
                                              state="waiting", changed="2026-01-01 12:00", asks=True,
                                              brief="Export logs", replies=[dict(who="Ops", text="Which format?")])]))
        self.send({}, 404)

    def do_POST(self):
        global answered
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/api/attachments/upload/demo":
            assert not self.headers.get("Authorization")
            uploads.append(body)
            return self.send({}, 503 if body == b"fail" else 200)
        if self.path == "/register":
            return self.send(dict(client_id="test-app"), 201)
        if self.path == "/token":
            params = parse_qs(body.decode())
            verifier = params["code_verifier"][0].encode()
            expected = base64.urlsafe_b64encode(hashlib.sha256(verifier).digest()).decode().rstrip("=")
            assert expected == challenge and params["code"] == ["code"]
            return self.send(dict(access_token="test-only-access", expires_in=3600, token_type="Bearer"))
        if self.path == "/mcp" and self.headers.get("Authorization") != "Bearer test-only-access":
            hint = 'Bearer resource_metadata="' + remote + '/.well-known/oauth-protected-resource/mcp"'
            return self.send({}, 401, {"WWW-Authenticate": hint})
        message = json.loads(body)
        method = message["method"]
        params = message["params"]

        def result(value, event=False, headers=None):
            self.send(dict(jsonrpc="2.0", id=message["id"], result=value), headers=headers, event=event)

        if method == "initialize":
            return result(dict(protocolVersion="2025-06-18", capabilities={}), headers={"Mcp-Session-Id": "session"})
        assert self.headers.get("Mcp-Session-Id") == "session"
        if method == "notifications/initialized":
            return self.send({}, 202)
        if method == "tools/list":
            tools = TOOLS[3:] if params.get("cursor") else TOOLS[:3]
            entries = [dict(name=n) for n in tools]
            if self.path == "/folders" and params.get("cursor"):
                entries.append(dict(name="t3_project_create"))
            if launch_options.is_set() and params.get("cursor"):
                entries.append(dict(name="orchestrator_capabilities"))
                launch = next(t for t in entries if t["name"] == "t3_thread_launch")
                launch["inputSchema"] = {"properties": {"scratch": {"type": "boolean"}}}
            return result(dict(tools=entries, nextCursor=None if params else "next"))
        name, args = params["name"], params["arguments"]
        calls.append((name, args))
        if name == blocked_call and all(args.get(k) == v for k, v in blocked_args.items()):
            started.set()
            release.wait(4)
        east = args.get("environmentId") == "east"

        def value(data):
            if east:
                result(dict(structuredContent=data, content=[]), event=True)
            else:
                result(dict(content=[dict(type="text", text=json.dumps(data))]))

        if self.path == "/services":
            if name == "t3_mcp_servers_read":
                return value(dict(servers=self.server.service_inventory[args.get("environmentId", "west")]))
            if name == "t3_thread_list":
                return value(dict(threads=[]))
            if name == "t3_environment_read":
                disk = dict(diskFreeGb=80.4) if east else dict(diskFreeGb=42.5, diskTotalGb=250.2)
                return value(dict(environmentId="east" if east else "west", label="Runner",
                                  machine=dict(cpuCount=8, cpuUsedPercent=20, memoryAvailableGb=12,
                                               memoryTotalGb=16, **disk)))
        if name == "t3_environment_read":
            if fail_read.is_set():
                fail_read.clear()
                return self.send({}, 503)
            machine = args.get("environmentId", "west")
            windows = self.path == "/folders" and machine == "west" and os.name == "nt"
            return value(dict(environmentId=machine, label="Runner" if east else "Studio",
                              platform={"os": "windows" if windows else "linux", "arch": "arm64"},
                              machine=dict(cpuCount=4, cpuUsedPercent=25, memoryAvailableGb=6,
                                           memoryTotalGb=16, pressure={"memory": "none"})))
        if name == "t3_environment_links":
            if self.path == "/folders":
                return value(dict(links=[dict(environmentId="east", label="Runner", status="reachable", access="full-access"),
                                         dict(environmentId="viewer", label="Viewer", status="reachable", access="read-only")]))
            if self.path == "/fleet":
                return value(dict(links=[dict(environmentId=k, label=k.title(), status=status, access=access)
                                         for k, (status, access) in fleet_links.copy().items()]))
            access = "read-only" if self.path == "/intake" else "auto"
            return value(dict(links=[dict(environmentId="east", label="Runner", status="reachable", access=access),
                                     dict(environmentId="sleeping", label="Laptop", status="unreachable")]))
        if name in ("t3_mcp_servers_read", "t3_mcp_server_update"):
            servers = {"docs": {"url": "https://do-not-forward.example", "headers": {"key": "do-not-forward"}}}
            if self.path == "/fleet" and "environmentId" in args:
                machine = args["environmentId"]
                if name == "t3_mcp_server_update":
                    assert args["name"] == "tuneiform" and "projectId" not in args
                    if args["server"] is None:
                        fleet_servers.pop(machine, None)
                    else:
                        fleet_servers[machine] = args["server"]
                if machine in fleet_servers:
                    servers["tuneiform"] = fleet_servers[machine]
                return value(dict(servers=servers))
            if not east:
                if name == "t3_mcp_server_update":
                    primary_servers[args["name"]] = args["server"]
                servers.update(primary_servers)
            return value(dict(servers=servers))
        if name == "orchestrator_capabilities":
            if reasoning_options.is_set():
                providers = [
                    dict(providerInstanceId="codex", displayName="Codex", canRunChildTask=True,
                         models=[dict(id="gpt-5.4", label="GPT-5.4",
                                      options=[dict(id="reasoningEffort",
                                                    values=["low", "medium", "high", "xhigh"],
                                                    default="medium")])]),
                    dict(providerInstanceId="claude", displayName="Claude Code", canRunChildTask=True,
                         models=[dict(id="claude-opus-4", label="Claude Opus 4",
                                      options=[dict(id="effort",
                                                    values=["low", "medium", "high", "max"],
                                                    default="high")]),
                                 dict(id="claude-haiku-4", label="Claude Haiku 4")]),
                ]
                return value(dict(providers=providers, inheritedProviderInstanceId="codex", inheritedModel="gpt-5.4"))
            providers = [dict(providerInstanceId="unavailable", canRunChildTask=False, models=[dict(id="other")])]
            if not east:
                providers.append(dict(providerInstanceId="home", driverKind="example", canRunChildTask=True,
                                      models=[dict(id="base")]))
            elif args.get("search") == "alternate":
                providers.append(dict(providerInstanceId="remote-2", displayName="Account", canRunChildTask=True,
                                      models=[dict(id="alternate", label="Alternate")]))
            else:
                providers.extend(dict(providerInstanceId="remote-" + str(i), displayName="Account", canRunChildTask=True,
                                      models=[dict(id="base", label="Base")], omittedModels=i - 1) for i in (1, 2))
            return value(dict(providers=providers, inheritedProviderInstanceId="remote-2" if east else "home",
                              inheritedModel="base"))
        if self.path == "/folders" and name == "t3_project_create":
            machine = args.get("environmentId", "west")
            project = dict(id="added", title=args["title"], workspaceRoot=args["workspaceRoot"])
            folder_projects[machine] = project
            return value(project)
        if name == "t3_project_list":
            if self.path == "/folders":
                machine = args.get("environmentId", "west")
                if not args["cursor"]:
                    project = dict(id="p", title="Atlas", workspaceRoot=f"/srv/{machine}/Atlas")
                    return value(dict(projects=[project], nextCursor=1))
                projects = [dict(id="q", title="Orbit", workspaceRoot=f"/srv/{machine}/Orbit",
                                 trackedFolders=[dict(name="Tools", path=f"/srv/{machine}/Tools")])]
                if machine in folder_projects:
                    projects.append(folder_projects[machine])
                return value(dict(projects=projects))
            if east and launch_options.is_set():
                return value(dict(projects=[dict(id="managed", title="No project", workspaceRoot="/test/scratch")]))
            if args["cursor"]:
                return value(dict(projects=[dict(id="empty", title="Empty")]))
            return value(dict(projects=[dict(id="p", title="Atlas")], nextCursor=1))
        if name == "t3_thread_list":
            if self.path in ("/fleet", "/folders"):
                return value(dict(threads=[]))
            if self.path == "/intake":
                assert args["allProjects"] and args["includeSubagents"]
                assert args.get("environmentId") in (None, "east")
                if args.get("settled"):
                    return value(dict(threads=[]))
                blank = dict(projectId="p", status="idle", itemCount=0, latestRunId=None,
                             updatedAt="2026-01-01T12:00:00Z", model="Test")
                task = dict(blank, title="Tuneiform: Compare two builds · 試験", threadId="transfer")
                if args["cursor"]:
                    return value(dict(threads=[task, dict(task, threadId="already-started", latestRunId="run"),
                                               dict(task, threadId="archived", archivedAt="2026-01-03T00:00:00Z")]))
                return value(dict(threads=[task, dict(blank, threadId="draft", title="Draft")], nextCursor=1))
            thread = dict(title="Synthetic", threadId="a", status="running", projectId="p", itemCount=14,
                          updatedAt="2026-01-01T12:00:00Z", model="Test")
            rows = [dict(thread, threadId=r["id"], projectId=r["project"], status=r["status"], settled=r["status"] == "completed")
                    for rid, r in runs.items() if r["east"] == east and
                    (args.get("settled") is not False or r["status"] != "completed")
                    and (not args.get("clientRequestId") or args["clientRequestId"] == rid)]
            for row in rows:
                row["title"] = titles.get((east, row["threadId"]), row["title"])
            if args.get("clientRequestId"):
                return value(dict(threads=rows))
            assert args["allProjects"] and args["includeSubagents"]
            if child_phase and not east and not args["cursor"]:
                thread.update(status="completed" if child_phase == "completed" else "waiting",
                              blockedOnThreadWait=child_phase != "completed")
                child = dict(thread, threadId="dynamic", title="Delegate", readOnly=True,
                             relationshipToParent="subagent", parentThreadId="a",
                             updatedAt=datetime.now(timezone.utc).isoformat(), status=child_phase,
                             settled=child_phase == "completed", blockedOnThreadWait=False)
                if child_phase == "pending":
                    thread["pendingBackgroundTasks"] = [
                        dict(kind="subagent", taskId="bg", childThreadId="dynamic", description="Delegate")
                    ]
                elif child["settled"] == args["settled"]:
                    rows.append(child)
            if args["cursor"]:
                # A page can overlap its predecessor when the sort order changes.
                child = dict(thread, threadId="b", parentThreadId="a", readOnly=True, status="completed")
                return value(dict(threads=[thread, child]))
            if not east:
                rows.extend(dict(thread, **row) for row in completion_rows
                            if row["settled"] == args.get("settled", False))
            if east and archive_fixture.is_set() and not args.get("settled"):
                rows.append(dict(thread, threadId="to-archive", status="idle"))
            if attention_phase and not east and not args.get("settled"):
                for kind in ("command", "monitor", "background_task"):
                    rows.append(dict(thread, threadId=kind, status="waiting",
                                     pendingBackgroundTasks=[dict(kind=kind, taskId="work")]))
                rows.extend([
                    dict(thread, threadId="stopped", status="interrupted"),
                    dict(thread, threadId="no-input", status="waiting"),
                    dict(thread, threadId="cleared", status="waiting", waitingForInput=True, pendingRequestCount=0),
                    dict(thread, threadId="failed", status="failed"),
                    dict(thread, threadId="approval", status="waiting", waitingForInput=True, pendingRequestCount=1),
                    dict(thread, threadId="concurrent", status="waiting",
                         waitingForInput=attention_phase == "question",
                         pendingBackgroundTasks=[dict(kind="command", taskId="pending")]),
                ])
            if east:
                thread.update(pullRequests=reviews, openPullRequestCount=len(reviews), pullRequestCount=len(reviews))
                if not answered:
                    thread.update(status="waiting", waitingForInput=True)
            thread["title"] = titles.get((east, "a"), thread["title"])
            return value(dict(threads=[thread, *rows], nextCursor=1))
        if name == "t3_queue":
            assert args["threadId"] == "a"
            queue = queues["east" if east else "west"]
            action = args["action"]
            if action == "list":
                assert args["limit"] == 100
                at = args["cursor"]
                items = [dict(item, text=item["text"][:1000], truncated=len(item["text"]) > 1000)
                         for item in queue[at:at+1]]
                return value(dict(items=items, nextCursor=at + 1 if at + 1 < len(queue) else None))
            item = next((q for q in queue if q["queuedRunId"] == args["queuedRunId"]), None)
            if not item or fail_queue.is_set():
                return result(dict(isError=True, content=[]))
            if action == "read":
                return value(dict(item, truncated=False))
            assert east
            if action == "edit":
                item["text"] = args["text"]
            elif action == "reorder":
                queue.remove(item)
                before = args["beforeRunId"]
                queue.insert(next((i for i, q in enumerate(queue) if q["queuedRunId"] == before), len(queue)), item)
            else:
                assert action == "cancel" or (action == "promote_to_steer" and args["targetRunId"] == "active")
                queue.remove(item)
            return value(dict(sequence=32))
        if name == "pull_request_read":
            scope = dict(repository="demo/app", number=42, environmentId="east")
            follow = "cursor" in args
            assert args == (dict(scope, cursor="page2") if follow else dict(scope, include=["checks", "threads"]))
            if fail_review.is_set():
                return result(dict(isError=True, content=[]))
            discussion = dict(id="r2" if follow else "r1", path="main.py", line=4, isResolved=not follow,
                              isOutdated=False, moreComments=False,
                              comments=[dict(author="alex", body="Check this" if follow else "Already fixed")])
            return value(dict(reviews[1], title="Change labels", headSha="abc", unresolvedThreads=1,
                              checks=dict(failed=["Unit"], passed=1, pending=0),
                              checkRuns=[dict(name="Unit", status="failure", description="Failing tests")],
                              conversation=dict(reviewThreads=[discussion], truncated=False,
                                                nextCursor=None if follow else "page2")))
        if name == "t3_pending_request":
            if args["action"] == "list":
                if args["threadId"] in ("no-input", "approval"):
                    return value(dict(requestIds=[]))
                return value(dict(requestIds=["q"]))
            if args["action"] == "read":
                return value(dict(questions=[dict(id="format", question="Which format?", allowCustomAnswer=False,
                                                  options=[dict(label="CSV"), dict(label="JSON")])]))
            assert args["answers"] == {"format": "CSV"}
            answered = True
            return value(dict(sequence=1))
        if name == "t3_thread_update":
            assert args["action"] == "rename" and args["threadId"]
            if args["title"] == "Rejected":
                return result(dict(isError=True, content=[]))
            titles[east, args["threadId"]] = args["title"]
            return value(dict(action="rename", threadId=args["threadId"], title=args["title"], sequence=22))
        if name == "t3_thread_organize":
            if args["action"] == "archive":
                assert args == {"threadId": "to-archive", "action": "archive", "environmentId": "east"}
                if fail_organize.is_set():
                    return value(dict(ok=True))  # No sequence, so the write is unconfirmed.
                release.set()
                assert archive_read.wait(3), "Conversation worker blocked during archive"
                archive_fixture.clear()
                return value(dict(sequence=23))
            assert args == {"threadId": "done", "action": "settle"}
            if fail_organize.is_set():
                return result(dict(isError=True, content=[]))
            for row in completion_rows:
                if row.get("threadId") == "done":
                    row["settled"] = True
            return value(dict(sequence=21))
        if name == "t3_thread_launch":
            if args["title"] == "Unconfirmed":
                return result(dict(isError=True, content=[]))
            run_id = "run-" + str(len(runs))
            project = ("managed" if east else None) if args.get("scratch") else args["projectId"]
            runs[args["clientRequestId"]] = dict(id=run_id, project=project, status="running", east=east)
            if args.get("title"):
                titles[east, run_id] = args["title"]
            return value(dict(threadId=run_id, runId=run_id + "-first", link=f"[Open](https://t3.example/{run_id})"))
        if name == "t3_attachment_prepare_upload":
            return value(dict(attachmentId="pending", relativeUrl="/api/attachments/upload/demo"))
        if name == "t3_attachment_discard":
            assert args["attachmentId"] == "pending"
            return value({})
        if name == "t3_thread_send_attachments":
            assert args["attachments"][0]["id"] == "pending"
            return value(dict(messageId="m", runId="r", threadId=args["threadId"]))
        if name == "t3_thread_read":
            if archive_fixture.is_set() and args["threadId"] == "b":
                archive_read.set()
            if args.get("maxCharsPerItem") == 1:
                assert args == dict(threadId="a", environmentId="east", limit=1, maxCharsPerItem=1)
                return value(dict(thread=dict(activeRunId="active"), items=[]))
            if secret_fixture.is_set():
                assert east and args["threadId"] == "a"
                if args["view"] == "messages":
                    return value(dict(thread=dict(activeRunId="live"), items=[]))
                return value(dict(thread=dict(activeRunId="live"), items=[
                    dict(type="secret_request", runId="live", status="waiting", text="do-not-display")]))
            if media_fixture.is_set() and not east and args.get("view") == "messages" and args["threadId"] == "a":
                return value(dict(items=[
                    dict(type="assistant_message", position=1, itemId="item-cited",
                         text=f"Saved screenshot: ![shot]({media_cited_path})"),
                    dict(type="user_message", position=2, itemId="item-upload", messageId="m",
                         createdBy="user", text="Uploaded media without attachments field"),
                    dict(type="assistant_message", position=3, itemId="item-doc",
                         text=f"Review the [concept paper]({media_doc_path}) before launch.{media_extra_doc_text}"),
                ]))
            if sender_fixture.is_set() and args.get("view") == "messages" and args["threadId"] in ("a", "b"):
                own = dict(type="user_message", position=1, sourceThreadId=args["threadId"], itemId="item-local",
                           messageId="m-local", createdBy="agent", creationSource="mcp", text="From Tuneiform")
                if east or args["threadId"] == "b":
                    return value(dict(items=[own]))
                return value(dict(items=[
                    own,
                    dict(own, position=2, itemId="item-human", messageId="m-human", createdBy="user",
                         creationSource="web", text="Run the formatter"),
                    dict(own, position=3, itemId="item-child", messageId="m-child", senderThreadId="b",
                         text="Formatting files"),
                    dict(own, position=4, itemId="item-result", messageId="m-result", creationSource="server",
                         text='Delegated task "Formatter" [completed] in child thread b (…abcd):\nReady'),
                    dict(own, position=5, itemId="item-other", messageId="m-other"),
                ]))
            if args["threadId"] == "concurrent":
                return value(dict(thread=dict(threadId="concurrent", pendingRequestCount=0), items=[]))
            if args["maxCharsPerItem"] == 12000:
                return value(dict(items=[dict(type="assistant_message", position=1, text="Old report"),
                                         dict(type="assistant_message", position=5, text="Latest report"),
                                         dict(type="user_message", position=9, text="Keep going")]))
            assert args["maxCharsPerItem"] == 20000
            if args["view"] == "activity":
                return value(dict(items=[dict(type="command", position=12, commandOutput="fail"),
                                         dict(type="command", position=13, commandInput="run tests", commandOutput="pass")]))
            if "beforePosition" in args:
                assert args["beforePosition"] == 1
                return value(dict(items=[dict(type="user_message", itemId="u", position=0, text="Original goal")], hasMore=True))
            if "itemId" in args:
                assert args["itemId"] == "a1" and args["textOffset"] == 20000
                return value(dict(items=[dict(type="assistant_message", itemId="a1", text=" end")]))
            # T3 returns the most recent page in ascending position order.
            # Its forward cursor is exhausted even though earlier pages exist.
            return value(dict(items=[dict(type="assistant_message", position=1, text="Old answer"),
                                     dict(type="assistant_message", position=6, text="x"*20000, itemId="a1",
                                          attachments=[dict(name="Result", mimeType="image/png", url="https://example.com/demo.png")],
                                          textTruncated=True, nextTextOffset=20000),
                                     dict(type="user_message", position=11, itemId="u2", text="New request from T3")],
                              earlierPosition=1, nextPosition=11, hasMore=False))
        if name == "t3_thread_send":
            assert args["mode"] == "auto"
            if sender_fixture.is_set() and args["message"] == "From Tuneiform":
                assert not east and args["threadId"] == "a"
                return value(dict(delivery="steered", threadId="a", runId="next", messageId="m-local"))
            if args.get("clientRequestId", "").startswith("local-"):
                return value(dict(delivery="queued", threadId=args["threadId"]))
            return value(dict(delivery="steered", threadId=args["threadId"], runId="next"))
        if name == "task_say":
            return value(dict(ok=True))
        return self.send({}, 404)


def api(path="overview", data=None, status=200, origin=None):
    headers = {"Content-Type": "application/json", "X-Tuneiform": "1", "Origin": origin or local}
    req = Request(local + "/api/v1/" + path, None if data is None else json.dumps(data).encode(), headers)
    try:
        response = urlopen(req, timeout=12)
    except HTTPError as exc:
        response = exc
    with response:
        if status is None:
            return response.status, json.load(response)
        assert response.status == status, (path, response.status, response.read())
        return json.load(response) if status == 200 else None


def command(status=200, **data):
    return api("command", data, status)


def panel_result(kind, owner, ticket, status=200):
    poll = dict(type=kind, id=owner, ticket=ticket)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        code, result = command(status=None, **poll)
        if "ticket" not in result:
            assert code == status, (code, result)
            return result
        assert code == 200 and result == {"ticket": ticket}
        time.sleep(0.04)
    raise AssertionError(f"Timed out polling {kind}")


@contextmanager
def runtime(settings):
    global process
    process = subprocess.Popen([BINARY, "--server"], env=settings)
    try:
        yield
    finally:
        process.terminate()
        process.wait(timeout=8)


def wait_for(check, timeout=15):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if process.poll() is not None:
            raise RuntimeError(f"Server exited with {process.returncode}")
        try:
            match = check(api())
            if match:
                return match
        except OSError:
            pass
        time.sleep(0.12)
    raise AssertionError("Expected board transition")


def ref(item):
    return dict(id=item["id"], version=item["version"])


def history(item, **args):
    page = command(type="thread", id=item["id"], **args)
    if not page.get("ticket"):
        return page
    def ready(_):
        result = command(type="thread", id=item["id"], ticket=page["ticket"])
        return result if not result.get("ticket") else None
    return wait_for(ready)


def attach(item, name, payload, expected=200):
    meta = dict(**ref(item), fileName=name, text="Test media")
    data = json.dumps(meta).encode() + b"\n" + payload
    headers = {"Content-Type": "application/octet-stream", "X-Tuneiform": "1", "Origin": local}
    try:
        response = urlopen(Request(local + "/api/v1/attachment", data, headers), timeout=15)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.status == expected, (response.status, response.read())
        if expected == 200:
            return history(item, ticket=json.load(response)["ticket"])


def test_conversations(s):
    assert not any(name == "t3_thread_read" for name, _ in calls)
    target = next(t for t in s["cards"] if t["id"] == "t3:east:a")
    locked = next(t for t in s["cards"] if t["id"] == "t3:west:b")
    command(type="message", **ref(locked), text="Must not send", status=409)
    command(type="message", id=target["id"], version="stale", text="Must not send", status=409)
    command(type="thread", id="unknown", status=409)
    hold("t3_thread_read")
    token = command(type="thread", id=target["id"])["ticket"]
    while_blocked(lambda: command(type="swarm", enabled=False))
    page = history(target, ticket=token)
    assert target["itemCount"] == 14 and page["earlierPosition"] == 1
    assert page["items"][0]["author"] == "You" and page["items"][0]["text"] == "New request from T3"
    assert page["items"][1]["nextTextOffset"] == 20000
    assert page["items"][1]["media"][0]["name"] == "Result"
    assert page["items"][2]["text"] == "Old answer"
    assert history(target, itemId="a1", textOffset=20000)["items"][0]["text"] == " end"
    older = history(target, beforePosition=1)
    assert older["items"][0]["text"] == "Original goal" and older.get("earlierPosition") is None
    output = history(target, view="activity")["items"][0]
    assert output["literal"] and output["text"] == "run tests\npass"
    assert command(type="report", **ref(target))["report"] == "Latest report"
    assert all(a["environmentId"] == "east" and a["threadId"] == "a" for n, a in calls if n == "t3_thread_read")
    assert "x"*20000 not in json.dumps(api("state"))
    command(type="thread", id=locked["id"], ticket=token, status=409)
    hold("t3_thread_send")
    receipt = command(type="message", **ref(target), text="Run the tests")
    while_blocked(lambda: api())
    assert history(target, ticket=receipt["ticket"])["delivery"] == "steered"
    sent = [a for n, a in calls if n == "t3_thread_send"]
    assert len(sent) == 1 and sent[0]["environmentId"] == "east" and sent[0]["threadId"] == "a"
    assert sent[0]["message"] == "Run the tests" and sent[0]["clientRequestId"]
    primary = next(t for t in s["cards"] if t["id"] == "t3:west:a")
    assert primary["attachments"] and not target["attachments"]
    attach(target, "wrong-machine.png", b"image", 409)
    attach(primary, "../../bad.png", b"image", 409)
    attach(primary, "no.txt", b"file", 409)
    assert not uploads
    png = Path("docs/terminal.png").read_bytes()
    movie = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256))*5000
    assert attach(primary, "image.png", png)["delivery"] == "attachment sent"
    assert attach(primary, "recording.mp4", movie)["delivery"] == "attachment sent"
    assert "upload failed" in attach(primary, "broken.mp4", b"fail")["error"]
    assert uploads == [png, movie, b"fail"]
    assert len([n for n, _ in calls if n == "t3_attachment_discard"]) == 1
    files = [a["attachments"][0] for n, a in calls if n == "t3_thread_send_attachments"]
    assert [(f["type"], f["mimeType"], f["sizeBytes"]) for f in files] == [
        ("image", "image/png", len(png)), ("file", "video/mp4", len(movie))]
    print("Passed byte-for-byte image/video transfers and failed-upload cleanup")
    print("Passed private history, pagination, long messages, activity, permissions and sending")


def fetch_media_raw(path, expected=200, extra_headers=None):
    headers = {"Origin": local}
    if extra_headers:
        headers.update(extra_headers)
    req = Request(local + path, headers=headers)
    try:
        response = urlopen(req, timeout=12)
    except HTTPError as exc:
        response = exc
    with response:
        body = response.read()
        assert response.status == expected, (path, response.status, body)
        return response.headers, body


def test_media_store(s, *, restarted=False, home_dir=None):
    global media_cited_path, media_doc_path, media_extra_doc_text
    primary = next(t for t in s["cards"] if t["id"] == "t3:west:a")
    png = Path("docs/terminal.png").read_bytes()
    doc_bytes = b"# Concept Paper\n\nAuthenticated remote document streaming.\n"
    with tempfile.TemporaryDirectory() as media_tmp:
        cited = Path(media_tmp) / "server-shot.png"
        cited.write_bytes(png)
        doc_file = Path(media_tmp) / "concept.md"
        doc_file.write_bytes(doc_bytes)
        fenced_doc = Path(media_tmp) / "fenced.md"
        fenced_doc.write_bytes(b"# Fenced\n")
        extra_parts = [f"\n```md\n[fenced]({fenced_doc})\n```"]
        home_note = None
        symlink_note = None
        if home_dir is not None:
            home_note = Path(home_dir) / "internal_note.md"
            home_note.write_bytes(b"# Internal home secret\n")
            extra_parts.append(f"\n[home]({home_note})")
            if os.name != "nt":
                link_home = Path(media_tmp) / "via_home"
                link_home.symlink_to(home_dir)
                symlink_note = link_home / "internal_note.md"
                extra_parts.append(f"\n[sym]({symlink_note})")
        media_cited_path = str(cited)
        media_doc_path = str(doc_file)
        media_extra_doc_text = "".join(extra_parts)
        media_fixture.set()
        try:
            page = history(primary)
        finally:
            media_fixture.clear()
            media_cited_path = ""
            media_doc_path = ""
            media_extra_doc_text = ""
        items = {m["itemId"]: m for m in page["items"]}
        cited_media = items["item-cited"]["media"]
        assert len(cited_media) == 1
        cited_src = cited_media[0]["source"]
        assert cited_src.startswith("/api/v1/media?id=") and cited_media[0]["mime"] == "image/png"
        hdrs, body = fetch_media_raw(cited_src, 200)
        assert body == png
        assert hdrs.get("Content-Type") == "image/png"
        assert hdrs.get("Accept-Ranges") == "bytes"
        assert hdrs.get("X-Media-Size") == str(len(png))
        assert hdrs.get("ETag") and hdrs.get("ETag").startswith(f'"{len(png)}-')
        assert hdrs.get("X-Content-Type-Options") == "nosniff"
        assert hdrs.get("Cache-Control") == "no-store"

        probe_hdrs, probe_body = fetch_media_raw(cited_src, 206, {"Range": "bytes=0-0"})
        assert probe_body == png[:1]
        assert probe_hdrs.get("Content-Range") == f"bytes 0-0/{len(png)}"
        assert probe_hdrs.get("ETag") == hdrs.get("ETag")

        range_hdrs, range_body = fetch_media_raw(cited_src, 206, {"Range": "bytes=0-3"})
        assert range_body == png[:4]
        assert range_hdrs.get("Content-Range") == f"bytes 0-3/{len(png)}"
        assert range_hdrs.get("Accept-Ranges") == "bytes"
        assert range_hdrs.get("X-Media-Size") == str(len(png))
        assert range_hdrs.get("ETag") == hdrs.get("ETag")

        oob_hdrs, _ = fetch_media_raw(cited_src, 416, {"Range": f"bytes={len(png)}-{len(png) + 10}"})
        assert oob_hdrs.get("Content-Range") == f"bytes */{len(png)}"
        assert oob_hdrs.get("ETag") == hdrs.get("ETag")

        doc_map = items["item-doc"].get("documents", {})
        assert str(doc_file) in doc_map, items["item-doc"]
        assert str(fenced_doc) not in doc_map, items["item-doc"]
        if home_note is not None:
            assert str(home_note) not in doc_map, items["item-doc"]
        if symlink_note is not None:
            assert str(symlink_note) not in doc_map, items["item-doc"]
        doc_src = doc_map[str(doc_file)]
        assert doc_src.startswith("/api/v1/media?id=")
        doc_hdrs, doc_body = fetch_media_raw(doc_src, 200)
        assert doc_body == doc_bytes
        assert doc_hdrs.get("Content-Type") == "text/markdown"
        assert doc_hdrs.get("ETag") and doc_hdrs.get("ETag").startswith(f'"{len(doc_bytes)}-')
        assert doc_hdrs.get("X-Content-Type-Options") == "nosniff"
        assert doc_hdrs.get("Cache-Control") == "no-store"

        upload_media = items["item-upload"]["media"]
        by_name = {m["name"]: m for m in upload_media}
        assert "image.png" in by_name and "recording.mp4" in by_name, upload_media
        up_src = by_name["image.png"]["source"]
        assert up_src.startswith("/api/v1/media?id=") and by_name["image.png"]["mime"] == "image/png"
        up_hdrs, up_body = fetch_media_raw(up_src, 200)
        assert up_body == png
        assert up_hdrs.get("Content-Type") == "image/png"
        assert up_hdrs.get("X-Content-Type-Options") == "nosniff"

        fetch_media_raw("/api/v1/media?id=missing_handle_12345", 404)
        fetch_media_raw("/api/v1/media?id=../etc/passwd", 400)
    print("Passed server media proxy and persistent upload archive" + (" after restart" if restarted else ""))


def test_senders(s, *, restarted=False):
    cards = {c["id"]: c for c in s["cards"]}
    target = cards["t3:west:a"]
    sender_fixture.set()
    try:
        if not restarted:
            receipt = command(type="message", **ref(target), text="From Tuneiform")
            assert history(target, ticket=receipt["ticket"])["delivery"] == "steered"
        items = {m["messageId"]: m for m in history(target)["items"]}
        child = items["m-child"]
        assert child["author"] == "Subagent" and child["senderTitle"] == "Synthetic"
        assert child["senderThreadId"] == "b" and child["sourceThreadId"] == "a"
        result = items["m-result"]
        assert result["author"] == "Subagent" and result["senderTitle"] == "Formatter"
        assert items["m-human"]["author"] == items["m-local"]["author"] == "You"
        # Same text with another message ID, or same ID in another machine/thread.
        assert items["m-other"]["author"] == "Agent"
        for key in ("t3:east:a", "t3:west:b"):
            assert history(cards[key])["items"][0]["author"] == "Agent"
    finally:
        sender_fixture.clear()
    print("Passed thread sender attribution" + (" after restart" if restarted else ""))


def orchestrate(title, machine):
    return command(type="create", title=title, project="Atlas", brief="Run the test suite",
                   target=f"t3:{machine}:p", orchestrate=True)["id"]


def test_private_card(s):
    item = next(t for t in s["cards"] if t["machine"] == "east" and t["threadId"] == "a")
    start = len(calls)
    secret_fixture.set()
    try:
        page = history(item)
        assert page["secretPending"] and "do-not-display" not in json.dumps(page)
        assert not history(item, beforePosition=10)["secretPending"]
        log = history(item, view="activity")
        assert log["secretPending"] and "do-not-display" not in json.dumps(log)
        assert [a["view"] for n, a in calls[start:] if n == "t3_thread_read"] == [
            "messages", "activity", "messages", "activity"]
        assert not any(n == "t3_thread_send" for n, a in calls[start:])
    finally:
        secret_fixture.clear()
    print("Passed private card detection without sending, echoing or polling older pages for secrets")


def test_queue():
    def queue(action, owner="t3:east:a", **args):
        expected = args.pop("status", 200)
        code, reply = command(type="queue", id=owner, action=action, status=None, **args)
        if code != 200:
            assert code == expected and reply["error"]
            return reply
        return panel_result("queue", owner, reply["ticket"], expected)

    def writes():
        return [a for n, a in calls if n == "t3_queue" and a["action"] not in ("list", "read")]

    start = len(calls)
    board = api()
    cards = {t["id"]: t for t in board["cards"]}
    assert cards["t3:east:a"]["canQueue"] and not cards["t3:west:b"]["canQueue"]
    queue("list", owner="t3:west:b", status=409)
    assert not any(n == "t3_queue" for n, _ in calls)
    page = queue("list")
    assert page["id"] == "t3:east:a" and [item["queuedRunId"] for item in page["items"]] == ["q1", "q2"]
    assert page["items"][0]["truncated"] and not page["items"][1]["truncated"]
    assert [a["cursor"] for n, a in calls if n == "t3_queue"] == [0, 1]
    full = queue("read", queuedRunId="q1")
    assert not full["truncated"] and full["text"] == queues["east"][0]["text"]
    assert "queue-only-" not in json.dumps(api("state"))
    west = queue("list", owner="t3:west:a")
    assert west["items"] == page["items"] and west["revision"] != page["revision"]
    queue("cancel", queuedRunId="q2", revision=west["revision"], confirm=True, status=409)
    rev = page["revision"]
    queue("cancel", queuedRunId="q2", revision=rev, status=400)
    queue("reorder", queuedRunId="q1", revision=rev, status=400)
    queue("promote_to_steer", queuedRunId="q1", revision=rev, targetRunId="old", confirm=True, status=409)
    # The preview still matches after a concurrent change beyond the text limit.
    queues["east"][0]["text"] += " changed"
    queue("edit", queuedRunId="q1", revision=rev, editRevision=full["editRevision"], text="New", status=409)
    assert not writes()
    current = queue("read", queuedRunId="q1")
    edit = dict(type="queue", id=page["id"], action="edit", queuedRunId="q1", revision=rev,
                editRevision=current["editRevision"], text="Revised")
    hold("t3_queue", action="edit")
    token = command(**edit)
    def during_edit():
        assert api()["slots"] == board["slots"]
        command(**edit, status=409)
        command(type="queue", id=west["id"], **token, status=409)
        command(type="review", id=page["id"], **token, status=409)
        assert command(type="queue", id=page["id"], **token) == token
    while_blocked(during_edit)
    assert panel_result("queue", page["id"], token["ticket"])["sequence"] == 32
    assert command(**edit, **token)["sequence"] == 32
    command(**edit, ticket="", status=409)
    queue("cancel", queuedRunId="q1", revision=rev, confirm=True, status=409)
    changed = queue("list")
    assert changed["items"][0]["text"] == "Revised"
    queue("reorder", queuedRunId="q1", revision=changed["revision"], beforeRunId=None)
    moved = queue("list")
    assert [q["queuedRunId"] for q in moved["items"]] == ["q2", "q1"]
    fail_queue.set()
    try:
        queue("cancel", queuedRunId="q2", revision=moved["revision"], confirm=True, status=409)
    finally:
        fail_queue.clear()
    assert queue("list") == moved
    queue("cancel", queuedRunId="q2", revision=moved["revision"], confirm=True)
    queue("promote_to_steer", queuedRunId="q1", revision=queue("list")["revision"],
          targetRunId="active", confirm=True)
    assert not queue("list")["items"] and queue("list", owner="t3:west:a") == west
    assert [(a["action"], a["queuedRunId"]) for a in writes()] == [
        ("edit", "q1"), ("reorder", "q1"), ("cancel", "q2"), ("cancel", "q2"), ("promote_to_steer", "q1")]
    assert all(a["environmentId"] == "east" and a["threadId"] == "a" for a in writes())
    assert not any(n in ("t3_thread_send", "t3_thread_launch") for n, _ in calls[start:])
    assert api()["slots"] == board["slots"]
    print("Passed paged T3 queues, full edit checks, move, cancellation, steering and machine isolation")


def test_reviews():
    start = len(calls)
    cards = {t["id"]: t for t in api()["cards"]}
    target = cards["t3:east:a"]
    source = reviews[1]["url"]
    assert target["canReview"] and target["prCount"] == 2 and target["prUrl"] == reviews[0]["url"]
    assert target["pullRequests"][1]["url"] == source
    command(type="review", **ref(cards["t3:west:a"]), url=source, status=409)
    command(type="review", **ref(target), url=source + "9", status=409)
    command(type="review", id=target["id"], version="stale", url=source, status=409)
    assert not any(n == "pull_request_read" for n, _ in calls)
    request = dict(type="review", **ref(target), url=source)
    fail_review.set()
    try:
        unavailable = panel_result("review", target["id"], command(**request)["ticket"])
        assert unavailable["error"] and unavailable["source"] == source and not unavailable["items"]
    finally:
        fail_review.clear()
    # Keep the board usable while the PR tool is waiting on the remote machine.
    hold("pull_request_read")
    pending = command(**request)
    def during_review():
        assert api()["connection"] == "connected"
        command(**request, status=409)
        command(type="review", id="t3:west:a", **pending, status=409)
        assert command(type="review", id=target["id"], **pending) == pending
        queued = command(type="queue", id=target["id"], action="list")
        assert not panel_result("queue", target["id"], queued["ticket"])["items"]
    while_blocked(during_review)
    report = panel_result("review", target["id"], pending["ticket"])
    assert report["id"] == target["id"] and report["source"] == source and not report["partial"]
    assert report["failed"] == report["unresolved"] == 1 and report["headSha"] == "abc"
    assert report["items"] == [dict(kind="check", label="Unit", detail="Failing tests"),
                               dict(kind="comment", label="main.py:4", detail="@alex Check this")]
    assert [a.get("cursor") for n, a in calls if n == "pull_request_read"] == [None, None, "page2"]
    state = json.dumps(api("state"))
    assert "Failing tests" not in state and "Check this" not in state
    assert not any(n in ("t3_thread_send", "t3_thread_launch") for n, _ in calls[start:])
    text = "Please fix the selected check: " + report["items"][0]["label"]
    receipt = command(type="message", **ref(target), text=text)
    assert history(target, ticket=receipt["ticket"])["delivery"] == "steered"
    assert [(a["environmentId"], a["threadId"], a["message"]) for n, a in calls[start:]
            if n == "t3_thread_send"] == [("east", "a", text)]
    print("Passed linked PR selection, fallback, pagination, isolated review and explicit owner follow-up")


def test_attention():
    global attention_phase
    def lookup(s):
        return {c["threadId"]: c for c in s["cards"] if c["machine"] == "west" and c["kind"] == "thread"}
    def refresh():
        source = lookup(api())["a"]
        token = command(type="message", text="Change simulated state", **ref(source))
        history(source, ticket=token["ticket"])
    attention_phase = "question"
    refresh()
    rows = lookup(wait_for(lambda s: s if "concurrent" in lookup(s) else None))
    for kind in ("command", "monitor", "background_task", "no-input", "cleared"):
        assert rows[kind]["lane"] == "Running" and not rows[kind]["inbox"] and rows[kind]["reply"]
        assert not rows[kind]["questions"] and not rows[kind]["reason"]
    assert rows["stopped"]["reason"] == "Interrupted" and not rows["stopped"]["inbox"]
    assert rows["failed"]["reason"] == "Failed" and rows["failed"]["inbox"] == "Open"
    assert rows["approval"]["reason"] == "T3 request" and not rows["approval"]["questions"]
    assert rows["concurrent"]["questions"] and rows["concurrent"]["inbox"] == "Open"
    assert not any(n == "t3_pending_request" and a["threadId"] in ("command", "monitor", "background_task")
                   for n, a in calls)
    # An operator answered in T3 between scans. Reading the stale question
    # should expedite a refresh without replying or marking it handled locally.
    attention_phase = "answered"
    history(rows["concurrent"])
    wait_for(lambda s: lookup(s)["concurrent"]["lane"] == "Running" and not lookup(s)["concurrent"]["inbox"],
             timeout=4)
    attention_phase = ""
    refresh()
    wait_for(lambda s: "concurrent" not in lookup(s))
    print("Passed background waits, interruption, approvals, live questions and external resolution")


def test_completion_inbox():
    global completion_rows
    start = len(calls)
    completed = dict(status="completed", settled=False, updatedAt=datetime.now(timezone.utc).isoformat())
    def days_ago(days):
        return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

    def lookup(s):
        return {c["threadId"]: c for c in s["cards"] if c["machine"] == "west" and c["kind"] == "thread"}

    def refresh():
        source = lookup(api())["a"]
        receipt = command(type="message", text="Refresh simulated completions", **ref(source))
        history(source, ticket=receipt["ticket"])

    def scan(phase, run):
        global completion_rows
        # The review thread changes on every scan so an unchanged Done card
        # can't make the test pass before the new snapshot has been published.
        completion_rows = (
            dict(completed, threadId="done", latestRunId=run),
            dict(completed, threadId="week", updatedAt=days_ago(8)),
            dict(completed, threadId="month", updatedAt=days_ago(31)),
            dict(completed, threadId="quarter", updatedAt=days_ago(91)),
            dict(completed, threadId="snoozed", snoozedUntil="2099-01-01T00:00:00Z"),
            dict(completed, threadId="muted", snoozed=True),
            dict(completed, threadId="awake", snoozedUntil="2020-01-01T00:00:00Z",
                 itemCount=15 if run == "run2" else 14),
            dict(completed, threadId="settled", latestRunId="closed", settled=True),
            dict(completed, threadId="settled-child", latestRunId="child", settled=True,
                 parentThreadId="a", relationshipToParent="subagent"),
            dict(completed, threadId="background", latestRunId="busy",
                 pendingBackgroundTasks=[dict(kind="command", taskId="command")]),
            dict(completed, threadId="review", latestRunId=phase, openPullRequestCount=1, updatedAt=days_ago(95)),
            dict(completed, threadId="question", latestRunId="ask", waitingForInput=True),
        )
        refresh()
        return lookup(wait_for(lambda s: s if lookup(s).get("review", {}).get("runId") == phase else None))

    try:
        rows = scan("initial", "run1")
        first = rows["done"]
        assert (first["status"], first["lane"], first["reason"], first["inbox"]) == (
            "completed", "Done", "Done", "Open")
        assert not first["parent"] and not first["settled"]
        assert not rows["snoozed"]["inbox"] and not rows["muted"]["inbox"] and "settled" not in rows
        assert rows["awake"]["inbox"] == "Open"
        assert rows["settled-child"]["settled"] and not rows["settled-child"]["inbox"]
        assert rows["background"]["lane"] == "Running" and not rows["background"]["inbox"]
        assert rows["review"]["lane"] == rows["review"]["reason"] == "Review"
        assert rows["question"]["reason"] == "Question" and rows["question"]["questions"]
        assert api()["doneDays"] == 30 and rows["week"]["inbox"] == "Open" and not rows["month"]["inbox"]
        command(type="retention", days=1, status=400)
        command(type="mark", action="handle", **ref(rows["week"]))
        for days, expected in [(7, ["", "", ""]), (90, ["Handled", "Open", ""]),
                               (0, ["Handled", "Open", "Open"]), (30, ["Handled", "", ""])]:
            command(type="retention", days=days)
            snapshot = api()
            visible = lookup(snapshot)
            assert snapshot["doneDays"] == days
            assert [visible[k]["inbox"] for k in ("week", "month", "quarter")] == expected
            assert visible["review"]["inbox"] == visible["question"]["inbox"] == "Open"
            assert visible["quarter"]["lane"] == "Done" and not visible["quarter"]["settled"]
        assert not any(n == "t3_thread_organize" for n, _ in calls[start:])
        command(type="mark", action="view", **ref(rows["question"]))
        command(type="mark", action="snooze", **ref(first))
        command(type="mark", action="view", **ref(first))
        assert lookup(api())["done"]["inbox"] == "Snoozed"
        command(type="mark", action="reopen", **ref(first))
        command(type="mark", action="view", **ref(first))
        command(type="mark", action="handle", **ref(rows["awake"]))
        refreshed = scan("refreshed", "run1")
        assert refreshed["question"]["inbox"] == "Open" and refreshed["awake"]["inbox"] == "Handled"
        same = refreshed["done"]
        assert same["lane"] == "Done" and same["inbox"] == "Handled"
        next_rows = scan("next", "run2")
        assert next_rows["awake"]["inbox"] == "Open"
        newer = next_rows["done"]
        assert newer["touched"] == first["touched"] and newer["version"] != first["version"]
        assert newer["lane"] == newer["reason"] == "Done" and newer["inbox"] == "Open"
        command(type="mark", action="view", **ref(first), status=409)
        assert lookup(api())["done"]["inbox"] == "Open"
        assert not any(name == "t3_thread_read" for name, _ in calls[start:])
        assert newer["canSettle"]
        command(type="settle", **ref(first), status=409)
        command(type="settle", **ref(next_rows["question"]), status=409)
        command(type="settle", **ref(next_rows["background"]), status=409)
        assert not any(name == "t3_thread_organize" for name, _ in calls[start:])
        fail_organize.set()
        command(type="settle", **ref(newer), status=409)
        fail_organize.clear()
        assert lookup(api())["done"]["inbox"] == "Open"
        command(type="settle", **ref(newer))
        wait_for(lambda s: "done" not in lookup(s))
        assert sum(name == "t3_thread_organize" for name, _ in calls[start:]) == 2
    finally:
        completion_rows = ()
    refresh()
    wait_for(lambda s: "done" not in lookup(s))
    print("Passed Done inbox priority, handling and reopening on a new run without reading transcripts")


def test_archive():
    start = len(calls)
    def lookup(s):
        return {c["id"]: c for c in s["cards"]}

    archive_fixture.set()
    try:
        source = lookup(api())["t3:west:a"]
        receipt = command(type="message", text="Refresh simulated archive", **ref(source))
        history(source, ticket=receipt["ticket"])
        card = wait_for(lambda s: lookup(s).get("t3:east:to-archive"))
        request = dict(type="archive", **ref(card))
        command(**dict(request, version="stale"), status=409)
        command(type="archive", **ref(source), status=409)
        assert not any(name == "t3_thread_organize" for name, _ in calls[start:])
        fail_organize.set()
        command(**request, status=409)
        fail_organize.clear()
        assert card["id"] in lookup(api())

        # The listener serves commands synchronously. The conversation worker
        # must still acquire the board mutex to move from read a to read b
        # while T3 holds the archive response.
        archive_read.clear()
        hold("t3_thread_read", threadId="a")
        command(type="thread", id=source["id"])
        def during_read():
            command(type="thread", id="t3:west:b")
            assert command(**request)["ok"]
        while_blocked(during_read)
        assert card["id"] not in lookup(api())
        command(**request, status=409)
        assert sum(name == "t3_thread_organize" for name, _ in calls[start:]) == 2
    finally:
        fail_organize.clear()
        archive_fixture.clear()
    print("Passed scoped thread archive with concurrent reads, stale and unconfirmed writes")


def test_child_cards():
    global child_phase
    def lookup(s, key):
        return next((c for c in s["cards"] if c["id"] == key), {})
    for phase, lane in [("pending", "Running"), ("running", "Running"),
                        ("waiting", "Waiting"), ("completed", "Done")]:
        child_phase = phase
        # A send requests an immediate fresh scan in the fake T3 environment.
        source = lookup(api(), "t3:west:a")
        receipt = command(type="message", text="Next test phase", **ref(source))
        history(source, ticket=receipt["ticket"])
        def observed(s):
            child = lookup(s, "t3:west:dynamic")
            if not child or child["lane"] != lane or (phase == "running" and not child["agent"]):
                return None
            return s
        s = wait_for(observed)
        child = lookup(s, "t3:west:dynamic")
        parent = lookup(s, "t3:west:a")
        assert child["parent"] == parent["id"] and child["parentTitle"] == "Synthetic"
        assert len([c for c in s["cards"] if c["id"] == child["id"]]) == 1
        assert parent["lane"] == ("Done" if phase == "completed" else "Running")
        assert parent["activeChildren"] == (0 if phase == "completed" else 1)
    child_phase = ""
    print("Passed stable subagent card from delegation through blocking and settled completion")


def test_orchestrators():
    for run in runs.values():
        run["status"] = "completed"
    west = orchestrate("Prepare tests", "west")
    other = orchestrate("Run checks", "west")
    east = orchestrate("East tests", "east")
    command(type="swarm", enabled=True)
    def assigned(s):
        links = {c["id"]: c["linked"] for c in s["cards"] if c["id"] in (west, other, east)}
        return links if len(links) == 3 and all(links.values()) else None
    links = wait_for(assigned, timeout=30)
    assert links[west] == links[other] and links[east] != links[west]
    launches = [a for n, a in calls if n == "t3_thread_launch" and a["title"].startswith("Project orchestrator")]
    assert len(launches) == 2 and all("delegate_task" in a["message"] for a in launches)
    assert {a.get("environmentId") for a in launches} == {None, "east"}
    messages = [a for n, a in calls if n == "t3_thread_send" and a.get("clientRequestId") == other]
    assert len(messages) == 1 and other in messages[0]["message"]
    assert messages[0]["threadId"] == runs[west]["id"] and "environmentId" not in messages[0]
    assert next(t for t in api()["cards"] if t["id"] == other)["lane"] == "Queued"
    command(type="swarm", enabled=False)
    def labelled(s):
        return {c["id"] for c in s["cards"] if c["kind"] == "thread" and c["orchestrator"]}
    wait_for(lambda s: labelled(s) == {links[west], links[east]})
    # Claiming a Backlog card with an orchestrator's threadId refuses to cover the orchestrator thread.
    orch_card = next(c for c in api()["cards"] if c["id"] == links[west])
    orch_claim_id = command(type="create", title="Claim orchestrator thread", project="t3:west:p", brief="No hijack")["id"]
    orch_claim_card = next(c for c in api()["cards"] if c["id"] == orch_claim_id)
    command(type="claim", **ref(orch_claim_card), agent="Orch",
            threadId=orch_card["threadId"], environmentId=orch_card["machine"])
    orch_claimed = next(c for c in api()["cards"] if c["id"] == orch_claim_id)
    assert orch_claimed["lane"] == "Running" and not orch_claimed["linked"]
    assert not next(c for c in api()["cards"] if c["id"] == orch_card["id"])["covered"]
    command(type="remove", **ref(orch_claimed))
    print("Passed project orchestrator reuse, claim non-hijack guard, and separation by T3 environment")


def test_renames():
    def request(t, title):
        return dict(type="rename", **ref(t), previousTitle=t["title"], title=title)

    start = len(calls)
    cards = {c["id"]: c for c in api()["cards"]}
    east = cards["t3:east:a"]
    west = next(t for t in cards.values() if t["kind"] == "thread" and t["orchestrator"] and t["machine"] == "west")
    covered_local = next(c for c in cards.values() if c["kind"] == "local" and c["linked"] and not c["orchestrated"])
    solo_local = next(c for c in cards.values() if c["kind"] == "local" and not c["linked"] and not c["reserved"])
    orch_local = next(c for c in cards.values()
                      if c["kind"] == "local" and c["orchestrated"] and c["title"] == "Run checks")
    assert east["canRename"] and west["canRename"] and west["title"] == "Project orchestrator · Atlas"
    assert solo_local["canRename"] and orch_local["canRename"]
    for denied in (cards["abc"], cards["t3:east:b"], covered_local):
        assert not denied["canRename"]
        command(**request(denied, "Forbidden"), status=409)
    # Direct local task rename: standalone & orchestrated succeed immediately without calling T3.
    local_edit = request(solo_local, "Board only renamed")
    assert command(**local_edit)["ok"]
    command(**local_edit, status=409)
    assert next(c for c in api()["cards"] if c["id"] == solo_local["id"])["title"] == "Board only renamed"
    orch_edit = request(orch_local, "Orchestrated task renamed")
    assert command(**orch_edit)["ok"]
    assert next(c for c in api()["cards"] if c["id"] == orch_local["id"])["title"] == "Orchestrated task renamed"
    assert not any(n == "t3_thread_update" for n, _ in calls[start:])
    for invalid in ("", "  ", "Two\nlines", "Escape\x1b"):
        command(**request(east, invalid), status=400)
    command(**dict(request(east, "Stale"), version="invalid"), status=409)
    command(**request(east, east["title"]))
    assert not any(n == "t3_thread_update" for n, _ in calls[start:])

    new = 'Build "east" · 試験'
    edit = request(east, new)
    hold("t3_thread_update")
    ticket = command(**edit)["ticket"]

    def during_rename():
        assert next(c for c in api()["cards"] if c["id"] == east["id"])["title"] == east["title"]
        command(**edit, status=409)
        command(type="rename", id=west["id"], ticket=ticket, status=409)

    while_blocked(during_rename)
    assert panel_result("rename", east["id"], ticket)["ok"]
    assert panel_result("rename", east["id"], ticket)["ok"]
    command(**edit, status=409)
    cards = {c["id"]: c for c in api()["cards"]}
    assert cards[east["id"]]["title"] == cards["t3:east:b"]["parentTitle"] == new
    assert cards["t3:west:a"]["title"] == cards["t3:west:b"]["parentTitle"] == "Synthetic"
    ticket = command(**request(west, "Rejected"))["ticket"]
    assert panel_result("rename", west["id"], ticket, status=409)["error"]
    assert next(c for c in api()["cards"] if c["id"] == west["id"])["title"] == west["title"]
    ticket = command(**request(west, "  Atlas coordinator  "))["ticket"]
    assert panel_result("rename", west["id"], ticket)["ok"]
    assert [a for n, a in calls[start:] if n == "t3_thread_update"] == [
        dict(action="rename", threadId="a", title=new, environmentId="east"),
        dict(action="rename", threadId=west["threadId"], title="Rejected"),
        dict(action="rename", threadId=west["threadId"], title="Atlas coordinator"),
    ]
    assert not any(n in ("t3_thread_launch", "t3_thread_send") for n, _ in calls[start:])
    print("Passed scoped, nonblocking thread rename, stale edits, failures and parent labels")


def test_service_urls():
    import select

    start = len(calls)
    dns = "https://host.example.ts.net:8443/mcp"
    ipv4 = "http://100.90.2.5:9000/sse"
    ipv6 = "https://[fd7a:115c:a1e0::111]:4321/mcp"
    with tempfile.TemporaryDirectory() as temp, socket.socket() as probe:
        # This service is a passive listener. Even a TCP probe would queue a connection.
        probe.bind(("127.0.0.1", 0))
        probe.listen()
        server.service_inventory = {
            "west": {
                "docs": dict(url=dns, headers={"Authorization": "Bearer do-not-forward-header"}),
                "ordinary": dict(url="https://do-not-forward.example/mcp"),
                "spoof": dict(url="https://host.example.ts.net.do-not-forward.example/mcp"),
                "local": dict(url=f"http://127.0.0.1:{probe.getsockname()[1]}/mcp"),
                "process": dict(command="do-not-forward-command", args=[dns], env={"TOKEN": "do-not-forward-env"}),
            },
            "east": {
                "docs": dict(url=ipv4, enabled=False),
                "tools": dict(url=ipv6),
                "userinfo": dict(url="https://user:do-not-forward-password@host.example.ts.net/mcp"),
                "query": dict(url=dns + "?key=do-not-forward-query"),
                "fragment": dict(url=dns + "#do-not-forward-fragment"),
                "path": dict(url=dns + "/do-not-forward-secret-token-123456789"),
            },
        }
        settings = dict(env, TUNEIFORM_HOME=temp, TUNEIFORM_CONFIG=str(Path(temp) / "config.json"),
                        T3_HOME=str(Path(temp) / "t3"))
        Path(settings["TUNEIFORM_CONFIG"]).write_text(json.dumps({
            "t3": {"diskTotalGbByEnvironment": {"west": 900, "east": 500.5}}
        }))
        with runtime(settings):
            wait_for(lambda s: s["connection"] == "disconnected")
            command(type="connect", url=remote + "/services")
            services = wait_for(lambda s: s["services"])
            hosts = {h["id"]: h for h in api()["hosts"]}
            assert hosts["west"]["telemetry"]["diskTotalGb"] == 250.2
            assert hosts["east"]["telemetry"]["diskTotalGb"] == 500.5
            assert hosts["east"]["telemetry"]["diskFreeGb"] == 80.4
            assert all(not h["history"] for h in hosts.values())
            expected = {"west/docs": dns, "east/docs": ipv4, "east/tools": ipv6}
            ids = {f"{machine}/{name}" for machine, entries in server.service_inventory.items() for name in entries}
            assert {row["id"] for row in services} == ids and len(services) == len(ids)
            for row in services:
                machine, name = row["machine"], row["name"]
                config = server.service_inventory[machine][name]
                assert row["id"] == f"{machine}/{name}"
                assert row["enabled"] == config.get("enabled", True)
                assert row["transport"] == ("HTTP" if "url" in config else "stdio")
                assert row.get("tailscaleUrl", "") == expected.get(row["id"], ""), row["id"]
            assert "do-not-forward" not in json.dumps([api(), api("state")])
        assert not select.select([probe], [], [], 0)[0]
        del server.service_inventory
    assert {name for name, _ in calls[start:]} <= {
        "t3_environment_read", "t3_environment_links", "t3_mcp_servers_read", "t3_project_list", "t3_thread_list",
    }
    print("Passed machine-scoped Tailscale service URLs, passive discovery and configured disk fallback")


def test_project_folders():
    start = len(calls)
    folder_projects.clear()
    with tempfile.TemporaryDirectory() as temp:
        home = Path(temp).resolve()
        identity = home / "t3" / "userdata" / "environment-id"
        identity.parent.mkdir(parents=True)
        identity.write_text("west\n")
        root = home / "Projects"
        existing = root / "Local project"
        existing.mkdir(parents=True)
        (root / "ignore.txt").write_text("regular file")
        settings = dict(env, TUNEIFORM_HOME=str(home / "board"), TUNEIFORM_CONFIG=str(home / "config.json"),
                        T3_HOME=str(home / "t3"), HOME=str(home), USERPROFILE=str(home))

        def folders(machine, path=""):
            request = command(type="projectFolders", id=machine, path=path)
            return panel_result("projectFolders", machine, request["ticket"])

        def add(machine, path, create):
            request = command(type="addProject", id=machine, path=path, create=create)
            ticket = request["ticket"]
            if machine == "east":
                def during_create():
                    assert api()["connection"] == "connected"
                    command(type="addProject", id="west", ticket=ticket, status=409)

                while_blocked(during_create)
            receipt = panel_result("addProject", machine, ticket)
            assert panel_result("addProject", machine, ticket) == receipt
            project = receipt["project"]
            assert project["name"] == f"t3:{machine}:added" and project["machine"] == machine
            assert project["target"] and project["projectId"] == "added"

        with runtime(settings):
            wait_for(lambda s: s["connection"] == "disconnected")
            command(type="connect", url=remote + "/folders")
            hosts = wait_for(lambda s: s["hosts"] if len(s["hosts"]) == 3 else None)
            assert {h["id"] for h in hosts if h["canAddProject"]} == {"west", "east"}
            local_folders = folders("west", str(root))
            assert local_folders["browse"] and Path(local_folders["path"]) == root
            assert Path(local_folders["parent"]) == home
            assert [Path(p) for p in local_folders["options"]] == [existing]
            linked = folders("east")
            assert not linked["browse"]
            assert {"/srv/east/", "/srv/east/Atlas", "/srv/east/Orbit", "/srv/east/Tools"} <= set(linked["options"])
            assert all(p.startswith("/srv/east/") for p in linked["options"])

            assert "/srv/east/" not in json.dumps(api())
            existing_project = command(type="addProject", id="east", path="/srv/east/Orbit")
            assert existing_project["project"]["name"] == "t3:east:q"
            for machine, path in [("viewer", "/srv/locked"), ("missing", "/srv/new"), ("east", "relative")]:
                code, rejected = command(type="addProject", id=machine, path=path, create=True, status=None)
                assert code in (400, 409) and rejected.get("error")
            assert not any(n == "t3_project_create" for n, _ in calls[start:])
            add("west", str(existing), False)
            hold("t3_project_create", environmentId="east")
            add("east", "/srv/east/Design · 試験", True)
            wait_for(lambda s: {p["machine"] for p in s["projects"] if p["projectId"] == "added"} == {"west", "east"})
            assert not api()["cards"]
        assert [args for name, args in calls[start:] if name == "t3_project_create"] == [
            dict(workspaceRoot=str(existing), title=existing.name, createWorkspaceRootIfMissing=False),
            dict(environmentId="east", workspaceRoot="/srv/east/Design · 試験", title="Design · 試験",
                 createWorkspaceRootIfMissing=True),
        ]
        assert {name for name, _ in calls[start:]} <= {
            "t3_environment_read", "t3_environment_links", "t3_mcp_servers_read", "t3_project_list",
            "t3_thread_list", "t3_project_create",
        }
    print("Passed local folder browsing, scoped T3 project registration, read-only refusal and ticket replay")


def test_thread_options():
    # A separate workspace starts on an environment with no regular projects.
    with tempfile.TemporaryDirectory() as home:
        settings = dict(env, TUNEIFORM_HOME=home)
        runs.clear()
        titles.clear()
        launch_options.set()
        start = len(calls)
        chosen = dict(instanceId="remote-2", model="alternate")
        with runtime(settings):
            wait_for(lambda s: s)
            command(type="swarm", enabled=False)
            command(type="connect", url=remote + "/direct")
            current = wait_for(lambda s: s if len(s["hosts"]) == 3 else None)
            assert command(type="settings") == {"t3Url": remote + "/direct"}
            assert current["providerPicker"] and (remote + "/direct") not in json.dumps(current)
            command(type="retention", days=90)
            scratch = {p["machine"]: p for p in current["projects"] if p["scratch"]}
            assert set(scratch) == {"west", "east"} and all(p["target"] for p in scratch.values())
            assert not any(p["projectId"] == "managed" for p in current["projects"])
            assert not any(n == "orchestrator_capabilities" for n, _ in calls[start:])
            assert {h["id"] for h in current["hosts"] if h["canSelectModel"]} == {"west", "east"}
            assert not any(h["canAddProject"] for h in current["hosts"])
            east = scratch["east"]["name"]
            west = scratch["west"]["name"]

            def create(dest, title, **kwargs):
                return command(type="create", target=dest, project=dest, title=title, brief="Check status", **kwargs)

            def models(dest, search=""):
                result = command(type="models", id=dest, search=search)
                return panel_result("models", dest, result["ticket"])

            command(type="models", id="scratch:sleeping", status=409)
            create(east, "No orchestrator", orchestrate=True, status=409)
            create(east, "Unknown", modelSelection=chosen, status=409)
            create(east, "Missing provider", modelSelection={"model":"alternate"}, status=400)
            hold("orchestrator_capabilities", environmentId="east")
            ticket = command(type="models", id=east)["ticket"]
            while_blocked(lambda: api())
            command(type="models", id=west, ticket=ticket, status=409)
            catalog = panel_result("models", east, ticket)
            assert catalog["defaultModel"] == dict(instanceId="remote-2", provider="Account", model="base", label="Base")
            assert [m["instanceId"] for m in catalog["models"]] == ["remote-1", "remote-2"]
            assert catalog["omitted"] == 1 and "unavailable" not in json.dumps(catalog)
            assert catalog["omittedByProvider"] == {"remote-1": 0, "remote-2": 1}
            assert all("refresh" not in args for name, args in calls[start:] if name == "orchestrator_capabilities")
            refreshed = command(type="models", id=east, refresh=True)
            assert panel_result("models", east, refreshed["ticket"]) == catalog
            assert ("orchestrator_capabilities", {"environmentId": "east", "refresh": True}) in calls[start:]
            assert models(east, "alternate")["models"][0]["model"] == "alternate"
            assert models(west)["models"][0]["instanceId"] == "home"
            create(west, "Wrong machine", modelSelection=chosen, status=409)
            create(east, "Wrong account", modelSelection=dict(chosen, instanceId="remote-1"), status=409)
            a = create(east, "No project with model", modelSelection=chosen)["id"]
            b = create(west, "No project with defaults")["id"]
            preferred = dict(instanceId="home", model="base")
            c = create("t3:west:p", "Direct launch", modelSelection=preferred)["id"]
            d = create("t3:west:empty", "First task", orchestrate=True, modelSelection=preferred)["id"]
            create("t3:west:empty", "Model conflict", orchestrate=True, modelSelection=preferred, status=409)
            assert not runs
        with runtime(settings):
            wait_for(lambda s: s["connection"] == "connected" and len(s["hosts"]) == 3)
            assert api()["doneDays"] == 90
            command(type="swarm", enabled=True)
            def launched(snapshot):
                items = {t["id"]: t for t in snapshot["cards"]}
                if all(ident in items and items[ident]["linked"] in items for ident in [a, b, c, d]):
                    return items
            cards = wait_for(launched)
            assert cards[a]["modelSelection"] == chosen
            assert cards[cards[a]["linked"]]["project"] == east
            assert cards[cards[b]["linked"]]["project"] == west
            launches = {args["clientRequestId"]: args for name, args in calls[start:] if name == "t3_thread_launch"}
            assert set(launches) == {a, b, c, d}
            for i in [a, b]:
                assert launches[i]["scratch"] and "projectId" not in launches[i] and "workspaceStrategy" not in launches[i]
            assert launches[a]["environmentId"] == "east" and launches[a]["modelSelection"] == chosen
            assert "environmentId" not in launches[b] and "modelSelection" not in launches[b]
            for i in [c, d]:
                assert launches[i]["workspaceStrategy"] == {"type": "worktree"} and "scratch" not in launches[i]
                assert launches[i]["modelSelection"] == preferred
            assert launches[c]["projectId"] == "p" and launches[d]["projectId"] == "empty"
            assert launches[d]["title"].startswith("Project orchestrator")
            command(type="swarm", enabled=False)
        launch_options.clear()
    print("Passed projectless threads, scoped provider search, defaults and queued model choices across restart")


def test_reasoning_options():
    with tempfile.TemporaryDirectory() as home:
        settings = dict(env, TUNEIFORM_HOME=home)
        runs.clear()
        titles.clear()
        launch_options.set()
        reasoning_options.set()
        start = len(calls)
        try:
            with runtime(settings):
                wait_for(lambda s: s)
                command(type="swarm", enabled=False)
                command(type="connect", url=remote + "/direct")
                wait_for(lambda s: s if len(s["hosts"]) == 3 else None)
                dest = "t3:west:p"
                catalog = panel_result("models", dest, command(type="models", id=dest)["ticket"])
                by_model = {m["model"]: m for m in catalog["models"]}
                assert by_model["gpt-5.4"]["reasoning"] == {
                    "id": "reasoningEffort",
                    "values": ["low", "medium", "high", "xhigh"],
                    "defaultValue": "medium",
                }
                assert by_model["claude-opus-4"]["reasoning"] == {
                    "id": "effort",
                    "values": ["low", "medium", "high", "max"],
                    "defaultValue": "high",
                }
                assert "reasoning" not in by_model["claude-haiku-4"]
                assert catalog["defaultModel"]["reasoning"] == by_model["gpt-5.4"]["reasoning"]

                # Reject invalid reasoning values, wrong option keys, and options on models without reasoning.
                def create(title, **kwargs):
                    return command(type="create", target=dest, project=dest, title=title, brief="Check reasoning", **kwargs)

                create("Bad value", modelSelection={"instanceId": "codex", "model": "gpt-5.4",
                                                    "options": {"reasoningEffort": "extreme"}}, status=409)
                create("Wrong key", modelSelection={"instanceId": "codex", "model": "gpt-5.4",
                                                    "options": {"effort": "high"}}, status=409)
                create("Unsupported model", modelSelection={"instanceId": "claude", "model": "claude-haiku-4",
                                                            "options": {"effort": "high"}}, status=409)

                # Valid reasoning option passes through to t3_thread_launch; empty options map is omitted.
                chosen = {"instanceId": "codex", "model": "gpt-5.4", "options": {"reasoningEffort": "high"}}
                a = create("High reasoning", modelSelection=chosen)["id"]
                b = create("Empty options", modelSelection={"instanceId": "claude", "model": "claude-opus-4",
                                                            "options": {}})["id"]
                c = command(type="create", target="t3:west:empty", project="t3:west:empty", title="Orch reasoning",
                            brief="Check orchestrator prompt", orchestrate=True, modelSelection=chosen)["id"]
                command(type="swarm", enabled=True)

                def launched(snapshot):
                    items = {t["id"]: t for t in snapshot["cards"]}
                    if all(ident in items and items[ident]["linked"] in items for ident in [a, b, c]):
                        return items

                wait_for(launched)
                launches = {args["clientRequestId"]: args for name, args in calls[start:] if name == "t3_thread_launch"}
                assert launches[a]["modelSelection"] == chosen
                assert launches[b]["modelSelection"] == {"instanceId": "claude", "model": "claude-opus-4"}
                assert "options" not in launches[b]["modelSelection"]
                assert launches[c]["modelSelection"] == chosen
                assert ("Always inherit your own provider and model when delegating "
                        "(omit target provider and model) unless the user explicitly specifies another agent."
                        in launches[c]["message"])
                command(type="swarm", enabled=False)
        finally:
            reasoning_options.clear()
            launch_options.clear()
    print("Passed reasoning option discovery, validation, launch passthrough and orchestrator prompt rule")


def test_failed_startup():
    with tempfile.TemporaryDirectory() as home:
        invalid = Path(home) / "config.json"
        invalid.write_text("{")
        settings = dict(env, TUNEIFORM_HOME=home, TUNEIFORM_CONFIG=str(invalid))
        result = subprocess.run([BINARY], env=settings, input=b"", capture_output=True, timeout=5)
        assert result.returncode == 1 and b"Invalid configuration" in result.stderr, result
        # Reuse the same port immediately after the failed child exits.
        subprocess.run([BINARY, "--check"], env=settings, capture_output=True, check=True, timeout=6)
    print("Passed startup failure cleanup and immediate server restart")


@contextmanager
def terminal_client(settings):
    import fcntl
    import select
    import struct
    import termios

    master, slave = os.openpty()

    def send(keys):
        os.write(master, keys.encode("utf-8"))

    def expect(text):
        output = b""
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.05)[0]:
                output += os.read(master, 65536)
                if text in output:
                    return output
        raise AssertionError(f"Missing {text!r} in terminal output. Last bytes {output[-350:]!r}")

    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 34, 180, 0, 0))
        client = subprocess.Popen([BINARY], stdin=slave, stdout=slave, stderr=slave,
                                  env=settings, start_new_session=True)
        try:
            expect(b"q quit")
            yield send, expect
            send("q")
            assert client.wait(timeout=5) == 0
        finally:
            if client.poll() is None:
                client.kill()
                client.wait(timeout=5)
    finally:
        os.close(master)
        os.close(slave)


def test_repeated_local_submissions():
    # A burst of Enter presses must persist each draft once, even across
    # restarts of the UI-owned server. Compare bodies, not just card counts.
    from terminal_smoke import expect_stopped

    expected = {}

    def check():
        cards = api()["cards"]
        assert len(cards) == len(expected)
        assert {t["title"]: t["brief"] for t in cards} == expected
        assert all(t["kind"] == "local" and not t["linked"] for t in cards)

    with tempfile.TemporaryDirectory() as home:
        settings = dict(env, TUNEIFORM_HOME=home, TERM="xterm-256color",
                        TUNEIFORM_CONFIG=str(Path(home) / "config.json"))
        for batch in range(4):
            with terminal_client(settings) as (send, expect):
                check()
                for i in range(5):
                    title = f"Task {batch}-{i} • 大阪"
                    brief = title + "\n" + "Compare deployment results.\n" * 8 + "Last line"
                    send("n")
                    expect(b"Enter submit")
                    send("\x1b[200~" + brief + "\x1b[201~")
                    expect(b"Last line")
                    send("\x10")
                    expect(b"Search projects")
                    send("Workspace\r")
                    expect(b"Enter submit")
                    send("\r\r")
                    expect(b"Task saved")
                    expected[title] = brief
                    check()
            expect_stopped(port)
            with closing(sqlite3.connect(Path(home) / "board.sqlite")) as db:
                assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    print("Passed 20 double submissions and 4 restarts with exact multiline Unicode bodies")


def test_terminal_new_task():
    # Drive the actual client against a fresh board and the loopback MCP fixture.
    title = "Prepare release notes"
    brief = title + "\nList fixes and test results"
    runs.clear()
    titles.clear()
    launch_options.set()
    start = len(calls)
    with tempfile.TemporaryDirectory() as home:
        settings = dict(env, TUNEIFORM_HOME=home, TERM="xterm-256color")
        with runtime(settings):
            wait_for(lambda s: s)
            command(type="connect", url=remote + "/direct")
            wait_for(lambda s: s["swarm"] and s["slots"] and len(s["hosts"]) == 3)
            with terminal_client(settings) as (send, expect):
                send("n")
                expect(b"Enter submit")
                send("\r")
                expect(b"before submitting")
                assert not any(t["kind"] == "local" for t in api()["cards"])
                # Pick a destination after typing. The first nonempty line
                # becomes the title while the entire brief goes to T3.
                send("\x0e" + brief.replace("\n", "\x0e"))  # Ctrl+N inserts a newline.
                expect(b"List fixes")
                send("\x10")
                expect(b"Search projects")
                send("Atlas west\r")
                expect(b"^B")
                send("\x0f")  # Ctrl+O toggles between direct and orchestrated delivery.
                expect(b"Direct")
                send("\x0f\x02")  # Return to the orchestrator and choose a provider/model.
                models = expect(b"base")
                assert b"home" in models
                send("\x1b[B\r")
                expect(b"List fixes")
                hold("t3_thread_launch")
                send("\r\r")

                def during_launch():
                    task, = [t for t in api()["cards"] if t["kind"] == "local"]
                    assert task["title"] == title and task["brief"] == brief
                    assert task["reserved"] and not task["linked"]
                    expect(b"q quit")
                    send("f")
                    expect(b"Fleet capacity")

                while_blocked(during_launch)
                task = wait_for(lambda s: next((t for t in s["cards"] if t["kind"] == "local" and t["linked"]), None))

            launch, = [args for name, args in calls[start:] if name == "t3_thread_launch"]
            assert launch["projectId"] == "p" and "environmentId" not in launch
            assert launch["modelSelection"] == {"instanceId": "home", "model": "base"}
            assert launch["clientRequestId"] == task["id"] and brief in launch["message"]
            assert task["orchestrator"] and task["lane"] == "Running" and not task["reserved"]
            assert task["linked"] == "t3:west:" + runs[task["id"]]["id"]
            assert not any(name == "t3_thread_send" for name, _ in calls[start:])
            # Quitting a client must leave an explicit --server running.
            assert process.poll() is None and api()["connection"] == "connected"
    launch_options.clear()
    print("Passed terminal New task, multiline brief, responsive dispatch and single T3 launch receipt")


def test_linked_intake():
    start = len(calls)
    with tempfile.TemporaryDirectory() as home:
        settings = dict(env, TUNEIFORM_HOME=home, TUNEIFORM_CONFIG=str(Path(home) / "config.json"))
        draft = dict(type="intake", title="Check data", brief="Read the report", requestId="post-1")
        with runtime(settings):
            wait_for(lambda s: s)
            command(**draft, status=409)
            command(type="connect", url=remote + "/intake")
            current = wait_for(lambda s: s if s["hosts"] else None)
            assert current["swarm"] and current["slots"] > 0 and current["queued"] == 0
            assert current["hosts"][1]["readonly"] and current["hosts"][2]["status"] == "down"
            tasks = [t for t in current["cards"] if t["kind"] == "local"]
            assert len(tasks) == 2 and len({t["id"] for t in tasks}) == 2
            for t, machine, label in zip(tasks, ["west", "east"], ["Studio", "Runner"]):
                assert t["source"] == dict(environmentId=machine, threadId="transfer", label=label)
                assert t["lane"] == "Backlog" and t["project"] == f"t3:{machine}:p"
                assert t["title"] == t["brief"] == "Compare two builds · 試験"
                assert t["waitReason"] == f"From {label}" and not t["inbox"]
                assert not any(t[k] for k in ("agent", "machine", "target", "linked", "threadId", "dispatch"))
                assert command(type="thread", view="board", id=t["id"])["items"][0]["author"] == f"Brief · {label}"
            assert {t["id"] for t in current["cards"] if t["covered"]} == {"t3:west:transfer", "t3:east:transfer"}
            command(type="claim", **ref(tasks[1]), agent="Reviewer")
            command(type="claim", **ref(tasks[1]), agent="Other", status=409)
            command(**draft, target="t3:west:p", status=400)
            receipt = command(**draft)
        with runtime(settings):
            current = wait_for(lambda s: s if s["hosts"] and not s["refreshing"] else None)
            assert command(**draft) == receipt
            assert current["swarm"] and current["queued"] == 0
            existing = {t["id"]: t for t in current["cards"] if t["kind"] == "local"}
            assert set(existing) == {tasks[0]["id"], tasks[1]["id"], receipt["id"]}
            assert existing[tasks[0]["id"]]["lane"] == "Backlog"
            assert existing[tasks[1]["id"]]["agent"] == "Reviewer"
            # Remove one T3 intake submission and confirm its idle source stays covered.
            command(type="remove", **ref(existing[tasks[0]["id"]]))
            after_remove = {t["id"]: t for t in api()["cards"]}
            assert tasks[0]["id"] not in after_remove
            assert after_remove["t3:west:transfer"]["covered"]
        with runtime(settings):
            rescanned = wait_for(lambda s: s if s["hosts"] and not s["refreshing"] else None)
            cards_after_scan = {t["id"]: t for t in rescanned["cards"]}
            assert tasks[0]["id"] not in cards_after_scan
            assert cards_after_scan["t3:west:transfer"]["covered"]
            assert cards_after_scan["t3:east:transfer"]["covered"]
            command(type="disconnect")
            remaining = {t["id"]: t for t in api()["cards"]}
            assert set(remaining) == {tasks[1]["id"], receipt["id"]}
            assert remaining[tasks[1]["id"]]["agent"] == "Reviewer"
            command(**draft, status=409)
        assert not any(name in ("t3_thread_launch", "t3_thread_send", "t3_thread_read",
                                "t3_mcp_server_update", "t3_thread_organize") for name, _ in calls[start:])
    print("Passed linked Backlog intake, machine isolation, claim, dismiss, restart and disconnect")


def test_fleet_sharing():
    read, update = "t3_mcp_servers_read", "t3_mcp_server_update"
    public = "https://board.example/mcp"
    protected = {"other": {"url": "https://existing.example/mcp"},
                 "disabled": {"url": public, "enabled": False}}
    fleet_servers.clear()
    fleet_servers.update(protected)
    fleet_links.clear()
    fleet_links.update({host: ("reachable", "full-access") for host in ("east", *protected)})
    fleet_links.update(viewer=("reachable", "read-only"), limited=("reachable", "auto"),
                       asleep=("unreachable", "full-access"))
    start = len(calls)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sharing_port = sock.getsockname()[1]
    endpoint = f"http://127.0.0.1:{sharing_port}"

    def access(state, machine):
        return next((h["boardAccess"] for h in state["hosts"] if h["id"] == machine), "")

    def credential(machine):
        entry = fleet_servers[machine]
        auth = entry["headers"]["Authorization"]
        assert entry == dict(url=public, enabled=True, headers={"Authorization": auth})
        assert auth.startswith("Bearer ") and len(auth[7:]) == 43
        assert len(base64.urlsafe_b64decode(auth[7:] + "=")) == 32
        return auth

    def rpc(auth, method="ping", *, status=200, path="/mcp", headers=None, verb="POST", **params):
        payload = dict(jsonrpc="2.0", method=method, params=params)
        if not method.startswith("notifications/"):
            payload["id"] = "fleet-request"
        options = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": "2025-11-25", **(headers or {})}
        if auth:
            options["Authorization"] = auth
        body = json.dumps(payload).encode() if verb == "POST" else None
        try:
            response = urlopen(Request(endpoint + path, body, options, method=verb), timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            assert response.status == status, (method, path, response.status, status)
            if status == 401:
                assert response.headers.get("WWW-Authenticate", "").startswith("Bearer")
            if status == 202:
                assert not response.read()
            if status == 200:
                assert "Mcp-Session-Id" not in response.headers
                reply = json.load(response)
                assert reply["jsonrpc"] == "2.0" and reply["id"] == payload["id"]
                return reply["result"]

    with tempfile.TemporaryDirectory() as home:
        cfg = Path(home) / "config.json"
        cfg.write_text(json.dumps(dict(fleet=dict(port=sharing_port, url=public))))
        settings = dict(env, TUNEIFORM_HOME=home, TUNEIFORM_CONFIG=str(cfg),
                        TUNEIFORM_TAILSCALE=str(Path(home) / "no-host-tailscale"))
        with runtime(settings):
            wait_for(lambda s: s["connection"] == "disconnected")
            hold(update, environmentId="east")
            command(type="connect", url=remote + "/fleet", registerBoard=True, shareFleet=True)

            def pending():
                assert access(api(), "east") != "Enabled"

            while_blocked(pending)
            wait_for(lambda s: s["fleetSharing"] and access(s, "east") == "Enabled")
            first = next(i for i, (name, args) in enumerate(calls[start:], start)
                         if name == update and args.get("environmentId") == "east")
            assert (read, {"environmentId": "east"}) in calls[first + 1:]
            east = credential("east")
            rpc("", status=401)
            rpc("Bearer invalid", status=401)
            rpc(east, headers={"Origin": "https://evil.example"}, status=403)
            rpc(east, headers={"Origin": "https://board.example"}, path="/mcp/")
            rpc(east, headers={"Content-Type": "text/plain"}, status=415)
            rpc(east, headers={"MCP-Protocol-Version": "invalid"}, status=400)
            rpc(east, verb="GET", status=405)
            rpc(east, verb="DELETE", status=405)
            rpc(east, path="/api/v1/command", status=404)
            rpc(east, path="/api/v1/overview", verb="GET", status=404)
            init = rpc(east, "initialize", protocolVersion="2025-11-25", capabilities={})
            assert init["protocolVersion"] == "2025-11-25" and "task_create" in init["instructions"]
            rpc(east, "notifications/initialized", status=202)
            names = {item["name"] for item in rpc(east, "tools/list")["tools"]}
            assert names == {"tasks_list", "task_show", "task_update", "board_overview", "task_claim", "task_create", "fleet_status"}
            draft = dict(requestId="fleet-1", title="Check revisions", brief="Report verification")
            assert rpc(east, "tools/call", name="task_create", arguments=dict(draft, type="create"))["isError"]
            receipt = rpc(east, "tools/call", name="task_create", arguments=draft)
            assert not receipt["isError"]
            card = json.loads(receipt["content"][0]["text"])
            assert card["lane"] == "Backlog"
            assert rpc(east, "tools/call", name="task_create", arguments=draft) == receipt
            task, = [t for t in api()["cards"] if t["kind"] == "local"]
            assert task["id"] == card["id"] and not task["dispatch"] and not task["linked"]

            # New links participate on the next fleet scan, without reconnecting.
            fleet_links["north"] = ("reachable", "full-access")
            wait_for(lambda s: access(s, "north") == "Enabled", timeout=25)
            north = credential("north")
            assert east != north
            shown = rpc(north, "tools/call", name="task_show", arguments={"id": card["id"]})
            assert json.loads(shown["content"][0]["text"])["task"]["title"] == draft["title"]
            claim = rpc(north, "tools/call", name="task_claim", arguments=dict(id=card["id"], agent="Reviewer"))
            assert not claim["isError"]
            question = dict(id=card["id"], kind="ask", text="Which revision should I verify?")
            assert not rpc(north, "tools/call", name="task_update", arguments=question)["isError"]
            task, = [t for t in api()["cards"] if t["id"] == card["id"]]
            assert task["lane"] == "Waiting" and task["reason"] == "Question"
            assert access(api(), "viewer") == "Read only" and access(api(), "limited") == "Restricted"
            assert set(fleet_servers) == {*protected, "east", "north"}
            assert all(fleet_servers[key] == entry for key, entry in protected.items())
            snapshot = json.dumps([api("state"), command(type="settings"), command(type="boardConfig")])
            snapshot += (Path(home) / "fleet.json").read_text() + (Path(home) / "connection.json").read_text()
            assert all(secret not in snapshot for secret in (east[7:], north[7:], "do-not-forward"))

        with runtime(settings):
            wait_for(lambda s: s["fleetSharing"] and all(access(s, k) == "Enabled" for k in ("east", "north")))
            assert credential("east") == east and credential("north") == north
            rpc(east)
            command(type="shareFleet", enabled=False)
            wait_for(lambda s: not s["fleetSharing"] and fleet_servers == protected)
            try:
                rpc(east, status=401)
            except OSError:
                pass  # The dedicated listener may have already closed.
            assert api()["connection"] == "connected"

        updates = [(i, args) for i, (name, args) in enumerate(calls[start:], start)
                   if name == update and "environmentId" in args]
        assert len(updates) == 4
        for machine in ("east", "north"):
            (install, add), (remove, drop) = [(i, args) for i, args in updates if args["environmentId"] == machine]
            assert add["server"] and drop["server"] is None
            lookup = (read, {"environmentId": machine})
            assert lookup in calls[start:install] and lookup in calls[install + 1:remove]
        assert not any(name in ("t3_thread_launch", "t3_thread_send") for name, _ in calls[start:])
    primary_servers.clear()
    print("Passed authenticated fleet MCP, Backlog intake, new links, restart and removal")


def test_registration():
    read, update = "t3_mcp_servers_read", "t3_mcp_server_update"
    server = dict(command=str(BINARY), args=["--mcp"], env={"PORT": str(port)}, enabled=True)
    entry = dict(name="tuneiform", server=server)

    def check_result(start, status, install=False):
        wait_for(lambda s: s["boardTools"].startswith(status))
        changes = [(i, args) for i, (name, args) in enumerate(calls[start:]) if name == update]
        assert [args for _, args in changes] == ([entry] if install else []), changes
        if install:
            index = start + changes[0][0]
            assert (read, {}) in calls[start:index] and (read, {}) in calls[index + 1:]
            assert primary_servers == {"tuneiform": server}
        else:
            assert (read, {}) in calls[start:]

    with tempfile.TemporaryDirectory() as home:
        settings = dict(env, TUNEIFORM_HOME=home, TUNEIFORM_CONFIG=str(Path(home) / "config.json"))
        initial = len(calls)
        with runtime(settings):
            wait_for(lambda s: s["connection"] == "disconnected")
            assert command(type="settings") == {"t3Url": ""}
            manual = {k: v for k, v in server.items() if k != "enabled"}
            config = json.loads(subprocess.check_output([BINARY, "--mcp-config"], env=settings, timeout=5))
            assert config == {"mcpServers": {"tuneiform": manual}}
            assert command(type="boardConfig") == {"name": "tuneiform", "transport": "stdio", "server": manual}
            assert str(BINARY) not in json.dumps(api("state"))
            assert not any(name == update for name, _ in calls[initial:])
            login = command(type="connect", url=remote + "/mcp", registerBoard=True)
            assert login["status"] == "authorizing"
            assert not any(name == update for name, _ in calls[initial:])
            start = len(calls)
            with urlopen(login["authorize"], timeout=8) as back:
                assert b"Return to Tuneiform" in back.read()
            check_result(start, "Enabled", install=True)
            assert command(type="settings") == {"t3Url": remote + "/mcp"}
            wait_for(lambda s: s["connection"] == "connected" and len(s["hosts"]) == 3)
            assert "do-not-forward" not in json.dumps(api("state"))
            assert [args for name, args in calls[initial:] if name == update] == [entry]

            # An identical entry is already usable. Never replace someone else's
            # server or silently turn a disabled entry back on.
            for existing, status in [
                (server, "Enabled"),
                (dict(server, enabled=False), "Conflict"),
                (dict(server, env={"PORT": "1"}), "Conflict"),
                (dict(url="https://other.example/mcp"), "Conflict"),
            ]:
                primary_servers["tuneiform"] = existing
                start = len(calls)
                # A conflicting T3 command, URL or token must never be copied.
                assert command(type="boardConfig")["server"] == manual
                command(type="registerBoard")
                check_result(start, status)
                assert primary_servers == {"tuneiform": existing}

            primary_servers.clear()
            start = len(calls)
            hold(update)
            command(type="registerBoard")
            def during_registration():
                assert api()["boardTools"].startswith("Registering")
            while_blocked(during_registration)
            check_result(start, "Enabled", install=True)

        # A saved OAuth session has no authority to reinstall a removed server.
        primary_servers.clear()
        start = len(calls)
        with runtime(settings):
            wait_for(lambda s: s["connection"] == "connected" and len(s["hosts"]) == 3)
            api("state")
            assert (read, {}) in calls[start:]
            assert not any(name == update for name, _ in calls[start:]) and not primary_servers

            # A direct, unauthenticated MCP endpoint has the same opt-in rules.
            url = remote + "/direct"
            command(type="connect", url=url, registerBoard=False)
            wait_for(lambda s: s["connection"] == "connected" and len(s["hosts"]) == 3)
            assert not any(name == update for name, _ in calls[start:])
            for install in (True, False):
                start = len(calls)
                command(type="connect", url=url, registerBoard=True)
                check_result(start, "Enabled", install=install)
                # Registration can finish before the new session's first scan.
                # Let the server publish it before reconnecting or stopping it.
                wait_for(lambda s: s["connection"] == "connected" and len(s["hosts"]) == 3 and not s["refreshing"])
        primary_servers.clear()
    print("Passed opt-in MCP registration, readback, retries, conflicts and saved login")


def test_board():
    initial = wait_for(lambda s: s)
    assert not initial["hosts"] and initial["swarm"]
    assert initial["loadedThreads"] == 0
    api("board", status=403, origin="https://foreign.example")
    command(type="connect", url="http://remote.example/mcp", status=409)
    command(type="swarm", enabled=False)
    login = command(type="connect", url=remote + "/mcp")
    assert login["status"] == "authorizing"
    try:
        urlopen(local + "/oauth/callback?state=wrong&code=bad", timeout=4)
        raise AssertionError("Bad OAuth state accepted")
    except HTTPError as err:
        assert err.code == 400
    hold("t3_thread_list", environmentId="east", cursor=1)
    with urlopen(login["authorize"], timeout=8) as back:
        assert b"Return to Tuneiform" in back.read()
    def during_discovery():
        first = api()
        assert first["connection"] == "connected" and first["refreshing"]
        # West has a and b. East has a. The imported board is independent of T3.
        assert first["loadedThreads"] == 3
        assert not first["hosts"] and not any(c["kind"] == "thread" for c in first["cards"])
        command(type="guide", text="Saved during discovery")
    while_blocked(during_discovery)
    s = wait_for(lambda s: s if len(s["hosts"]) == 3 else None)
    assert s["loadedThreads"] == sum(c["kind"] == "thread" for c in s["cards"]) == 4
    print("Passed live initial thread count, overlapping pages and atomic fleet publication")
    assert s["notes"][0]["text"] == "Saved during discovery"
    assert len(s["projects"]) == 5 and len(s["services"]) == 2
    assert {p["name"] for p in s["projects"] if p["active"]} == {"t3:west:p", "t3:east:p"}
    assert {p["name"] for p in s["projects"] if p["target"] and not p["active"]} == {"t3:west:empty", "t3:east:empty"}
    assert [h["slots"] for h in s["hosts"]] == [3, 3, 0]
    assert len({c["id"] for c in s["cards"] if c["parent"]}) == 2
    assert "do-not-forward" not in json.dumps(s) and "test-only-access" not in json.dumps(api("state"))
    q = next(t for t in s["cards"] if t["questions"])
    command(type="message", **ref(q), text="Skip pending request", status=409)
    command(type="answer", **ref(q), answers={"format": "unsafe"}, status=409)
    fail_read.set()
    command(type="answer", **ref(q), answers={"format": "CSV"})
    answered_card = next(t for t in api()["cards"] if t["id"] == q["id"])
    assert not answered_card["questions"] and not answered_card["requestId"]
    assert answered_card["lane"] == "Running" and not answered_card["reason"] and not answered_card["inbox"]
    # Answering a T3 question with default decision (omitted/false) does NOT add a standing decision.
    assert len(api()["notes"]) == 1 and api()["notes"][0]["id"] == "guide"
    command(type="answer", **ref(q), answers={"format": "CSV"}, status=409)
    stale = wait_for(lambda data: data if data["connection"] == "error" else None)
    assert stale["projects"] == s["projects"] and stale["slots"] == 0
    assert not any(c["canRename"] for c in stale["cards"])
    assert all(not h["slots"] for h in stale["hosts"])
    wait_for(lambda data: data["connection"] == "connected" and data["slots"] == 6)
    print("Passed retaining the last board through an MCP error and automatic recovery")
    test_conversations(api())
    test_media_store(api(), home_dir=temp)
    test_senders(api())
    test_private_card(api())
    test_queue()
    test_reviews()
    test_attention()
    test_completion_inbox()
    test_archive()
    test_child_cards()
    imported = next(t for t in s["cards"] if t["id"] == "abc")
    assert [m["text"] for m in history(imported)["items"]] == ["Which format?", "Export logs"]
    command(type="reply", **ref(imported), text="OK")
    assert any(name == "task_say" and args["as"] == "operator" for name, args in calls)
    # Replying to a local Question task (default decision omitted/false) stays on the task log only.
    one_off_id = command(type="create", title="One-off question", project="t3:east:p", brief="Clarify once")["id"]
    one_off = next(t for t in api()["cards"] if t["id"] == one_off_id)
    command(type="update", **ref(one_off), state="waiting", text="Need clarification?", asks=True)
    one_off = next(t for t in api()["cards"] if t["id"] == one_off_id)
    assert one_off["reason"] == "Question"
    command(type="reply", **ref(one_off), text="One-off task clarification")
    one_off = next(t for t in api()["cards"] if t["id"] == one_off_id)
    assert one_off["lane"] == "Running" and one_off["detail"] == "One-off task clarification"
    command(type="reply", **ref(one_off), text="Follow-up note", decision=False)
    one_off = next(t for t in api()["cards"] if t["id"] == one_off_id)
    assert len(api()["notes"]) == 1 and api()["notes"][0]["id"] == "guide"
    command(type="remove", **ref(one_off))

    command(type="guide", text="Post every milestone on the board.")
    command(type="deleteDecision", id="guide", status=400)
    command(type="deleteDecision", id="", status=400)
    command(type="deleteDecision", id="missing-decision", status=409)
    command(type="decision", project=None, text="Use the shared API.")
    command(type="decision", project="t3:east:p", text="East uses CSV.")
    command(type="decision", project="t3:east:p", text="Temporary east rule.")
    notes_before_del = api()["notes"]
    assert len(notes_before_del) == 4
    temp_note = next(n for n in notes_before_del if n["text"] == "Temporary east rule.")
    command(type="deleteDecision", id=temp_note["id"])
    assert len(api()["notes"]) == 3 and not any(n["id"] == temp_note["id"] for n in api()["notes"])
    command(type="deleteDecision", id=temp_note["id"], status=409)
    local_id = command(type="create", title="Board only", project="Board", brief="Local only")["id"]
    for i in range(5):
        command(type="create", title=f"Job {i}", brief="Test", project="Atlas", target="t3:west:p")
    command(type="create", title="Priority", urgent=True, brief="First", project="West", target="t3:west:empty")
    command(type="create", title="East", brief="Other machine", project="Atlas", target="t3:east:p")
    command(type="create", title="Unconfirmed", brief="Never retry", project="Atlas", target="t3:east:p")
    assert not runs
    hold("t3_thread_launch")
    command(type="swarm", enabled=True)
    def during_launch():
        command(type="swarm", enabled=False)
        board = api()
        assert not board["swarm"]
        states = {t["title"]: t["lane"] for t in board["cards"]}
        assert states["Board only"] == "Backlog" and states["Priority"] == states["Job 0"] == "Queued"
        reserved = next(t for t in board["cards"] if t["title"] == "Priority")
        assert reserved["reserved"]
        command(type="remove", **ref(reserved), status=409)
    while_blocked(during_launch)
    wait_for(lambda s: any(c["title"] == "Priority" and c["linked"] for c in s["cards"]))
    assert not api()["swarm"] and len(runs) == 1
    def active_projects(s):
        return {p["name"] for p in s["projects"] if p["active"]}
    wait_for(lambda s: active_projects(s) == {"t3:west:p", "t3:east:p", "t3:west:empty"})
    command(type="swarm", enabled=True)
    def card(s, title):
        return next(t for t in s["cards"] if t["kind"] == "local" and t["title"] == title)
    wait_for(lambda s: card(s, "Unconfirmed")["lane"] == "Waiting" and len(runs) == 4)
    launches = [args for name, args in calls if name == "t3_thread_launch"]
    assert launches[0]["title"] == "Priority" and launches[0]["workspaceStrategy"] == {"type": "worktree"}
    east = next(r for r in launches if r["title"] == "East")
    assert east["environmentId"] == "east" and "East uses CSV." in east["message"]
    assert "Post every milestone" in east["message"] and "Use the shared API" in east["message"]
    assert "Temporary east rule." not in east["message"]
    assert "One-off task clarification" not in east["message"] and "Which format?" not in east["message"]
    assert "East uses CSV." not in launches[0]["message"] and "Which format?" not in launches[0]["message"]
    assert "One-off task clarification" not in launches[0]["message"]
    for run in runs.values():
        if not run["east"]:
            run["status"] = "failed" if run["id"] == "run-1" else "completed"
    wait_for(lambda s: len(runs) == 7 and card(s, "Priority")["lane"] == "Review")
    s = api()
    assert card(s, "Job 0")["lane"] == "Waiting"
    assert "t3:west:empty" not in active_projects(s)
    assert card(s, "Priority")["link"].startswith("https://")
    assert next(c for c in s["cards"] if c["id"] == card(s, "Priority")["linked"])["covered"]
    history(card(s, "Priority"))
    assert [a for n, a in calls if n == "t3_thread_read"][-1]["threadId"] == card(s, "Priority")["threadId"]
    assert history(card(s, "Priority"), view="board")["items"][-1]["text"] == "First"
    assert card(s, "Board only")["lane"] == "Backlog"
    assert len([n for n, _ in calls if n == "t3_thread_launch"]) == 8
    command(type="swarm", enabled=False)
    review = card(api(), "Priority")
    assert review["kind"] == "local" and review["inbox"] == "Open"
    start = len(calls)
    command(type="settle", **ref(review))
    done = card(api(), "Priority")
    assert done["lane"] == "Done" and not done["inbox"]
    assert not any(n == "t3_thread_organize" for n, a in calls[start:])
    test_agent(local_id)
    test_orchestrators()
    test_renames()
    removed_ids = test_remove()
    print("Passed T3 OAuth, discovery, answers, scoped decisions, automatic refill and board MCP")
    return removed_ids


def test_remove():
    start = len(calls)

    def card_by_id(task_id):
        return next((c for c in api()["cards"] if c["id"] == task_id), None)

    # Local task removal: stale version rejected, valid ref removes it.
    removed_id = command(type="create", title="Disposable task", project="Board", brief="Remove me")["id"]
    created = card_by_id(removed_id)
    assert created and created["kind"] == "local" and not created["reserved"]
    command(type="remove", id=removed_id, version="stale", status=409)
    assert card_by_id(removed_id) is not None
    command(type="remove", **ref(created))
    assert card_by_id(removed_id) is None
    command(type="remove", **ref(created), status=409)

    # Non-local cards (T3 thread and external) cannot be removed.
    thread_card = card_by_id("t3:west:a")
    external_card = card_by_id("abc")
    assert thread_card and thread_card["kind"] == "thread"
    assert external_card and external_card["kind"] == "external"
    command(type="remove", **ref(thread_card), status=409)
    command(type="remove", **ref(external_card), status=409)
    assert card_by_id(thread_card["id"]) is not None and card_by_id(external_card["id"]) is not None

    # Prerequisite handling: Done prerequisite strips edge; unfinished leaves Missing prerequisite.
    done_prereq = command(type="create", title="Done prereq", project="Board", brief="Finish then remove")["id"]
    open_prereq = command(type="create", title="Open prereq", project="Board", brief="Remove while open")["id"]
    dependent = command(type="create", title="Dependent task", project="Board", brief="Wait on prereqs",
                        dependsOn=[done_prereq, open_prereq])["id"]
    command(type="update", **ref(card_by_id(done_prereq)), state="done", text="Completed")
    dep_before_done_remove = card_by_id(dependent)
    command(type="remove", **ref(card_by_id(done_prereq)))
    assert card_by_id(done_prereq) is None
    dep_after_done = card_by_id(dependent)
    assert dep_after_done["dependsOn"] == [open_prereq] and done_prereq not in dep_after_done["dependsOn"]
    assert dep_after_done["version"] != dep_before_done_remove["version"]
    assert dep_after_done["lane"] == "Waiting"
    command(type="update", **ref(dep_before_done_remove), state="doing", text="Stale version", status=409)

    command(type="remove", **ref(card_by_id(open_prereq)))
    assert card_by_id(open_prereq) is None
    dep_missing = card_by_id(dependent)
    assert dep_missing["lane"] == "Waiting" and "Missing prerequisite" in dep_missing["waitReason"]
    assert dep_missing["dependsOn"] == [open_prereq]

    command(type="dependencies", **ref(dep_missing), dependsOn=[])
    dep_cleared = card_by_id(dependent)
    assert dep_cleared["dependsOn"] == [] and dep_cleared["lane"] == "Backlog"
    command(type="remove", **ref(dep_cleared))
    assert card_by_id(dependent) is None

    # Removing an MCP requestId task prevents reusing that requestId to resurrect it.
    mcp_task = command(type="intake", title="MCP removable", brief="Initial", requestId="remove-req-1")["id"]
    mcp_card = card_by_id(mcp_task)
    assert mcp_card and mcp_task.startswith("local-mcp-")
    command(type="remove", **ref(mcp_card))
    assert card_by_id(mcp_task) is None
    command(type="intake", title="MCP retry", brief="Other", requestId="remove-req-1", status=409)
    assert card_by_id(mcp_task) is None

    assert not any(n in ("t3_thread_organize", "t3_thread_update", "t3_thread_send", "t3_thread_launch")
                   for n, _ in calls[start:])

    # Removing the launching orchestrator task keeps the project orchestrator thread for subsequent tasks
    # and does not cost its machine a dispatch slot when settled.
    west_slots_before = next(h["slots"] for h in api()["hosts"] if h["id"] == "west")
    orch_before = len([n for n, _ in calls if n == "t3_thread_launch"])
    orch_first = command(type="create", title="Orch keep 1", brief="Start", project="West",
                         target="t3:west:empty", orchestrate=True)["id"]
    command(type="dispatch", **ref(card_by_id(orch_first)))
    orch_card = card_by_id(orch_first)
    assert orch_card["orchestrator"] and orch_card["threadId"]
    orch_thread = orch_card["threadId"]
    orch_second = command(type="create", title="Orch keep 2", brief="Reuse", project="West",
                          target="t3:west:empty", orchestrate=True)["id"]
    command(type="remove", **ref(orch_card))
    assert card_by_id(orch_first) is None
    command(type="dispatch", **ref(card_by_id(orch_second)))
    orch_second_card = card_by_id(orch_second)
    assert orch_second_card["threadId"] == orch_thread
    assert len([n for n, _ in calls if n == "t3_thread_launch"]) == orch_before + 1
    command(type="remove", **ref(orch_second_card))
    assert card_by_id(orch_second) is None
    # Mark the orchestrator thread settled and verify the next scan queries
    # by the original launch request ID without leaking a host slot.
    runs[orch_first]["status"] = "completed"
    lookup_start = len(calls)
    wait_for(lambda s: any(n == "t3_thread_list" and a.get("clientRequestId") == orch_first
                           for n, a in calls[lookup_start:]))
    wait_for(lambda s: next(h["slots"] for h in s["hosts"] if h["id"] == "west") == west_slots_before)

    # Board MCP must expose only the 7 existing tools and no remove/delete tool.
    child = subprocess.Popen([BINARY, "--mcp"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True, encoding="utf-8")
    try:
        for method, params in [("initialize", dict(protocolVersion="2025-06-18")), ("tools/list", {})]:
            print(json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=params)), file=child.stdin, flush=True)
            reply = json.loads(child.stdout.readline())["result"]
        tool_names = {t["name"] for t in reply["tools"]}
        assert tool_names == {"tasks_list", "task_show", "task_update", "board_overview",
                              "task_claim", "task_create", "fleet_status"}
        assert not any("remove" in n or "delete" in n for n in tool_names)
    finally:
        child.stdin.close()
        child.stdout.close()
        child.wait(timeout=6)

    print("Passed manual local task removal, guards, prerequisites and MCP tool surface")
    return {removed_id, done_prereq, open_prereq, dependent}


def test_prerequisites(rpc, tool):
    start = len(calls)
    board = api()
    assert not board["swarm"]
    create = dict(type="create", project="Prerequisites", brief="Synthetic dependency test")
    source = command(**create, title="Prepare inputs")["id"]
    for invalid in (source, [1], ["missing"], ["abc"], ["t3:west:a"], [source, source]):
        command(**create, title="Invalid dependency", dependsOn=invalid, status=409)
    assert not any(c["title"] == "Invalid dependency" for c in api()["cards"])
    local = command(**create, title="Validate inputs", dependsOn=[source])["id"]
    target = command(**create, title="Publish report", target="t3:west:p", dependsOn=[local])["id"]

    def card(task):
        return tool("task_show", id=task)["task"]

    # No task in the chain can depend on itself, directly or transitively.
    original = card(source)
    for invalid in ([source], [target], [local, local], ["missing"]):
        command(type="dependencies", **ref(original), dependsOn=invalid, status=409)
    assert ref(card(source)) == ref(original)
    previous = card(target)
    command(type="dependencies", **ref(previous), dependsOn=[source, local])
    command(type="dependencies", **ref(previous), dependsOn=[], status=409)
    blocked = card(target)
    assert blocked["dependsOn"] == [source, local] and blocked["waitTarget"] == source
    assert blocked["lane"] == "Waiting" and not blocked["dispatch"] and api()["queued"] == board["queued"]
    command(type="dispatch", **ref(blocked), status=409)
    command(type="update", **ref(blocked), state="doing", text="Skip prerequisites", status=409)
    assert ref(card(target)) == ref(blocked)

    waiting = card(local)
    assert waiting["status"] == "open" and waiting["waitTarget"] == source
    assert rpc("tools/call", name="task_claim", arguments=dict(id=local, agent="Reviewer"))["isError"]
    assert rpc("tools/call", name="task_update", arguments=dict(id=local, kind="done", text="Skipped"))["isError"]
    assert ref(card(local)) == ref(waiting)
    # A dropped task is visually in Done but cannot unlock downstream work.
    command(type="update", **ref(original), state="dropped", text="Unavailable")
    assert card(source)["lane"] == "Done" and card(local)["waitReason"].startswith("Dropped")
    assert not card(target)["dispatch"]
    command(type="update", **ref(card(source)), state="open", text="Resume")
    tool("task_update", id=source, kind="done", text="Inputs prepared")
    assert card(local)["lane"] == "Backlog" and card(target)["waitTarget"] == local
    tool("task_claim", id=local, agent="Reviewer")
    assert card(local)["agent"] == "Reviewer"
    command(type="dependencies", **ref(card(local)), dependsOn=[], status=409)
    tool("task_update", id=local, kind="review", text="Inputs reviewed")
    assert not card(target)["dispatch"]
    tool("task_update", id=local, kind="done", text="Inputs verified")
    released = card(target)
    assert released["lane"] == "Queued" and released["dispatch"] and released["waitTarget"] == "workspace"
    assert api()["queued"] == board["queued"] + 1
    # Retire the synthetic task before the existing orchestrator test resumes dispatch.
    command(type="update", **ref(released), state="dropped", text="Fixture complete")
    assert api()["queued"] == board["queued"]
    assert not any(n in ("t3_thread_launch", "t3_thread_send") for n, _ in calls[start:])
    print("Passed prerequisite validation, cycle checks, blocked claims, updates and dispatch, and Done release")


def test_dispatch_attempt(rpc, tool):
    task = next(c for c in api()["cards"] if c["kind"] == "local" and c["title"] == "East")
    attempt = task["attempt"]
    assert task["linked"] and task["lane"] == "Running" and attempt == 1
    launches = [a for n, a in calls if n == "t3_thread_launch" and a["clientRequestId"] == task["id"]]
    assert len(launches) == 1 and f"attempt {attempt}" in launches[0]["message"]
    for stale in ({}, {"attempt": attempt - 1}, {"attempt": attempt + 1}):
        args = dict(id=task["id"], kind="done", text="Stale completion", **stale)
        assert rpc("tools/call", name="task_update", arguments=args)["isError"]
    assert ref(tool("task_show", id=task["id"])["task"]) == ref(task)
    tool("task_update", id=task["id"], kind="progress", text="Current assignment", attempt=attempt)
    updated = tool("task_show", id=task["id"])["task"]
    assert updated["detail"] == "Current assignment" and updated["linked"] == task["linked"]
    assert updated["version"] != task["version"] and updated["attempt"] == attempt
    print("Passed dispatched assignment checks for missing, stale, wrong and current attempts")


def test_agent_submission(rpc, tool):
    start = len(calls)
    before = {t["id"] for t in tool("tasks_list")}
    draft = dict(title="Review imported changes", brief='Compare "one"\nwith 試験.')
    for invalid in ({"title": "Missing brief"}, {"brief": "Missing title"}, dict(draft, requestId=" "),
                    dict(draft, project="missing"), dict(draft, target="t3:east:p"), dict(draft, urgent=True),
                    dict(draft, type="create"), dict(draft, source={"environmentId": "west"})):
        assert rpc("tools/call", name="task_create", arguments=invalid)["isError"]
    assert {t["id"] for t in tool("tasks_list")} == before

    request = dict(draft, project="t3:east:p", requestId="fixture:submission:1")
    receipt = tool("task_create", **request)
    assert receipt["id"].startswith("local-") and receipt["lane"] == "Backlog"
    assert tool("task_create", **request) == receipt
    assert rpc("tools/call", name="task_create", arguments=dict(request, brief="Different"))["isError"]
    assert {t["id"] for t in tool("tasks_list")} == before | {receipt["id"]}
    item = tool("task_show", id=receipt["id"])["task"]
    assert (item["project"], item["lane"], item["brief"]) == ("t3:east:p", "Backlog", draft["brief"])
    listed = next(t for t in tool("tasks_list", project=item["project"]) if t["id"] == item["id"])
    assert listed["source"] == item["source"] and listed["source"]["label"]
    assert not any(item[k] for k in ("target", "agent", "dispatch", "linked", "urgent", "reserved"))
    command(type="dispatch", **ref(item), status=409)
    tool("task_claim", id=item["id"], agent="Reviewer")
    assert tool("task_create", **request) == dict(id=item["id"], lane="Running")
    assert tool("task_show", id=item["id"])["task"]["lane"] == "Running"
    default = tool("task_create", **draft)
    assert tool("task_show", id=default["id"])["task"]["project"] == "Workspace"
    assert not any(n in ("t3_thread_launch", "t3_thread_send") for n, _ in calls[start:])
    print("Passed agent Backlog submissions, retry safety, scheduling restrictions and pickup")


def test_agent(task_id):
    child = subprocess.Popen([BINARY, "--mcp"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True, encoding="utf-8")
    def rpc(method, **params):
        print(json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=params)), file=child.stdin, flush=True)
        return json.loads(child.stdout.readline())["result"]

    def tool(name, **args):
        result = rpc("tools/call", name=name, arguments=args)
        assert not result["isError"], result
        return json.loads(result["content"][0]["text"])

    try:
        init = rpc("initialize", protocolVersion="2025-06-18")
        assert "threadId" in init["instructions"]
        tools = {t["name"]: t for t in rpc("tools/list")["tools"]}
        assert set(tools) == {"tasks_list", "task_show", "task_update", "board_overview", "task_claim", "task_create", "fleet_status"}
        claim_schema = tools["task_claim"]["inputSchema"]
        assert claim_schema["required"] == ["id", "agent"]
        assert claim_schema["properties"]["threadId"]["type"] == "string"
        assert claim_schema["properties"]["environmentId"]["type"] == "string"
        assert not tools["task_create"]["inputSchema"]["additionalProperties"]
        assert tools["board_overview"]["annotations"]["readOnlyHint"]
        assert tools["fleet_status"]["annotations"]["readOnlyHint"]

        # Optional thread-linking on task_claim: invalid params, ambiguous threadId, unique subagent link, orchestrator refusal.
        link_sub_id = command(type="create", title="Claim linked subagent", project="t3:west:p", brief="Verify thread link")["id"]
        for bad in ({"threadId": 123}, {"threadId": "   "}, {"threadId": "bad\nline"}, {"environmentId": 99}):
            assert rpc("tools/call", name="task_claim", arguments=dict(id=link_sub_id, agent="Worker", **bad))["isError"]
        # Ambiguous threadId "b" exists on both west and east; omitting environmentId leaves unlinked.
        ambig_id = command(type="create", title="Claim ambiguous thread", project="t3:west:p", brief="Ambiguous")["id"]
        tool("task_claim", id=ambig_id, agent="Worker", threadId="b")
        ambig_task = tool("task_show", id=ambig_id)["task"]
        assert ambig_task["lane"] == "Running" and not ambig_task["linked"]
        # Unique subagent match with threadId + environmentId links, covers the raw subagent, and preserves task title.
        tool("task_claim", id=link_sub_id, agent="Worker", threadId="b", environmentId="west")
        linked_task = tool("task_show", id=link_sub_id)["task"]
        assert linked_task["linked"] == "t3:west:b" and linked_task["threadId"] == "b"
        assert linked_task["title"] == "Claim linked subagent"
        assert linked_task["machine"] == "west" and linked_task["host"] == "Studio"
        assert linked_task["parent"] == "t3:west:a"
        overview_after_link = tool("board_overview")
        assert all(c["id"] != "t3:west:b" for c in overview_after_link["cards"])
        linked_overview = next(c for c in overview_after_link["cards"] if c["id"] == link_sub_id)
        assert linked_overview["linkedThread"] == "b" and linked_overview["parent"] == "t3:west:a"
        # Clean up synthetic claim-linking tasks before continuing existing assertions.
        for cleanup_id in (link_sub_id, ambig_id):
            command(type="remove", **ref(next(c for c in api()["cards"] if c["id"] == cleanup_id)))

        done_id = command(type="create", title="Agent handoff", project="Board", brief="Verify")["id"]
        expected = {c["id"] for c in api()["cards"] if not c["covered"]}
        overview = tool("board_overview")
        assert overview["total"] == len(expected) and {c["id"] for c in overview["cards"]} == expected
        assert {c["kind"] for c in overview["cards"]} == {"local", "thread", "external"}
        assert all(not {"brief", "log", "detail", "questions", "link"}.intersection(c) for c in overview["cards"])
        page = tool("board_overview", project="Board", lane="Backlog", limit=1)
        assert page["total"] == 2 and page["nextOffset"] == 1
        rest = tool("board_overview", project="Board", lane="Backlog", offset=page["nextOffset"])
        assert rest["nextOffset"] is None and len(rest["cards"]) == 1
        assert {c["id"] for c in page["cards"] + rest["cards"]} == {task_id, done_id}
        assert rpc("tools/call", name="board_overview", arguments={"limit": 0})["isError"]
        before = next(c for c in overview["cards"] if c["id"] == done_id)
        launches = len(runs)
        tool("task_claim", id=done_id, agent="Reviewer")
        assert rpc("tools/call", name="task_claim", arguments={"id": done_id, "agent": "Other"})["isError"]
        assert rpc("tools/call", name="task_claim", arguments={"id": "abc", "agent": "Other"})["isError"]
        tasks = tool("tasks_list", project="Board")
        assert {c["id"] for c in tasks} == {task_id, done_id}
        claimed = next(c for c in tasks if c["id"] == done_id)
        assert (claimed["lane"], claimed["agent"]) == ("Running", "Reviewer")
        assert claimed["version"] != before["version"] and len(runs) == launches
        assert tool("board_overview", project="Board", lane="Backlog")["total"] == 1
        for kind, lane in [("progress", "Running"), ("blocked", "Waiting"), ("progress", "Running"),
                           ("review", "Review"), ("done", "Done")]:
            r = rpc("tools/call", name="task_update", arguments=dict(id=done_id, kind=kind, text="Tests passed"))
            assert not r["isError"] and next(t for t in api()["cards"] if t["id"] == done_id)["lane"] == lane
        assert "Use the shared API" in str(rpc("tools/call", name="task_show", arguments={"id": task_id}))
        for kind in ("ask", "done"):
            r = rpc("tools/call", name="task_update", arguments=dict(id=task_id, kind=kind, text="Ready?"))
            assert r["isError"] == (kind == "done")
        item = next(t for t in api()["cards"] if t["id"] == task_id)
        assert item["inbox"] == "Open"
        command(type="mark", **ref(item), action="snooze")
        snoozed = next(t for t in api()["cards"] if t["id"] == task_id)
        assert snoozed["inbox"] == "Snoozed"
        # Agent progress notes succeed while a Question is open without clearing Question, detail or snooze.
        tool("task_update", id=task_id, kind="progress", text="Checked logs while waiting")
        after_prog = tool("task_show", id=task_id)["task"]
        assert after_prog["lane"] == "Waiting" and after_prog["status"] == "waiting"
        assert after_prog["reason"] == "Question" and after_prog["detail"] == "Ready?"
        assert after_prog["inbox"] == "Snoozed" and after_prog["version"] != snoozed["version"]
        assert after_prog["log"][-1]["label"] == "agent" and after_prog["log"][-1]["text"] == "Checked logs while waiting"
        for blocked_kind in ("review", "done", "blocked", "ask"):
            assert rpc("tools/call", name="task_update",
                       arguments=dict(id=task_id, kind=blocked_kind, text="Not allowed"))["isError"]
        test_prerequisites(rpc, tool)
        test_dispatch_attempt(rpc, tool)
        # Replying via type="message" with taskId clears a linked local task's Question -> Running.
        east_task = next(c for c in api()["cards"] if c["kind"] == "local" and c["title"] == "East")
        tool("task_update", id=east_task["id"], kind="ask", text="Ship east build?", attempt=east_task["attempt"])
        east_q = tool("task_show", id=east_task["id"])["task"]
        assert east_q["lane"] == "Waiting" and east_q["reason"] == "Question"
        tool("task_update", id=east_task["id"], kind="progress", text="Drafted release notes", attempt=east_task["attempt"])
        east_prog = tool("task_show", id=east_task["id"])["task"]
        assert east_prog["lane"] == "Waiting" and east_prog["reason"] == "Question"
        assert east_prog["detail"] == "Ship east build?" and east_prog["log"][-1]["text"] == "Drafted release notes"
        for denied_kind in ("review", "done"):
            assert rpc("tools/call", name="task_update",
                       arguments=dict(id=east_task["id"], kind=denied_kind, text="Skip Q", attempt=east_task["attempt"]))["isError"]
        east_thread = next(c for c in api()["cards"] if c["id"] == east_task["linked"])
        receipt = command(type="message", **ref(east_thread), text="Yes, ship east", taskId=east_task["id"])
        assert history(east_thread, ticket=receipt["ticket"])["delivery"] == "steered"
        east_resolved = tool("task_show", id=east_task["id"])["task"]
        assert east_resolved["lane"] == "Running" and east_resolved["status"] == "doing"
        assert east_resolved["reason"] == "" and east_resolved["detail"] == "Yes, ship east"
        assert east_resolved["log"][-1]["label"] == "operator"
        # Replying directly to a non-orchestrated linked thread without taskId also clears its Question.
        tool("task_update", id=east_task["id"], kind="ask", text="Tag release too?", attempt=east_task["attempt"])
        assert tool("task_show", id=east_task["id"])["task"]["reason"] == "Question"
        east_thread = next(c for c in api()["cards"] if c["id"] == east_task["linked"])
        receipt2 = command(type="message", **ref(east_thread), text="Yes, tag it")
        assert history(east_thread, ticket=receipt2["ticket"])["delivery"] == "steered"
        east_resolved2 = tool("task_show", id=east_task["id"])["task"]
        assert east_resolved2["lane"] == "Running" and east_resolved2["status"] == "doing"
        assert east_resolved2["reason"] == "" and east_resolved2["detail"] == "Yes, tag it"
        test_agent_submission(rpc, tool)
    finally:
        child.stdin.close()
        child.stdout.close()
        child.wait(timeout=6)


with tempfile.TemporaryDirectory() as temp:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    local = f"http://127.0.0.1:{port}"
    server = ThreadingHTTPServer(("127.0.0.1", 0), T3)
    remote = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    cfg = Path(temp) / "config.json"
    cfg.write_text(json.dumps({"taskboard": {"url": remote + "/board", "operator": "operator"}}))
    env = dict(os.environ, TUNEIFORM_HOME=temp, TUNEIFORM_CONFIG=str(cfg), PORT=str(port),
               TUNEIFORM_AUTO_UPDATE="0")
    try:
        removed_ids = set()
        for attempt in range(2):
            with runtime(env):
                if attempt == 0:
                    removed_ids = test_board()
                else:
                    s = wait_for(lambda s: s if s["connection"] == "connected" and s["hosts"] else None)
                    assert not s["swarm"] and len(s["notes"]) == 3
                    assert any(t["inbox"] == "Snoozed" for t in s["cards"])
                    assert removed_ids and not ({c["id"] for c in s["cards"]} & removed_ids)
                    test_senders(s, restarted=True)
                    test_media_store(s, restarted=True, home_dir=temp)
                    prior = next(c["linked"] for c in s["cards"] if c["title"] == "Prepare tests")
                    assert any(c["id"] == prior and c["orchestrator"] and c["title"] == "Atlas coordinator"
                               for c in s["cards"])
                    assert any(c["id"] == "t3:east:b" and c["parentTitle"] == 'Build "east" · 試験' for c in s["cards"])
                    again = orchestrate("After restart", "west")
                    command(type="swarm", enabled=True)
                    wait_for(lambda s: any(c["id"] == again and c["linked"] == prior for c in s["cards"]))
                    command(type="swarm", enabled=False)
                    s = api()
                    hold("t3_environment_links")
                    thread = next(t for t in s["cards"] if t["kind"] == "thread" and t["reply"])
                    command(type="reply", text="Refresh", **ref(thread))
                    def disconnect_during_refresh():
                        cached = api()
                        assert cached["refreshing"] and cached["projects"] == s["projects"]
                        def without_age(hosts):
                            out = []
                            for h in hosts:
                                item = dict(h)
                                for k in ("gpu", "disks"):
                                    if isinstance(item.get(k), dict):
                                        sub = dict(item[k])
                                        sub.pop("ageSeconds", None)
                                        item[k] = sub
                                out.append(item)
                            return out
                        assert without_age(cached["hosts"]) == without_age(s["hosts"])
                        assert cached["loadedThreads"] == s["loadedThreads"] > 0
                        command(type="disconnect")
                        assert api()["loadedThreads"] == 0
                        # Ask the same worker to poll the external board after the scan.
                        board_fetched.clear()
                        command(type="reply", text="Refresh", **ref(next(t for t in s["cards"] if t["id"] == "abc")))
                    while_blocked(disconnect_during_refresh)
                    assert board_fetched.wait(8)
                    detached = api()
                    assert detached["connection"] == "disconnected" and not detached["hosts"]
                    assert detached["loadedThreads"] == 0
                    assert not (Path(temp) / "connection.json").exists()
        assert not any(name == "t3_mcp_server_update" for name, _ in calls)
        with closing(sqlite3.connect(Path(temp) / "board.sqlite")) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        print("Passed restart, SQLite integrity and disconnect")
        test_linked_intake()
        test_registration()
        test_fleet_sharing()
        test_service_urls()
        test_project_folders()
        test_thread_options()
        test_reasoning_options()
        test_failed_startup()
        if os.name == "posix":
            test_terminal_new_task()
            test_repeated_local_submissions()
    finally:
        server.shutdown()
        server.server_close()
