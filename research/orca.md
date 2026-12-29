# Orca ideas for Tuneiform

These design notes record the original six proposals. See the [current controls](../README.md#keyboard-controls) and [client API](../docs/api.md) for the implementation. T3 runs and places agents. Tuneiform displays the work and lets the operator intervene.

## 1. Follow a swarm from one card

Start here. An orchestrator with eight children can look busy even when one child needs an answer. Give its card a clickable count such as **8 agents · 3 running · 1 needs you**. Expand it to see child titles, status dots, host names and the outstanding question. Keep each child in its own Kanban stage. Clicking a child opens its thread with a parent breadcrumb and a sibling picker. A read-only child can offer **Message parent** when the parent accepts replies. Show the recipient before sending.

Orca’s [agent card](https://github.com/stablyai/orca/blob/6e44aa2fe3b45a1bb4277520bf137d9ce364d394/src/renderer/src/components/dashboard/board/AgentKanbanCard.tsx#L213-L354) gives the question its own strip. Its [message preview](https://github.com/stablyai/orca/blob/6e44aa2fe3b45a1bb4277520bf137d9ce364d394/src/renderer/src/components/dashboard/board/AgentCardLastMessages.tsx#L22-L47) keeps the operator’s last instruction shorter than the agent’s response. In Tuneiform, use existing board details and results the operator already opened. Reading a child’s final result through T3 can mark it delivered. Expanding a family should make **zero transcript requests**.

Build a child index from the existing [discovery relationships](../terminal/discovery.blood) and [overview](../docs/api.md). Keep environment IDs in the keys, skip forks and retain children whose parents are offline. Test two hosts with identically named projects, a missing parent and one newly blocked child.

## 2. Give the inbox a triage view

Put **Needs you**, **Failed**, **Done** and **All** above the existing inbox. Keep an open item in place until the reader closes, even if the completion becomes Handled. Offer bulk acknowledgement for completed items. Require a separate, explicit action to settle a T3 thread. A background command or child wait belongs in activity. A verified question belongs in Needs you.

Orca separates its [agents feed](https://orca.dev/docs/activity) from attention requests and [keeps the selected item visible](https://github.com/stablyai/orca/blob/6e44aa2fe3b45a1bb4277520bf137d9ce364d394/src/renderer/src/components/activity/inbox/activity-inbox-filters.ts#L39-L65). Start from Tuneiform’s [inbox rules](../terminal/board.blood). Track acknowledgements by card and run. Keep unresolved questions out of bulk actions. A later completion on the same thread must reappear.

## 3. Let the operator change what an orchestrator does next

Add a **Next in this thread** drawer above the composer. Show a short preview for each queued message and offer edit, move, cancel and **Steer now**. The board’s Queued stage tracks tasks awaiting dispatch. The drawer tracks messages T3 has already accepted for one thread. Show those counts separately so queued messages never consume a second compute slot.

Orca provides a [collapsible queue](https://github.com/stablyai/orca/blob/6e44aa2fe3b45a1bb4277520bf137d9ce364d394/src/renderer/src/components/native-chat/queue/NativeChatQueuedMessageList.tsx#L73-L149) and a [steer control](https://github.com/stablyai/orca/blob/6e44aa2fe3b45a1bb4277520bf137d9ce364d394/src/renderer/src/components/native-chat/queue/NativeChatQueuedMessageSendNow.tsx#L15-L55). When the connected server advertises `t3_queue`, request the list on expansion. Read an item before editing. Scope changes by environment, thread and queued run ID. Bind `promote_to_steer` to the current target run. If the turn has started, refresh the drawer and preserve the draft. Never resend automatically.

## 4. Jump across projects and machines

Borrow the [Jump Palette](https://orca.dev/docs/model/quick-open). A single shortcut should find a project, agent, machine or task by name. Rank outstanding decisions and recent cards first. Freeze the order while the operator types so an incoming update cannot redirect Enter to another thread. Search the cached overview first so children are included. T3’s optional `t3_thread_search` omits subagents and can supplement local matches on demand.

## 5. Explain why a task has not started

Show one reason on each waiting card, such as **Needs a decision**, **Waiting for schema migration**, **Host unavailable** or **Queued in T3**. Clicking it should open the blocking task, decision or host. Keep the board task ID stable across dispatch attempts. Only the matching run should be able to complete that attempt, especially when one orchestrator serves several tasks.

Orca’s [orchestration CLI](https://orca.dev/docs/cli/orchestration) distinguishes tasks, dependencies, attempts and decision gates. Its documentation flags the experimental panel as unavailable. Tuneiform’s [scheduler](../terminal/t3.blood) already checks matching run IDs on shared threads. Start with reasons it can prove. Adding explicit task dependencies later would require persisted edges, cycle checks and a rule for failed prerequisites.

## 6. Make review actionable

For linked pull requests show a compact review summary with the failing check count and unresolved comments. Let the operator select failures, inspect the outgoing text and send it to the owning agent. Orca’s [hosted review workflow](https://orca.dev/docs/review/github) is a useful reference. Load details only on selection, using `pull_request_read` where available. Fall back to the source link when the connected server lacks review tools. A follow-up through `t3_thread_send` can start paid work.

## First milestone

Build the family view and inbox filters from a single overview snapshot. Verify that switching projects, zooming and refreshing preserve the selected card, a completion arrives once per run, and no background transcript reads are added. Then add the queue drawer behind T3 capability detection. Keep queue contents out of fleet snapshots and put relationship and waiting-state logic in the shared Blood backend so another client can render the same swarm.
