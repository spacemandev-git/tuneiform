import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { cpSync, existsSync, mkdtempSync, readdirSync, rmSync, statSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const dir = resolve('terminal');
const suffix = process.platform === 'win32' ? '.exe' : '';
const installed = join(homedir(), '.blood', 'bin', 'blood' + suffix);
const compiler = process.env.BLOOD ?? (existsSync(installed) ? installed : 'blood');
const mac = process.argv.includes('--mac');
const binary = join(dir, mac ? 'tuneiform-mac' : 'tuneiform' + suffix);
function bloodIn(cwd, ...args) {
	const result = spawnSync(compiler, args, { cwd, stdio: 'inherit' });
	if (result.error) throw new Error('Install Blood 0.0.26 or set BLOOD to the compiler path. See README.md.');
	if (result.status !== 0) throw new Error('Blood ' + args[0] + ' failed.');
}
const blood = (...args) => bloodIn(dir, ...args);

// Compile the shared model and commands with a separate GUI manifest. The
// portable terminal should never link a desktop toolkit on a headless host.
function buildMac(test = false) {
	const stage = mkdtempSync(join(tmpdir(), 'tuneiform-mac-'));
	try {
		for (const file of readdirSync('macos').filter((f) => /\.(blood|lock)$/.test(f)))
			cpSync(join('macos', file), join(stage, file));
		for (const file of readdirSync(dir).filter(
			(f) => f.endsWith('.blood') && !['package.blood', 'main.blood'].includes(f)
		))
			cpSync(join(dir, file), join(stage, file));
		bloodIn(stage, 'pkg', 'fetch');
		if (test) for (const action of ['test', 'check', 'lint']) bloodIn(stage, action, '--frozen');
		bloodIn(stage, 'build', '--frozen', '-o', join(dir, 'tuneiform-mac'));
	} finally {
		rmSync(stage, { recursive: true, force: true });
	}
}

function build() {
	const modified = statSync(binary, { throwIfNoEntry: false })?.mtimeMs ?? 0;
	if (
		!modified ||
		(existsSync(join(dir, 'package.blood')) &&
			(mac ? [dir, 'macos'] : [dir]).some((folder) =>
				readdirSync(folder).some(
					(f) => /\.(blood|lock)$/.test(f) && statSync(join(folder, f)).mtimeMs >= modified
				)
			))
	) {
		if (mac) buildMac();
		else {
			blood('pkg', 'fetch');
			blood('build', '--frozen', '-o', binary);
		}
	}
}

const check = process.argv.includes('--check');
const demo = check || process.argv.includes('--demo');
const port = Number(process.env.PORT ?? (demo ? 7402 : 7400));
const origin = 'http://127.0.0.1:' + port;
const env = { ...process.env, PORT: String(port), TUNEIFORM_PLATFORM: process.platform };
let server;
let client;
async function ready() {
	const res = await fetch(origin + '/api/v1/overview', {
		signal: AbortSignal.timeout(2000),
		redirect: 'error'
	}).catch((error) => {
		if (error.cause?.code === 'ECONNREFUSED') return null;
		throw error;
	});
	if (!res) return false;
	const data = await res.json().catch(() => null);
	if (!res.ok || !Array.isArray(data?.cards) || data.demo !== demo)
		throw new Error('Port ' + port + ' is in use or running a different mode. Choose another PORT.');
	return true;
}
async function launch() {
	if (mac && process.platform !== 'darwin')
		throw new Error('The native window requires macOS. Run tuneiform without --mac for the terminal.');
	if (!mac && !check && (!process.stdin.isTTY || !process.stdout.isTTY))
		throw new Error('Use an interactive terminal or start the API with --server.');
	if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid PORT');
	build();
	if (!(await ready())) {
		server = spawn(process.execPath, ['src/server/main.ts', ...(demo ? ['--demo'] : [])], {
			env,
			stdio: ['ignore', 'ignore', 'inherit']
		});
		for (let i = 0; !(await ready()); i++) {
			if (server.exitCode !== null || i > 100) throw new Error('Could not start Tuneiform on ' + origin);
			await delay(100);
		}
	}
	client = spawn(binary, check ? ['--check'] : [], { env, stdio: 'inherit' });
	const [code] = await once(client, 'exit');
	process.exitCode = code ?? 1;
}
for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP'])
	process.once(signal, () => {
		if (client) client.kill(signal);
		else process.exit(1);
	});
// Only stop a backend we started. A shared server keeps scheduling after the window closes.
process.on('exit', () => server?.kill());
try {
	if (process.argv.includes('--test')) {
		blood('pkg', 'fetch');
		blood('test', '--frozen');
		blood('check', '--frozen');
		blood('lint', '--frozen');
		blood('build', '--frozen', '-o', binary);
		if (process.platform === 'darwin') buildMac(true);
	} else await launch();
} catch (error) {
	console.error(error.message);
	process.exitCode = 1;
} finally {
	server?.kill();
}
