import { Actions } from './actions.ts';
import { readConfig, parseConfig } from './config.ts';
import { apiServer } from './http.ts';
import { Live } from './live.ts';
import { Demo } from './demo.ts';

const demo = process.argv.includes('--demo');
const port = Number(process.env.PORT ?? (demo ? 7402 : 7400));
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid PORT');
const config = demo ? parseConfig({}) : readConfig();
const source = demo ? new Demo() : new Live(config, port);
const actions =
	source instanceof Live ? source.actions : new Actions(config, () => source.board, source.workspace);
const server = apiServer(source, actions);
server.listen(port, '127.0.0.1', () => {
	console.log('Tuneiform API' + (demo ? ' · Demo' : '') + '  http://127.0.0.1:' + port + '/api/v1');
	source.start();
});
process.on('exit', () => source.stop());
for (const sig of ['SIGINT', 'SIGTERM', 'SIGHUP'] as const) process.once(sig, () => process.exit(0));
