import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { simulatedT3 } from './mcp-fixture.ts';
import { taskUrl } from '../src/lib/tasks.ts';
import { slots } from '../src/server/scheduler.ts';

const temp = mkdtempSync(join(tmpdir(), 'tuneiform-swarm-'));
process.env.TUNEIFORM_HOME = temp;
const { parseConfig } = await import('../src/server/config.ts');
const { Live } = await import('../src/server/live.ts');

async function until(done: () => boolean) {
	for (let i = 0; i < 200 && !done(); i++) await delay(10);
	assert.ok(done(), 'expected board transition');
}

test('T3 load, reservations, priority, linked projects and automatic refill after settlement', async (ctx) => {
	const remote = await simulatedT3(false);
	const live = new Live(parseConfig({}), 17433);
	ctx.after(() => {
		live.stop();
		remote.stop();
		rmSync(temp, { recursive: true, force: true });
	});
	await live.t3.connect(remote.url);
	const west = live.t3.hosts[0];
	assert.equal(slots(west, []), 6);
	assert.equal(slots(west, [], Date.now() + 31000), 0);
	assert.equal(slots({ ...west, readOnly: true }, []), 0);
	assert.equal(slots({ ...west, status: 'down' }, []), 0);
	assert.equal(slots({ ...west, sample: { ...west.sample!, cpuUnknown: true } }, []), 0);
	assert.equal(slots({ ...west, sample: { ...west.sample!, t3Error: 'Cannot read threads' } }, []), 0);
	assert.equal(slots({ ...west, sample: { ...west.sample!, pressure: { memory: 'severe' } } }, []), 0);
	assert.equal(slots({ ...west, sample: { ...west.sample!, memUsed: 15e9 } }, []), 1);
	const actions = live.actions;
	const queue = (title: string, target?: string, urgent = false) =>
		actions.command({
			type: 'create',
			project: 'Workspace',
			title,
			brief: 'Implement in a worktree',
			target,
			urgent
		});
	assert.equal(live.board.workspace?.swarm, true);
	await actions.command({ type: 'swarm', enabled: false });
	await queue('Board only');
	for (let i = 0; i < 9; i++) await queue('Task ' + i, 't3:west:p');
	await queue('Priority', 't3:west:empty', true);
	await queue('Other environment', 't3:east:p');
	await queue('Unconfirmed', 't3:east:p');
	assert.equal(remote.runs.size, 0);
	const launches = () => remote.calls.filter((c) => c.name === 't3_thread_launch');
	const find = (title: string) => live.board.tasks.find((t) => t.title === title)!;
	await actions.command({ type: 'swarm', enabled: true });
	await until(
		() =>
			live.board.tasks.filter((t) => t.linkedThread).length === 7 && find('Unconfirmed').state === 'waiting'
	);
	assert.equal(launches().length, 8);
	assert.equal(launches()[0].args.title, 'Priority');
	assert.equal(launches()[0].args.projectId, 'empty');
	assert.deepEqual(launches()[0].args.workspaceStrategy, { type: 'worktree' });
	assert.equal(launches().find((c) => c.args.title === 'Other environment')?.args.environmentId, 'east');
	assert.equal(find('Task 5').state, 'open');
	assert.equal(find('Board only').state, 'open');
	assert.equal(live.board.workspace?.slots.west, 0);
	remote.runs.get(find('Task 0').id)!.status = 'completed';
	remote.runs.get(find('Task 1').id)!.status = 'failed';
	// Force the same discovery cycle used by the periodic poll.
	await live.t3.connect(remote.url);
	await until(() => !!find('Task 7').linkedThread);
	assert.equal(find('Task 0').state, 'review');
	assert.equal(
		taskUrl(live.board, find('Task 0')),
		'https://t3.example/threads/' + find('Task 0').linkedThread
	);
	assert.equal(find('Task 1').state, 'waiting');
	assert.equal(find('Task 8').state, 'open');
	assert.equal(launches().length, 11);
	assert.equal(new Set(launches().map((c) => c.args.clientRequestId)).size, 11);
	assert.equal(live.board.workspace?.slots.west, 0);
	// Simulate a process exit after persisting a reservation but before receiving the link.
	const reserved = find('Task 8');
	live.workspace.update(reserved, 'Requesting a T3 thread.', 'operator', 'doing', false, {
		who: 'T3',
		machineId: 'west'
	});
	live.t3.disconnect();
	live.stop();
	const restored = new Live(parseConfig({}), 17433);
	try {
		restored.start();
		assert.equal(restored.board.tasks.find((t) => t.id === reserved.id)?.state, 'waiting');
		assert.equal(restored.board.inbox?.find((item) => item.id === reserved.id)?.state, 'Open');
		assert.equal(launches().length, 11);
	} finally {
		restored.stop();
	}
});
