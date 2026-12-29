import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';

import { version } from '../lib/swarm.ts';
import { projectTitle } from '../lib/tasks.ts';
import type { Board, Task } from '../lib/types.ts';
import type { Config } from './config.ts';

import { commandSchema } from '../lib/commands.ts';
import { Conflict, type Workspace } from './workspace.ts';

import { ready } from './scheduler.ts';
import type { T3 } from './t3.ts';

async function postTask(config: Config, task: Task, text: string) {
	const board = config.taskboard;
	if (!board?.operator) throw new Conflict('Task replies are disabled.');
	const client = new Client({ name: 'tuneiform', version: '0.1.0' });
	const transport = new StreamableHTTPClientTransport(new URL(board.url + '/mcp'), {
		requestInit: { redirect: 'error' }
	});
	const signal = AbortSignal.timeout(15000);
	try {
		await client.connect(transport, { signal });
		const result = await client.callTool(
			{ name: 'task_say', arguments: { id: task.id, as: board.operator, text } },
			undefined,
			{ signal }
		);
		if (result.isError) throw new Conflict('The board rejected the reply. Check the task before retrying.');
	} finally {
		await client.close();
	}
}

export function briefing(board: Board, t: Task) {
	const decisions = board.workspace!.decisions.filter((d) => !d.project || d.project === t.project);
	return [
		'Work on Tuneiform task ' + t.id + ' in ' + projectTitle(board, t.project) + '.',
		t.title,
		t.brief,
		'Workspace instructions',
		board.workspace!.guidance,
		'Operator decisions, newest first',
		...decisions.map((d) => d.text),
		'Use the task board as the record of work. Read it before changing files and again before handoff.',
		'If Tuneiform MCP tools are available, read the task and use task_update for progress, questions and review. Otherwise use T3 questions for blockers and submit a final report for operator review.',
		'Record proposals as questions. Only the operator decides. If the board is unavailable, say so.'
	].join('\n\n');
}

export class Actions {
	#config: Config;
	#board: () => Board;
	#workspace: Workspace;
	#busy = new Set<string>();
	#sent = new Map<string, string>();
	readonly t3?: T3;
	constructor(config: Config, board: () => Board, workspace: Workspace, t3?: T3) {
		this.t3 = t3;
		this.#config = config;
		this.#board = board;
		this.#workspace = workspace;
	}

	async command(data: unknown) {
		const c = commandSchema.parse(data);
		const b = this.#board();
		const w = this.#workspace;
		switch (c.type) {
			case 'connect':
			case 'disconnect': {
				if (!this.t3) throw new Conflict('Connections are disabled in demo mode.');
				if (c.type === 'connect') return this.t3.connect(c.url);
				this.t3.disconnect();
				return { ok: true };
			}
			case 'swarm':
				if (b.demo) throw new Conflict('Demo work stays on the board.');
				w.swarm(c.enabled);
				return { ok: true };
			case 'guide':
				w.guide(c.text);
				return { ok: true };
			case 'decision':
				w.decide(c.project, null, c.text);
				return { ok: true };
			case 'create':
				return { id: w.create(c.title, c.brief, c.target ?? c.project, c.urgent, c.target) };
		}
		const task = b.tasks.find((t) => t.id === c.id);
		if (!task || version(task) !== c.version)
			throw new Conflict('This item has changed. Reopen it to see the latest update.');
		if (c.type === 'mark') {
			w.mark(task, c.action);
			return { ok: true };
		}
		if (this.#busy.has(task.id)) throw new Conflict('An action on this item is already in progress.');
		if (c.type === 'update') {
			if (!task.local) throw new Conflict('Use the original task board to change this item.');
			if (
				c.agent &&
				(['done', 'dropped', 'open'].includes(c.state) || ['done', 'dropped'].includes(task.state))
			)
				throw new Conflict('Agents can hand off for review. Only the operator closes work.');
			w.update(task, c.text, c.agent ? 'agent' : 'operator', c.state, c.state === 'waiting' && !!c.asks);
			return { ok: true };
		}
		if (c.type === 'dispatch') {
			const target = b.workspace?.targets.find((p) => p.id === task.t3Project);
			if (!ready(task) || !target || !b.workspace?.dispatch || b.demo || !this.t3)
				throw new Conflict('Select a local T3 project and enable dispatch.');
			this.#busy.add(task.id);
			try {
				// Reserve before launching. A timeout may still have started work, so never retry automatically.
				w.update(task, 'Requesting a T3 thread.', 'operator', 'doing', false, {
					who: 'T3',
					machineId: target.machineId,
					on: target.machine
				});
				const reserved = this.#board().tasks.find((t) => t.id === task.id)!;
				try {
					const { id, link } = await this.t3.launch(
						target.machineId,
						target.projectId,
						task.title,
						briefing(b, task),
						task.id
					);
					w.update(reserved, 'T3 thread started.', 'operator', 'doing', false, {
						linkedThread: id,
						linkedUrl: link
					});
					return { threadId: id };
				} catch {
					w.update(reserved, 'Launch unconfirmed. Check T3 before requeuing.', 'operator', 'waiting');
					throw new Conflict('Launch unconfirmed. Check T3 before requeuing.');
				}
			} finally {
				this.#busy.delete(task.id);
			}
		}
		if (c.type === 'report') {
			if (!task.thread || !this.t3) throw new Conflict('No T3 thread selected.');
			return { report: await this.t3.report(task.thread.machineId, task.thread.id) };
		}
		if (c.type === 'answer') {
			const t = task.thread;
			const request = t?.request;
			if (
				!this.t3 ||
				!t ||
				t.readOnly ||
				request?.kind !== 'user_input_request' ||
				!request.questions?.length ||
				this.#sent.get(task.id) === c.version
			)
				throw new Conflict('Resolve this request in T3.');
			if (Object.keys(c.answers).length !== request.questions.length)
				throw new Conflict('Check the number of answers.');
			const notes = request.questions.map((q) => {
				const value = c.answers[q.id];
				if (!Object.hasOwn(c.answers, q.id) || !!q.multiSelect !== Array.isArray(value))
					throw new Conflict('Answer every question.');
				const choices = Array.isArray(value) ? value : [value];
				if (
					new Set(choices).size < (q.minSelections ?? 1) ||
					(q.allowCustomAnswer === false &&
						choices.some((a) => !q.options.some((o) => (o.value ?? o.label) === a)))
				)
					throw new Conflict('Check the selected options.');
				return q.question + ' — ' + choices.join(', ');
			});
			this.#busy.add(task.id);
			try {
				await this.t3.answer(t.machineId, t.id, request.id, c.answers);
				this.#sent.set(task.id, c.version);
				if (c.decision) w.decide(task.project, task.id, notes.join('\n'));
				return { ok: true };
			} finally {
				this.#busy.delete(task.id);
			}
		}
		if (!task.canReply || (!task.local && (b.demo || (!task.thread && b.error))))
			throw new Conflict('Reply in the source application.');
		if (this.#sent.get(task.id) === c.version)
			throw new Conflict('A reply to this update has already been submitted.');
		this.#busy.add(task.id);
		try {
			const text = (c.decision ? '[Decision] ' : '') + c.text;
			if (task.local) {
				w.update(task, text, 'operator', task.asks ? 'doing' : task.state);
			} else if (task.thread) {
				if (!this.t3) throw new Conflict('T3 is offline.');
				await this.t3.send(task.thread.machineId, task.thread.id, c.text);
			} else await postTask(this.#config, task, text);
			if (c.decision) w.decide(task.project, task.id, c.text);
			this.#sent.set(task.id, c.version);
			if (c.notify && task.local && task.linkedThread && task.machineId && this.t3) {
				try {
					await this.t3.send(task.machineId, task.linkedThread, 'Board update for ' + task.id + '\n' + text);
				} catch {
					return { warning: 'Recorded on the board. Delivery to T3 was not confirmed.' };
				}
			}
			return { ok: true };
		} finally {
			this.#busy.delete(task.id);
		}
	}
}
