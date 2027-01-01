# <img src="docs/tuneiform.svg" width="40" align="absmiddle" alt=""> Tuneiform

A terminal and native macOS control board for [T3 Code](https://github.com/pingdotgg/t3code) swarms. Follow each task and subagent on a Kanban board across projects and machines. Open a card to read its thread, answer questions in one inbox, and send queued work to available compute through T3.

[Install](#install) · [Connect T3](#connect-t3-code) · [Subagents](#run-a-swarm) · [Swarm map](#swarm-map) · [Threads](#work-inside-a-card) · [Mac app](#native-macos-window) · [Controls](#keyboard-controls) · [Contributing](#contributing)

![Live board with agents and queued work on the left, running tasks in the center, and free capacity on the right](docs/mac-live.png)

[Watch the five-second Live demo](docs/swarm-demo.mp4) to see tasks move from the queue to active work and completion. The video and screenshots use simulated projects. Run `./tuneiform --demo` to explore them without a T3 account.

**New in v0.21** · New **Machines** board view (`Kanban | Machines | Swarm`) with per-host columns, live slots, CPU/RAM/GPU telemetry, and active cards/subagents grouped directly under their host; up to **5 GiB** chunked HTTP byte-range video streaming (configurable `media.maxServeVideoBytes` up to 10 GiB) on a dedicated non-blocking cancellable background worker with 1-byte `ETag` cache revalidation and concurrent-safe caching; authenticated remote streaming for linked documents (`.md`, `.txt`, `.pdf`, `.json`, `.yaml`, `.csv`, etc.) across POSIX and Windows with canonical symlink and secret-path hardening; read-only composer guards on `Done`, settled, and unlinked cards with direct `"Go to thread"` / `"Go to parent"` buttons; routine subagent finishes kept out of Inbox with unlinked MCP question routing fixed; and `"Quiet"` renamed to `"Idle"` in `Review` with active-run protection and linked-thread context.

## Install

Download a [release](https://github.com/spacemandev-git/tuneiform/releases/latest) and extract the archive for your machine. The terminal, native Mac window, T3 MCP client, scheduler, SQLite storage and board tools are written in [Blood](https://github.com/anomalyco/blood). Each executable runs on its own. No language runtime or package manager is required.

| Platform | Download | Try the isolated demo from the extracted folder |
| --- | --- | --- |
| macOS 15+ on Apple Silicon | [macOS arm64](https://github.com/spacemandev-git/tuneiform/releases/download/v0.21/tuneiform-v0.21-macos-arm64.tar.gz) | `./tuneiform --demo` or `open Tuneiform.app --args --demo` |
| Linux on Intel or AMD | [Linux x64](https://github.com/spacemandev-git/tuneiform/releases/download/v0.21/tuneiform-v0.21-linux-x64.tar.gz) | `./tuneiform --demo` |
| Linux on Arm | [Linux arm64](https://github.com/spacemandev-git/tuneiform/releases/download/v0.21/tuneiform-v0.21-linux-arm64.tar.gz) | `./tuneiform --demo` |
| Windows on Intel or AMD | [Windows x64](https://github.com/spacemandev-git/tuneiform/releases/download/v0.21/tuneiform-v0.21-windows-x64.zip) | `.\tuneiform.exe --demo` in PowerShell |

Linux downloads require glibc 2.34 or newer, available on Debian 12 and Ubuntu 22.04 or later. Windows support is experimental.

macOS builds (`Tuneiform.app` and `tuneiform`) are signed with a Developer ID certificate and notarized by Apple, while Linux and Windows builds are unsigned. Compare the archive's SHA-256 digest with [SHA256SUMS.txt](https://github.com/spacemandev-git/tuneiform/releases/download/v0.21/SHA256SUMS.txt) before installing. Use `shasum -a 256` on macOS, `sha256sum` on Linux or `Get-FileHash` in PowerShell.

## Connect T3 Code

1. Run `./tuneiform` on macOS or Linux, or `.\tuneiform.exe` on Windows. You can also open **Tuneiform.app** on macOS.
2. In T3 Code, copy the MCP URL from **Settings → Sharing & access**. On a headless host, use `t3 mcp url`. See [T3's external client guide](https://github.com/pingdotgg/t3code/blob/main/docs/user/outside-agents.md).
3. Press **c** or click **Connect T3**, paste the URL and continue.
4. Choose **Connect only** (**n**), **Local tools** (**y**) for all projects on this T3 server, or **Local + fleet** (**f**) to include linked computers. The local tools require T3 on the same computer as Tuneiform. Finish authorization in your browser if prompted.
5. Open **Services → Board MCP** to see the local server command, argument and port. Choose **Copy JSON** for manual setup. To register automatically, choose **Set up board tools** in Services. See [agent access](docs/configuration.md#agent-access) for permissions and remote setups.
6. Open **Fleet** to see linked environments. On the board, click **All projects** on Mac or press **p** in the terminal to browse projects with active threads.

A fresh workspace has no machines, projects or credentials. Tuneiform discovers them through your T3 server, subject to its access rules. The demo uses synthetic data in memory and never connects to your T3 account.

**Upgrading to v0.21?** Close both interfaces and stop any separate `tuneiform --server` before starting the new version. Restart a standalone server first if you use one. Keep the same data directory and port to reuse your sign-in and board.

**Automatic updates** are available in packaged builds that include the updater. The original v0.13 downloads need one manual upgrade. For a new install, extract the archive. The `.ota` and `-macos-arm64-app.zip` files are for the updater.

The terminal and Mac window each check the [latest stable release](https://github.com/spacemandev-git/tuneiform/releases/latest) on launch and every six hours. Each updates its own installation. **Settings** shows the result. Restart the updated interface to use it. Restart any standalone server separately. The updater checks the file size and SHA-256 digest from GitHub, then runs the staged executable with `--version` before replacing the installed copy. On macOS, `Tuneiform.app` updates download `-macos-arm64-app.zip` and replace the entire signed bundle after verifying its SHA-256 digest and Developer ID signature. Existing v0.16 or earlier `Tuneiform.app` installations require a one-time manual install of `Tuneiform.app` from the macOS archive to switch to the signed app; automatic updates afterward replace the whole signed app bundle. It requires a writable installation folder.

Run `./tuneiform --check-updates` to check without installing or `./tuneiform --update` to install now. Use `.\tuneiform.exe` in PowerShell. Set `TUNEIFORM_AUTO_UPDATE=0` to disable background checks. Demo mode, standalone servers, MCP tools and development builds skip automatic checks.

During initial discovery, **Syncing T3** shows the number of threads loaded so far. The board appears when the fleet scan finishes. Subsequent updates run in the background. **T3 error** means the upstream refresh failed and Tuneiform is retrying. **Local offline** means the interface has repeatedly failed to reach the local server.

### Receive tasks from linked computers

To give agents on linked computers the same board, open **Settings → Fleet access → Share with fleet**. In the terminal press **,**, **f**, then **e**. Tuneiform uses Tailscale Serve by default and registers its six board tools on reachable full-access T3 links, including new links as they appear. The other computers need access to the private HTTPS endpoint. Only the board computer needs Tuneiform.

Keep Tuneiform running. Check each computer in **Fleet access** and open a new T3 session there. Ask the agent to use `tuneiform` to submit a Backlog task, check for decisions or report progress. See [fleet access](docs/configuration.md#fleet-access) for credentials, private HTTPS setup and revocation.

Even with sharing off, you can send a task through T3. On the sending computer, create an **empty** T3 thread titled `Tuneiform: Check the release notes`. Leave it idle. The next sync adds **Check the release notes** to **Backlog** with the sender’s name. Ordinary chats stay separate.

Agents with access to this board’s MCP tools can send a longer brief with `task_create`. Both routes leave the task unassigned for pickup, even with automatic dispatch enabled. An existing agent can use `task_claim` to take it. See [sending work to Backlog](docs/configuration.md#sending-work-to-backlog) for examples and retry behavior.

## Run a swarm

![Terminal board with four demo machines, queued tasks, active subagents and collapsed Done](docs/terminal.png)

Click **Kanban**, **Machines** or **Swarm** on the board, or press **Shift+V** to cycle through them. Switching views keeps your project and search. Each view remembers its own Done setting.

**Main agents** and **Orchestrators** have tinted cards in Kanban, Machines, the Swarm map, Inbox, Jump and the agent family view. On Kanban, Machines and the map they also have pixel portraits. An orchestrator is the main agent Tuneiform reuses for new project tasks. Both can delegate work. Subagents have neutral backgrounds. Forks and tasks have their own labels.

Click **All work** or press **g** to cycle through **All work**, **Subagents**, **Tasks** and **Top level**. Top level hides delegated cards while keeping their counts and pending decisions on their parent. Open the count to see the family. The filter leaves the inbox and scheduling unchanged.

On Board, Inbox and Workspace, the project filter lists projects with queued, running, waiting or review threads, including subagents. **All projects** keeps standalone tasks and recent results visible. When the last active thread finishes, the filter returns to **All projects** once you leave the card or finish editing.

In **Kanban**, click a stage heading to fold or expand it. The count stays visible. **Done** starts folded. In the terminal, use **1** through **6** in stage order, or **a** for Done.

| Stage | Work shown |
| --- | --- |
| Backlog | Unassigned board-only and imported tasks awaiting pickup |
| Queued | Tasks waiting for dispatch or launch and threads queued in T3 |
| Running | Work in progress, including parents waiting on active subagents |
| Waiting | Operator questions and blockers |
| Review | Results ready for inspection |
| Done | Finished work, including recent settled subagents |

![Subagents filter showing four running cards across projects and one completed card, with the Atlas benchmark selected](docs/subagents.png)

In the demo, open **Benchmark index writes under load** and choose **Parent** or press **u** to reach the Atlas project orchestrator. Press **F** to see the family, including siblings and outstanding questions. This uses the board snapshot and leaves each child’s transcript unread. When a child is read-only, **Message parent** lets you review the recipient and draft a message for its writable parent.

Use **Jump** or **⌘K** on Mac, or **J** or **Ctrl+K** in the terminal, to find a project, task, agent or machine. Matches keep their order while you type, even if the board refreshes.

Cards move with T3 status and agent reports. The default scan includes settled subagents from the last 24 hours. Other settled threads and archived threads stay hidden. [Configuration](docs/configuration.md) explains how to include older history.

**Automatic dispatch is on by default. Creating a task on a writable T3 machine can start paid work immediately, including with No project.** Press **w**, then **y** to pause or resume. Pausing keeps existing threads running. Choose **Workspace** for a local task.

- Press **n** or click **New task** and start typing. The workspace and model controls sit above the draft. Changing them keeps your text. The first nonempty line becomes the card title. Use **Add title** or **Ctrl+T** in the terminal to set a custom title, then apply it with **Enter**.
- Open the workspace dropdown or press **Ctrl+P** in the terminal. Type a project or machine name to narrow the list. Use **↑** and **↓** to highlight a match, then press **Enter** to select it. **Esc** closes the list without changing the destination.
- To register a folder in T3, choose **+ Add folder** in the workspace menu or the Mac board’s project menu. In the terminal, press **Ctrl+F** on the board or in the workspace picker. Choose a computer, browse locally or enter a path on that computer, then choose **Add project**. Tuneiform selects the [new project](docs/configuration.md#project-folders) in your draft. Only **Submit** creates a task.
- Choose **No project · machine name** to start a direct thread in a fresh T3 Scratch folder. This works even on a machine with no Git projects when T3 supports Scratch. Destinations marked **Board only** keep tasks local.
- **Project orchestrator** is the default for a writable T3 project. The first dispatch creates one persistent thread. Later tasks go to the same thread, even after a restart. Each task asks the orchestrator to delegate independent work through T3, verify it and report back on its own board card. Actual delegation depends on the agent and its T3 permissions.
- Click **Orchestrator ⇄** or press **Ctrl+O** in the terminal to switch to **Direct** for a dedicated thread in a new Git worktree. The picker includes writable projects even before their first thread.
- Open **Provider & model** with a click, **⌘B** on Mac or **Ctrl+B** in the terminal. Choose a connected account, then a model. Search by account or model name, or keep **T3 default**. Opening the picker loads the machine’s model list and shows the default provider and model when known. The first orchestrator can use your selection. If a project already has an orchestrator, **Current agent** keeps using it. Picking another model switches this task to a new direct thread.
- The brief accepts up to 8,000 bytes. Every multiline field opens at three lines, wraps and grows to six, then scrolls vertically. Use **Shift+Return** on Mac or **Ctrl+N** in the terminal for a new line. Only the automatic title is shortened to the 160-byte card limit. The full brief goes to the agent.
- Choose **Prerequisites** or press **Ctrl+G** while entering the brief to wait for selected local tasks to reach Done. To change the list later, open the unstarted task and choose **Prerequisites** or press **D**. Click a waiting reason or press **W** to inspect the blocker.
- Choose **Submit** or press **Enter** in the brief. **Task saved** confirms that Tuneiform recorded the card on the board. The card shows the reason for any wait. **T3 accepted** or **Queued in T3** means T3 returned a thread ID. If a save is unconfirmed, check the board before retrying to avoid starting duplicate work.
- By default, Tuneiform waits five seconds between completed fleet scans and the next poll. When a slot opens, it offers queued work to that project's T3 environment. Urgent work goes first, then the oldest tasks. Projects with the same title on different machines stay distinct.
- T3 enforces permissions. The queue uses CPU and memory availability without a token budget. [Scheduling details](docs/configuration.md#scheduling) explain how slots are estimated. The demo never dispatches.
- If a thread finishes without an explicit completion report, its linked task goes to **Review**. Failures and uncertain launches go to **Waiting**. Check T3 before requeuing an uncertain launch. Operators resolve decisions and can reopen, drop or remove local tasks from the board; removing a task leaves any linked T3 thread open in T3.

| New task in the terminal | New task on macOS |
| --- | --- |
| ![Terminal task editor with workspace and model above the draft](docs/new-task.png) | ![Native task editor with a focused two-line brief](docs/mac-new-task.png) |

<details>
<summary>Choose a provider and model for a new Scratch thread</summary>

| Connected accounts on the chosen machine | Models for the selected account |
| --- | --- |
| ![Provider picker showing two separate Codex accounts](docs/mac-providers.png) | ![Models for the selected Codex account](docs/mac-models.png) |

</details>

To keep dispatch running with both interfaces closed, start `./tuneiform --server` or `.\tuneiform.exe --server` in a separate session first. Both interfaces reuse it. When an interface starts its own server, quitting that interface stops the server, polling and dispatch. Other clients using the same port then need to reconnect. A crash or force quit also releases the server. T3 continues any work it already accepted.

### Swarm map

Choose **Swarm** on the board or press **⌘G** on Mac or **G** in the terminal. The map follows T3 delegation links across machines. In the demo, follow **Atlas** → **Benchmark index writes under load** → **Backfill historical embeddings**. A **Helper** is a thread delegated by another subagent. The map follows further generations as long as T3 reports their parent links.

![Mac Swarm map with the Atlas orchestrator connected to a benchmark subagent and its backfill helper](docs/mac-swarm-map.png)

- Click a node or press **Enter** to open its thread. Use **↑** and **↓** to move through the visible threads. **→** expands a branch or moves to its first child. **←** collapses it or moves to its parent.
- Click a branch count on Mac or a disclosure arrow in the terminal to fold or expand that branch. Search temporarily reveals the path to each match. Try searching for **helper** to see nested delegates and their parents. Clearing the search restores your collapsed branches.
- **Show Done** or **a** in the terminal includes completed threads in the current snapshot. By default, completed threads stay visible only when they have a pending decision or lead to visible descendants.

The map reads the board snapshot without opening transcripts. A thread with a missing parent appears separately. Forks stay independent. Provider-internal helpers without their own T3 threads are invisible to Tuneiform.

<details>
<summary>Swarm map in the terminal</summary>

![Terminal Swarm map with the helper selected under Atlas](docs/swarm-map.png)

</details>

### Machines view

Choose **Machines** or press **⌘L** on Mac or **L** in the terminal to view active work grouped by physical machine alongside each host's slot usage and CPU, RAM, and GPU telemetry. Remote subagents appear directly under the machine where they execute with a `↳ of <parent>` breadcrumb. **Done** starts hidden; choose **Show Done** or press **a** to include completed tasks.

![Terminal Machines view grouping tasks by host with slot and resource telemetry](docs/live.png)

### Work inside a card

![Orbit thread in the terminal with a formatted recommendation for retaining logs and summaries](docs/reader.png)

Click a card on the board or in the inbox. In the terminal you can also select it with the arrows and press **Enter**. Use **Esc** to return to the same view.

- **Rename** changes a writable thread’s title in T3 without starting a turn. On Mac, click **Rename** beside the title. In the terminal, press **N**, then **Ctrl+U** to clear the current title. Press **Enter** to save or **Esc** to cancel. A linked task keeps its own name. Renaming the project orchestrator keeps its routing intact. Demo changes last until you close the demo.
- **Next in this thread** (**Q**) loads messages already queued in T3. In the terminal use **e** to edit, **u** or **d** to reorder, **x** to cancel and **s** to steer the active turn. Use **r** to refresh. Queued messages are separate from the board’s Queued tasks. This control requires T3’s queue tool. Try it on the Atlas orchestrator in the demo.
- **PR review** (**V**) loads failing checks and unresolved comments on a linked pull request. Select items with **Space**, preview with **Enter**, then press **e** to put the feedback in the reply editor. Sending it is a separate action that can start paid work. If T3 requires a thread context or lacks review access, open the linked PR at its source. Try **Verify the new session refresh flow** in the demo.

Both readers format Markdown in messages, task logs and **Catch up**. Click a link by its label. Unnamed web links show the host, and local documents show the filename. Text documents open in an editor on Mac. PDFs on Mac and supported documents on Windows open in the file manager. Linux opens the containing folder. Local files must be on the machine running the reader. Rendering a message never opens a link. The Mac app loads attached and linked images to show them inline, from local paths, HTTPS or this machine’s own servers. The terminal only loads an image when you choose to view it. Command and tool output stays in a monospaced block with its original indentation.

Drag to highlight text. On Mac, select within one message or summary section and press **⌘C**. In the terminal, drag across visible rows, then press **y** or **Ctrl+C** to copy using OSC 52. Your terminal must allow clipboard writes. Press **Esc** to clear the selection.

Threads open **Oldest first**, with the latest message at the bottom. Click the order button on Mac or press **s** in the terminal to switch to **Newest first**. The setting applies to other cards until you quit. Direction arrows show which way leads to older messages. Click the edge controls or use **Home** and **End** in the terminal to jump within the page. **First** and **Latest** identify the ends of the thread. The live view follows incoming messages until you scroll away.

Timestamps use the reader’s local time zone. Your own messages are inset with **You** on the right. Tuneiform labels subagents and parent agents using T3 sender metadata. If an agent can’t be identified by name, its message still has an agent label when T3 supplies the role.

Use **Older**, **Newer** and **More text** to read beyond a single T3 response. Older pages stay in place. Use **Latest** or **0** to return to the live page. **Activity** includes the tool and command details T3 exposes. Reading a child agent's final result can mark it delivered in T3.

**Catch up** puts pending questions first and lists up to five reported accomplishments. **Latest reply asks** highlights possible questions in the most recent agent reply. The summary uses local text matching, so it can miss results. It checks the latest page and, when needed, up to 100 earlier messages. **Recent accomplishments** indicates that the history may be incomplete. Catch up does not start a model turn.

**Reply** sends to the selected thread and can start paid work. For a linked local card, switch to **Task log** to see its brief, updates and board decisions. An unlinked task opens its board history. Read-only cards retain the actions allowed by their source.

Replies, workspace instructions and decisions grow as you type or paste. The input shows up to six lines, fewer in a short window. For longer drafts, scroll inside the box or drag the scrollbar on Mac. In the terminal, use **↑** and **↓** to scroll the draft. **Shift+Return** on Mac or **Ctrl+N** in the terminal inserts a line break. **Enter** submits.

![A multiline reply with its own scrollbar in a compact Mac window](docs/mac-draft.png)

### Images and video

In a writable thread on the directly connected T3 server, choose **+ Attach** or press **p**. Paste the file path, confirm it, add an optional caption and send. Images can be PNG, JPEG, GIF or WebP up to 10 MiB. Videos can be MP4, M4V, MOV, WebM or MKV up to 50 MiB. T3 accepts videos as files. Provider support for interpreting them varies.

On Mac, the attached image appears above the reply box. **Remove** detaches it and keeps your caption. Images in messages appear below the text. Click one to open it larger, and again to close it.

Use **View image** or **Play video** to inspect media on the current page. Image previews are inline in both interfaces. Local videos open in your system player and web links open in your browser. Local paths must exist on this machine. If MCP history only supplies a `t3-context://` reference or omits the attachment, Tuneiform has no file to preview. Choose **Open in T3** to view the original or attach files on a linked machine.

### Operator inbox

![Demo inbox with the log retention question selected alongside blocked work and review requests](docs/inbox.png)

The inbox collects completed runs, questions, blocked tasks, failures, reviews and work quiet for two hours. A thread waiting on a command, monitor or subagent stays in **Running**. An interrupted run is labeled **Interrupted** and stays out of the inbox.

Filter by **All**, **Needs you**, **Failed** or **Done**. **Handle done** (**A**) previews the number of open completions in the filtered view. Confirm to acknowledge up to 100 at once in Tuneiform. This leaves T3 threads open. If a selected run changed, the whole batch stays untouched.

**Done** appears in the inbox even when the Done stage is collapsed. Opening the thread moves that completion to **Handled** once its messages load. A new completed run brings it back. Tuneiform skips settled or snoozed completions and avoids duplicating a linked review. T3’s MCP server omits the time you last viewed a thread, so Tuneiform tracks this locally. A thread already read in T3 can appear once in Tuneiform.

Click **✓ Clear** or press **x** on an inbox row to mark the notification **Handled** locally without closing the task or settling the T3 thread. **Snooze** (**z**) hides it for an hour. Use **Complete task** (for local tasks in Review) or **Settle thread** (for finished or failed non-orchestrator T3 threads) from the thread header, right-click menu or **d** on the board/reader when you want to close work explicitly. The item stays visible if T3 does not confirm settlement. Persistent project orchestrators are never settled from Tuneiform. Use **o** for the source.

### Answer a question

![Question card in the Mac app with two retry options and a custom answer](docs/mac-question.png)

Open a question on Mac or press **e** in the terminal. Click choices, use **Space** or press **1** through **9**. A question can allow several choices or a custom reply. Use **Next** for each question, then **Submit & record** to send the answers to T3 and save them as a project decision. In the terminal, **Enter** advances or submits. Try the retry policy question in **Demo** to practice without sending anything.

For approvals and private requests, choose **Open in T3**. Paste secrets only in T3’s private card. Its MCP question API cannot submit a secret to that card. Ordinary answers and board decisions can appear in later task instructions.

### Fleet

![Terminal Fleet showing free CPU, RAM, disk and open slots on four simulated hosts](docs/fleet.png)

**Fleet** shows free CPU, RAM and disk as percentages and as free / total amounts. The summary combines online machines. For example, a machine with eight cores at 25% utilization contributes six free cores. **Open slots** estimates how many more threads the scheduler could start given memory, running work and access limits.

Kanban shows the same free percentages in a compact form, while Machines displays per-host slots and CPU, RAM, and GPU utilization above each machine's tasks. If T3 reports only free disk space, the board shows free GB and Fleet marks the missing total and percentage with a dash. See [disk totals](docs/configuration.md#fleet-capacity) for older T3 servers.

To expose GPU metrics (utilization, VRAM, temperature, power and active GPU processes) and disk volume capacities (total, used and free space) from Linux, macOS or Windows machines, run `tuneiform --probe` on each host. The lightweight read-only HTTP probe serves cached readings at `GET /v1/probe` (default port `17403`), binds to loopback and Tailscale IPv4 or an explicit private interface (`--listen`), restricts callers to loopback plus `--allow`, and supports `--no-processes`, `--no-disk-paths`, `--no-disks` and `--disk-network`. See [Machine probe](docs/configuration.md#machine-probe) for flags, sources and service examples.

![Native Fleet showing free and total capacity for the pool and each machine](docs/mac-fleet.png)

### Services

**Services** lists the MCP servers T3 lets you see on each machine. If Tuneiform can identify a [Tailscale address](docs/configuration.md#service-urls), choose **Copy URL** on Mac or select the service and press **y** in the terminal. The enabled state comes from T3. Tuneiform does not probe the service.

![Mac Services showing a Tailscale URL and Copy URL action](docs/mac-services.png)

**Board MCP** shows the settings for Tuneiform’s own local server, even before sign-in. Run `./tuneiform --mcp-config` to print the JSON for that executable. The server inventory keeps other commands, arguments and credentials private.

![Terminal Services with the selected server’s Tailscale URL](docs/services.png)

### Native macOS window

![Native Mac window showing the fleet, task cards, project orchestrator and delegated agents](docs/macos.png)

Move **Tuneiform.app** to Applications before connecting if you intend to keep it there. Double-click the title bar to maximize or restore the window. Use **⌘+** or **⌘=** to zoom in, **⌘−** to zoom out and **⌘0** to reset. The window scales from 80% to 150% and adjusts the number of cards across each stage. When the machines wrap onto more rows, scroll within the fleet area above the board to reach every host. You can move the terminal executable to a directory on your PATH independently. Both interfaces use the same workspace, inbox and queue.

| Compact board | Atlas subagent and its parent |
| --- | --- |
| ![Two-column board in a narrow Mac window](docs/mac-compact.png) | ![Atlas benchmark with Catch up and a Parent button in the compact Mac window](docs/mac-agent.png) |

![Native Tuneiform window showing a thread, Catch up and the reply composer](docs/mac-thread.png)

### Settings

Open **Settings** with **⌘,** on Mac or **,** in the terminal.

- **Hide Done after** keeps 30 days of completed runs in the inbox by default. Choose 7, 30 or 90 days, or **Off** to see all of them again. This applies to Open and Handled notifications. Questions, reviews, active snoozes, board cards and T3 threads stay intact.
- **T3 MCP URL** shows the connection Tuneiform uses to read T3. Copy the URL, connect to a different server or disconnect. **Board MCP** shows the local command that gives T3 agents access to Tuneiform.
- **Remote** (**Shift+R** in Settings) connects the Mac app or terminal to a remote Tuneiform instance (saved across launches, with `--remote` / `TUNEIFORM_REMOTE_URL` and `--local` CLI overrides) and lets a host share its board over Tailscale Serve, a reverse proxy or a private bind with bearer-token authentication. See [remote instances](docs/configuration.md#remote-tuneiform-instances).
- **Theme** opens the appearance picker. You can also press **Y**. Use the arrows to preview Graphite, Ink, Dusk, Forest, Ember, Paper, Sand or Mist. **Enter** applies the choice and **Esc** cancels. Graphite is the default. Both clients read the saved theme on startup. Demo sessions keep changes in memory.

![Settings showing Done inbox cleanup, theme, T3 connection and board MCP configuration](docs/mac-settings.png)

![Appearance picker with eight palettes over the Graphite board](docs/mac-themes.png)

## Keyboard controls

| Keys | Action |
| --- | --- |
| `b` `i` `f` `s` `w` | Board, inbox, fleet, services, workspace |
| `,` · `1` `2` `3` `0` in Settings | Open Settings · hide Done after 7, 30 or 90 days, or turn cleanup off |
| Arrows, `j` `k`, Home, End, Page Up / Down | Navigate |
| `p` · `/` · Esc | Cycle active projects · search · back or clear filters |
| `V` on board · `K` · `L` · `G` | Cycle views · select Kanban · toggle Machines · toggle Swarm |
| `g` in Kanban or Machines · `m` on board | Cycle All work, Subagents, Tasks and Top level · toggle list or stage rows |
| `←` `→` in Swarm · `Y` | Navigate or fold branches · open Appearance |
| `J` or Ctrl+K · `F` | Jump to a project, machine or card · view a family |
| `W` · `D` · Ctrl+G | Inspect blocker · edit prerequisites · choose prerequisites during a new task brief |
| `1` – `6` in Kanban · `a` on board | Fold or expand a stage · toggle Done in the current view |
| `r` in Services | Set up board tools for the connected T3 server |
| `y` in Services | Copy the selected service’s Tailscale URL when available |
| `M` in Services · `y` · `j` | View Board MCP · copy command · copy JSON |
| Ctrl+P · Ctrl+O · Ctrl+T in New task | Choose a workspace · toggle direct and orchestrated work · edit the card title |
| Ctrl+F on board or in workspace picker | Add a T3 project folder |
| Ctrl+N · Ctrl+S in folder picker | Toggle creation of a missing folder · add the project |
| Ctrl+B in New task · Ctrl+R | Choose a provider and model for the selected machine · refresh the catalog |
| `n` · `v` · `t` | New task · change local stage · manually launch eligible work after confirmation |
| `X` (and `Del` / `⌘⌫` on Mac) | Remove a local task from the board after confirmation |
| `e` · `o` | Reply or answer · open the source |
| Ctrl+N · ↑ ↓ · Enter in a draft | Insert a line break · scroll the draft · submit |
| `a` in inbox | Cycle open, snoozed and handled items |
| `1` – `4` · `T` · `A` in inbox | Select or cycle a triage filter · acknowledge completed runs after confirmation |
| `d` in inbox or thread | Move an eligible item to Done |
| `x` · `z` · `r` in inbox | Handle · snooze for an hour · reopen |
| `g` · `d` · `y` in workspace | Edit launch instructions · record a decision · pause or resume dispatch |
| Enter | Open card or expand details |
| `c` · `u` · `q` | Connect · disconnect · quit |

Inside a card the keys change.

| Keys | Thread action |
| --- | --- |
| `e` or Enter · `c` · `r` | Reply or answer · catch up · refresh |
| `N` | Rename the open thread |
| `F` · `P` · `Q` · `V` | View family · message parent · inspect queued messages · review linked PR |
| `s` | Switch between oldest first and newest first |
| `[` · `]` · `0` · `+` | Older page · newer page · latest · continue long text |
| Arrows, mouse wheel, Page Up / Down | Scroll the current page |
| Home · End | Jump to the top or bottom of the page |
| Mouse drag · `y` or Ctrl+C | Highlight visible text · copy selection |
| `a` · `l` | Toggle activity · switch between linked thread and task log |
| `p` · `m` · `<` / `>` | Attach media · view or play · select previous or next file |
| `x` · `z` · `R` | Handle · snooze · reopen an inbox item |
| `u` · `o` · Esc | Open parent · open source · close preview, cancel edit or go back |

## Keep decisions on the board

Edit the shared instructions in Workspace. Record a decision for all projects or select a project to scope it. New T3 threads receive the brief, instructions and relevant decisions. Existing threads keep their original instructions.

Enable the [board MCP tools](docs/configuration.md#agent-access) during connection or from Services. Agents can inspect the cross-project board, submit and claim Backlog tasks, report progress, ask questions and request review. Without board access, the launch instructions direct agents to use T3 questions and reports.

The built-in Blood server owns OAuth, SQLite and the queue. Its [versioned API](docs/api.md) exposes snapshots, events and commands for other clients, including a 3D view of the swarm. See [configuration and storage](docs/configuration.md) for data handling and optional external taskboard integration.

## Contributing

We welcome bug reports, feature requests and documentation feedback through [GitHub Issues](https://github.com/spacemandev-git/tuneiform/issues). **We don’t accept pull requests.**

Search existing issues first. If you find a match, add any new details there. Otherwise, [open an issue](https://github.com/spacemandev-git/tuneiform/issues/new).

- **For bugs**, include your operating system, Tuneiform version (`tuneiform --version`), T3 Code version and whether you used the terminal or Mac app. List the steps to reproduce, what you expected and what happened. Mention whether you can reproduce it with `--demo`.
- **For feature requests**, describe what you’re trying to do, where you get stuck and how the change would help.
- **For documentation feedback**, link to the section and explain what was missing or unclear.

Issues are public. Remove tokens, MCP URLs, machine names, private paths and thread contents from logs and screenshots. Use the demo workspace for screenshots when possible.

## Build from source

Install [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) and its [platform prerequisites](https://github.com/anomalyco/blood#get-started). The terminal builds directly with the Blood compiler.

```sh
git clone https://github.com/spacemandev-git/tuneiform.git
cd tuneiform/terminal
blood pkg fetch
blood build --frozen -o tuneiform
./tuneiform --demo
```

Run `./tuneiform` for your own workspace. Windows users can build with `-o tuneiform.exe` and run `.\tuneiform.exe` in PowerShell. See [Blood's Windows setup](https://github.com/anomalyco/blood/blob/v0.0.26/docs/windows-bootstrap.md).

### Development and release checks

Run these commands from the repository root. Python 3.10+ is used only by the build and test helpers. The macOS build combines the shared Blood sources with the native window manifest, keeping desktop libraries out of the terminal.

```sh
python3 scripts/build.py --test
python3 tests/integration.py
python3 tests/update_smoke.py  # disposable install and offline release fixture
python3 tests/terminal_smoke.py  # macOS and Linux
python3 scripts/build.py --package
```

On macOS, `python3 scripts/build.py --mac` builds only the window. Start it with `./terminal/tuneiform-mac --demo`. `python3 scripts/build.py --package` signs and notarizes on macOS by default; pass `--unsigned` for an unsigned local development package. Set `BLOOD` to a custom compiler path and `BLOOD_ROOT` to the extracted toolchain directory if necessary.

Releases are built on the maintainers' own machines, one per target, and published together. See [Releasing](docs/releasing.md).

The board and fleet views grew out of t3-util. The operator inbox draws inspiration from [Cairn Harness](https://rune.fast/harness).
