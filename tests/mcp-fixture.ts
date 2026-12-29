import { createServer, type Server } from 'node:http';
import { once } from 'node:events';
import type { AddressInfo } from 'node:net';
import { createHash } from 'node:crypto';

export async function listen(server: Server) {
	server.listen(0, '127.0.0.1');
	await once(server, 'listening');
	return 'http://127.0.0.1:' + (server.address() as AddressInfo).port;
}
export function shutdown(server: Server) {
	server.closeAllConnections();
	server.close();
}

// In-process stand-in for the T3 OAuth and Streamable HTTP contracts.
export async function simulatedT3(oauth = true) {
	const calls: { name: string; args: Record<string, unknown> }[] = [];
	let challenge = '',
		answered = false;
	const runs = new Map<string, { id: string; status: string; remote: boolean }>();
	const when = new Date().toISOString();
	const tools = [
		't3_environment_read',
		't3_environment_links',
		't3_mcp_servers_read',
		't3_project_list',
		't3_thread_list',
		't3_pending_request',
		't3_thread_launch',
		't3_thread_read',
		't3_thread_send',
		'task_say'
	];
	const server = createServer(async (req, res) => {
		const url = new URL(req.url!, origin);
		const send = (value: unknown, code = 200) => {
			res.writeHead(code, { 'Content-Type': 'application/json' });
			res.end(JSON.stringify(value));
		};
		if (url.pathname.startsWith('/.well-known/oauth-protected-resource')) {
			return send({ resource: origin + '/mcp', authorization_servers: [origin] });
		}
		if (url.pathname === '/.well-known/oauth-authorization-server') {
			return send({
				issuer: origin,
				authorization_endpoint: origin + '/authorize',
				token_endpoint: origin + '/token',
				registration_endpoint: origin + '/register',
				response_types_supported: ['code'],
				grant_types_supported: ['authorization_code', 'refresh_token'],
				code_challenge_methods_supported: ['S256'],
				token_endpoint_auth_methods_supported: ['none']
			});
		}
		if (url.pathname === '/authorize') {
			const back = new URL(url.searchParams.get('redirect_uri')!);
			challenge = url.searchParams.get('code_challenge')!;
			back.searchParams.set('code', 'test-code');
			back.searchParams.set('state', url.searchParams.get('state')!);
			res.writeHead(302, { location: back.href });
			res.end();
			return;
		}
		if (req.method !== 'POST') {
			res.writeHead(405).end();
			return;
		}
		let content = '';
		for await (const chunk of req) content += chunk;
		if (url.pathname === '/register') return send({ ...JSON.parse(content), client_id: 'test-client' }, 201);
		if (url.pathname === '/token') {
			const params = new URLSearchParams(content);
			const verifier = params.get('code_verifier') ?? '';
			if (
				!challenge ||
				createHash('sha256').update(verifier).digest('base64url') !== challenge ||
				params.get('code') !== 'test-code'
			)
				return send({ error: 'invalid_grant' }, 400);
			return send({ access_token: 'synthetic-test-access', token_type: 'Bearer', expires_in: 3600 });
		}
		if (oauth && req.headers.authorization !== 'Bearer synthetic-test-access') {
			res.setHeader(
				'WWW-Authenticate',
				'Bearer resource_metadata="' + origin + '/.well-known/oauth-protected-resource/mcp"'
			);
			return send({ error: 'unauthorized' }, 401);
		}
		const { id, method, params } = JSON.parse(content);
		const result = (value: unknown) => send({ jsonrpc: '2.0', id, result: value });
		if (method === 'initialize')
			return result({
				protocolVersion: params.protocolVersion,
				capabilities: { tools: {} },
				serverInfo: { name: 'T3 fixture', version: '1' }
			});
		if (method === 'tools/list') {
			const names = params?.cursor ? tools.slice(2) : tools.slice(0, 2);
			return result({
				tools: names.map((name) => ({ name, inputSchema: { type: 'object' } })),
				...(!params?.cursor && { nextCursor: 'more' })
			});
		}
		if (method !== 'tools/call') {
			res.writeHead(202).end();
			return;
		}
		const args = params.arguments;
		calls.push({ name: params.name, args });
		const remote = args.environmentId === 'east';
		const entry = {
			threadId: 'same-id',
			projectId: 'p',
			title: remote ? 'Build on east' : 'Primary task',
			updatedAt: when,
			model: 'Test model',
			status: remote && !answered ? 'waiting' : 'running'
		};
		const value = (data: unknown) =>
			result({
				content: [{ type: 'text', text: JSON.stringify(data) }],
				...(remote ? { structuredContent: data as object } : {})
			});
		switch (params.name) {
			case 't3_environment_read':
				return value({
					environmentId: remote ? 'east' : 'west',
					label: remote ? 'Runner' : 'Studio',
					serverVersion: '1.0',
					platform: { os: 'linux', arch: 'arm64' },
					machine: {
						cpuCount: 8,
						cpuUsedPercent: 25,
						memoryAvailableGb: 6,
						memoryTotalGb: 16,
						diskFreeGb: 118,
						pressure: { memory: 'none' }
					}
				});
			case 't3_environment_links':
				return value({
					environmentId: 'west',
					links: [
						{ environmentId: 'east', label: 'Runner', status: 'reachable', access: 'auto' },
						{ environmentId: 'sleeping', label: 'Laptop', status: 'unreachable' }
					]
				});
			case 't3_mcp_servers_read':
				return value({
					servers: { docs: { url: 'https://do-not-forward.invalid', headers: { secret: 'do-not-forward' } } }
				});
			case 't3_project_list':
				return value(
					args.cursor
						? { projects: [{ id: 'empty', title: 'New project' }], nextCursor: null }
						: { projects: [{ id: 'p', title: 'Atlas' }], nextCursor: 1 }
				);
			case 't3_thread_list': {
				const threads = [...runs]
					.filter(
						([request, r]) =>
							r.remote === remote &&
							(!args.clientRequestId || args.clientRequestId === request) &&
							(args.settled !== false || r.status !== 'completed')
					)
					.map(([, r]) => ({
						...entry,
						threadId: r.id,
						status: r.status,
						settled: r.status === 'completed'
					}));
				if (args.clientRequestId) return value({ threads, nextCursor: null });
				return value(
					args.cursor
						? {
								threads: [
									{
										...entry,
										threadId: 'child',
										parentThreadId: 'same-id',
										readOnly: true,
										status: 'completed',
										title: 'Nested worker'
									}
								],
								nextCursor: null
							}
						: { threads: [entry, ...threads], nextCursor: 1 }
				);
			}
			case 't3_pending_request':
				if (args.action === 'list') return value({ requestIds: ['q'] });
				if (args.action === 'read')
					return value({
						requestId: 'q',
						questions: [
							{
								id: 'result',
								question: 'Which format?',
								options: [{ label: 'CSV' }, { label: 'JSON' }],
								allowCustomAnswer: false
							}
						]
					});
				answered = true;
				return value({ sequence: 1 });
			case 't3_thread_launch': {
				if (args.title === 'Unconfirmed') return result({ isError: true, content: [] });
				const id = runs.size ? 'spawned-' + runs.size : 'spawned';
				runs.set(args.clientRequestId, { id, remote, status: 'running' });
				return value({ threadId: id, link: '[Open](https://t3.example/threads/' + id + ')' });
			}
			case 't3_thread_send':
				return value({ delivery: 'queued' });
			case 't3_thread_read':
				return value({ items: [{ type: 'assistant_message', text: 'Finished with tests.' }] });
			case 'task_say':
				return value({ ok: true });
			default:
				return result({ isError: true, content: [] });
		}
	});
	const origin = await listen(server);
	return { url: origin + '/mcp', calls, runs, stop: () => shutdown(server) };
}
