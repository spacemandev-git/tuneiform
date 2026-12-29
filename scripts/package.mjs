// Assemble in a fresh directory. Ship only the runtime, compiled frontends and server files.
import { execFileSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { createServer } from 'node:net';
import { once } from 'node:events';

const win = process.platform === 'win32';
const platform = { darwin: 'macos', win32: 'windows', linux: 'linux' }[process.platform];
const { version } = JSON.parse(readFileSync('package.json', 'utf8'));
const manifest = readFileSync('terminal/package.blood', 'utf8');
if (!manifest.includes('version: "' + version + '"'))
	throw new Error('Node and Blood package versions disagree.');
if (process.env.GITHUB_REF_TYPE === 'tag' && process.env.GITHUB_REF_NAME !== 'v' + version)
	throw new Error('The tag must match both package versions.');
const name = 'tuneiform-v' + version + '-' + platform + '-' + process.arch;
const extension = win ? '.zip' : '.tar.gz';
const scratch = mkdtempSync(join(tmpdir(), 'tuneiform-'));
const outer = join(scratch, name);
const mac = platform === 'macos';
const contents = join(outer, 'Tuneiform.app', 'Contents');
const root = mac ? join(contents, 'Resources') : outer;
const archive = join(scratch, name + extension);
const bloodVersion = manifest.match(/toolchain: "([^"]+)"/)[1];
const bloodRoot = process.env.BLOOD_ROOT ?? join(homedir(), '.blood', 'toolchains', 'v' + bloodVersion);

function copy(source, destination = source) {
	const path = join(root, destination);
	mkdirSync(dirname(path), { recursive: true });
	cpSync(source, path, { recursive: true });
}

async function stage() {
	for (const path of [
		'package.json',
		'package-lock.json',
		'scripts/launch.mjs',
		'scripts/terminal.mjs',
		'README.md',
		'tuneiform.example.json',
		...(mac ? ['terminal/tuneiform-mac'] : []),
		win ? 'terminal/tuneiform.exe' : 'terminal/tuneiform'
	])
		copy(path);
	const tracked = execFileSync(
		'git',
		['ls-files', '-z', '--', 'src/server', 'src/agent.ts', 'src/lib', 'docs'],
		{ encoding: 'utf8' }
	);
	for (const path of tracked.split('\0')) {
		if (/\.(ts|md|png)$/.test(path)) copy(path);
	}
	// Install from the checked-in lock in isolation, without local links or lifecycle hooks.
	execFileSync(
		process.execPath,
		[
			process.env.npm_execpath,
			'ci',
			'--omit=dev',
			'--no-bin-links',
			'--ignore-scripts',
			'--no-audit',
			'--no-fund'
		],
		{ cwd: root, stdio: 'inherit' }
	);
	copy(process.execPath, win ? 'runtime/node.exe' : 'runtime/node');
	const license = resolve(dirname(process.execPath), win ? '.' : '..', 'LICENSE');
	if (existsSync(license)) copy(license, 'runtime/LICENSE');
	else {
		const response = await fetch(
			'https://raw.githubusercontent.com/nodejs/node/' + process.version + '/LICENSE'
		);
		if (!response.ok) throw new Error('Could not retrieve Node license');
		writeFileSync(join(root, 'runtime', 'LICENSE'), await response.text());
	}
	for (const file of ['LICENSE', 'THIRD-PARTY-NOTICES.md', 'UNICODE-LICENSE.txt'])
		copy(join(bloodRoot, file), 'terminal/' + file);
	if (win)
		writeFileSync(
			join(root, 'tuneiform.cmd'),
			'@echo off\r\n"%~dp0runtime\\node.exe" "%~dp0scripts\\launch.mjs" %*\r\n'
		);
	else {
		const launcher = (path, folder, flag = '') =>
			writeFileSync(
				path,
				'#!/bin/sh\nset -eu\ncd "$(dirname "$0")' +
					folder +
					'"\nexec ./runtime/node ./scripts/launch.mjs ' +
					flag +
					'"$@"\n',
				{ mode: 0o755 }
			);
		launcher(join(outer, 'tuneiform'), mac ? '/Tuneiform.app/Contents/Resources' : '');
		if (mac) {
			mkdirSync(join(contents, 'MacOS'));
			launcher(join(contents, 'MacOS', 'Tuneiform'), '/../Resources', '--mac ');
			writeFileSync(
				join(contents, 'Info.plist'),
				`<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>com.github.spacemandev-git.tuneiform</string>
  <key>CFBundleName</key><string>Tuneiform</string>
  <key>CFBundleExecutable</key><string>Tuneiform</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>${version}</string>
  <key>CFBundleShortVersionString</key><string>${version}</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>\n`
			);
			execFileSync('plutil', ['-lint', join(contents, 'Info.plist')]);
			cpSync('README.md', join(outer, 'README.md'));
		}
	}
}

async function verify() {
	// Re-extract into a path containing spaces and run that copy with no compiler or npm on PATH.
	const dir = join(scratch, 'installed copy');
	mkdirSync(dir);
	execFileSync('tar', ['-xf', archive, '-C', dir]);
	const socket = createServer().listen(0, '127.0.0.1');
	await once(socket, 'listening');
	const port = socket.address().port;
	await new Promise((resolve) => socket.close(resolve));
	const cwd = join(dir, name);
	const env = {
		...process.env,
		PORT: String(port),
		BLOOD: 'unavailable',
		TUNEIFORM_HOME: join(scratch, 'data')
	};
	for (const key in env) if (key.toLowerCase() === 'path') delete env[key];
	env.PATH = win ? join(process.env.SystemRoot, 'System32') : '/usr/bin:/bin';
	const cmd = win ? process.env.ComSpec : join(cwd, 'tuneiform');
	const run = (arg) =>
		execFileSync(cmd, win ? ['/d', '/c', 'tuneiform.cmd', arg] : [arg], {
			cwd,
			env,
			encoding: 'utf8',
			timeout: 30000
		});
	if (run('--version').trim() !== 'Tuneiform ' + version) throw new Error('Invalid release version');
	run('--check');
	if (mac) {
		const capture = join(scratch, 'mac-demo.png');
		execFileSync(join(cwd, 'Tuneiform.app', 'Contents', 'MacOS', 'Tuneiform'), ['--demo'], {
			cwd,
			env: { ...env, TUNEIFORM_DEMO_SCREENSHOT: capture },
			timeout: 30000
		});
		if (readFileSync(capture).length < 10000) throw new Error('Missing native demo frame');
	}
}

try {
	await stage();
	execFileSync('tar', [win ? '-acf' : '-czf', name + extension, name], {
		cwd: scratch,
		env: { ...process.env, COPYFILE_DISABLE: '1' }
	});
	await verify();
	mkdirSync('release', { recursive: true });
	copyFileToRelease();
} finally {
	rmSync(scratch, { recursive: true, force: true });
}

function copyFileToRelease() {
	const path = join('release', name + extension);
	cpSync(archive, path);
	console.log('Verified ' + path);
}
