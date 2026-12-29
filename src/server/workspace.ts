import { DatabaseSync } from 'node:sqlite';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
import { randomUUID } from 'node:crypto';
import type { Board, Decision, Task, WorkspaceData } from '../lib/types.ts';
import { version } from '../lib/swarm.ts';

import { dataDir } from './config.ts';
import { join } from 'node:path';

export class Conflict extends Error {}

const defaults =
	'Keep progress, blockers and handoffs on the task board. Ask for decisions there. Treat recorded operator decisions as authoritative. Include verification and remaining risks when requesting review.';

export class Workspace {
	#db: DatabaseSync;

	#changed: () => void;
	#targets: WorkspaceData['targets'] = [];
	constructor(changed: () => void, path = join(dataDir, 'board.sqlite')) {
		this.#changed = changed;
		if (path !== ':memory:') mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
		this.#db = new DatabaseSync(path);
		this.#db.exec(`
			PRAGMA busy_timeout=3000;
			CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
			CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
			CREATE TABLE IF NOT EXISTS decisions(at INTEGER, project TEXT, task TEXT, text TEXT NOT NULL);
			CREATE TABLE IF NOT EXISTS marks(task TEXT PRIMARY KEY, version TEXT NOT NULL, until INTEGER NOT NULL);
		`);
	}
	merge(board: Board, targets: WorkspaceData['targets'] = []): Board {
		this.#targets = targets;
		const local = this.#db
			.prepare('SELECT payload FROM tasks ORDER BY rowid DESC')
			.all()
			.map((row) => JSON.parse(String(row.payload)) as Task);
		const projects = [...board.projects];
		for (const t of local) {
			if (!projects.some((p) => p.name === t.project))
				projects.push({
					name: t.project,
					title: targets.find((p) => p.project === t.project)?.title ?? t.project
				});
		}
		const guidance = String(
			this.#db.prepare("SELECT value FROM settings WHERE key='guidance'").get()?.value ?? defaults
		);
		const decisions = this.#db
			.prepare('SELECT * FROM decisions ORDER BY rowid DESC')
			.all() as unknown as Decision[];
		const marks = Object.fromEntries(
			this.#db
				.prepare('SELECT * FROM marks')
				.all()
				.map((r) => [r.task, { version: String(r.version), until: Number(r.until) }])
		);
		return {
			...board,
			projects,
			tasks: [...local, ...board.tasks],
			workspace: {
				targets: this.#targets,
				decisions,
				guidance,
				marks,
				dispatch: !!board.connection?.canLaunch,
				swarm:
					!board.demo &&
					this.#db.prepare("SELECT value FROM settings WHERE key='swarm'").get()?.value !== 'off',
				slots: {}
			}
		};
	}
	swarm(enabled: boolean) {
		this.#db.prepare("INSERT OR REPLACE INTO settings VALUES ('swarm',?)").run(enabled ? 'on' : 'off');
		this.#changed();
	}
	guide(text: string) {
		this.#db.prepare("INSERT OR REPLACE INTO settings VALUES ('guidance',?)").run(text);
		this.#changed();
	}
	decide(project: string | null, task: string | null, text: string) {
		this.#db.prepare('INSERT INTO decisions VALUES (?,?,?,?)').run(Date.now(), project, task, text);
		this.#changed();
	}
	mark(t: Task, action: 'handle' | 'snooze' | 'reopen') {
		if (action === 'reopen') this.#db.prepare('DELETE FROM marks WHERE task=?').run(t.id);
		else
			this.#db
				.prepare('INSERT OR REPLACE INTO marks VALUES (?,?,?)')
				.run(t.id, version(t), action === 'handle' ? 0 : Date.now() + 3600000);
		this.#changed();
	}
	create(title: string, brief: string, project: string, urgent: boolean, t3Project?: string) {
		if (t3Project && !this.#targets.some((t) => t.id === t3Project))
			throw new Conflict('Unknown T3 project.');
		const task: Task = {
			id: 'local-' + randomUUID().slice(0, 12),
			local: true,
			t3Project,
			title,
			brief,
			project,
			urgent,
			state: 'open',
			who: null,
			on: null,
			branch: null,
			changed: Date.now(),
			asks: false,
			why: '',
			replies: 0,
			last: null,
			log: [],
			canReply: true
		};
		this.#db.prepare('INSERT INTO tasks VALUES (?,?)').run(task.id, JSON.stringify(task));
		this.#changed();
		return task.id;
	}
	update(task: Task, text: string, who: string, state = task.state, asks = false, extra: Partial<Task> = {}) {
		if (!task.local) throw new Conflict('Only local tasks can be updated directly.');
		const changed = Math.max(Date.now(), task.changed + 1);
		const last = { at: changed, text, who };
		const next = {
			...task,
			...extra,
			changed,
			state,
			asks,
			why: state === 'waiting' ? text : '',
			last,
			replies: task.replies + 1,
			log: [...(task.log ?? []), last]
		};
		const result = this.#db
			.prepare('UPDATE tasks SET payload=? WHERE id=? AND payload=?')
			.run(JSON.stringify(next), task.id, JSON.stringify(task));
		if (!result.changes) throw new Conflict('This task changed. Reload and try again.');
		this.#changed();
	}
	close() {
		this.#db.close();
	}
}
