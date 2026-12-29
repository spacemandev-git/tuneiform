import { test } from 'node:test';
import assert from 'node:assert/strict';
import { simulatedT3 } from './mcp-fixture.ts';
import { parseTasks } from '../src/server/taskboard.ts';
import { parseConfig } from '../src/server/config.ts';
import { Workspace } from '../src/server/workspace.ts';
import { Actions } from '../src/server/actions.ts';
import { version, inbox } from '../src/lib/swarm.ts';

test('optional taskboard is read-only until configured and uses task_say for explicit replies', async (ctx) => {
	const remote = await simulatedT3(false);
	const url = new URL(remote.url).origin;
	const data = {
		commit: 'v1',
		projects: [{ name: 'one', title: 'Example' }],
		tasks: [
			{
				id: 'task-1',
				project: 'one',
				title: 'Create a sample',
				prio: 1,
				state: 'waiting',
				asks: true,
				changed: '2026-01-01 12:00',
				replies: [{ who: 'author', text: 'Ready?', at: '2026-01-01T12:00:00Z' }]
			}
		]
	};
	const workspace = new Workspace(() => {}, ':memory:');
	ctx.after(() => {
		remote.stop();
		workspace.close();
	});
	const read = parseConfig({ taskboard: { url } });
	const write = parseConfig({ taskboard: { url, operator: 'operator' } });
	assert.equal(parseTasks(data, read).tasks[0].canReply, false);
	assert.throws(() => parseTasks({ ...data, tasks: [...data.tasks, ...data.tasks] }, read), /Duplicate/);
	const board = workspace.merge({ ...parseTasks(data, write), loaded: true, error: null, url });
	const item = board.tasks[0];
	assert.equal(item.changed, item.last?.at);
	assert.equal(inbox(board)[0].reason, 'Question');
	const api = new Actions(write, () => board, workspace);
	const reply = { type: 'reply', id: item.id, version: version(item), decision: true, text: 'Go ahead' };
	await api.command(reply);
	await assert.rejects(api.command(reply), /already/);
	assert.deepEqual(remote.calls, [
		{ name: 'task_say', args: { id: item.id, as: 'operator', text: '[Decision] Go ahead' } }
	]);
	assert.equal(workspace.merge(board).workspace?.decisions[0].text, 'Go ahead');
});
