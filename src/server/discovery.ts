import { z } from 'zod';
import type { MachineState, Point, Sample, Service, Task, ThreadInfo } from '../lib/types.ts';

export type Call = (name: string, args: Record<string, unknown>) => Promise<unknown>;
export type Host = MachineState & { history: Point[]; readOnly?: boolean };
const link = z.object({
	environmentId: z.string(),
	label: z.string(),
	status: z.string(),
	access: z.string().optional()
});
const environment = z.object({
	environmentId: z.string(),
	label: z.string(),
	serverVersion: z.string().optional(),
	platform: z.object({ os: z.string(), arch: z.string() }).optional(),
	machine: z
		.object({
			cpuCount: z.number().int().positive().max(65536).catch(0),
			cpuUsedPercent: z.number().finite().catch(NaN),
			memoryTotalGb: z.number().catch(0),
			memoryAvailableGb: z.number().catch(0),
			diskFreeGb: z.number().nullable().catch(null),
			pressure: z.record(z.string(), z.string()).optional()
		})
		.optional()
});
const project = z.object({
	id: z.string(),
	title: z.string(),
	deletedAt: z.string().nullish(),
	archivedAt: z.string().nullish()
});
const thread = z.object({
	threadId: z.string(),
	title: z.string(),
	projectId: z.string().nullish(),
	status: z.string(),
	updatedAt: z.string(),
	model: z.string().nullish(),
	providerInstanceId: z.string().optional(),
	link: z.string().nullish(),
	parentThreadId: z.string().nullish(),
	relationshipToParent: z.string().nullish(),
	readOnly: z.boolean().nullish(),
	delegatedFrom: z.object({ environmentId: z.string(), threadId: z.string() }).nullish(),
	waitingForInput: z.boolean().nullish(),
	blockedOnThreadWait: z.boolean().nullish(),
	movedTo: z.unknown().nullish(),
	openPullRequestCount: z.number().nullish(),
	settled: z.boolean().nullish()
});

async function pages<T extends { id: string } | { threadId: string }>(
	call: Call,
	field: 'threads' | 'projects',
	params: Record<string, unknown>,
	schema: z.ZodType<T>
) {
	const rows = new Map<string, T>();
	let cursor = 0;
	do {
		const name = field === 'projects' ? 't3_project_list' : 't3_thread_list';
		const raw = await call(name, { ...params, limit: 100, cursor });
		const page = z.object({ nextCursor: z.number().int().nullish() }).passthrough().parse(raw);
		for (const item of z.array(schema).parse(page[field]))
			rows.set('threadId' in item ? item.threadId : item.id, item);
		if (page.nextCursor == null) break;
		if (page.nextCursor <= cursor) throw new Error('Invalid cursor');
		cursor = page.nextCursor;
	} while (true);
	return [...rows.values()];
}

export function threadLink(value?: string | null) {
	const url = value?.match(/\]\(([^)]+)\)$/)?.[1] ?? value;
	return url && /^(https:\/\/|t3-thread:\/\/)/i.test(url) ? url : undefined;
}

async function question(call: Call, args: Record<string, unknown>) {
	try {
		const { requestIds } = z
			.object({ requestIds: z.array(z.string()) })
			.parse(await call('t3_pending_request', { ...args, action: 'list' }));
		if (!requestIds.length) return null;
		const id = requestIds[0];
		const raw = await call('t3_pending_request', { ...args, action: 'read', requestId: id });
		const { questions } = z
			.object({
				questions: z.array(
					z.object({
						id: z.string(),
						question: z.string(),
						options: z
							.array(
								z.object({
									label: z.string(),
									value: z.string().optional(),
									description: z.string().optional()
								})
							)
							.default([]),
						multiSelect: z.boolean().optional(),
						minSelections: z.number().optional(),
						allowCustomAnswer: z.boolean().optional()
					})
				)
			})
			.parse(raw);
		return { id, kind: 'user_input_request', questions, text: questions.map((q) => q.question).join('\n') };
	} catch {
		return null;
	}
}

// Discard all URLs, arguments, environment, OAuth and header values here.
async function inventory(call: Call, target: Record<string, unknown>): Promise<Service[]> {
	const { servers } = z
		.object({
			servers: z.record(
				z.string(),
				z.object({
					enabled: z.boolean().optional(),
					url: z.string().optional()
				})
			)
		})
		.parse(await call('t3_mcp_servers_read', target));
	return Object.entries(servers).map(([name, item]) => ({
		name,
		enabled: item.enabled !== false,
		transport: item.url ? 'HTTP' : 'stdio'
	}));
}

async function inspect(
	call: Call,
	remote: z.infer<typeof link>,
	home: boolean,
	includeSettled: boolean,
	tracked: Task[],
	previous?: Host
): Promise<Host> {
	const id = remote.environmentId;
	const host: Host = {
		id,
		label: remote.label,
		status: 'down',
		error: null,
		sample: null,
		history: previous?.history ?? [],
		readOnly: remote.access === 'read-only'
	};
	if (remote.status !== 'reachable') return { ...host, error: remote.status };
	const target = home ? {} : { environmentId: id };
	try {
		const e = environment.parse(await call('t3_environment_read', target));
		if (e.environmentId !== id) throw new Error('Environment mismatch');
		host.label = e.label;
		const m = e.machine;
		const count = m?.cpuCount ?? 0;
		const used = m && Number.isFinite(m.cpuUsedPercent) ? m.cpuUsedPercent / 100 : null;
		const memTotal = (m?.memoryTotalGb ?? 0) * 1e9;
		const memUsed = Math.max(0, memTotal - (m?.memoryAvailableGb ?? 0) * 1e9);
		const sample: Sample = {
			mcp: true,
			environmentId: id,
			model: [e.platform?.os, e.platform?.arch].filter(Boolean).join(' · ') || 'T3 Code',
			os: e.platform?.os ?? 'unknown',
			cpuCount: count,
			cpuUnknown: used === null,
			memUsed,
			memTotal,
			pressure: m?.pressure,
			diskFreeGb: m?.diskFreeGb,
			t3Version: e.serverVersion ?? null,
			t3Error: null,
			threads: Object.create(null),
			services: [],
			projects: []
		};
		host.sample = sample;
		host.status = 'live';
		const now = Date.now();
		host.history = [...host.history.filter((p) => p[0] > now - 3600000), [now, (used ?? 0) * count, memUsed]];
		const [projects, threads, services] = await Promise.allSettled([
			pages(call, 'projects', target, project),
			pages(
				call,
				'threads',
				{
					...target,
					allProjects: true,
					archived: false,
					includeSubagents: true,
					...(includeSettled ? {} : { settled: false })
				},
				thread
			),
			inventory(call, target)
		]);
		if (services.status === 'fulfilled') sample.services = services.value;
		if (projects.status === 'fulfilled')
			sample.projects = projects.value
				.filter((p) => !p.deletedAt && !p.archivedAt)
				.map(({ id, title }) => ({ id, title }));
		else sample.t3Error = 'Cannot read projects';
		if (threads.status === 'rejected') {
			sample.t3Error = 'Cannot read threads';
			return host;
		}
		// A fast run can settle between polls. Recover only our missing launches
		// by T3 client request ID rather than downloading every archived thread.
		const ids = new Set(threads.value.map((t) => t.threadId));
		for (const task of tracked) {
			if (task.machineId !== id || !task.linkedThread || ids.has(task.linkedThread)) continue;
			try {
				const rows = await pages(
					call,
					'threads',
					{ ...target, allProjects: true, clientRequestId: task.id },
					thread
				);
				const match = rows.find((t) => t.threadId === task.linkedThread);
				if (match) threads.value.push(match);
			} catch {
				// Keep the reservation until T3 confirms the outcome.
			}
		}
		const titles = new Map(sample.projects!.map((p) => [p.id, p.title]));
		const waiting: Promise<void>[] = [];
		for (const t of threads.value) {
			if (
				t.movedTo ||
				(!includeSettled &&
					t.settled &&
					!tracked.some((task) => task.machineId === id && task.linkedThread === t.threadId))
			)
				continue;
			const active = ['running', 'queued', 'waiting', 'preparing', 'starting'].includes(t.status);
			const info: ThreadInfo = {
				title: t.title,
				model: t.model ?? null,
				provider: t.providerInstanceId,
				projectId: t.projectId ?? undefined,
				project: t.projectId ? (titles.get(t.projectId) ?? t.projectId) : null,
				updatedAt: t.updatedAt,
				link: threadLink(t.link),
				status: t.status,
				run: active ? t.status : null,
				runStartedAt: null,
				relationship: t.relationshipToParent,
				parent: t.parentThreadId ?? t.delegatedFrom?.threadId,
				parentEnvironment: t.delegatedFrom?.environmentId,
				review: t.openPullRequestCount ?? 0,
				waitingForInput: !!t.waitingForInput,
				readOnly: host.readOnly || !!t.readOnly,
				settled: !!t.settled
			};
			sample.threads[t.threadId] = info;
			if ((t.waitingForInput || t.status === 'waiting') && !t.blockedOnThreadWait) {
				waiting.push(
					question(call, { ...target, threadId: t.threadId }).then((q) => {
						info.request = q;
					})
				);
			}
		}
		await Promise.all(waiting);
		return host;
	} catch {
		return { ...host, status: 'down', error: 'T3 environment unavailable', sample: null };
	}
}

export async function discover(
	call: Call,
	includeSettled = false,
	previous: Host[] = [],
	tracked: Task[] = []
) {
	const home = environment.parse(await call('t3_environment_read', {}));
	let warning: string | undefined;
	const links = new Map<string, z.infer<typeof link>>();
	links.set(home.environmentId, { ...home, status: 'reachable' });
	try {
		const result = z.object({ links: z.array(link) }).parse(await call('t3_environment_links', {}));
		for (const item of result.links) if (!links.has(item.environmentId)) links.set(item.environmentId, item);
	} catch {
		warning = 'Linked environments unavailable. Check T3 access.';
	}
	const hosts: Host[] = [];
	// Bound concurrency across large fleets. A down machine remains visible.
	const all = [...links.values()];
	for (let i = 0; i < all.length; i += 4) {
		hosts.push(
			...(await Promise.all(
				all.slice(i, i + 4).map((item) => {
					const primary = item.environmentId === home.environmentId;
					const cached: Call = (name, args) =>
						primary && name === 't3_environment_read' ? Promise.resolve(home) : call(name, args);
					return inspect(
						cached,
						item,
						primary,
						includeSettled,
						tracked,
						previous.find((p) => p.id === item.environmentId)
					);
				})
			))
		);
	}
	return { hosts, warning, homeId: home.environmentId };
}
