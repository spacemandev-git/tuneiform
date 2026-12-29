# A simpler swarm board

Tuneiform 0.13 gives main agents a pixel portrait and a tinted background. The **Orchestrator** label identifies the main agent that receives new work for its project. **Top level** hides delegated cards, and a parent’s subagent count opens the family. The following ideas are proposals for the next pass.

## 1. Fold the fleet into a status line

Start here on small windows. The [compact board](../docs/mac-compact.png) spends much of its first screen on machine details. Keep one clickable line above the stages, such as **4 online · 44 open slots · 1 offline**. Expand it to see every machine and its charts. Remember the choice per device.

This trades an always-visible CPU history for room to read tasks. Keep offline and stale counts visible while folded. Check that **Running** comes into view on a laptop and every host remains reachable at maximum zoom.

## 2. Expand one family in place

On **Top level**, expand a parent's count into a short list directly under that card. Show unanswered questions first, then active subagents. Use a single **Show all 12** action to reach the existing family panel. Leave the other families folded.

Inline expansion can push the next row offscreen. Keep the parent anchored and return focus to it on collapse. Preserve each child’s real stage, including when it runs on another machine. Opening the list should leave every transcript unread.

## 3. Give the header one job per row

Keep project, scope, search and **New task** together. Put low-frequency settings such as theme and chart history under a single menu on narrow windows. In the terminal, show the shortcuts for the current selection and put the full list behind **?**.

Shortcuts become harder to discover when hidden. Keep **Reply**, **Answer**, **Open in T3** and pending decision counts visible whenever applicable. Test the entire route from a waiting card to an answer using only the keyboard.

## 4. Offer a quieter Live layout

The [Live view](../docs/mac-live.png) lists running work twice. An optional compact layout could replace the left roster with one line per project, such as **Atlas · 3 running · 1 needs you**. Selecting a project would filter the central cards. A second click would clear the filter.

The project list loses the direct shortcut to each running task. Keep **Jump** available and show agents without a project under **Unassigned**. A project holding a decision should remain visible even when it has no active compute.
