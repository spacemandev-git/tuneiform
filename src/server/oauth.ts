import { randomUUID } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import type { OAuthClientProvider } from '@modelcontextprotocol/sdk/client/auth.js';
import type { OAuthClientInformationMixed, OAuthTokens } from '@modelcontextprotocol/sdk/shared/auth.js';
import { dataDir } from './config.ts';

type Session = {
	endpoint: string;
	callback: string;
	client?: OAuthClientInformationMixed;
	tokens?: OAuthTokens;
};

export function endpoint(raw: string) {
	const url = new URL(raw);
	const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
	if (
		(url.protocol !== 'https:' && !(local && url.protocol === 'http:')) ||
		url.username ||
		url.password ||
		url.hash ||
		url.search
	)
		throw new Error('Use an HTTPS or loopback MCP URL without credentials.');
	return url;
}

// Only the SDK sees credentials. The browser gets the authorization redirect once.
export class Login implements OAuthClientProvider {
	#file: string;
	#session?: Session;
	#nonce?: string;
	#verifier?: string;
	redirect?: URL;
	readonly redirectUrl: string;
	constructor(port: number, dir = dataDir) {
		this.redirectUrl = 'http://127.0.0.1:' + port + '/oauth/callback';
		this.#file = join(dir, 'connection.json');
		mkdirSync(dir, { mode: 0o700, recursive: true });
		if (existsSync(this.#file)) {
			const session = JSON.parse(readFileSync(this.#file, 'utf8')) as Session;
			this.#session =
				session.callback === this.redirectUrl
					? session
					: { endpoint: session.endpoint, callback: this.redirectUrl };
		}
	}
	get url() {
		return this.#session ? endpoint(this.#session.endpoint) : null;
	}
	select(url: URL) {
		if (this.url?.href !== url.href) this.#session = { endpoint: url.href, callback: this.redirectUrl };
		this.#nonce = this.#verifier = this.redirect = undefined;
	}
	save() {
		if (!this.#session) return;
		const tmp = this.#file + '.' + randomUUID();
		writeFileSync(tmp, JSON.stringify(this.#session), { mode: 0o600 });
		renameSync(tmp, this.#file);
	}
	forget() {
		this.#session = this.#nonce = this.#verifier = this.redirect = undefined;
		rmSync(this.#file, { force: true });
	}
	get clientMetadata() {
		return {
			client_name: 'Tuneiform',
			redirect_uris: [this.redirectUrl],
			grant_types: ['authorization_code', 'refresh_token'],
			response_types: ['code'],
			token_endpoint_auth_method: 'none'
		};
	}
	state() {
		return (this.#nonce = randomUUID());
	}
	verify(state: string | null) {
		if (!this.#nonce || this.#nonce !== state) throw new Error('Invalid sign-in state');
		this.#nonce = undefined;
		this.redirect = undefined;
	}
	clientInformation() {
		return this.#session?.client;
	}
	saveClientInformation(client: OAuthClientInformationMixed) {
		if (this.#session) this.#session.client = client;
	}
	tokens() {
		return this.#session?.tokens;
	}
	saveTokens(tokens: OAuthTokens) {
		if (this.#session) {
			this.#session.tokens = tokens;
			this.save();
		}
	}
	saveCodeVerifier(code: string) {
		this.#verifier = code;
	}
	codeVerifier() {
		if (!this.#verifier) throw new Error('Restart sign-in');
		return this.#verifier;
	}
	redirectToAuthorization(url: URL) {
		if (
			url.protocol !== 'https:' &&
			!(url.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname))
		)
			throw new Error('Invalid OAuth URL');
		this.redirect = url;
	}
	invalidateCredentials(scope: 'all' | 'client' | 'tokens' | 'verifier' | 'discovery') {
		if (!this.#session) return;
		if (scope === 'all' || scope === 'client') delete this.#session.client;
		if (scope === 'all' || scope === 'tokens') delete this.#session.tokens;
		if (scope === 'all' || scope === 'verifier') this.#verifier = undefined;
	}
}
