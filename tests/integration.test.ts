import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { overview } from '../src/server/overview.ts';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { simulatedT3, listen, shutdown } from './mcp-fixture.ts';
import { version } from '../src/lib/swarm.ts';
import type { Board, Task } from '../src/lib/types.ts';

const temp = mkdtempSync(join(tmpdir(), 'tuneiform-test-'));
process.env.TUNEIFORM_HOME = temp;
const { parseConfig } = await import('../src/server/config.ts');
const { Live } = await import('../src/server/live.ts');

const { apiServer } = await import('../src/server/http.ts');

test('T3 OAuth, paginated discovery, inbox response, dispatch and durable local board', async (ctx) => {
	const remote = await simulatedT3();
	const config = parseConfig({});
	assert.deepEqual(Object.keys(config), ['t3']);
	const live = new Live(config, 17432);
	const actions = live.actions;
	const server = apiServer(live, actions);
	const origin = await listen(server);
	ctx.after(() => {
		remote.stop();
		shutdown(server);
		live.stop();
		rmSync(temp, { recursive: true, force: true });
	});
	live.start();
	const api = origin + '/api/v1/';
	const command = (data: unknown) =>
		fetch(api + 'command', {
			method: 'POST',
			headers: { origin, 'X-Tuneiform': '1', 'Content-Type': 'application/json' },
			body: JSON.stringify(data)
		});
	const state = async () => (await (await fetch(api + 'board')).json()) as Board;
	const ref = (t: Task) => ({ version: version(t), id: t.id });
	assert.equal((await fetch(api + 'command', { method: 'POST' })).status, 403);
	assert.equal((await fetch(api + 'state', { headers: { origin: 'https://other.invalid' } })).status, 403);
	assert.equal((await command({ type: 'connect', url: 'http://remote.test/mcp' })).status, 409);
	const login = (await (await command({ type: 'connect', url: remote.url })).json()) as {
		authorize: string;
		status: string;
	};
	assert.equal(login.status, 'authorizing');
	const redirect = await fetch(login.authorize, { redirect: 'manual' });
	const back = new URL(redirect.headers.get('location')!);
	assert.equal((await fetch(origin + '/oauth/callback?code=no&state=wrong')).status, 400);
	const callback = await fetch(origin + back.pathname + back.search, { redirect: 'manual' });
	assert.equal(callback.status, 200);
	assert.match(await callback.text(), /Return to Tuneiform/);
	assert.equal((await fetch(origin)).status, 404);
	const board = await state();
	assert.equal(board.connection?.status, 'connected');
	assert.equal(JSON.stringify(board).includes('synthetic-test-access'), false);
	assert.equal(board.projects.length, 4);
	assert.equal(new Set(board.projects.map((p) => p.name)).size, 4);
	assert.equal(board.tasks.length, 4);
	assert.equal(board.tasks.filter((t) => t.thread?.parent).length, 2);
	assert.ok(
		remote.calls
			.filter((c) => c.name === 't3_thread_list')
			.every((c) => c.args.allProjects && c.args.includeSubagents)
	);
	const snapshot = live.snapshot();
	assert.equal(snapshot.machines.length, 3);
	assert.equal(snapshot.machines[2].status, 'down');
	assert.equal(snapshot.machines[0].history.at(-1)?.[1], 2);
	const q = board.tasks.find((t) => t.asks)!;
	const compact = (await (await fetch(api + 'overview')).json()) as ReturnType<typeof overview>;
	assert.equal(compact.hosts[0].cpu, 25);
	assert.equal(compact.hosts[2].cpu, -1);
	assert.deepEqual(compact.hosts[0].history[0].slice(1), [25, 63]);
	assert.equal(compact.services.length, 2);
	assert.equal(compact.services[0].name, 'docs');
	assert.equal(JSON.stringify(snapshot).includes('do-not-forward'), false);
	assert.equal(compact.cards[0].id, q.id);
	assert.equal(compact.cards[0].inbox, 'Open');
	assert.equal(compact.cards[0].version, version(q));
	assert.equal(compact.projects.length, 4);
	for (const child of compact.cards.filter((c) => c.parent)) {
		const parent = compact.cards.find((c) => c.id === child.parent);
		assert.ok(parent);
		assert.equal(parent.machine, child.machine);
		assert.equal(parent.kind, 'thread');
	}
	assert.equal(compact.notes[0].label, 'Agent instructions');
	assert.equal(JSON.stringify(compact).includes('synthetic-test-access'), false);
	const events = await fetch(api + 'events');
	const reader = events.body!.getReader();
	const first = await reader.read();
	assert.match(new TextDecoder().decode(first.value), /^data: \{"type":"snapshot"/);
	await reader.cancel();
	assert.equal(board.inbox?.[0].id, q.id);
	const answer = { type: 'answer', ...ref(q), decision: true, answers: { result: 'CSV' } };
	assert.equal((await command({ ...answer, version: 'stale' })).status, 409);
	assert.equal((await command(answer)).status, 200);
	assert.equal((await command(answer)).status, 409);
	assert.equal(remote.calls.find((c) => c.args.action === 'respond')?.args.environmentId, 'east');
	assert.equal((await command({ type: 'guide', text: 'Post each milestone to the board.' })).status, 200);
	assert.equal((await command({ type: 'swarm', enabled: false })).status, 200);
	const create = await command({
		type: 'create',
		title: 'Ship export',
		project: 'Atlas',
		brief: 'Export data',
		target: q.project,
		urgent: false
	});
	const { id } = (await create.json()) as { id: string };
	const pick = () => live.board.tasks.find((t) => t.id === id)!;
	assert.ok(pick());
	const dispatch = { type: 'dispatch', ...ref(pick()) };
	assert.equal((await command(dispatch)).status, 200);
	assert.equal((await command(dispatch)).status, 409);
	const launch = remote.calls.find((c) => c.name === 't3_thread_launch')!;
	assert.equal(launch.args.environmentId, 'east');
	assert.equal(launch.args.projectId, 'p');
	assert.match(String(launch.args.message), /CSV/);
	assert.match(String(launch.args.message), /Post each milestone/);
	assert.equal(pick().linkedThread, 'spawned');
	const agent = new Client({ name: 'test-worker', version: '1' });
	const worker = new StdioClientTransport({
		command: process.execPath,
		args: ['src/agent.ts'],
		env: { PORT: new URL(origin).port }
	});
	try {
		await agent.connect(worker);
		assert.deepEqual((await agent.listTools()).tools.map((t) => t.name).sort(), [
			'task_show',
			'task_update',
			'tasks_list'
		]);
		const response = await agent.callTool({ name: 'task_show', arguments: { id } });
		assert.match(JSON.stringify(response.content), /Post each milestone/);
		assert.match(JSON.stringify(response.content), /CSV/);
		const question = await agent.callTool({
			name: 'task_update',
			arguments: { id, kind: 'ask', text: 'Ready?' }
		});
		assert.ok(!question.isError);
		assert.equal(pick().asks, true);
		const rejected = await agent.callTool({
			name: 'task_update',
			arguments: { id, kind: 'done', text: 'Closed' }
		});
		assert.equal(rejected.isError, true);
		assert.equal(pick().state, 'waiting');
	} finally {
		await agent.close();
	}
	assert.equal((await command({ type: 'mark', ...ref(pick()), action: 'snooze' })).status, 200);
	assert.equal(live.board.inbox?.find((i) => i.id === id)?.state, 'Snoozed');
	assert.equal(
		(await command({ type: 'reply', ...ref(pick()), decision: true, text: 'Yes', notify: true })).status,
		200
	);
	assert.equal(remote.calls.find((c) => c.name === 't3_thread_send')?.args.threadId, 'spawned');
	assert.equal(pick().state, 'doing');
	assert.equal(
		(await command({ type: 'update', ...ref(pick()), state: 'done', agent: true, text: 'Done' })).status,
		409
	);
	assert.equal(
		(await command({ type: 'update', ...ref(pick()), state: 'review', agent: true, text: 'Verify' })).status,
		200
	);
	assert.equal(live.board.inbox?.find((i) => i.id === id)?.state, 'Open');
	assert.equal((await command({ type: 'mark', ...ref(pick()), action: 'handle' })).status, 200);
	assert.equal((await command({ type: 'report', ...ref(q) })).status, 200);
	assert.ok(readFileSync(join(temp, 'connection.json'), 'utf8').includes('synthetic-test-access'));
	live.stop();
	const restored = new Live(config, 17432);
	try {
		await restored.t3.connect(remote.url);
		assert.equal(restored.t3.state.status, 'connected');
		assert.equal(restored.board.workspace?.swarm, false);
		assert.equal(restored.board.workspace?.decisions.length, 2);
		assert.equal(restored.board.inbox?.find((i) => i.id === id)?.state, 'Handled');
		restored.t3.disconnect();
		assert.equal(restored.board.tasks.length, 1);
		assert.ok(!existsSync(join(temp, 'connection.json')));
	} finally {
		restored.stop();
	}
});
