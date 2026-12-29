import { setTimeout as delay } from 'node:timers/promises';
import { z } from 'zod';
import type { Board, Task } from '../lib/types.ts';
import type { Config } from './config.ts';

const time = z
	.string()
	.transform((value) =>
		Date.parse(/^\d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?$/.test(value) ? value.replace(' ', 'T') + 'Z' : value)
	)
	.pipe(z.number().finite());
const source = z.object({
	commit: z.string(),
	decisions: z.string().optional(),
	projects: z.array(z.object({ name: z.string(), title: z.string() })),
	tasks: z.array(
		z.object({
			id: z.string().min(1),
			project: z.string(),
			title: z.string(),
			prio: z.number(),
			state: z.enum(['open', 'doing', 'waiting', 'review', 'done', 'dropped']),
			who: z.string().nullish(),
			on: z.string().nullish(),
			branch: z.string().nullish(),
			changed: time,
			why: z.string().default(''),
			asks: z.boolean().default(false),
			brief: z.string().default(''),
			needs: z.array(z.object({ id: z.string(), done: z.boolean() })).default([]),
			replies: z.array(z.object({ at: time, who: z.string(), text: z.string() })).default([])
		})
	)
});
export function parseTasks(data: unknown, config: Config) {
	const { commit, projects, decisions, tasks: raw } = source.parse(data);
	const tasks = raw.map((t): Task => {
		const last = t.replies.at(-1);
		return {
			id: t.id,
			project: t.project,
			title: t.title,
			urgent: t.prio === 1,
			state: t.state,
			who: t.who ?? null,
			machineId: t.on ?? null,
			on: t.on ?? null,
			branch: t.branch ?? null,
			changed: t.changed,
			why: t.why,
			asks: t.asks,
			brief: t.brief.slice(0, 4000),
			needs: t.needs,
			replies: t.replies.length,
			last: last ? { ...last, text: last.text.slice(0, 4000) } : null,
			canReply: Boolean(config.taskboard?.operator) && t.state !== 'done' && t.state !== 'dropped'
		};
	});
	if (new Set(tasks.map((t) => t.id)).size !== tasks.length) throw new Error('Duplicate task id');
	return {
		commit,
		rules: decisions,
		remoteProjects: projects,
		projects: projects.filter((p) => tasks.some((t) => t.project === p.name)),
		tasks
	};
}

/** The JSON feed is authoritative. SSE commit notices invalidate it. */
export class Taskboard {
	board: Board;
	#commit?: string;
	#stop = new AbortController();
	#config: Config;
	#changed: () => void;

	constructor(config: Config, changed: () => void) {
		this.#config = config;
		this.#changed = changed;
		this.board = {
			url: config.taskboard?.url ?? '',
			loaded: !config.taskboard,
			error: null,
			projects: [],
			tasks: []
		};
	}

	async start() {
		const signal = this.#stop.signal;
		let retry = 2000;
		if (!this.board.url) return;
		while (!signal.aborted) {
			try {
				await this.#load();
				await this.#follow(() => (retry = 2000));
				throw new Error('Stream closed');
			} catch (error) {
				if (signal.aborted) return;
				const reason = error instanceof z.ZodError ? 'Invalid task data' : (error as Error).message;
				this.board = { ...this.board, error: `Task board offline · ${reason}. Retrying…` };
				this.#changed();
			}
			await delay(retry, undefined, { signal }).catch(() => {});
			retry = Math.min(30000, retry * 2);
		}
	}

	stop() {
		this.#stop.abort();
	}

	async #load() {
		const signal = AbortSignal.any([this.#stop.signal, AbortSignal.timeout(15000)]);
		const response = await fetch(this.board.url + '/data.json', { signal, redirect: 'error' });
		if (!response.ok) throw new Error('HTTP ' + response.status);
		const { commit, ...data } = parseTasks(await response.json(), this.#config);
		this.#commit = commit;
		this.board = { ...this.board, ...data, loaded: true, error: null };
		this.#changed();
	}

	async #follow(connected: () => void) {
		const abort = new AbortController();
		const signal = AbortSignal.any([abort.signal, this.#stop.signal]);
		let timer = setTimeout(() => abort.abort(), 15000);
		try {
			const res = await fetch(this.board.url + '/events', { signal, redirect: 'error' });
			if (!res.ok || !res.body) throw new Error('HTTP ' + res.status);
			let pending = '';
			for await (const chunk of res.body.pipeThrough(new TextDecoderStream())) {
				clearTimeout(timer);
				timer = setTimeout(() => abort.abort(), 50000);
				const events = (pending + chunk).split(/\r?\n\r?\n/);
				pending = events.pop()!;
				if (pending.length > 65536) throw new Error('Invalid task stream');
				const commit = events.map((e) => e.match(/^data: *(.*)$/m)?.[1]).findLast(Boolean);
				if (commit && commit !== this.#commit) await this.#load();
				connected();
			}
		} finally {
			clearTimeout(timer);
			abort.abort();
		}
	}
}
