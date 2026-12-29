import type { Board, StreamEvent } from '../lib/types.ts';
import { Actions } from './actions.ts';
import { plan, slots } from './scheduler.ts';
import { Conflict, Workspace } from './workspace.ts';
import { inbox, projectKey, swarmBoard, version } from '../lib/swarm.ts';
import type { Config } from './config.ts';
import { Taskboard } from './taskboard.ts';
import { T3 } from './t3.ts';

export interface Source {
	start(): void;
	stop(): void;
	snapshot(): Extract<StreamEvent, { type: 'snapshot' }>;
	subscribe(fn: (event: StreamEvent) => void): () => void;
}
export class Live implements Source {
	#listeners = new Set<(event: StreamEvent) => void>();
	#board: Taskboard;
	#config: Config;
	#stop = new AbortController();

	readonly t3: T3;
	readonly actions: Actions;
	#queued = false;
	board: Board;
	workspace: Workspace;
	#tick?: NodeJS.Timeout;

	constructor(config: Config, port: number) {
		this.t3 = new T3(
			config,
			port,
			() => this.#refresh(true),
			() => this.board.tasks.filter((t) => t.local && t.linkedThread && t.state === 'doing')
		);
		this.#config = config;
		this.workspace = new Workspace(() => this.#refresh());
		this.#board = new Taskboard(config, () => this.#refresh());
		this.board = this.#compose();
		this.actions = new Actions(config, () => this.board, this.workspace, this.t3);
	}
	#compose() {
		const remote = this.#board.board;
		const projects = [...remote.projects];
		const targets = this.t3.hosts.flatMap((m) =>
			(m.sample?.projects ?? [])
				.map((p) => {
					const key = projectKey(m.id, p.id);
					projects.push({ name: key, title: p.title });
					return {
						id: key,
						title: p.title,
						projectId: p.id,
						machineId: m.id,
						project: key,
						machine: m.label
					};
				})
				.filter(() => !m.readOnly && m.status === 'live')
		);
		const base = {
			...remote,
			projects,
			connection: this.t3.state,
			operator: this.#config.taskboard?.operator
		};
		const board = this.workspace.merge(swarmBoard(base, this.t3.hosts), targets);
		board.workspace!.slots = Object.fromEntries(this.t3.hosts.map((h) => [h.id, slots(h, board.tasks)]));
		board.inbox = inbox(board);
		return board;
	}
	#refresh(full = false) {
		this.board = this.#compose();
		this.#emit(full ? this.snapshot() : { type: 'board', board: this.board });
		if (this.#queued || this.t3.state.status !== 'connected') return;
		this.#queued = true;
		queueMicrotask(() => {
			try {
				if (!this.#stop.signal.aborted) this.#refill();
			} finally {
				this.#queued = false;
			}
		});
	}
	#refill() {
		for (const task of this.board.tasks) {
			if (!task.local || task.state !== 'doing' || !task.linkedThread) continue;
			const host = this.t3.hosts.find((h) => h.id === task.machineId);
			const status = host?.sample?.threads[task.linkedThread]?.status;
			if (host?.status !== 'live' || !status) continue;
			try {
				if (status === 'completed')
					this.workspace.update(task, 'T3 finished. Review the linked thread.', 'T3', 'review');
				else if (['failed', 'interrupted', 'cancelled', 'rolled_back'].includes(status))
					this.workspace.update(
						task,
						'T3 reported ' + status + '. Check the linked thread.',
						'T3',
						'waiting'
					);
			} catch (error) {
				if (!(error instanceof Conflict)) throw error;
			}
		}
		// The shared command path reserves each task in SQLite before the first await.
		for (const task of plan(this.board)) {
			void this.actions.command({ type: 'dispatch', id: task.id, version: version(task) }).catch((error) => {
				if (!(error instanceof Conflict) && !this.#stop.signal.aborted)
					console.error('T3 dispatch failed. Check the task board.');
			});
		}
	}
	start() {
		if (this.#tick) return;
		// An exit between the reservation and T3's response leaves an ambiguous
		// launch. Surface it to the operator, without retrying or losing a slot.
		for (const t of this.board.tasks) {
			if (t.local && t.t3Project && t.who === 'T3' && !t.linkedThread && t.state === 'doing')
				this.workspace.update(t, 'Launch interrupted. Check T3 before requeuing.', 'T3', 'waiting');
		}
		this.#tick = setInterval(() => this.#refresh(), 30000);
		void this.#board.start();
		this.t3.start();
	}
	snapshot() {
		return {
			type: 'snapshot' as const,
			machines: this.t3.hosts,
			board: this.board
		};
	}
	subscribe(fn: (event: StreamEvent) => void) {
		this.#listeners.add(fn);
		return () => this.#listeners.delete(fn);
	}
	#emit(event: StreamEvent) {
		for (const fn of this.#listeners) fn(event);
	}
	stop() {
		if (this.#stop.signal.aborted) return;
		this.#stop.abort();
		clearInterval(this.#tick);
		this.t3.stop();
		this.#board.stop();
		this.#listeners.clear();
		this.workspace.close();
	}
}
