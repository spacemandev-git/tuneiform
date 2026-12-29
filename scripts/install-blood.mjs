// Install the compiler in the runner's temporary directory. Never change the user's default.
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { appendFileSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { join } from 'node:path';

const versions = {
	'darwin-arm64': ['macos-arm64.tar.gz', 'd057a989731a975d68da322a5cee546b72dff5a0553ae9a7df0bf3cdbe2bf028'],
	'linux-x64': ['linux-x86_64.tar.gz', '48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6'],
	'linux-arm64': ['linux-arm64.tar.gz', '5dfb7513c951b806aa32caf6c2bfedefd07e509571634624f5f27062ad219870'],
	'win32-x64': ['windows-x86_64.zip', '99ce754484151e748bb0a02d67c5e2889c25ba56f1b1a805a28bc4d96d3f3cbb']
};

const version = '0.0.26';
if (!readFileSync('terminal/package.blood', 'utf8').includes('toolchain: "' + version + '"'))
	throw new Error('Update the pinned compiler and archive digests together.');
const [suffix, digest] = versions[process.platform + '-' + process.arch];
const root = mkdtempSync(join(process.env.RUNNER_TEMP, 'blood-'));
const archive = join(root, 'blood-' + version + '-' + suffix);
const url =
	'https://github.com/anomalyco/blood/releases/download/v' + version + '/blood-' + version + '-' + suffix;
execFileSync(
	'curl',
	['--fail', '--location', '--retry', '3', '--silent', '--show-error', '--output', archive, url],
	{ stdio: 'inherit' }
);
if (createHash('sha256').update(readFileSync(archive)).digest('hex') !== digest)
	throw new Error('Blood compiler checksum mismatch');
execFileSync('tar', ['-xf', archive, '-C', root], { stdio: 'inherit' });
rmSync(archive);
const blood = process.platform === 'win32' ? join(root, 'bin', 'blood.exe') : join(root, 'blood');
execFileSync(blood, ['--version'], { stdio: 'inherit' });
appendFileSync(process.env.GITHUB_ENV, 'BLOOD=' + blood + '\nBLOOD_ROOT=' + root + '\n');
