import { overview } from './overview.ts';
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { z } from 'zod';
import type { Actions } from './actions.ts';
import { Conflict } from './workspace.ts';
import type { Source } from './live.ts';
import type { StreamEvent } from '../lib/types.ts';

function stream(source: Source, res: ServerResponse) {
	res.writeHead(200, {
		'Content-Type': 'text/event-stream',
		'Cache-Control': 'no-store',
		'X-Accel-Buffering': 'no'
	});
	function push(event: StreamEvent) {
		if (res.writableLength > 4 * 1024 * 1024) return res.destroy();
		res.write('data: ' + JSON.stringify(event) + '\n\n');
	}
	push(source.snapshot());
	const unsubscribe = source.subscribe(push);
	const heartbeat = setInterval(() => push({ type: 'ping' }), 8000);
	res.on('close', () => {
		clearInterval(heartbeat);
		unsubscribe();
	});
}

async function body(req: IncomingMessage) {
	const chunks: Buffer[] = [];
	let size = 0;
	for await (const chunk of req) {
		size += chunk.length;
		if (size > 64000) throw new Conflict('Reply is too long.');
		chunks.push(chunk);
	}
	return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

export function apiServer(source: Source, actions: Actions) {
	return createServer(async (req, res) => {
		const host = req.headers.host;
		const origin = req.headers.origin;
		const localPort = req.socket.localPort;
		const path = req.url?.split('?')[0];
		const callback = path === '/oauth/callback' && req.method === 'GET';
		res.setHeader('X-Content-Type-Options', 'nosniff');
		res.setHeader('X-Frame-Options', 'DENY');
		res.setHeader('Referrer-Policy', 'no-referrer');
		res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
		if (
			!['localhost:' + localPort, '127.0.0.1:' + localPort].includes(host ?? '') ||
			(!callback &&
				((origin && origin !== 'http://' + host) ||
					(req.headers['sec-fetch-site'] === 'cross-site' && path?.startsWith('/api/'))))
		) {
			res.writeHead(403).end();
			return;
		}
		if (callback && actions.t3) {
			try {
				const params = new URL(req.url!, 'http://' + host).searchParams;
				await actions.t3.callback(params.get('code') ?? '', params.get('state'));
				res
					.writeHead(200, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' })
					.end('Sign-in complete. Return to Tuneiform.');
			} catch {
				res
					.writeHead(400, { 'Content-Type': 'text/plain' })
					.end('T3 sign-in failed. Return to Tuneiform to try again.');
			}
			return;
		}

		if (path === '/api/v1/events' && req.method === 'GET') return stream(source, res);
		res.setHeader('Cache-Control', 'no-store');
		res.setHeader('Content-Type', 'application/json');
		if (path === '/api/v1/board' && req.method === 'GET') {
			res.end(JSON.stringify(source.snapshot().board));
			return;
		}
		if (path === '/api/v1/overview' && req.method === 'GET') {
			res.end(JSON.stringify(overview(source.snapshot())));
			return;
		}
		if (path === '/api/v1/state' && req.method === 'GET') {
			res.end(JSON.stringify(source.snapshot()));
			return;
		}
		if (path !== '/api/v1/command') {
			res.writeHead(404).end('{}');
			return;
		}
		if (
			req.method !== 'POST' ||
			!origin ||
			req.headers['content-type'] !== 'application/json' ||
			req.headers['x-tuneiform'] !== '1'
		) {
			res.writeHead(403).end('{}');
			return;
		}
		try {
			const input = await body(req);
			const output = await actions.command(input);
			res.end(JSON.stringify(output));
		} catch (e) {
			const invalid = e instanceof z.ZodError || e instanceof SyntaxError;
			const error =
				e instanceof Conflict
					? e.message
					: invalid
						? 'Invalid request.'
						: 'Could not confirm with the source. Check the original before retrying.';
			res.writeHead(e instanceof Conflict ? 409 : invalid ? 400 : 502).end(JSON.stringify({ error }));
		}
	});
}
