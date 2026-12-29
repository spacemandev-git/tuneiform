import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';
import { version } from './lib/swarm.ts';
import type { Board } from './lib/types.ts';

const port = Number(process.env.PORT ?? 7400);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid PORT');
const origin = 'http://127.0.0.1:' + port;
const server = new McpServer({ name: 'tuneiform-board', version: '0.1.0' });
const id = z.string().min(1);
const result = (data: unknown) => ({ content: [{ type: 'text' as const, text: JSON.stringify(data) }] });

async function board() {
	const res = await fetch(origin + '/api/v1/board', { signal: AbortSignal.timeout(5000) });
	if (!res.ok) throw new Error('Cannot read Tuneiform');
	return (await res.json()) as Board;
}
async function get(id: string) {
	const b = await board();
	const task = b.tasks.find((t) => t.id === id && t.local);
	if (!task) throw new Error('No such Tuneiform task.');
	const decisions = b.workspace?.decisions.filter((d) => !d.project || d.project === task.project);
	return { task, guidance: b.workspace?.guidance, decisions };
}

server.registerTool(
	'tasks_list',
	{
		description: 'List local Tuneiform tasks and their current stage.',
		inputSchema: { project: z.string().optional() }
	},
	async ({ project }) =>
		result(
			(await board()).tasks
				.filter((t) => t.local && (!project || t.project === project))
				.map(({ id, title, project, state, linkedThread }) => ({ id, title, project, state, linkedThread }))
		)
);
server.registerTool(
	'task_show',
	{
		description:
			'Read a Tuneiform task, its history, workspace instructions and operator decisions before starting work.',
		inputSchema: { id }
	},
	async ({ id }) => result(await get(id))
);
server.registerTool(
	'task_update',
	{
		description:
			'Record progress, ask the operator a question, flag a blocker or submit work for review. Decisions belong to the operator.',
		inputSchema: {
			id,
			kind: z.enum(['progress', 'ask', 'blocked', 'review']),
			text: z.string().trim().min(1).max(8000)
		}
	},
	async ({ id, kind, text }) => {
		const { task } = await get(id);
		const state = { progress: 'doing', ask: 'waiting', blocked: 'waiting', review: 'review' }[kind];
		const response = await fetch(origin + '/api/v1/command', {
			method: 'POST',
			headers: { origin, 'Content-Type': 'application/json', 'X-Tuneiform': '1' },
			body: JSON.stringify({
				type: 'update',
				id,
				version: version(task),
				state,
				agent: true,
				asks: kind === 'ask',
				text
			}),
			signal: AbortSignal.timeout(5000)
		});
		if (!response.ok) throw new Error(await response.text());
		return result({ id, state });
	}
);
await server.connect(new StdioServerTransport());
