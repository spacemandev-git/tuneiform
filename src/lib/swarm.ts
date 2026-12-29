import type { Board, MachineState, Task, ThreadInfo } from './types.ts';
import { isQuiet } from './tasks.ts';

export const lanes = ['Queued', 'Running', 'Waiting', 'Review', 'Done'] as const;
export type Lane = (typeof lanes)[number];

export function lane(t: Task): Lane {
	if (t.state === 'open' && t.why) return 'Waiting';
	return (
		{
			open: 'Queued',
			doing: 'Running',
			waiting: 'Waiting',
			review: 'Review',
			done: 'Done',
			dropped: 'Done'
		} as const
	)[t.state];
}

export function attention(t: Task, now: number) {
	if (t.asks) {
		switch (t.thread?.request?.kind) {
			case 'approval_request':
				return 'Approval';
			case 'secret_request':
				return 'Secret requested';
			case 'link_request':
				return 'Link requested';
			default:
				return 'Question';
		}
	}
	if (t.state === 'waiting') return t.thread?.status === 'failed' ? 'Failed' : 'Blocked';
	if (t.state === 'review') return 'Review';
	if (isQuiet(t, now)) return 'Quiet';
	return null;
}

export function version(t: Task) {
	return JSON.stringify([
		t.id,
		t.changed,
		t.state,
		t.asks,
		t.replies,
		t.thread?.request?.id,
		t.last?.at,
		t.last?.text.length
	]);
}

function threadState(x: ThreadInfo): Task['state'] {
	if (x.request || x.waitingForInput) return 'waiting';
	switch (x.status ?? x.run) {
		case 'queued':
			return 'open';
		case 'running':
		case 'preparing':
		case 'starting':
			return 'doing';
		case 'waiting':
		case 'failed':
		case 'interrupted':
			return 'waiting';
		case 'cancelled':
		case 'rolled_back':
			return 'dropped';
		case 'completed':
			return x.review ? 'review' : 'done';
		default:
			return x.review ? 'review' : 'open';
	}
}

export const threadKey = (machine: string, thread: string) => 't3:' + machine + ':' + thread;
export const projectKey = (machine: string, project: string) => 't3:' + machine + ':' + project;

// Keep tasks and threads addressable even when two environments have identical titles.
export function swarmBoard(base: Board, machines: MachineState[]): Board {
	const projects = [...base.projects];
	const tasks = [...base.tasks];
	const ids = new Set<string>();
	for (const m of machines) {
		const sample = m.sample;
		if (m.status !== 'live' || !sample) continue;
		const env = sample.environmentId;
		for (const [id, t] of Object.entries(sample.threads)) {
			const key = threadKey(env || m.id, id);
			if (ids.has(key)) continue;
			ids.add(key);
			const name = t.project || 'Unassigned';
			const project = t.projectId ? projectKey(m.id, t.projectId) : name;
			if (!projects.some((p) => p.name === project)) projects.push({ name: project, title: name });
			const state = threadState(t);
			const status = t.status || t.run || 'idle';
			const request = t.request;
			const asks = !!request || !!t.waitingForInput;
			const canReply = Boolean(
				base.connection?.canSend &&
				!t.readOnly &&
				(!request || request.kind === 'user_input_request') &&
				status !== 'waiting' &&
				!asks
			);
			const why =
				request?.text ||
				(asks ? 'Open T3 to resolve this request.' : state === 'waiting' ? 'Thread ' + status : '');
			tasks.push({
				id: key,
				project,
				title: t.title,
				state,
				urgent: false,
				who: t.model || t.provider || 'T3',
				on: m.label,
				machineId: m.id,
				changed: Date.parse(t.updatedAt) || 0,
				why,
				asks,
				branch: t.branch ?? null,
				replies: 0,
				last: null,
				canReply,
				thread: {
					id,
					url:
						t.link ??
						(env
							? 'https://app.t3.codes/threads/' + encodeURIComponent(env) + '/' + encodeURIComponent(id)
							: null),
					request,
					status,
					provider: t.provider,
					model: t.model,
					parent: t.parent,
					parentEnvironment: t.parentEnvironment,
					projectId: t.projectId,
					readOnly: t.readOnly,
					machineId: m.id,
					startedAt: t.runStartedAt
				}
			});
		}
	}
	return { ...base, projects, tasks };
}

export function compare(a: Task, b: Task) {
	return (
		Number(b.asks) - Number(a.asks) ||
		Number(b.state === 'waiting') - Number(a.state === 'waiting') ||
		Number(b.urgent) - Number(a.urgent) ||
		b.changed - a.changed ||
		a.id.localeCompare(b.id)
	);
}

export function inbox(board: Board, now = Date.now()): NonNullable<Board['inbox']> {
	return board.tasks
		.filter((t) => attention(t, now))
		.sort(compare)
		.map((t) => {
			const mark = board.workspace?.marks[t.id];
			const current = mark?.version === version(t);
			const state =
				current && mark.until === 0 ? 'Handled' : current && mark.until > now ? 'Snoozed' : 'Open';
			return { id: t.id, reason: attention(t, now)!, state };
		});
}
