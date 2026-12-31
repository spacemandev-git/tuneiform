# Building another Tuneiform client

The local server owns connections, task identity, instructions and mutations. The live origin is normally `http://127.0.0.1:7400`. Start `./tuneiform --server --demo` for a separate demo API on `http://127.0.0.1:7402`. Both use the same paths. Use it to develop a visualization without sending work to T3.

## Reading state

| GET endpoint | Response |
| --- | --- |
| `/api/v1/overview` | Compact snapshot for polling. Contains projects, cards, hosts, services, notes and connection status. |
| `/api/v1/state` | A snapshot with `machines`, `board` and `overview` |
| `/api/v1/board` | Tasks, projects, persisted workspace, connection status and demo flag |
| `/api/v1/events` | One server-sent snapshot per connection with a two-second reconnect delay. |

### Building a scene

Start with `overview`. Use each host ID as a machine and each card ID as a work item. Display names can repeat. The following joins are stable across refreshes.

For project browsing, filter `projects` by `active`. This flag includes queued, running, waiting and review threads on that environment, including subagents. For creating work, filter by `target` instead. A project can accept its first task before it has an active thread.

Kanban, Live and Swarm use the same snapshot. Keep the view switch and Done visibility in client state. Live initially skips cards with `lane: "Done"`. Selecting Swarm displays the delegation map. The `swarm` command controls automatic dispatch independently of the view.

An entry with `scratch: true` represents **No project** on its machine. Its `name` is a destination key and its `projectId` is empty. Use the same `target` filter. Check `hosts[].canSelectModel` for model discovery on a writable machine.

| Card field | Meaning |
| --- | --- |
| `machine` | Host ID, or an empty string for unassigned work |
| `source` | Optional origin of an incoming task. `label` names the sender. For T3 submissions, `environmentId` and `threadId` identify the idle source thread. Board MCP submissions leave these two IDs empty. |
| `project` | Project key matching `projects[].name`. Use `group` as a display label. |
| `modelSelection` | Optional provider `instanceId`, `model`, and optional `options` map (such as a reasoning level) saved with a local launch request |
| `kind` | `thread`, `local` or `external` |
| `orchestrator` · `orchestrated` | The project orchestrator thread and its original launch task carry `orchestrator`. A task routed through that thread carries `orchestrated`. Kanban and Live show portraits on main agents, including project orchestrators. |
| `parent` | Parent card ID for a child thread, including its environment |
| `parentTitle` · `forked` | Label for the parent and whether this relationship is a fork. A thread with a parent that is not a fork is a subagent. |
| `children` · `activeChildren` | Total visible subagents and those still working or waiting |
| `covered` | The board displays a local task for a direct launch or incoming submission. Keep the T3 row for thread actions and relationships, and skip it when listing work. |
| `linked` | T3 thread card ID for a dispatched local task |
| `canRename` | Whether the thread supports a title change through T3 or the in-memory demo |
| `dependsOn` · `attempt` | IDs of required local tasks and the reservation number of the latest dispatch. The task ID stays stable. |
| `waitReason` · `waitTarget` | Current explanation and optional target. Resolve a card ID, `host:<machine>` or `workspace`. This field alone does not imply an inbox item. |
| `canQueue` · `activeRunId` | Availability of T3 message queue operations and the current run, when known |
| `prCount` · `prUrl` · `pullRequests` · `canReview` | Linked PR count, first source link, references and whether review details can be requested. T3 can still decline a request. |
| `lane` | Backlog, Queued, Running, Waiting, Review or Done. Untargeted open tasks appear in Backlog. Collapsing a stage is local to a client. |
| `inbox` | Open, Snoozed, Handled or an empty string. `reason` explains why an item needs attention. |
| `age` | Minutes since the last change |
| `link` | Source link for opening a T3 thread or external task, or an empty string |
| `version` | Opaque revision to echo on writes |
| `itemCount` · `runId` | Number of T3 timeline items and latest run ID on a thread. Either can change while the stage stays the same. |
| `settled` | T3 has settled the thread. Settled results contribute to history and stay out of active project browsing. |
| `canSettle` | T3 permits thread organization for this card. Check the inbox reason and outstanding work before offering settlement. |
| `questions` | Pending question IDs and titles with options, labels, descriptions and answer constraints. A request without supported questions must be handled at its source. |
| `snoozed` | T3 reported an active snooze at the last scan. Tuneiform's own snoozes are recorded in `inbox`. |

A parent, linked thread or host can be absent from a snapshot. Keep the item visible even when the other end of the relationship is offline or filtered. Count running thread cards to avoid counting both the local task and the agent it launched.

Use `inbox` to decide which cards need attention. A T3 thread can have `status: "waiting"` while a command or monitor runs. The board keeps that card in Running unless T3 also reports a pending operator request. An interrupted run has the reason `Interrupted` with an empty inbox.

An unsettled, unsnoozed completion can have both `lane: "Done"` and `inbox: "Open"`. A pending request, review, linked handoff or active background work takes precedence. T3 MCP omits the last visit time, so Tuneiform tracks acknowledgements locally by thread and run. When a run ID is unavailable it uses the update time and item count. Fetching a snapshot or transcript alone leaves the local inbox unchanged.

In the Open inbox, the Done filter lists open completions first, then recent Done cards with an empty `inbox`, excluding dropped tasks. Each group sorts by descending `touched`. History uses the `doneDays` window and includes only cards in the snapshot. Enable `t3.includeSettled` to load the full unarchived T3 history. Only open completions qualify for bulk acknowledgement.

Host `cpu` and `memory` are percentages used. The `free` and `diskTotal` fields are rounded disk GB, with `-1` for unknown values. Optional `hosts[].telemetry` provides `cpuUsedPercent`, `memoryTotalGb`, `memoryAvailableGb`, `diskFreeGb` and `diskTotalGb` for aggregation. Disk totals can come from [local or configured values](configuration.md#fleet-capacity) when T3 omits them. The legacy `history` array stays empty.

Optional `hosts[].cpuInfo` is present for live hosts once a probe has reported CPU details (`cpu: {model, cores, threads}`) and omitted when absent or when the host is offline. Fleet headers prefer `cpuInfo.model` over `hosts[].model` when present. The server strips trademark marks (`(R)`, `(TM)`, `®`, `™`) and extra spaces from decoded GPU and CPU names.

Optional `hosts[].gpu` is present for live hosts once a probe (`GET /v1/probe`) has answered and omitted when no probe has answered or the host is offline. It carries `sampledAt`, `ageSeconds`, `stale` (true after three polling intervals without a fresh sample), `source` (`nvidia-smi`, `amd-sysfs`, `intel-sysfs`, `windows-counters`, `macos-ioreg` or `none`), `error`, and `gpus`. Each `gpus[]` entry reports `index`, `vendor` (`nvidia`, `amd`, `intel`, `apple` or `unknown`), `name`, `utilPercent`, `memUsedMb`, `memTotalMb`, `unifiedMemory`, `tempC`, `powerW` and `processes` (up to 8 entries with `pid`, base `name` and `memMb`; empty when no compute processes run or process reporting is disabled). Numeric GPU fields use `-1` for unknown values.

Optional `hosts[].disks` is present for live hosts once a probe has answered with a `diskSource` other than `"none"`, and omitted otherwise or when the host is offline. It carries `sampledAt`, `ageSeconds`, `stale` (true when `diskSampledAt` is older than three disk intervals or three minutes, whichever is larger), `source` (`statvfs`, `macos-df`, `windows-cim` or `none`), `error`, and `disks`. Each `disks[]` entry (root first, up to 32) reports `mount` (or anonymized `disk1`, `disk2`… when paths are hidden), `fsType`, decimal GB `totalGb`, `usedGb` and `freeGb` (`-1` when unknown), `readOnly` and `network`.

For free CPU, sum `cores × (100 − cpuUsedPercent) / 100` across live machines. For each resource divide the sum of free amounts by the sum of total amounts to get the free fraction. Omit the fraction if any live machine lacks either measurement. The `slots` field estimates additional threads the scheduler can start.

Each service can include an optional `tailscaleUrl` for display or copying. A [recognized address](configuration.md#service-urls) can be present even when the service is disabled. Check `enabled` for the T3 configuration state. The inventory carries no reachability guarantee.

Notes begin with the current instructions, followed by decisions, newest first.

### Live updates

The overview exposes `loadedThreads` during the initial sync. It counts unique loaded T3 threads across environments before the first fleet is published. It excludes local and imported tasks. During later scans it retains the previous completed count until publication. Disconnect resets it to zero.

The overview includes a `refreshing` flag. During a fleet scan the server returns the previous snapshot with `refreshing: true`. Local edits remain available. When `connection` is `error`, retained T3 data may be stale and automatic launches are suspended until discovery succeeds.

Use a native client with an EventSource implementation. Each response carries a complete snapshot and the server closes the connection. Honor the two-second retry interval to keep receiving updates. Clients that prefer a compact model can poll `overview`. The [Blood model](../terminal/model.blood) defines the payload.

```js
const feed = new EventSource('http://127.0.0.1:7402/api/v1/events');
feed.onmessage = ({ data }) => {
  const { overview } = JSON.parse(data);
  console.table(overview.cards.filter(card => card.inbox === 'Open'));
};
```

## Commands

Send JSON to `POST /api/v1/command`. Browsers must use the same origin. Native clients also supply `Origin` matching the loopback server. Requests require `Content-Type: application/json` and `X-Tuneiform: 1`. See the [command definitions](../terminal/commands.blood) for each request body. Use a card's current ID and version for task-specific commands.

```js
const origin = 'http://127.0.0.1:7402';
const api = origin + '/api/v1';
const { cards } = await (await fetch(api + '/overview')).json();
const item = cards.find(card => card.inbox === 'Open');
if (item) {
  const response = await fetch(api + '/command', {
    method: 'POST',
    headers: { origin, 'Content-Type': 'application/json', 'X-Tuneiform': '1' },
    body: JSON.stringify({
      type: 'mark', action: 'snooze', id: item.id, version: item.version
    })
  });
  if (!response.ok) throw new Error((await response.json()).error);
}
```

- `connect` takes the T3 MCP `url` and optional `registerBoard` boolean. Only set this to true after the operator confirms access for agents in all projects on the same machine. To request setup on an existing connection use `{"type":"registerBoard"}`. Check `overview.boardTools` for the result. Setup runs asynchronously.
- Set `shareFleet: true` on `connect` or `registerBoard` to opt in to the [fleet MCP endpoint](configuration.md#fleet-access). Omission preserves the existing choice when reconnecting to the same T3 URL. Use `{"type":"shareFleet","enabled":true}` on an existing connection to configure only linked computers. Pass `false` to revoke access, even during an upstream outage. The command acknowledges the saved preference. Provisioning and cleanup run in the background.
- Read `fleetSharing`, `fleetStatus`, `fleetUrl` and each host’s `access` and `boardAccess` on the overview. An empty `boardAccess` is normal on the primary. `Enabled` means T3 returned a matching configuration. Reachability from the remote computer depends on its network. The separate Streamable HTTP listener accepts authenticated MCP POST requests at `/mcp` only. It serves the seven board tools and has no operator API.
- `{"type":"boardConfig"}` returns the local board's `name`, `transport` and `server` with its executable path, arguments and port. Request it on demand for manual setup. It works before sign-in, is disabled in demo mode and leaves T3 settings unchanged.
- `remoteAccess` (`{"type":"remoteAccess","enabled":true|false}`) enables or disables the dedicated authenticated remote operator listener (default port `17402`), which serves `/api/v1/*` with `Authorization: Bearer <token>` and never mounts `/oauth/callback`. `{"type":"remoteRotate"}` rotates the server's remote bearer token immediately. Read `remoteAccess`, `remoteStatus` and `remoteUrl` on the overview; fetch the token on demand via `{"type":"settings"}`.
- `{"type":"settings"}` returns `t3Url` along with `remoteUrl`, `remoteToken`, `remoteBind` and `remotePort` for the local settings panel. Keep these out of public views and logs.
- `{"type":"retention","days":30}` sets `overview.doneDays` to 7, 30, 90 or 0 (off). The default is 30. A filtered Done card has an empty `inbox` and stays on the board. This setting is reversible and applies to all clients.
- `intake` accepts `title`, `brief` and optional `project` and `requestId` while connected to T3. The response contains the local `id` and `lane`. Only unassigned Backlog tasks can be submitted. Extra fields such as `target`, `agent` and `source` are rejected. See [sending work to Backlog](configuration.md#sending-work-to-backlog).
- `claim` takes the current local Backlog card's `id`, `version` and an `agent` display name. A successful claim moves it to Running. Concurrent or stale claims return 409.
- `create` optionally accepts `dependsOn`. Use `{"type":"dependencies","id":"…","version":"…","dependsOn":["…"]}` to replace the list on an unstarted local task. Pass an empty list to clear it. The server rejects cycles, duplicates, unknown tasks and more than 64 direct edges. An unresolved prerequisite blocks dispatch, claim and work updates.
- `acknowledge` takes `items`, an array of 1–100 unique `{id, version}` pairs from open **Done** notifications. A stale or ineligible selection rejects the entire batch. Success marks the selected runs Handled locally without sending a T3 settlement.
- `guide` replaces the shared instructions. `decision` appends a workspace or project decision.
- `create` accepts `project`, `title`, `brief`, `urgent` and optional `target`. For paid T3 work, set both `project` and `target` to the `name` of a destination with `target: true`. Add `"orchestrate": true` to create or reuse a project orchestrator. Omit the flag for a direct thread. Scratch requires direct dispatch. Omit `target` for a board-only task.
- `{ "type": "swarm", "enabled": false }` persists a pause. Set `enabled` to true to resume. The overview exposes `swarm`, `queued`, total `slots` and `hosts[].slots`. The scheduler uses only writable T3 destinations. A manual `dispatch` overrides automatic scheduling and can incur charges.
- `update` changes a local task and records the update. `reply` writes to the selected source. A local reply can explicitly notify its linked T3 thread.
- `answer` responds to a pending T3 question set. Include the card ID, version and an `answers` object keyed by question ID. Show each option’s `labels[i]` and `descriptions[i]`, then send its underlying `options[i]` value. Use an array for multiple selections. Free text is a string when `custom` is allowed. Honor `required`, `minimum` and the editable `initial` text. Set `decision` to true to save the chosen answers on the board.
- `report` requests recent assistant text. Reading a child result can mark it delivered in T3. Fetch a report only on user action.
- `{"type":"archive","id":"…","version":"…"}` archives a T3 thread on its originating environment via `t3_thread_organize`. The card must have `canSettle` and a thread ID, be outside Running, and have no reservation or pending or active children. A missing, stale or ineligible card returns 409. On success the card leaves the board. Demo mode removes it from memory only. Archive is unavailable through Board MCP.
- `settle` takes the card’s `id` and `version`. Use it to explicitly complete a local task in `Review` or settle an eligible non-orchestrator T3 thread with `canSettle` outside `Running`/`queued` (not waiting on a decision or `Blocked`, with no pending or active children). Persistent project orchestrators and pending `Question`, `T3 request` or `Blocked` items are rejected with 409. A direct T3 action calls `t3_thread_organize` on the originating environment. Completing a local task records `done` on the board and leaves the linked thread alone. Keep the item visible until success. Refresh on a conflict or an unconfirmed response.
- `{"type":"remove","id":"…","version":"…"}` removes a local task and its local inbox marks from the board. Only `kind: "local"` cards without an active launch reservation (`reserved: false`) can be removed; non-local cards, reserved launches and stale versions return 409. Linked T3 threads stay open in T3, and persistent project orchestrator links survive removing their launching task. Removed T3 `Tuneiform:` intake submissions and Board MCP `requestId` submissions are remembered as dismissed so later scans or retries neither recreate them nor resurface unmodified idle source threads. Removing a `done` task strips satisfied prerequisite edges from other local tasks (advancing their versions); removing an unfinished task keeps dependents blocked as missing prerequisites until updated. This command is not exposed through the Board MCP server.
- `mark` handles, snoozes for an hour or reopens an inbox item. It does not resolve the underlying T3 request.
- After displaying a nonempty latest page for an explicitly opened **Done** notification, send `mark` with `action: "view"` and the selected card’s `id` and `version`. This handles only an open Done item. A changed version returns 409. Leave the newer run open.

Refresh before handling a 409 conflict. For a timeout or server error, inspect the source before retrying a launch, answer or message. The operation may have completed. Use the terminal or Mac window for OAuth and never copy connection credentials into a frontend.

### Project folders

Use `hosts[].id` as the machine ID for both commands. Offer live, writable hosts with `canAddProject: true` while connected. Linked machines require `access: "full-access"`. Use `hosts[].windows` to choose the path format.

1. Send `{"type":"projectFolders","id":"<machine>","path":""}` on machine selection. The result contains `path`, `parent`, `options` (folder paths) and `browse`. When `browse` is true, an empty path opens the home directory. Repeat with a selected child or parent path to browse. Otherwise, the options are T3 project roots, tracked folders and their parent paths from the last scan. Allow manual entry even with no suggestions. See [local machine detection](configuration.md#project-folders).
2. On confirmation send `{"type":"addProject","id":"<machine>","path":"~/Projects/Atlas","create":false}`. Use an absolute path or `~/folder` on the destination. Set `create` to true only to create a missing directory. Tuneiform reuses a known project with the exact path on that machine, or calls `t3_project_create` with the folder name as the title. Use the returned `project.name` to preselect the draft destination. Submit a separate `create` command only when the user submits the task.

Either command can return a pending ticket. Poll with the original type, machine ID and ticket only, for example `{"type":"addProject","id":"<machine>","ticket":"<ticket>"}`. Check T3 Projects before retrying an unconfirmed registration.

### Provider and model selection

When the operator opens the picker, send `{"type":"models","id":"<destination name>","search":""}`. For a pending ticket, poll with `{"type":"models","id":"<same destination name>","ticket":"<ticket>"}`. The result includes `models` with `provider`, `instanceId`, `label`, `model` and optional `reasoning` (`id`, `values`, optional `defaultValue`) per choice. Group providers by `instanceId` because different accounts can share a display name. If `omitted` is positive, repeat the original request with a search term for more matches. Pass `"refresh":true` only for an explicit refresh.

To specify a model, include `"modelSelection":{"instanceId":"…","model":"…"}` in `create`, with an optional `"options":{"<reasoning.id>":"<value>"}` object when the chosen model declares `reasoning` options. Use an exact pair and option value offered on the selected machine. A stale or invalid selection can require reloading the picker. Omit the field for the T3 default or when reusing an orchestrator. Only a new direct thread or the first project orchestrator can accept an explicit choice.

### Thread titles, queues and linked reviews

Resolve a local task’s `linked` card before requesting thread operations. Keep queue messages and review details out of board polling. Load them only when someone opens the relevant panel.

Each command can return an immediate response or a pending `ticket`. Submit an action once. If given a ticket, poll the command endpoint with only `{"type":"queue","id":"<same thread card ID>","ticket":"<ticket>"}`, using the original command type (`queue`, `rename` or `review`). Tickets are scoped to connection, command and thread. They expire after 90 seconds and a bounded cache can evict older results sooner. After a conflict or timeout, inspect current state before retrying.

- `{"type":"rename","id":"…","version":"…","previousTitle":"Build","title":"Build for release"}` changes a thread with `canRename`. Echo the exact original thread title, including on a project orchestrator. The new title must fit on one line and contain visible text. T3 receives `t3_thread_update` on the thread’s own environment. Refresh the overview after `{"ok":true}` to get the new title and updated child labels. The linked task title stays unchanged.
- `{"type":"queue","id":"…","action":"list"}` returns a `revision` and queued items. Use `read` with a `queuedRunId` before editing. Send `edit` with `queuedRunId`, `revision`, `editRevision` and the new `text`. Reordering uses `reorder` with the current revision, item ID and `beforeRunId` or null to move last. `cancel` and `promote_to_steer` require `confirm: true`. The latter also requires the active `targetRunId`. Refresh the list after a write.
- `{"type":"review","id":"…","version":"…","url":"<linked PR URL>"}` requests the selected PR’s failures and unresolved comments. Inspect `error` and `partial` and offer the linked `source` when access is unavailable. Stage selected feedback in the owner’s reply composer and require an explicit send.

### Conversation requests

Send `{"type":"thread","id":"<card ID>","view":"messages"}` to the command endpoint on explicit selection. Use `activity` for the wider T3 timeline, or `board` to see a linked task’s own log. A response can be a page or a pending ticket. For a nonempty ticket, poll with `{"type":"thread","id":"<same card ID>","ticket":"<ticket>"}` until the ticket is empty. Check `error` before consuming results. Tickets are ephemeral and tied to the connection and card. The overview never contains the fetched T3 transcript.

Pages contain `items` in descending T3 position order, newest first, with author, text, time, optional media references and an item ID. The built-in readers reverse each page for display by default and open at the bottom. Pass `earlierPosition` as `beforePosition` to fetch the next older page. For a truncated item, request its `itemId` and set `textOffset` to its `nextTextOffset`. Reading a child result can mark it delivered.

Keep the original `time` and localize it on the display machine. Prefer `author` and optional `senderTitle` for the byline. `sourceThreadId` names the timeline that owns the message. `senderThreadId` identifies the authoring agent when known. The Catch up reader sets `forReport` on one earlier page to request up to 100 items instead of 20.

The latest page can include `secretPending: true` when T3 reports a waiting private card in the current run. Open the source link and leave secret entry to T3. Never send a secret through `message`, `reply` or `answer`. The same handoff applies to approvals and unsupported requests labeled **T3 request**.

The API keeps Markdown source in `text`. When `literal` is true, display the item as preformatted output, preserving whitespace. For other items, join any continuation text before rendering Markdown. Treat all output as untrusted text, strip terminal controls and leave embedded HTML and remote media inactive.

To message a writable T3 thread use `type: "message"`, its current thread card `id`, `version` and `text`. Resolve a local card’s `linked` ID first. This may start paid work. Poll the returned ticket for `delivery`. Never repeat the original send to poll for its result.

For a thread with `reply` and `attachments` enabled, POST to `/api/v1/attachment` with the same origin and Tuneiform headers and `Content-Type: application/octet-stream`. Send one UTF-8 JSON line with `id`, `version`, `fileName` and optional `text`, then LF and the unmodified file bytes. Use a basename without directories. Poll the receipt through the command endpoint. Only the client reads the selected file.
