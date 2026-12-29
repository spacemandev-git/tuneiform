# Building another Tuneiform client

The local server owns connections, task identity, instructions and mutations. The live origin is normally `http://127.0.0.1:7400`. Start `./tuneiform --server --demo` for a separate demo API on `http://127.0.0.1:7402`. Both use the same paths. Use it to develop a visualization without sending work to T3.

## Reading state

| GET endpoint | Response |
| --- | --- |
| `/api/v1/overview` | Compact snapshot for polling. Contains projects, cards, hosts, services, notes and connection status. |
| `/api/v1/state` | Full snapshot of every machine, its history and the board |
| `/api/v1/board` | Only the board, including its workspace, targets, inbox marks, tasks and T3 status |
| `/api/v1/events` | Server-sent events. Each connection begins with a full snapshot. |

### Building a scene

Start with `overview`. Use each host ID as a machine and each card ID as a work item. Display names can repeat. The following joins are stable across refreshes.

| Card field | Meaning |
| --- | --- |
| `machine` | Host ID, or an empty string for unassigned work |
| `project` | Project key matching `projects[].name`. Use `group` as a display label. |
| `kind` | `thread`, `local` or `external` |
| `parent` | Parent card ID for a child thread, including its environment |
| `linked` | T3 thread card ID for a dispatched local task |
| `lane` | Queued, Running, Waiting, Review or Done |
| `inbox` | Open, Snoozed, Handled or an empty string. `reason` explains why an item needs attention. |
| `age` | Minutes since the last change |
| `link` | Source link for opening a T3 thread or external task, or an empty string |
| `version` | Opaque revision to echo on writes |

A parent, linked thread or host can be absent from a snapshot. Keep the item visible even when the other end of the relationship is offline or filtered. Count running thread cards to avoid counting both the local task and the agent it launched.

Host CPU and memory are percentages. Missing measurements are -1. History rows contain `[ageIn15SecondBuckets, cpuPercent, memoryPercent]` for the past hour. Notes begin with the current instructions, followed by decisions, newest first.

### Live updates

Use a native SSE client such as Node.js EventSource for the full stream. The HTTP service accepts loopback clients and disallows browser cross-origin access. The [event types](../src/lib/types.ts) describe the complete payload. Replace the entire model on `snapshot`, replace just the board on `board`, and merge machine metadata on `update`. Keep the previous sample if the event omits it. Append the optional history point and discard samples older than one hour. Ignore `ping` heartbeats. Reconnecting yields a fresh snapshot.

```js
const feed = new EventSource('http://127.0.0.1:7402/api/v1/events');
feed.onmessage = ({ data }) => {
  const event = JSON.parse(data);
  if (event.type === 'snapshot' || event.type === 'board') {
    console.table(event.board.inbox.filter(item => item.state === 'Open'));
  }
};
```

## Commands

Send JSON to `POST /api/v1/command`. Browsers must use the same origin. Native clients also supply `Origin` matching the loopback server. Requests require `Content-Type: application/json` and `X-Tuneiform: 1`. The [command schema](../src/lib/commands.ts) defines the body. Use a card's current ID and version for task-specific commands.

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

- `guide` replaces the shared instructions. `decision` appends a workspace or project decision.
- `create` accepts `project`, `title`, `brief`, `urgent` and optional `target`. Supplying an ID from `board.workspace.targets` queues paid T3 work. Omit `target` for a board-only task.
- `{ "type": "swarm", "enabled": false }` persists a pause. Set `enabled` to true to resume. The overview exposes `swarm`, `queued`, total `slots` and `hosts[].slots`. The scheduler uses only writable T3 projects. A manual `dispatch` overrides automatic scheduling and can incur charges.
- `update` changes a local task and records the update. `reply` writes to the selected source. A local reply can explicitly notify its linked T3 thread.
- `answer` responds to a supported pending T3 question. `report` requests recent assistant text. Reading a child result can mark it delivered in T3. Fetch a report only on user action.
- `mark` handles, snoozes for an hour or reopens an inbox item. It does not resolve the underlying T3 request.

Refresh before handling a 409 conflict. For a timeout or 502, inspect the source before retrying a launch, answer or message. The operation may have completed. Use the terminal or Mac window for OAuth and never copy connection credentials into a frontend.
