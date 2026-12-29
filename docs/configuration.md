# Configuration and data handling

Press **c** in the terminal or choose **Connect T3** in the Mac window. No configuration file is required. You can copy [the example](../tuneiform.example.json) to `tuneiform.local.json` in the repository root and restart the server after changes. The local file is ignored by Git. For packaged installs set `TUNEIFORM_CONFIG` to an absolute path outside the install. Use separate data directories when running multiple independent instances.

| Variable | Meaning |
| --- | --- |
| `TUNEIFORM_CONFIG` | Path to a JSON configuration file. An explicitly supplied path must exist. |
| `TUNEIFORM_HOME` | Data directory, normally `~/.tuneiform` |
| `PORT` | Loopback port. Defaults are 7400 for live work and 7402 for the isolated demo. Use the same port for the server, TUI and board MCP tools. |
| `BLOOD` | Optional path to the Blood compiler for the terminal launcher |

The `t3` object accepts `refreshSeconds` from 5 to 600 and `includeSettled` as a boolean. A shorter interval or a large history increases MCP traffic. T3 permissions determine whether a thread can be read, messaged or launched. Tuneiform can display only the resources returned by the selected server and its links.

## Scheduling

Tuneiform calls `t3_environment_read` and `t3_environment_links` for machine load and access. It reads projects and threads through the same T3 MCP connection. The service inventory shows configured MCP servers, without probing them. There is no dependency on SSH or a machine list.

For each writable environment the scheduler estimates one slot per idle logical core and per available GB of memory, taking the lower number. It limits concurrency by the number of cores less running, starting, preparing and queued T3 threads, including subagents. It deducts local launches that T3 has yet to list. A missing sample, a sample older than 30 seconds, failed project or thread discovery, or severe resource pressure suspends automatic launches on that machine. These estimates are scheduling hints. They cannot reserve system resources.

The default five-second poll and changes to the board trigger scheduling. Only unblocked, open, local tasks with an explicit T3 target can run. A task stays with its selected project and environment. Automatic dispatch starts enabled. Pause it with **w** then **y**. Manual dispatch can still launch an eligible task while paused. Launches can incur provider charges.

Tuneiform reserves each task in SQLite before asking `t3_thread_launch` for a worktree with the task ID as its client request ID. Use Git projects that support T3 worktrees. A launch error sends the task to Waiting for operator inspection. After checking T3, use **v** to change an unlinked task back to `open` if appropriate. Tasks are never relaunched merely because their thread finished.

## Agent access

Register the extracted launcher as a stdio MCP server with T3 on the same machine. Keep the Tuneiform backend running. For clients accepting an `mcpServers` object, use the absolute path to your own launcher.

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

On Windows use the bundled `runtime/node.exe` as the command and the absolute path to `scripts/launch.mjs` followed by `--mcp` as arguments. For a checkout, use `node` with the absolute path to `src/agent.ts`. The stdio server connects to Tuneiform on loopback. A remote environment needs its own authorized path to the same board. Keep the local HTTP API off the public network.

- `tasks_list` lists local tasks and stages.
- `task_show` returns the task history, workspace instructions and applicable decisions.
- `task_update` accepts progress, questions, blockers and review requests. Decisions and closure stay with the operator.

## Storage

- `connection.json` contains the selected endpoint, OAuth client registration and tokens. Treat it as a credential. New files use mode 0600 on Unix. Changing the callback port can require a fresh sign-in.
- `board.sqlite` stores local tasks, their updates, decisions, instructions and inbox marks. The directory is private by default on Unix. The database contains plaintext. Keep it out of source control and back it up with the service stopped.
- Discovery results and up to one hour of telemetry live in server memory. Individual agent reports are fetched on demand. A decision or handoff you choose to save can include information from a thread.
- Programs on this computer can start T3 work. Keep the loopback server on a trusted host. Origin checks protect browser writes. They do not authenticate local programs. Run isolated demo mode to explore without loading your connections.

## Optional external taskboard

To import tasks from an existing compatible board, add the following section to the local JSON configuration.

```json
{
  "taskboard": { "url": "https://board.example.org" }
}
```

Tuneiform reads `/data.json` and listens for commit notifications on `/events`. The expected task schema is in [taskboard.ts](../src/server/taskboard.ts). Add an `operator` string to this object only if you intend to send explicit replies through the board's `task_say` tool on `/mcp`. This adapter assumes the board is reachable from your private network and accepts that identity. Use a trusted transport. The built-in board works independently.
