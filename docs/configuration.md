# Configuration and data handling

Press **c** in the terminal or choose **Connect T3** in the Mac window. No configuration file is required. You can copy [the example](../tuneiform.example.json) to `~/.tuneiform/config.json` and restart the server after changes. For packaged installs set `TUNEIFORM_CONFIG` to an absolute path outside the install. Use separate data directories when running multiple independent instances.

| Variable | Meaning |
| --- | --- |
| `TUNEIFORM_CONFIG` | Path to a JSON configuration file. The default path is `config.json` under the data directory. |
| `TUNEIFORM_HOME` | Data directory, normally `~/.tuneiform` |
| `TUNEIFORM_AUTO_UPDATE` | Set to `0` to skip automatic GitHub update checks. Packaged apps check on startup and every six hours by default. |
| `TUNEIFORM_TAILSCALE` | Optional path to the Tailscale CLI on the board computer. |
| `T3_HOME` | T3 data directory on the board computer. Defaults to `~/.t3`. Tuneiform reads the local environment ID here for [folder browsing](#project-folders). |
| `PORT` | Loopback port. Defaults are 7400 for live work and 7402 for the isolated demo. Use the same port for the server, TUI and board MCP tools. |
| `TUNEIFORM_REMOTE_URL` | Optional remote Tuneiform URL override for the TUI and Mac app (equivalent to `--remote`). |
| `TUNEIFORM_REMOTE_TOKEN` | Bearer token for connecting to a remote Tuneiform instance (preferred over `--token`). |
| `TUNEIFORM_REMOTE_ACCESS_TOKEN` | Optional fixed bearer token for the server's authenticated remote operator listener. |

The `t3` object accepts `refreshSeconds` from 5 to 600 and `includeSettled` as a boolean. A shorter interval or a large history increases MCP traffic. T3 permissions determine whether a thread can be read, messaged or launched. Tuneiform can display only the resources returned by the selected server and its links.

By default the board also checks the newest 100 settled threads per environment for subagent results from the last 24 hours. Enable `includeSettled` to include the full unarchived history. A pending subagent with a T3 child thread ID can appear before the full thread arrives. Its card keeps the same identity when the task starts, blocks or completes.

## Settings

Open **Settings** with **⌘,** on Mac or **,** in the terminal. Copy the T3 MCP URL with **y** or choose **Connect T3** to edit it. Open **Board MCP** with **M** for the local stdio configuration. The T3 URL and board server have separate roles. See [agent access](#agent-access) for setup.

**Hide Done after** filters Open and Handled completion notifications using the thread’s last update time from T3. The cutoff is 30 days by default. Press **1**, **2** or **3** for 7, 30 or 90 days. Press **0** to turn the filter off. Widening the window restores eligible notifications with their original handling state. The filter skips active snoozes and items without a usable timestamp. It never settles a T3 thread or removes a task. All clients using the same board share this setting.

The **Kanban / Live / Swarm** switch and **Show Done** affect only the current client. Live starts with Done hidden. Changing views preserves each view’s Done setting and leaves inbox retention unchanged.

## Project folders

On Mac, choose **+ Add folder** from the board’s project menu or the New task workspace menu. In the terminal press **Ctrl+F** on the board or in the workspace picker. Choose a live, writable computer. T3 must offer both `t3_project_create` and `t3_thread_launch`. Linked computers require **full-access**.

- **Local browsing** starts in your home folder. At startup the board server reads `$T3_HOME/userdata/environment-id` (default `~/.t3/userdata/environment-id`). Tuneiform lists local directories only when the selected computer’s ID matches that file. In the terminal use **Enter** to open a folder, **Ctrl+P** for its parent or **Ctrl+O** to browse a typed path.
- **Folder suggestions** appear if the ID is missing or differs. T3’s MCP server exposes project roots and tracked folders. Tuneiform also suggests their parent paths so you can type a sibling folder name. For other locations, enter an absolute path or `~/folder` on the selected computer.

Choosing a path that exactly matches a registered project selects that project. For a new project, the folder must exist by default. Enable **Create missing folder** (**Ctrl+N** in the terminal) to let T3 create it. **Add project** (**⌘Return** on Mac or **Ctrl+S** in the terminal) registers the folder in T3 using its final name and selects it in a new or existing draft. Cancelling the draft leaves the project registered. **Submit** creates the task. The project enters the board filter once it has an active thread.

## Fleet capacity

Fleet totals include online machines. Each percentage divides the combined free amount by the combined total, so a 32-core machine carries four times the weight of an eight-core machine in the CPU figure. An open slot estimates capacity for one additional thread under the [scheduling rules](#scheduling).

Tuneiform uses disk totals from T3 when available. Some T3 MCP servers report only free disk space. For a matching local T3 environment, Tuneiform can read the size of the volume containing T3’s data directory when its free space agrees with T3’s reading to within 1 GB. Tuneiform never runs disk commands on linked computers.

For machines that omit the total, you can supply the volume size in decimal GB under `t3.diskTotalGbByEnvironment`. Replace the example key with the exact `hosts[].id` from the [overview](api.md). Restart Tuneiform after editing the file.

```json
{
  "t3": {
    "diskTotalGbByEnvironment": {
      "example-environment-id": 1000
    }
  }
}
```

T3 readings take precedence, followed by configured sizes (`t3.diskTotalGbByEnvironment`), probe disk volume totals (matching the volume whose `freeGb` agrees with T3's `diskFreeGb` within 1 GB or 1%, otherwise falling back to the root volume), and finally the local volume check. Tuneiform ignores totals smaller than the reported free space. If any online machine lacks a disk total, Fleet still shows the combined free GB when available and leaves the pool’s disk total and percentage blank with a dash.

### Probe polling

Tuneiform can poll lightweight [probe](#machine-probe) endpoints (`GET /v1/probe`, default port `17403`) for GPU and disk readings on a background worker without blocking board refreshes or the UI. Configure polling under `probes` in `~/.tuneiform/config.json`:

```json
{
  "probes": {
    "port": 17403,
    "intervalSeconds": 10,
    "urlByEnvironment": {
      "example-environment-id": "http://100.64.0.10:17403"
    },
    "disabled": false
  }
}
```

When `urlByEnvironment` does not list a host, the local machine uses `http://127.0.0.1:<port>` and linked machines resolve through their Tailscale address as known from T3 links, Tailscale peer status, or service URLs (for example `gpu-host.example.ts.net`). Requests use a two-second timeout with at most one request in flight per host. Tuneiform retains the last valid reading, marks GPU data stale after three polling intervals and disk data stale after three disk intervals or three minutes (whichever is larger), omits probe data for offline hosts, and skips the probe worker entirely when `probes.disabled` is `true`.

## Service URLs

Services shows a Tailscale URL when T3 supplies a recognized HTTP or HTTPS address on a [tailnet DNS name](https://tailscale.com/docs/features/magicdns) or a Tailscale [IPv4](https://tailscale.com/docs/concepts/tailscale-ip-addresses) or [IPv6](https://tailscale.com/docs/concepts/ipv6) address. Tuneiform keeps only familiar service paths such as `/mcp`, `/sse` and paths named for the service. It omits URLs with embedded credentials, arbitrary path tokens, query strings or fragments.

For a local loopback service, Tuneiform can also read existing [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) routes and match the upstream port and path. It skips Funnel routes. The local Tuneiform command shows the shared board URL when [fleet access](#fleet-access) is active through Tailscale. Viewing Services never enables sharing, changes a route or contacts the listed services.

## Scheduling

A local task can depend on up to 64 other local tasks. Each prerequisite must have status `done` before the dependent task can start. Review, failure, a dropped task or a missing prerequisite keeps it blocked. Use **Prerequisites** on the unstarted dependent card to change the list. The scheduler checks again before reserving work.

Tuneiform calls `t3_environment_read` and `t3_environment_links` for machine load and access. It reads projects and threads through the same T3 MCP connection. The service inventory shows configured MCP servers, without probing them. There is no dependency on SSH or a machine list.

For each writable environment the scheduler estimates one slot per idle logical core and per available GB of memory, taking the lower number. It limits concurrency by the number of cores less running, starting, preparing and queued T3 threads, including subagents. It deducts local launches that T3 has yet to list. A missing sample, a sample older than 30 seconds, failed project or thread discovery, or severe resource pressure suspends automatic launches on that machine. These estimates are scheduling hints. They cannot reserve system resources.

Fleet scans run one at a time in the background. The default five-second interval starts when a scan finishes. Some commands request an earlier refresh. During a scan the server keeps the last snapshot available and accepts board edits. A failed T3 refresh disables automatic launches until the next successful scan.

Only unblocked, open, local tasks with an explicit T3 target can run. A task stays with its selected project and environment. Automatic dispatch starts enabled. Pause it with **w** then **y**. An in-flight launch can still finish. Manual dispatch can still launch an eligible task while paused. Launches can incur provider charges.

Tuneiform reserves each task in SQLite before dispatch. The first orchestrated task for each T3 project and environment uses `t3_thread_launch` with an isolated worktree. The launch receipt stays on the first board task. Subsequent tasks use `t3_thread_send` in automatic mode with their own task IDs as client request IDs. T3 can start, steer or queue the turn. Tuneiform includes instructions to delegate through T3 and report each task separately. Configure the board tools below so agents can update tasks independently, including when several share a thread. Automatic review reconciliation requires a matching run ID on shared threads.

Direct tasks in a project each request a new Git worktree. **No project** uses T3 Scratch on the selected machine. Each launch gets a fresh folder and a direct thread, with no Git requirement. This choice appears when the server supports Scratch. **Workspace** stores a task locally.

Open **Provider & model** in New task to load the selected machine’s runnable accounts. Select an account to see just its models. Search by account, provider or model. If T3 returns a partial list, Tuneiform asks for more matches as you type. Choose **Refresh** or press **Ctrl+R** in the terminal to ask T3 to check providers again. An explicit choice stays with the queued task across restarts. Changing the destination clears the choice. **T3 default** lets T3 choose at launch. After the first orchestrator task is queued, selecting a model switches the new task to direct delivery.

An unconfirmed launch sends the task to Waiting for operator inspection. Further work for a project waits if its first orchestrator launch is unresolved. After checking T3, use **v** to change an unlinked task back to `open` if appropriate. Tasks are never relaunched merely because their thread finished.

## Sending work to Backlog

**From another T3 computer**, create an idle thread on that computer with a title starting with `Tuneiform:`. For example, a T3 client can call `t3_thread_launch` with these arguments on the sending machine.

```json
{
  "projectId": "your-project-id",
  "title": "Tuneiform: Compare the last two builds",
  "clientRequestId": "build-comparison-42"
}
```

Omit `message` and `attachments` so the thread stays idle. If T3 supports Scratch, you can replace `projectId` with `"scratch": true`. Reuse the same `clientRequestId` for a retry. No Tuneiform installation is required on that computer.

Tuneiform checks the connected T3 server and its reachable links on each scan, including links with read-only access. It uses the text after the prefix as the brief. The thread must be empty, top-level, unarchived, unsnoozed and unsettled, with no run or pending work. Tuneiform reads only the thread listing for the submission and leaves the source unchanged.

Each board that can see the marked thread accepts it once per environment and thread ID. The saved card keeps its project, source link and sending computer after disconnect. Renaming the source or scanning again leaves the accepted task and any claim intact. Use a fresh thread to send another task.

**From an agent with access to the board MCP server**, use `task_create` while Tuneiform is connected to T3. This supports a separate multiline brief.

```json
{
  "title": "Compare the last two builds",
  "brief": "Check startup time and peak memory. Include the test setup.",
  "requestId": "build-comparison-42"
}
```

Both routes create an unassigned local **Backlog** card with no launch target. The scheduler leaves it for pickup. An existing agent can find it with `board_overview` filtered by `"lane": "Backlog"`, inspect it with `task_show` and take it with `task_claim`. A T3 link alone does not grant access to the board’s stdio tools.

## Agent access

If T3 and Tuneiform run on the same machine, choose **Local tools** in the connection wizard. This grants T3 agents across all projects access to the shared board, including local task history, workspace instructions and applicable decisions. Choose **Connect only** to skip it. You can return to **Services → Set up board tools** at any time, or press **s**, then **r**, then **y** in the terminal.

Tuneiform asks the primary T3 server to register `tuneiform` using `t3_mcp_server_update`. It supplies the absolute path of the executable that started the backend, the argument `--mcp`, and the current `PORT`. It checks the existing entry before writing and verifies the result. The local option leaves linked environments, other MCP servers and conflicting or disabled entries alone. A saved login never reinstalls a removed entry. Disconnecting clears the T3 login and leaves the board server registration in T3. Disable or remove that entry in T3 to revoke access.

Keep the app, terminal interface or a standalone `tuneiform --server` running while agents work. Start a new T3 session to pick up newly registered tools. If you move the executable, update the path in T3 or remove the old entry and repeat setup.

### Fleet access

Choose **Local + fleet** (**f**) in the connection wizard to register both the local bridge and the linked computers. If you already have a connection, open **Settings → Fleet access → Share with fleet** (**,**, **f**, **e** in the terminal). That control manages only linked computers. Sharing is off by default. Reconnecting to the same T3 endpoint preserves your choice.

1. Make sure the board computer and the T3 computers can reach each other on a private network. The default uses [Tailscale Serve](https://tailscale.com/kb/1312/serve) with MagicDNS and HTTPS enabled. Allow access to TCP 17401 for the intended computers. Tuneiform sets up a private HTTPS route for `/mcp` and leaves unrelated routes and Funnel settings alone.
2. Grant Tuneiform’s T3 connection permission to manage environment MCP servers. Tuneiform checks each reachable **full-access** link, calls `t3_mcp_server_update` for the environment, then verifies the result. New links join automatically after discovery. Offline computers wait until reachable. Read-only and restricted links are skipped. A conflicting, disabled or manually removed entry stays untouched.
3. Look for **Enabled** beside each computer in **Fleet access**. This verifies the T3 configuration. To check the network path, start a new T3 session there and ask the agent to list the Tuneiform Backlog. MCP initialization includes board instructions. No additional app or skill is required on the other computers.
4. Use **Stop sharing** (**d**) to revoke the credentials immediately. Leave Tuneiform running while it removes its matching Serve route and matching T3 entries. Unreachable computers can retain inactive entries until they reconnect. Disconnecting from T3 revokes access but can leave remote entries behind. Closing the board shuts down the listener and preserves setup for next time.

**Trust boundary.** Every project on each eligible computer can read board cards, local task details, guidance and decisions, and submit, claim and update tasks. Tuneiform generates a separate random bearer credential per computer. T3 stores it as a literal Authorization header. Treat anyone who can read those T3 MCP settings as having board access. Keep the endpoint private, trust all full-access links, and avoid sharing T3 configuration dumps. Tuneiform checks that the link is still live and full-access after each scan. A new opt-in after revocation issues fresh credentials.

**Private HTTPS without Tailscale.** Set `fleet.url` to a private HTTPS address ending in `/mcp`. Route only that path to the dedicated loopback listener, preserving the request body and Authorization header. Use a certificate trusted by every T3 computer. Never proxy the operator API on `PORT`. The optional `fleet.port` selects the dedicated listener port from 1024 through 65535. With Tailscale this also sets the HTTPS port. Configuration alone never enables sharing.

```json
{
  "fleet": {
    "url": "https://board.example/mcp",
    "port": 17401
  }
}
```

For this example, the proxy target is `http://127.0.0.1:17401/mcp`. Omit `url` to use Tailscale Serve.

### Manual setup

Open **Services → Board MCP** in the live app, even before connecting to T3. In the terminal press **s**, then **M**. The panel shows the executable and port of the running board. Viewing or copying settings leaves registration unchanged.

![Board MCP showing the local server fields and copy controls on macOS](mac-board-mcp.png)

In T3, add a local **stdio** server named `tuneiform`. Use **Copy command** (**y**) for the executable path, enter `--mcp` as a separate argument, and set `PORT` to the value shown. **Copy JSON** (**j**) gives the complete entry for clients that accept an `mcpServers` object. Terminal copying requires OSC 52 clipboard support.

You can also run `./tuneiform --mcp-config` or `.\tuneiform.exe --mcp-config` from your install folder. This prints settings for that executable and the current `PORT` environment variable, which defaults to 7400. The output has this shape.

```json
{
  "mcpServers": {
    "tuneiform": {
      "command": "/absolute/path/to/tuneiform",
      "args": ["--mcp"],
      "env": { "PORT": "7400" }
    }
  }
}
```

On Windows set `command` to the absolute path of `tuneiform.exe` and keep the same arguments. The stdio server connects to Tuneiform on loopback. A remote environment needs its own authorized path to the same board. Keep the local HTTP API off the public network.

- `board_overview` lists local, imported and T3 cards. Optional `project` and `lane` filters use exact keys. Results include up to 50 cards by default. Pass `nextOffset` as `offset` to continue. The maximum `limit` is 100.
- `fleet_status` lists each machine's `id`, `name`, `online`, `access`, `cpuUsedPercent`, `memoryAvailableGb`, `memoryTotalGb`, `diskFreeGb`, `openSlots`, and optional `gpu` and `disks` probe readings (with `ageSeconds`, `stale`, `source`, `error`, per-GPU metrics/processes and per-volume usage). Read-only; available on both local `--mcp` and the fleet HTTP MCP listener.
- `tasks_list` lists local tasks, agents, stages and versions.
- `task_create` accepts a single-line `title` up to 160 bytes, a `brief` up to 8,000 bytes and an optional exact `project` key. The default is `Workspace`. Supply a unique `requestId` up to 256 bytes to retry safely. An identical retry returns the original ID and current lane, including after pickup or restart. A different payload with that ID is rejected. Without an ID every submission creates a new task.
- `task_claim` takes an `id` and an `agent` name. It moves an open local Backlog task to Running for an existing agent. The first claim wins and does not launch additional T3 work. If a claim fails, refresh before choosing another task.
- `task_show` returns the task history, workspace instructions and applicable decisions.
- `task_update` moves a card to Running with `progress`, Waiting with `ask` or `blocked`, Review with `review` and Done with `done`. Include verification in the completion text. For dispatched work include the numeric `attempt` from the assignment and pass it to delegates. A stale attempt cannot complete a newer reservation. An agent cannot bypass a pending operator question, drop a task or reopen completed work.

## Connection security

Use only trusted MCP endpoints. Blood 0.0.26 is pre-alpha, including its native HTTP and TLS libraries. The connection flow uses browser authorization with PKCE and requires an HTTPS or loopback HTTP URL. Tuneiform requests a public OAuth client through dynamic registration when the server requires sign-in.

## Remote Tuneiform instances

Both the terminal interface and the native macOS app can connect to a Tuneiform server running on another computer.

### Share a Tuneiform instance

On the host computer running Tuneiform, open **Settings → Remote** (**⌘,** then **Shift+R** on Mac, or **,** then **R** in the terminal) and choose **Enable remote access** (**e**). You can also start a standalone server with `./tuneiform --server --remote-access`.

- **Default transport (Tailscale Serve).** Tuneiform starts a separate authenticated operator API listener on loopback port **17402** and configures a private Tailscale Serve HTTPS route at `https://<host>.ts.net:17402`. Every request requires `Authorization: Bearer <token>`. The unauthenticated loopback listener on `PORT` and `/oauth/callback` stay local.
- **Reverse proxy or direct bind.** Configure the `remote` object in `~/.tuneiform/config.json` (or pass `--remote-port`, `--remote-bind`, `--remote-url` to `--server`). Setting `remote.url` uses your own HTTPS or private-network reverse proxy and skips Tailscale Serve. Setting `remote.bind` (for example `0.0.0.0` or a Tailscale/LAN IPv4 address) binds the authenticated listener directly to that interface.

```json
{
  "remote": {
    "enabled": true,
    "port": 17402,
    "bind": "127.0.0.1",
    "url": "https://board.example"
  }
}
```

Use **Copy URL** (**y**), **Copy token** (**k**) or **Copy pair** (**p**) in **Settings → Remote** to copy credentials for another client. Use **Rotate token** (**w**) to revoke the current token immediately, or **Disable remote access** (**d**) to stop the listener and remove the managed Tailscale Serve route.

### Connect from the Mac app or terminal

- **In-app Settings.** Open **Settings → Remote** and choose **Connect remote** (**c**). Enter the remote URL and access token—or paste the copied `URL token` pair into the URL field to fill both at once—and connect. The choice is saved in `~/.tuneiform/client.json` across restarts. Choose **Use local** (**l**) to return to your local server, or **Reconnect saved** (**u**) to switch back.
- **CLI & environment overrides.** Run `./tuneiform --remote https://<host>.ts.net:17402` with `TUNEIFORM_REMOTE_TOKEN=<token>` (or `--token <token>`), or set `TUNEIFORM_REMOTE_URL` and `TUNEIFORM_REMOTE_TOKEN`. Pass `--local` to force the local server for a single session.
- **Transport safety.** Clients require HTTPS for public hostnames and allow plaintext HTTP only on loopback, Tailscale (`.ts.net`, `100.64.0.0/10`, `fd7a:115c:a1e0::/48`), `.local` and RFC 1918 private LAN addresses.

## Storage

- `media/` (configurable via `media.dir` in `config.json` or `TUNEIFORM_MEDIA_DIR`) archives images and videos uploaded through Tuneiform (`uploads/` + `index.json`, bounded by `media.maxBytes`, default 512 MiB, and `media.maxItems`, default 500) so sent attachments stay viewable in thread history across restarts and remote clients. The server also streams media and linked documents (`.md`, `.markdown`, `.mdx`, `.txt`, `.rst`, `.log`, `.csv`, `.json`, `.toml`, `.yaml`, `.yml`, and `.pdf`, up to 25 MiB) cited in threads over authenticated `GET /api/v1/media?id=<handle>` using server-minted opaque handles (never raw paths) and 8 MiB HTTP byte-range (`Range` / `206 Partial Content`) chunking so multi-gigabyte videos transfer with ~8 MiB peak memory on both server and client and open instantaneously from local cache on replay. Document streaming strictly blocks symlinks, private configuration and credential directories (`~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.config/gh`, `~/.tuneiform`, `~/.t3/userdata/secrets`, and `media.dir`), and sensitive filenames (`connection.json`, `remote_access.json`, `client.json`, `fleet.json`, `credentials.json`, `secrets.json`, `.env`, `.env.*`). Video playback over `/api/v1/media` is bounded separately from T3's 50 MiB upload limit by `media.maxServeVideoBytes` (default 5 GiB, clamped to 50 MiB–10 GiB; also overridable in MiB via `TUNEIFORM_MAX_SERVE_VIDEO_MB`).
- For multi-machine clusters with a shared NAS, NFS, or SMB mount, configure `media.pathAliases` in `config.json` (or `TUNEIFORM_MEDIA_ALIASES="from1=to1;from2=to2"`) so paths cited from worker machines resolve on the Tuneiform server:

```json
{
  "media": {
    "dir": "/path/to/tuneiform-media",
    "maxBytes": 536870912,
    "maxItems": 500,
    "maxServeVideoBytes": 5368709120,
    "pathAliases": [
      { "from": "/Users/alice/NAS/team-share", "to": "/mnt/team-share" },
      { "from": "Z:\\team-share", "to": "/mnt/team-share" }
    ]
  }
}
```

- `client.json` records the client's local/remote target selection and saved remote URL and bearer token. Treat it as a credential.
- `remote_access.json` records the server's remote operator access state, bearer token, digest and managed Tailscale Serve port. Treat it as a credential.

- `appearance.json` records the selected theme in the local data directory. Both clients default to Graphite when no saved choice is available. Demo mode skips this file.
- Queue messages and PR check details are fetched on demand by separate workers. The server keeps a bounded in-memory response cache for up to 90 seconds. It discards responses on connection changes.

- `fleet.json` records the managed Serve port, registration ownership and credential fingerprints. Keep it private with the connection file.
- `connection.json` contains the selected endpoint, OAuth client registration and tokens. Treat it as a credential. Keep the data directory private. New data directories use mode 0700 on Unix. Changing the callback port can require a fresh sign-in.
- `board.sqlite` stores local tasks, their updates, decisions, instructions and inbox marks. The `operator_sends` table stores environment, thread and message IDs returned by T3 so the reader can recognize your own sends after a restart. These receipts contain no message text or attachment data. The directory is private by default on Unix. The database contains plaintext. Keep it out of source control and back it up with the service stopped.
- Discovery results and up to one hour of telemetry live in server memory. Thread pages and file transfers use a separate worker. Pages expire after 90 seconds and are invalidated when the T3 connection changes. The client remembers files sent while the card is open. Media previews require an explicit action. A decision or handoff you choose to save can include information from a thread.
- Programs on this computer can start T3 work. Keep the loopback server on a trusted host. Origin checks protect browser writes. They do not authenticate local programs. Run isolated demo mode to explore without loading your connections.

## Optional external taskboard

To import tasks from an existing compatible board, add the following section to the local JSON configuration.

```json
{
  "taskboard": { "url": "https://board.example.org" }
}
```

Tuneiform polls `/data.json` at the configured refresh interval. The adapter in [t3.blood](../terminal/t3.blood) reads projects and tasks. Add an `operator` string to this object only if you intend to send explicit replies through the board's `task_say` tool on `/mcp`. This adapter assumes the board is reachable from your private network and accepts that identity. Use a trusted transport. The built-in board works independently.

## Machine probe

Run `tuneiform --probe` on any machine whose GPUs and disks you want to expose to Tuneiform. The probe runs in the foreground as a small, read-only HTTP service serving `GET /v1/probe` without a TUI, a T3 connection or a Tuneiform data directory.

```sh
tuneiform --probe [--port N] [--listen ADDR[,ADDR]] [--allow IP[,IP]] [--interval SECONDS] [--no-processes] [--disk-interval SECONDS] [--no-disks] [--disk-network] [--no-disk-paths]
```

| Flag | Environment variable | Default | Meaning |
| --- | --- | --- | --- |
| `--port N` | `TUNEIFORM_PROBE_PORT` | `17403` | TCP port to listen on (`1`–`65535`). |
| `--listen ADDR[,ADDR]` | `TUNEIFORM_PROBE_LISTEN` | `127.0.0.1` + Tailscale IPv4 | Comma-separated IPv4 addresses to bind. Wildcard `0.0.0.0` is refused. |
| `--allow IP[,IP]` | `TUNEIFORM_PROBE_ALLOW` | *(empty: loopback only)* | Comma-separated IPv4 client addresses permitted in addition to loopback (`127.0.0.0/8`). |
| `--interval SECONDS` | `TUNEIFORM_PROBE_INTERVAL` | `10` | Background GPU sampling interval in seconds, clamped to `2`–`300`. |
| `--no-processes` | `TUNEIFORM_PROBE_PROCESSES=0` | enabled (`1`) | Privacy switch that leaves GPU `processes` empty (`[]`) and skips compute-process queries. |
| `--disk-interval SECONDS` | `TUNEIFORM_PROBE_DISK_INTERVAL` | `60` | Background disk sampling interval in seconds, clamped to `10`–`3600`. |
| `--no-disks` | `TUNEIFORM_PROBE_DISKS=0` | enabled (`1`) | Disables disk sampling (`diskSource: "none"`, `disks: []`). |
| `--disk-network` | `TUNEIFORM_PROBE_DISK_NETWORK=1` | disabled (`0`) | Include mounted network file systems (`cifs`, `smb3`, `nfs`, `nfs4`, `fuse.sshfs`, `fuse.rclone`, `9p`, macOS `smbfs`/`nfs`/`afpfs`, Windows network drives), flagged `network: true`. |
| `--no-disk-paths` | `TUNEIFORM_PROBE_DISK_PATHS=0` | enabled (`1`) | Privacy switch that replaces disk mount paths with `disk1`, `disk2`, … in sorted order. |

CLI flags override the corresponding environment variables. When `--listen` and `TUNEIFORM_PROBE_LISTEN` are unset, the probe listens on `127.0.0.1` and discovers the machine's Tailscale IPv4 (`100.64.0.0/10`) directly from the local network interfaces (`getifaddrs` on Linux and macOS, network adapter enumeration on Windows), falling back to `tailscale ip -4` (invoked with `TERM=dumb`, honouring `TUNEIFORM_TAILSCALE`). Under bare `launchd` on macOS, the address comes directly from the interface list without needing the Tailscale CLI. If Tailscale is not up yet, the probe keeps serving loopback and retries the Tailscale bind every 30 seconds.

**Private network without Tailscale.** Tailscale is optional. Pass `--listen` (or `TUNEIFORM_PROBE_LISTEN`) with explicit loopback and private interface IPv4 addresses, together with the Tuneiform host's IPv4 address in `--allow`:

```sh
tuneiform --probe --listen 127.0.0.1,192.0.2.10 --allow 192.0.2.20 --interval 10 --disk-interval 60
```

### GPU and disk sources

GPU metrics and disk metrics sample on separate background timers and update an in-memory JSON snapshot served on `GET /v1/probe`; incoming HTTP requests never trigger hardware or filesystem queries. Every external command has a bounded timeout (5 seconds for local commands, 2 seconds for network-mount queries), and a failing source records its error text (`error` or `diskError`) rather than exiting. Between samples the process sleeps in the OS poller without busy waiting.

**GPU sources** (chosen automatically, first available):

- **NVIDIA (Linux and Windows):** queries `nvidia-smi` for GPU utilization, memory, temperature, power draw and compute processes (`nvidia-smi.exe` from `PATH` or `C:\Windows\System32` on Windows). On Windows WDDM, processes are read via `nvidia-smi -q -d PIDS` keeping only pure compute (`C`) processes so desktop GUI apps (`G` / `C+G`) do not mark the GPU busy. GPUs with unknown total memory are marked `unifiedMemory: true`.
- **AMD and Intel (Linux):** reads `/sys/class/drm/card*/device` (`0x1002` / `0x8086`) and its `hwmon` temperature and power sensors directly from sysfs. GPU names come from `/sys/class/drm/card*/device/product_name` when present, else a single startup lookup in `pci.ids` (`/usr/share/hwdata/pci.ids`, `/usr/share/misc/pci.ids` or `/usr/share/pci.ids`) shortened to a readable model name, falling back to the PCI device ID (`AMD GPU 0x...` / `Intel GPU 0x...`).
- **Windows without NVIDIA (AMD / Intel):** starts one long-lived, non-interactive PowerShell helper (never spawning PowerShell per sample; restarted automatically if it exits). The helper enumerates hardware adapters via DXGI (`IDXGIFactory1::EnumAdapters1`, refreshed hourly), drops software renderers (`DXGI_ADAPTER_FLAG_SOFTWARE`), and streams continuous PDH counters (`Get-Counter -Continuous -SampleInterval N`) for 3D engine utilization (`\GPU Engine(*engtype_3D)\Utilization Percentage`, summed per adapter LUID and capped at 100) and dedicated VRAM usage (`\GPU Adapter Memory(*)\Dedicated Usage`), pairing counters strictly by adapter LUID. Expected steady-state CPU cost is well under 1% of one core at the 10-second default interval.
- **macOS (Apple Silicon):** reads `ioreg -r -d 1 -w 0 -c IOAccelerator` for device utilization and in-use system memory, with model and unified memory total from `sysctl`.
- **None:** when no supported GPU is found, returns `source: "none"` and `gpus: []`.

**Disk sources** (reported in decimal GB to one decimal place; volumes under 1 GB are omitted; sorted with root `/` or `C:` first, then by mount, capped at 32 entries):

- **Linux (`statvfs`):** reads `/proc/self/mountinfo` and calls `statvfs(2)` directly without spawning a subprocess for local block-backed file systems (`ext2`/`3`/`4`, `xfs`, `btrfs`, `f2fs`, `zfs`, `bcachefs`, `jfs`, `ntfs`/`ntfs3`/`fuseblk`, `exfat`, `vfat`). Pseudo and virtual mounts (`tmpfs`, `proc`, `sysfs`, `overlay`, `squashfs`, `autofs`, user FUSE mounts, etc.) are skipped, and duplicate mounts on the same block device (bind mounts, btrfs subvolumes, immutable-OS layouts) are deduplicated preferring `/`, then `/var/home` or `/home`, then `/sysroot`, then `/var`, then the shortest path. Mounted network file systems are queried only with `--disk-network`, off the HTTP task with a 2-second timeout; unmounted `autofs` triggers are never touched, and a timed-out network mount is reported with `-1` sizes.
- **macOS (`macos-df`):** combines `/sbin/mount` flags and filesystem types with `df -k -P -l` (or `df -k -P` when `--disk-network` is set). Reports `/System/Volumes/Data` as `/` with APFS container figures and keeps real writable `/Volumes/*` mounts (and network shares when `--disk-network` is set), while skipping `nobrowse` system/recovery volumes, simulator runtimes and read-only local disk images. Read-only volumes never trigger Fleet's ≥ 90% disk usage warning.
- **Windows (`windows-cim`):** starts one long-lived PowerShell helper that enumerates fixed drives (`DriveType=3`) via in-process `.NET` `DriveInfo` on the configured disk interval without spawning a process per sample (expected CPU cost well under 0.1% at the 60-second default). Network drives (`DriveType=4`) are included only with `--disk-network` and queried with a 2-second timeout, reporting `-1` sizes if unreachable.
- **None:** when `--no-disks` / `TUNEIFORM_PROBE_DISKS=0` is set, returns `diskSource: "none"` and `disks: []`.

Top-level CPU and disk fields alongside the GPU fields in `GET /v1/probe`: `cpu` (`model`, `cores`, `threads`, read once at startup from `/proc/cpuinfo` and device-tree/MIDR on Linux, `sysctl` on macOS, or `ProcessorNameString` on Windows with boilerplate stripped), `diskSource`, `diskError`, `diskSampledAt` (RFC 3339 UTC) and `disks` (`mount`, `fsType`, `totalGb`, `usedGb`, `freeGb`, `readOnly`, `network`). `freeGb` is space available to unprivileged users and `usedGb` is total minus free-for-root (`-1` when unknown).

### Security and privacy

- **Restricted bind addresses.** The probe binds only to loopback and Tailscale IPv4 by default, or to the explicit IPv4 addresses passed in `--listen`. It refuses `0.0.0.0`.
- **Explicit peer allow list.** By default, `--allow` is empty and only loopback (`127.0.0.0/8`) is permitted. Add the IPv4 address of the Tuneiform server with `--allow` (for example `--allow 100.64.0.10`). Any other peer receives HTTP `403 Forbidden` with an empty body.
- **Minimal read-only surface.** Only `GET /v1/probe` returns `200 OK` (`application/json`). Other paths return `404` and other methods return `405` (`Allow: GET`). The server caps request header size and never reads request bodies.
- **Privacy switches.** GPU process reporting includes at most eight processes per GPU by base executable name only (no directory paths or arguments); pass `--no-processes` (`TUNEIFORM_PROBE_PROCESSES=0`) to omit processes completely. Pass `--no-disk-paths` (`TUNEIFORM_PROBE_DISK_PATHS=0`) to replace mount paths with `disk1`, `disk2`, …, or `--no-disks` (`TUNEIFORM_PROBE_DISKS=0`) to disable disk reporting altogether. Network mounts stay excluded unless `--disk-network` is enabled.

### Service examples

Replace the executable path and the example allow-listed IPv4 address (`100.64.0.10`) with your own Tuneiform server address. Once running, check the endpoint locally with `curl -s http://127.0.0.1:17403/v1/probe`.

**Linux (systemd user unit)** — save to `~/.config/systemd/user/tuneiform-probe.service`, then run `systemctl --user daemon-reload && systemctl --user enable --now tuneiform-probe.service`:

```ini
[Unit]
Description=Tuneiform Machine Probe
After=network-online.target

[Service]
ExecStart=/usr/local/bin/tuneiform --probe --allow 100.64.0.10 --interval 10 --disk-interval 60
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```

**macOS (launchd LaunchAgent)** — save to `~/Library/LaunchAgents/com.tuneiform.probe.plist`, then load with `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.tuneiform.probe.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.tuneiform.probe</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/local/bin/tuneiform</string>
    <string>--probe</string>
    <string>--allow</string>
    <string>100.64.0.10</string>
    <string>--interval</string>
    <string>30</string>
    <string>--disk-interval</string>
    <string>60</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
</dict>
</plist>
```

**Windows (Scheduled Task)** — run in an elevated PowerShell or Command Prompt:

```powershell
schtasks /Create /TN "TuneiformProbe" /SC ONSTART /RU "NT AUTHORITY\LOCAL SERVICE" /TR "\"C:\Program Files\Tuneiform\tuneiform.exe\" --probe --allow 100.64.0.10 --interval 10 --disk-interval 60" /F
```
