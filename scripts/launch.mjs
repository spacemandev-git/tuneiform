// Shared by the Windows and Unix archive entry points.
import { resolve } from 'node:path';
import { readFileSync } from 'node:fs';

process.chdir(resolve(import.meta.dirname, '..'));
const args = process.argv.slice(2);
if (args.includes('--help')) {
	console.log('Usage: tuneiform [--demo] [--mac | --server] | --mcp | --check | --version');
} else if (args.includes('--version')) {
	console.log('Tuneiform ' + JSON.parse(readFileSync('package.json', 'utf8')).version);
} else if (args.length === 1 && args[0] === '--mcp') {
	await import('../src/agent.ts');
} else if (args.length === 1 && args[0] === '--check') {
	await import('./terminal.mjs');
} else if (!args.every((arg) => ['--mac', '--server', '--demo'].includes(arg))) {
	console.error('Unknown option. Run tuneiform --help for usage.');
	process.exitCode = 1;
} else if (args.includes('--server')) {
	await import('../src/server/main.ts');
} else {
	await import('./terminal.mjs');
}
