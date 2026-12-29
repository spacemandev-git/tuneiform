import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';
import { z } from 'zod';
import type { Board, Task } from '../lib/types.ts';
import { Conflict } from './workspace.ts';
import { Login, endpoint } from './oauth.ts';
import { discover, threadLink, type Host } from './discovery.ts';
import type { Config } from './config.ts';

export class T3 {
	#login: Login;
	#client?: Client;
	#transport?: StreamableHTTPClientTransport;
	#config: Config;
	#changed: () => void;
	#tracked: () => Task[];
	#timer?: NodeJS.Timeout;
	#epoch = 0;
	#busy = false;
	#tools = new Set<string>();
	hosts: Host[] = [];
	homeId?: string;
	state: NonNullable<Board['connection']> = { status: 'disconnected' };

	constructor(config: Config, port: number, changed: () => void, tracked: () => Task[] = () => []) {
		this.#tracked = tracked;
		this.#config = config;
		this.#login = new Login(port);
		this.#changed = changed;
	}
	start() {
		if (this.#login.url) void this.connect(this.#login.url.href);
	}
	async connect(value: string) {
		if (this.#busy) throw new Conflict('Connection in progress.');
		let url: URL;
		try {
			url = endpoint(value);
		} catch {
			throw new Conflict('Use the T3 HTTPS or loopback MCP URL.');
		}
		this.stop();
		this.#busy = true;
		this.#tools.clear();
		this.homeId = undefined;
		this.hosts = [];
		this.#login.select(url);
		this.state = { status: 'connecting', host: url.host };
		this.#changed();
		const transport = (this.#transport = new StreamableHTTPClientTransport(url, {
			authProvider: this.#login
		}));
		const client = (this.#client = new Client({ name: 'Tuneiform', version: '0.1.0' }));
		try {
			await client.connect(transport, { timeout: 20000 });
			const seen = new Set<string>();
			let cursor: string | undefined;
			do {
				const page = await client.listTools(cursor ? { cursor } : undefined, { timeout: 15000 });
				for (const tool of page.tools) this.#tools.add(tool.name);
				cursor = page.nextCursor;
				if (cursor && seen.has(cursor)) throw new Error('Repeated tools cursor');
				if (cursor) seen.add(cursor);
			} while (cursor);
			if (!this.#tools.has('t3_environment_read') || !this.#tools.has('t3_thread_list'))
				throw new Error('Not T3');
			this.#login.save();
			await this.#poll(this.#epoch);
		} catch {
			this.state = this.#login.redirect
				? { status: 'authorizing', host: url.host }
				: { status: 'error', host: url.host, error: 'Cannot connect to T3. Check the MCP URL and access.' };
			this.#changed();
		} finally {
			this.#busy = false;
		}
		return { authorize: this.#login.redirect?.href, status: this.state.status };
	}
	async callback(code: string, state: string | null) {
		this.#login.verify(state);
		if (!this.#transport || !this.#login.url || !code) throw new Conflict('Restart sign-in.');
		await this.#transport.finishAuth(code);
		await this.connect(this.#login.url.href);
	}
	stop() {
		++this.#epoch;
		clearTimeout(this.#timer);
		void this.#client?.close().catch(() => {});
		this.#client = undefined;
		this.#transport = undefined;
	}
	disconnect() {
		if (this.#busy) throw new Conflict('Connection in progress.');
		this.stop();
		this.#login.forget();
		this.hosts = [];
		this.homeId = undefined;
		this.state = { status: 'disconnected' };
		this.#changed();
	}
	async call(name: string, args: Record<string, unknown>) {
		if (!this.#client || !this.#tools.has(name))
			throw new Conflict('This tool is unavailable. Check your T3 permissions.');
		const result = await this.#client.callTool({ name, arguments: args }, undefined, { timeout: 20000 });
		if (result.isError)
			throw new Conflict('T3 declined the request. Check your access and the current thread state.');
		if (result.structuredContent) return result.structuredContent;
		const block = z
			.array(z.object({ type: z.string(), text: z.string().optional() }))
			.parse(result.content)
			.find((c) => c.type === 'text');
		if (!block?.text) throw new Error('No MCP result');
		return JSON.parse(block.text) as unknown;
	}
	async #poll(epoch: number) {
		try {
			const result = await discover(
				(n, a) => {
					if (epoch !== this.#epoch) throw new Error('T3 connection changed');
					return this.call(n, a);
				},
				this.#config.t3.includeSettled,
				this.hosts,
				this.#tracked()
			);
			if (epoch !== this.#epoch) return;
			this.hosts = result.hosts;
			this.homeId = result.homeId;
			this.state = {
				status: 'connected',
				host: this.state.host,
				updated: Date.now(),
				error: result.warning,
				canLaunch: this.#tools.has('t3_thread_launch'),
				canSend: this.#tools.has('t3_thread_send')
			};
		} catch {
			if (epoch !== this.#epoch) return;
			this.state = {
				status: this.#login.redirect ? 'authorizing' : 'error',
				host: this.state.host,
				error: 'T3 update failed. Check the connection.'
			};
			this.hosts = this.hosts.map((h) => ({ ...h, status: 'down', error: 'T3 disconnected' }));
		}
		this.#changed();
		if (this.state.status !== 'authorizing')
			this.#timer = setTimeout(() => {
				if (this.state.status === 'error' && this.#login.url) void this.connect(this.#login.url.href);
				else void this.#poll(epoch);
			}, this.#config.t3.refreshSeconds * 1000);
	}

	scope(machineId: string) {
		if (
			this.state.status !== 'connected' ||
			!this.hosts.some((h) => h.id === machineId && h.status === 'live')
		)
			throw new Conflict('That T3 environment is unavailable.');
		return machineId === this.homeId ? {} : { environmentId: machineId };
	}
	async launch(
		machineId: string,
		projectId: string,
		title: string,
		message: string,
		clientRequestId: string
	) {
		const result = await this.call('t3_thread_launch', {
			...this.scope(machineId),
			projectId,
			workspaceStrategy: { type: 'worktree' },
			title,
			message,
			clientRequestId
		});
		const launch = z.object({ threadId: z.string().min(1), link: z.string().nullish() }).parse(result);
		return { id: launch.threadId, link: threadLink(launch.link) };
	}
	async answer(
		machineId: string,
		threadId: string,
		requestId: string,
		answers: Record<string, string | string[]>
	) {
		await this.call('t3_pending_request', {
			...this.scope(machineId),
			threadId,
			requestId,
			action: 'respond',
			answers
		});
	}
	async send(machineId: string, threadId: string, message: string) {
		await this.call('t3_thread_send', { ...this.scope(machineId), threadId, message, mode: 'auto' });
	}
	async report(machineId: string, threadId: string) {
		const raw = await this.call('t3_thread_read', {
			...this.scope(machineId),
			threadId,
			view: 'messages',
			limit: 6,
			maxCharsPerItem: 12000
		});
		const result = z
			.object({ items: z.array(z.object({ type: z.string(), text: z.string().nullish() })) })
			.parse(raw);
		return result.items.find((item) => item.type.includes('assistant'))?.text ?? null;
	}
}
