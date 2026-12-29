import type { Board, MachineState, Point, StreamEvent, Task, ThreadInfo } from '../lib/types.ts';
import { slots } from './scheduler.ts';
import { Workspace } from './workspace.ts';

import { inbox, swarmBoard } from '../lib/swarm.ts';
import type { Source } from './live.ts';

const projects = ['Atlas', 'Relay', 'Prism', 'Orbit'];
const nodes = ['studio', 'forge-01', 'nova', 'edge-02'];
const GB = 1e9;
const now = Date.now();
const ago = (minutes: number) => now - minutes * 60000;

function machine(i: number): MachineState & { history: Point[] } {
	const count = [12, 32, 16, 8][i];
	const mem = [32, 128, 64, 16][i] * GB;
	const id = nodes[i];
	return {
		id,
		label: id,
		status: 'live',
		error: null,
		history: [],
		sample: {
			model: ['Apple M4 Pro', 'AMD Ryzen 9', 'Apple M3 Max', 'Intel Core i7'][i],
			os: i % 2 ? 'Linux' : 'macOS',
			t3Version: 'Demo',
			t3Error: null,
			threads: {},
			mcp: true,
			cpuCount: count,
			memTotal: mem,
			memUsed: 0,
			diskFreeGb: 670 - 100 * i,
			services: [
				{ name: 'docs', transport: 'HTTP', enabled: true },
				{ name: 'board', transport: 'stdio', enabled: i !== 2 }
			]
		}
	};
}

function sample(m: ReturnType<typeof machine>, i: number, at: number) {
	const s = m.sample!;
	const t = at / 2000;
	const wave = (phase: number) =>
		Math.sin(t / 12 + phase) * 0.1 + Math.cos(t / 5 + phase) * 0.085 + Math.sin(t * 1.618 + phase) * 0.044;
	const load = [0.39, 0.65, 0.28, 0.16][i] + wave(i);
	const busy = Math.max(0, load) * s.cpuCount!;
	s.memUsed = s.memTotal * (0.38 + i * 0.06 + 0.24 * wave(i + 1));
	const point: Point = [at, busy, s.memUsed];
	m.history.push(point);
	if (m.history.length > 1800) m.history.shift();
	return point;
}

function populate(machines: ReturnType<typeof machine>[]): Board {
	const tasks: Task[] = [];
	function task(
		project: number,
		title: string,
		state: Task['state'],
		age: number,
		who: string | null = null,
		report = '',
		asks = false,
		urgent = false
	) {
		const i = tasks.length;
		const id = projects[project].slice(0, 3).toUpperCase() + '-' + (182 + i);
		const on = who ? nodes[i % 4] : null;
		tasks.push({
			id,
			title,
			project: projects[project],
			state,
			urgent,
			who,
			on,
			machineId: on,
			changed: ago(age),
			asks,
			why: '',
			branch: who ? 'work/' + id.toLowerCase() : null,
			replies: report ? i + 1 : 0,
			last: report ? { who: who ?? 'planner', at: ago(age), text: report } : null
		});
	}
	function thread(
		i: number,
		p: number,
		title: string,
		model: string,
		status: string,
		age: number,
		parent?: string,
		question?: string
	) {
		const threads = machines[i].sample!.threads;
		const id = 'run-' + i + '-' + Object.keys(threads).length;
		const info: ThreadInfo = {
			title,
			project: projects[p],
			model,
			updatedAt: new Date(ago(age)).toISOString(),
			run: status === 'completed' ? null : status,
			status,
			runStartedAt: new Date(ago(age + 12)).toISOString(),
			branch: 'agent/' + id,
			parent,
			request: question ? { id: 'q1', kind: 'user_input_request', text: question } : null
		};
		threads[id] = info;
		return id;
	}
	task(0, 'Add cursor pagination to the search API', 'open', 4, null, '', false, true);
	task(2, 'Audit keyboard navigation in dialogs', 'open', 12);
	task(1, 'Batch webhook delivery retries', 'open', 19);
	task(3, 'Scope team permissions by workspace', 'open', 36);
	task(2, 'Document design token aliases', 'open', 72);
	const parent = thread(1, 0, 'Rebuild the vector indexing pipeline', 'GPT-5.4', 'running', 0);
	thread(0, 2, 'Implement the new color picker', 'Claude Opus', 'running', 1);
	thread(2, 1, 'Reduce cold start latency', 'GPT-5.4', 'running', 3);
	thread(3, 3, 'Stream logs from remote workers', 'Gemini Pro', 'running', 6);
	thread(1, 0, 'Benchmark index writes under load', 'Codex', 'running', 8, parent);
	task(
		0,
		'Backfill historical embeddings',
		'doing',
		10,
		'builder-3',
		'Backfill is at 62%. No errors so far.'
	);
	thread(2, 2, 'Generate component snapshots', 'Claude Sonnet', 'running', 16);
	task(
		1,
		'Choose a retry policy for failed jobs',
		'waiting',
		2,
		'coordinator',
		'Should we cap retries at five attempts or keep the existing ten?',
		true
	);
	thread(
		0,
		3,
		'Set retention limits for run logs',
		'Claude Opus',
		'waiting',
		7,
		undefined,
		'Should we store full logs for 7 days or 30 days?'
	);
	task(
		2,
		'Connect the component registry',
		'waiting',
		22,
		'builder-2',
		'Waiting for the registry to finish publishing the new icon pack.'
	);
	task(
		3,
		'Verify the new session refresh flow',
		'review',
		5,
		'reviewer',
		'Session rotation and the expiry tests passed. Ready for review.'
	);
	task(
		0,
		'Split ingestion into smaller jobs',
		'review',
		15,
		'builder-1',
		'All 38 tests passed. The queue drains in under a minute.'
	);
	task(
		1,
		'Migrate delivery metrics to OpenTelemetry',
		'review',
		31,
		'reviewer',
		'The new exporter is ready to merge.'
	);
	task(
		2,
		'Update empty states in the editor',
		'done',
		9,
		'designer',
		'All ten states now include a next action.'
	);
	thread(1, 0, 'Fix duplicate records on reindex', 'Codex', 'completed', 18);
	task(3, 'Add a health check to the worker', 'done', 25, 'builder-4', 'Health checks deployed.');
	task(1, 'Remove legacy webhook routes', 'done', 45, 'builder-2');
	return swarmBoard(
		{
			tasks,
			projects: projects.map((name) => ({ name, title: name })),
			demo: true,
			loaded: true,
			error: null,
			url: ''
		},
		machines
	);
}

// This source never opens a connection or loads the operator's configuration.
export class Demo implements Source {
	#machines = nodes.map((_, i) => machine(i));
	#board = populate(this.#machines);
	#listeners = new Set<(event: StreamEvent) => void>();
	#timer?: NodeJS.Timeout;
	workspace = new Workspace(() => {
		const board = this.board;
		for (const fn of this.#listeners) fn({ type: 'board', board });
	}, ':memory:');
	get board() {
		const board = this.workspace.merge(this.#board);
		board.workspace!.slots = Object.fromEntries(this.#machines.map((h) => [h.id, slots(h, board.tasks)]));
		board.inbox = inbox(board);
		return board;
	}
	snapshot() {
		return { type: 'snapshot' as const, board: this.board, machines: this.#machines };
	}
	start() {
		this.#machines.forEach((m, i) => {
			for (let n = 1800; n > 0; n--) sample(m, i, Date.now() - 2000 * n);
		});
		this.#timer = setInterval(
			() =>
				this.#machines.forEach((m, i) => {
					const point = sample(m, i, Date.now());
					const { sample: reading, history, ...machine } = m;
					for (const fn of this.#listeners) fn({ type: 'update', machine, sample: reading!, point });
				}),
			2000
		);
	}
	stop() {
		clearInterval(this.#timer);
		this.#listeners.clear();
		this.workspace.close();
	}
	subscribe(fn: (event: StreamEvent) => void) {
		this.#listeners.add(fn);
		return () => this.#listeners.delete(fn);
	}
}
