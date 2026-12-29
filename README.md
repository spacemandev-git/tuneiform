# <img src="docs/tuneiform.svg" width="40" align="absmiddle" alt=""> Tuneiform

A terminal and native macOS control board for [T3 Code](https://github.com/pingdotgg/t3code) swarms. Follow each task and subagent on a Kanban board across projects and machines. Open a card to read its thread, answer questions in one inbox, and send queued work to available compute through T3.

[Install](#install) · [Connect T3](#connect-t3-code) · [Subagents](#run-a-swarm) · [Threads](#work-inside-a-card) · [Mac app](#native-macos-window) · [Controls](#keyboard-controls) · [Contributing](#contributing)

![Terminal board with the Atlas orchestrator selected, one of two subagents active, and six stages with Done collapsed](docs/terminal.png)

All screenshots use the isolated demo. Run `./tuneiform --demo` to explore the same projects without a T3 account.

## Install

Download a [release](https://github.com/spacemandev-git/tuneiform/releases/latest) and extract the archive for your machine. The terminal, native Mac window, T3 MCP client, scheduler, SQLite storage and board tools are written in [Blood](https://github.com/anomalyco/blood). Each executable runs on its own. No language runtime or package manager is required.

| Platform | Download | Try the isolated demo from the extracted folder |
| --- | --- | --- |
| macOS 15+ on Apple Silicon | [macOS arm64](https://github.com/spacemandev-git/tuneiform/releases/download/v0.11/tuneiform-v0.11-macos-arm64.tar.gz) | `./tuneiform --demo` or `open Tuneiform.app --args --demo` |
| Linux on Intel or AMD | [Linux x64](https://github.com/spacemandev-git/tuneiform/releases/download/v0.11/tuneiform-v0.11-linux-x64.tar.gz) | `./tuneiform --demo` |
| Linux on Arm | [Linux arm64](https://github.com/spacemandev-git/tuneiform/releases/download/v0.11/tuneiform-v0.11-linux-arm64.tar.gz) | `./tuneiform --demo` |
| Windows on Intel or AMD | [Windows x64](https://github.com/spacemandev-git/tuneiform/releases/download/v0.11/tuneiform-v0.11-windows-x64.zip) | `.\tuneiform.exe --demo` in PowerShell |

Linux downloads require glibc 2.34 or newer, available on Debian 12 and Ubuntu 22.04 or later. Windows support is experimental.

These builds are unsigned and the macOS app is unnotarized. Compare the archive's SHA-256 digest with [SHA256SUMS.txt](https://github.com/spacemandev-git/tuneiform/releases/download/v0.11/SHA256SUMS.txt) before installing. Use `shasum -a 256` on macOS, `sha256sum` on Linux or `Get-FileHash` in PowerShell.

## Connect T3 Code

1. Run `./tuneiform` on macOS or Linux, or `.\tuneiform.exe` on Windows. You can also open **Tuneiform.app** on macOS.
2. In T3 Code, copy the MCP URL from **Settings → Sharing & access**. On a headless host, use `t3 mcp url`. See [T3's external client guide](https://github.com/pingdotgg/t3code/blob/main/docs/user/outside-agents.md).
3. Press **c** or click **Connect T3**, paste the URL and continue.
4. If T3 runs on this machine, choose **Enable board tools** or press **y** to let agents in all projects read the shared board and update local tasks. Choose **Connect only** or press **n** to skip registration. Finish authorization in your browser if prompted.
5. Open **Services** to check registration or run **Set up board tools** later with **r**. See [agent access](docs/configuration.md#agent-access) for permissions and remote setups.
6. Open **Fleet** to see linked environments. On the board, click **All projects** on Mac or press **p** in the terminal to browse projects with active threads.

A fresh workspace has no machines, projects or credentials. Tuneiform discovers them through your T3 server, subject to its access rules. The demo uses synthetic data in memory and never connects to your T3 account.

**Upgrading from v0.1.0?** Close both interfaces and stop any separate `tuneiform --server` before starting the new version. Restart a standalone server first if you use one. Keep the same data directory and port to reuse your sign-in and board.

During initial discovery, **Syncing T3** shows the number of threads loaded so far. The board appears when the fleet scan finishes. Subsequent updates run in the background. **T3 error** means the upstream refresh failed and Tuneiform is retrying. **Local offline** means the interface has repeatedly failed to reach the local server.

## Run a swarm

Each task or subagent has its own card. Choose **All work** or press **g** on the board to cycle between all work, subagents and tasks. A direct task keeps its original card when T3 assigns an agent. A shared orchestrator shows its active subagent count.

On Board, Inbox and Workspace, the project filter lists projects with queued, running, waiting or review threads, including subagents. **All projects** keeps standalone tasks and recent results visible. When the last active thread finishes, the filter returns to **All projects** once you leave the card or finish editing.

Click a stage heading to fold or expand it. The count stays visible. **Done** starts folded. In the terminal, use **1** through **6** in stage order, or **a** for Done.

| Stage | Work shown |
| --- | --- |
| Backlog | Unassigned board-only and imported tasks awaiting pickup |
| Queued | Tasks waiting for dispatch or launch and threads queued in T3 |
| Running | Work in progress, including parents waiting on active subagents |
| Waiting | Operator questions and blockers |
| Review | Results ready for inspection |
| Done | Finished work, including recent settled subagents |

![Subagents filter showing three running cards across projects and one completed card, with the Atlas benchmark selected](docs/subagents.png)

In the demo, open **Benchmark index writes under load** and choose **Parent** or press **u** to reach the Atlas project orchestrator. The same shortcut lets you steer a read-only subagent through its parent.

Cards move with T3 status and agent reports. The default scan includes settled subagents from the last 24 hours. Other settled threads and archived threads stay hidden. [Configuration](docs/configuration.md) explains how to include older history.

**Automatic dispatch is on by default. Creating a task in a writable T3 project can start paid work immediately.** Press **w**, then **y** to pause or resume. Pausing keeps existing threads running. Choose **Workspace** for a local task.

- Press **n** or click **New task**. Click the project dropdown or press **p** in the terminal. Type a project or machine name to narrow the list. Use **↑** and **↓** to highlight a match, then press **Enter** to select it. **Esc** closes the list without changing the destination.
- The picker includes writable projects even before their first thread. Destinations marked **Board only** keep tasks local. Check the project and machine, then choose **Continue** to enter the title and brief.
- **Project orchestrator** is the default for a writable T3 project. The first dispatch creates one persistent thread marked **◆ Project orchestrator**. Later tasks go to the same thread, even after a restart. Each task asks the orchestrator to delegate independent work through T3, verify it and report back on its own board card. Actual delegation depends on the agent and its T3 permissions.
- Choose **Use direct thread** or press **Space** in the destination step for a dedicated worktree and thread. The demo never dispatches.
- By default, Tuneiform waits five seconds between completed fleet scans and the next poll. When a slot opens, it offers queued work to that project's T3 environment. Urgent work goes first, then the oldest tasks. Projects with the same title on different machines stay distinct.
- Each launch requests a separate Git worktree through T3. T3 chooses the model and provider and enforces permissions. The queue uses CPU and memory availability without a token budget. [Scheduling details](docs/configuration.md#scheduling) explain how slots are estimated.
- If a thread finishes without an explicit completion report, its linked task goes to **Review**. Failures and uncertain launches go to **Waiting**. Check T3 before requeuing an uncertain launch. Operators resolve decisions and can reopen or drop work.

| New task in the terminal | New task on macOS |
| --- | --- |
| ![Terminal project search with Orbit highlighted](docs/new-task.png) | ![Native project dropdown filtered to Orbit](docs/mac-new-task.png) |

To keep dispatch running with both interfaces closed, start `./tuneiform --server` or `.\tuneiform.exe --server` in a separate session first. Both interfaces reuse it. Otherwise closing the interface that started the server also stops polling and dispatch. T3 continues any work it already accepted.

### Work inside a card

![Orbit thread in the terminal with a formatted recommendation for retaining logs and summaries](docs/reader.png)

Click a card on the board or in the inbox. In the terminal you can also select it with the arrows and press **Enter**. Use **Esc** to return to the same view.

Both readers format Markdown in messages, task logs and **Catch up**. Headings, lists, checkboxes, quotes, tables and code blocks keep their structure. Links show their destinations inline. Rendering a message never opens a URL or downloads an image. Command and tool output stays in a monospaced block with its original indentation.

The newest message appears at the top. The open thread refreshes automatically, including messages sent from T3 Code. **Older**, **Newer** and **More text** let you read beyond a single T3 response. Older pages stay in place. Use **Latest** or **0** to return to live updates. **Activity** includes the tool and command details T3 exposes. Reading a child agent's final result can mark it delivered in T3.

**Catch up** builds a short local summary from the goal, recent messages and current status or question. It does not start a model turn. **Reply** sends to the selected thread and can start paid work. For a linked local card, switch to **Task log** to see its brief, updates and board decisions. An unlinked task opens its board history. Read-only cards retain the actions allowed by their source.

### Images and video

In a writable thread on the directly connected T3 server, choose **+ Attach** or press **p**. Paste the file path, confirm it, add an optional caption and send. Images can be PNG, JPEG, GIF or WebP up to 10 MiB. Videos can be MP4, M4V, MOV, WebM or MKV up to 50 MiB. T3 accepts videos as files. Provider support for interpreting them varies.

Use **View image** or **Play video** to inspect media on the current page. Image previews are inline in both interfaces. Local videos open in your system player and web links open in your browser. Tuneiform recognizes media links in messages and attachment metadata when T3 supplies it. Files referenced by local paths must exist on the client. For older files missing from MCP history, or to attach files on a linked machine, use **Open in T3**.

### Operator inbox

![Demo inbox with the log retention question selected alongside blocked work and review requests](docs/inbox.png)

The inbox collects questions, blocked tasks, failures, reviews and work quiet for two hours. A thread waiting on a command, monitor or subagent stays in **Running**. An interrupted run is labeled **Interrupted** and stays out of the inbox.

Answer a supported T3 question with **e**. The answer becomes a project decision. Handle or snooze items to organize your inbox. New activity brings them back. Use **o** for the source thread, including approvals labeled **T3 request**.

### Fleet

![CPU and memory history with available slots on four simulated hosts](docs/fleet.png)

The pool summary adds up used and total cores, used and total RAM, free disk and open slots for online machines. For example, 25% utilization on eight cores contributes two cores used. Offline machines stay in the list. A dash means there is no reliable total for that measurement. T3 reports free disk space only.

![Native Fleet showing pooled usage and available slots above per-machine histories](docs/mac-fleet.png)

The Services view lists environment MCP servers by name, transport and enabled state when T3 allows it. It excludes URLs, commands, credentials and arguments.

### Native macOS window

![Native Mac window showing the fleet, task cards, project orchestrator and delegated agents](docs/macos.png)

Move **Tuneiform.app** to Applications before connecting if you intend to keep it there. Double-click the title bar to maximize or restore the window. Use **⌘+** or **⌘=** to zoom in, **⌘−** to zoom out and **⌘0** to reset. The window scales from 80% to 150% and adjusts the number of cards across each stage. The compact layout keeps the board and conversation controls available. You can move the terminal executable to a directory on your PATH independently. Both interfaces use the same workspace, inbox and queue.

| Compact board | Atlas subagent and its parent |
| --- | --- |
| ![Two-column board in a narrow Mac window](docs/mac-compact.png) | ![Atlas benchmark with Catch up and a Parent button in the compact Mac window](docs/mac-agent.png) |

![Native Tuneiform window showing a thread, Catch up and the reply composer](docs/mac-thread.png)

## Keyboard controls

| Keys | Action |
| --- | --- |
| `b` `i` `f` `s` `w` | Board, inbox, fleet, services, workspace |
| Arrows, `j` `k`, Home, End, Page Up / Down | Navigate |
| `p` · `/` · Esc | Cycle active projects · search · back or clear filters |
| `g` · `m` on board | All work, subagents or tasks · list or stage rows |
| `1` – `6` · `a` on board | Fold or expand a stage · toggle Done |
| `r` in Services | Set up board tools for the connected T3 server |
| `n` · `v` · `t` | New task · change local stage · manually launch eligible work after confirmation |
| `e` · `o` | Reply or answer · open the source |
| `a` in inbox | Cycle open, snoozed and handled items |
| `x` · `z` · `r` in inbox | Handle · snooze for an hour · reopen |
| `g` · `d` · `y` in workspace | Edit launch instructions · record a decision · pause or resume dispatch |
| `h` · Enter | Cycle 5, 15 and 60 minute histories · open card or expand details |
| `c` · `u` · `q` | Connect · disconnect · quit |

Inside a card the keys change.

| Keys | Thread action |
| --- | --- |
| `e` or Enter · `c` · `r` | Reply or answer · catch up · refresh |
| `[` · `]` · `0` · `+` | Older page · newer page · latest · continue long text |
| Arrows, mouse wheel, Page Up / Down | Scroll the current page |
| `a` · `l` | Toggle activity · switch between linked thread and task log |
| `p` · `m` · `<` / `>` | Attach media · view or play · select previous or next file |
| `x` · `z` · `R` | Handle · snooze · reopen an inbox item |
| `u` · `o` · Esc | Open parent · open source · close preview, cancel edit or go back |

## Keep decisions on the board

Edit the shared instructions in Workspace. Record a decision for all projects or select a project to scope it. New T3 threads receive the brief, instructions and relevant decisions. Existing threads keep their original instructions.

Enable the [board MCP tools](docs/configuration.md#agent-access) during connection or from Services. Agents can inspect the cross-project board, claim a local Backlog task, report progress, ask questions and request review. Without board access, the launch instructions direct agents to use T3 questions and reports.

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
python3 tests/terminal_smoke.py  # macOS and Linux
python3 scripts/build.py --package
```

On macOS, `python3 scripts/build.py --mac` builds only the window. Start it with `./terminal/tuneiform-mac --demo`. Set `BLOOD` to a custom compiler path and `BLOOD_ROOT` to the extracted toolchain directory if necessary.

The [release workflow](.github/workflows/release.yml) builds and verifies extracted archives on all four targets. Version tags publish the full set together after the tests pass.

The board and fleet views grew out of t3-util. The operator inbox draws inspiration from [Cairn Harness](https://rune.fast/harness).
