import type { Board, Task } from '../lib/types.ts';
import type { Host } from './discovery.ts';

const consuming = new Set(['starting', 'running', 'queued', 'preparing']);

// T3 reports the load of the whole machine, including non-agent processes.
// Charge unobserved launches against the same sample until T3 lists them.
export function slots(host: Host, tasks: Task[], now = Date.now()) {
	const sample = host.sample;
	const point = host.history.at(-1);
	if (
		host.status !== 'live' ||
		host.readOnly ||
		!sample?.mcp ||
		!sample.cpuCount ||
		sample.cpuUnknown ||
		sample.t3Error ||
		!point ||
		now - point[0] > 30000 ||
		Object.values(sample.pressure ?? {}).includes('severe')
	)
		return 0;
	const active = Object.values(sample.threads).filter(
		(t) => consuming.has(t.status ?? '') && !t.waitingForInput
	).length;
	const pending = tasks.filter(
		(t) =>
			t.local &&
			t.machineId === host.id &&
			t.state === 'doing' &&
			t.who === 'T3' &&
			(!t.linkedThread || !sample.threads[t.linkedThread])
	).length;
	const free = Math.min(
		sample.cpuCount - Math.max(active, point[1]),
		(sample.memTotal - sample.memUsed) / 1e9
	);
	return Math.max(0, Math.floor(free) - pending);
}

export function ready(task: Task) {
	return !!(
		task.local &&
		task.t3Project &&
		task.state === 'open' &&
		!task.linkedThread &&
		!task.asks &&
		!task.why &&
		!task.needs?.some((n) => !n.done)
	);
}

export function plan(board: Board) {
	const w = board.workspace;
	if (!w?.swarm || !w.dispatch || board.demo || board.connection?.status !== 'connected') return [];
	const available = new Map(Object.entries(w.slots));
	const targets = new Map(w.targets.map((t) => [t.id, t.machineId]));
	// Local tasks are stored newest first. Keep FIFO for equal priorities.
	return board.tasks
		.filter(ready)
		.reverse()
		.sort((a, b) => Number(b.urgent) - Number(a.urgent))
		.filter((t) => {
			const host = targets.get(t.t3Project!);
			if (!host) return false;
			const count = available.get(host) ?? 0;
			if (count < 1) return false;
			available.set(host, count - 1);
			return true;
		});
}
