import { compare, inbox, lane, version, threadKey } from '../lib/swarm.ts';
import { ready } from './scheduler.ts';
import { plain, projectTitle, taskUrl } from '../lib/tasks.ts';
import type { StreamEvent } from '../lib/types.ts';

// Compact read model for clients that poll. Sample the last hour in 15 second
// buckets. A negative reading means this source didn't report the metric.
function pct(used: number, total: number) {
	return total > 0 && Number.isFinite(used)
		? Math.max(0, Math.min(Math.round((100 * used) / total), 100))
		: -1;
}

export function overview({ machines, board }: Extract<StreamEvent, { type: 'snapshot' }>, now = Date.now()) {
	const attention = new Map(inbox(board, now).map((item) => [item.id, item]));
	const hosts = machines.map((state) => {
		const sample = state.status === 'live' ? state.sample : null;
		const cpu = sample?.cpuUnknown ? 0 : (sample?.cpuCount ?? 0);
		const ram = sample?.memTotal ?? 0;
		const measurements = new Map<number, number[]>();
		if (sample)
			for (const [at, busy, used] of state.history) {
				const age = Math.floor(Math.max(0, now - at) / 15000);
				if (age < 240) measurements.set(age, [age, pct(busy, cpu), pct(used, ram)]);
			}
		const point = state.history.at(-1);
		return {
			id: state.id,
			name: state.label,
			slots: board.workspace?.slots[state.id] ?? 0,
			status: state.status,
			model: sample?.model ?? '',
			error: state.error || sample?.t3Error || '',
			cpu: point ? pct(point[1], cpu) : -1,
			cores: cpu,
			memory: sample ? pct(sample.memUsed, ram) : -1,
			ram: Math.round(ram / 1e9),
			free: Math.round(sample?.diskFreeGb ?? -1),
			pressure: sample?.pressure ?? {},
			history: [...measurements.values()]
		};
	});
	return {
		demo: !!board.demo,
		swarm: !!board.workspace?.swarm,
		queued: board.tasks.filter(ready).length,
		slots: Object.values(board.workspace?.slots ?? {}).reduce((a, b) => a + b, 0),
		connection: board.connection?.status ?? 'disconnected',
		error: board.connection?.error || board.error || '',
		projects: board.projects.map((p) => {
			const host = board.workspace?.targets.find((t) => t.project === p.name)?.machine;
			return {
				name: p.name,
				title: host ? p.title + ' · ' + host : p.title,
				target: !!host && !!board.workspace?.dispatch
			};
		}),
		notes: [
			{ id: 'guide', project: '', label: 'Agent instructions', text: board.workspace?.guidance ?? '' },
			...(board.workspace?.decisions ?? []).map((d, i, list) => ({
				id: String(d.at) + '-' + (list.length - i),
				project: d.project ?? '',
				label: d.project ? projectTitle(board, d.project) : 'Workspace',
				text: d.text
			}))
		],
		hosts,
		services: machines.flatMap((state) =>
			(state.status === 'live' ? (state.sample?.services ?? []) : []).map((s) => ({
				id: state.id + '/' + s.name,
				host: state.label,
				machine: state.id,
				...s
			}))
		),
		cards: board.tasks.toSorted(compare).map((t) => {
			const entry = attention.get(t.id);
			return {
				id: t.id,
				version: version(t),
				link: taskUrl(board, t),
				reply: !!t.canReply && (!board.demo || !!t.local),
				dispatch: !!(
					t.local &&
					t.state === 'open' &&
					t.t3Project &&
					!t.linkedThread &&
					board.workspace?.dispatch &&
					board.workspace.targets.some((d) => d.id === t.t3Project)
				),
				questions:
					!board.demo && !t.thread?.readOnly
						? (t.thread?.request?.questions ?? []).map((q) => ({
								id: q.id,
								title: q.question,
								multiple: !!q.multiSelect,
								options: q.options.map((o) => o.value ?? o.label)
							}))
						: [],
				project: t.project,
				group: projectTitle(board, t.project),
				title: t.title,
				lane: lane(t),
				inbox: entry?.state ?? '',
				reason: entry?.reason ?? '',
				urgent: t.urgent,
				host: t.on ?? '',
				machine: t.machineId ?? '',
				kind: t.thread ? 'thread' : t.local ? 'local' : 'external',
				linked: t.linkedThread && t.machineId ? threadKey(t.machineId, t.linkedThread) : '',
				agent: t.who ?? '',
				branch: t.branch ?? '',
				parent: t.thread?.parent
					? threadKey(t.thread.parentEnvironment ?? t.thread.machineId, t.thread.parent)
					: '',
				detail: plain(t.why || t.last?.text || t.brief || '').slice(0, 1000),
				age: Math.max(0, Math.floor((now - t.changed) / 60000))
			};
		})
	};
}
