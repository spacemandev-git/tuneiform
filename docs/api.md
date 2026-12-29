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

| Card field | Meaning |
| --- | --- |
| `machine` | Host ID, or an empty string for unassigned work |
| `project` | Project key matching `projects[].name`. Use `group` as a display label. |
| `kind` | `thread`, `local` or `external` |
| `parent` | Parent card ID for a child thread, including its environment |
| `parentTitle` · `forked` | Label for the parent and whether this relationship is a fork. A thread with a parent that is not a fork is a subagent. |
| `children` · `activeChildren` | Total visible subagents and those still working or waiting |
| `covered` | The board shows the linked direct task as the work card. Keep the T3 row for thread actions and relationships. |
| `linked` | T3 thread card ID for a dispatched local task |
| `lane` | Backlog, Queued, Running, Waiting, Review or Done. Untargeted open tasks appear in Backlog. Collapsing a stage is local to a client. |
| `inbox` | Open, Snoozed, Handled or an empty string. `reason` explains why an item needs attention. |
| `age` | Minutes since the last change |
| `link` | Source link for opening a T3 thread or external task, or an empty string |
| `version` | Opaque revision to echo on writes |
| `itemCount` · `runId` | Number of T3 timeline items and latest run ID on a thread. Either can change while the stage stays the same. |
| `settled` | T3 has settled the thread. Settled results contribute to history and stay out of active project browsing. |

A parent, linked thread or host can be absent from a snapshot. Keep the item visible even when the other end of the relationship is offline or filtered. Count running thread cards to avoid counting both the local task and the agent it launched.

Use `inbox` to decide which cards need attention. A T3 thread can have `status: "waiting"` while a command or monitor runs. The board keeps that card in Running unless T3 also reports a pending operator request. An interrupted run has the reason `Interrupted` with an empty inbox.

Host CPU and memory are percentages. Optional `hosts[].telemetry` carries the original `cpuUsedPercent`, `memoryTotalGb`, `memoryAvailableGb` and `diskFreeGb` values for aggregation. Compute core usage per live host as `cores × cpuUsedPercent / 100` before summing. For RAM subtract available from total on each live host. Missing measurements are -1. History rows contain `[ageIn15SecondBuckets, cpuPercent, memoryPercent]` for the past hour. Notes begin with the current instructions, followed by decisions, newest first.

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
- `claim` takes the current local Backlog card's `id`, `version` and an `agent` display name. A successful claim moves it to Running. Concurrent or stale claims return 409.
- `guide` replaces the shared instructions. `decision` appends a workspace or project decision.
- `create` accepts `project`, `title`, `brief`, `urgent` and optional `target`. Supplying the `name` of an `overview.projects` entry with `target: true` queues paid T3 work. Add `"orchestrate": true` to reuse the project's orchestrator, the default choice in both interfaces. Omitting the flag preserves direct dispatch for existing API clients. Omit `target` for a board-only task. A T3 thread card with `orchestrator: true` is a project orchestrator. Local tasks routed through it have `orchestrated: true`.
- `{ "type": "swarm", "enabled": false }` persists a pause. Set `enabled` to true to resume. The overview exposes `swarm`, `queued`, total `slots` and `hosts[].slots`. The scheduler uses only writable T3 projects. A manual `dispatch` overrides automatic scheduling and can incur charges.
- `update` changes a local task and records the update. `reply` writes to the selected source. A local reply can explicitly notify its linked T3 thread.
- `answer` responds to a supported pending T3 question. `report` requests recent assistant text. Reading a child result can mark it delivered in T3. Fetch a report only on user action.
- `mark` handles, snoozes for an hour or reopens an inbox item. It does not resolve the underlying T3 request.

Refresh before handling a 409 conflict. For a timeout or server error, inspect the source before retrying a launch, answer or message. The operation may have completed. Use the terminal or Mac window for OAuth and never copy connection credentials into a frontend.

### Conversation requests

Send `{"type":"thread","id":"<card ID>","view":"messages"}` to the command endpoint on explicit selection. Use `activity` for the wider T3 timeline, or `board` to see a linked task’s own log. A response can be a page or a pending ticket. For a nonempty ticket, poll with `{"type":"thread","id":"<same card ID>","ticket":"<ticket>"}` until the ticket is empty. Check `error` before consuming results. Tickets are ephemeral and tied to the connection and card. The overview never contains the fetched T3 transcript.

Pages contain `items` in descending T3 position order, newest first, with author, text, time, optional media references and an item ID. Pass `earlierPosition` as `beforePosition` to fetch the next older page. For a truncated item, request its `itemId` and set `textOffset` to its `nextTextOffset`. Reading a child result can mark it delivered.

The API keeps Markdown source in `text`. When `literal` is true, display the item as preformatted output, preserving whitespace. For other items, join any continuation text before rendering Markdown. Treat all output as untrusted text, strip terminal controls and leave embedded HTML and remote media inactive.

To message a writable T3 thread use `type: "message"`, its current thread card `id`, `version` and `text`. Resolve a local card’s `linked` ID first. This may start paid work. Poll the returned ticket for `delivery`. Never repeat the original send to poll for its result.

For a thread with `reply` and `attachments` enabled, POST to `/api/v1/attachment` with the same origin and Tuneiform headers and `Content-Type: application/octet-stream`. Send one UTF-8 JSON line with `id`, `version`, `fileName` and optional `text`, then LF and the unmodified file bytes. Use a basename without directories. Poll the receipt through the command endpoint. Only the client reads the selected file.
