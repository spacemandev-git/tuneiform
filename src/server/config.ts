import { readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { z } from 'zod';

export const dataDir = process.env.TUNEIFORM_HOME ?? join(homedir(), '.tuneiform');

const id = z.string().regex(/^[a-z0-9][a-z0-9._-]*$/i);
const board = z.strictObject({
	url: z
		.url({ protocol: /^https?$/ })
		.refine((value) => {
			const u = new URL(value);
			return !u.username && !u.password && !u.search && !u.hash;
		}, 'Use the base URL without credentials, query or fragment')
		.transform((s) => s.replace(/\/+$/, '')),
	operator: id.optional()
});
const schema = z.strictObject({
	taskboard: board.optional(),
	t3: z
		.strictObject({
			includeSettled: z.boolean().default(false),
			refreshSeconds: z.number().int().min(5).max(600).default(5)
		})
		.prefault({})
});

export type Config = z.infer<typeof schema>;

export function parseConfig(input: unknown): Config {
	const config = schema.safeParse(input);
	if (!config.success)
		throw new Error(config.error.issues.map((i) => i.path.join('.') + ' — ' + i.message).join('\n'));
	return config.data;
}

export function readConfig(): Config {
	const path = process.env.TUNEIFORM_CONFIG ?? 'tuneiform.local.json';
	try {
		return parseConfig(JSON.parse(readFileSync(path, 'utf8')));
	} catch (error) {
		if (!process.env.TUNEIFORM_CONFIG && (error as NodeJS.ErrnoException).code === 'ENOENT')
			return parseConfig({});
		throw error;
	}
}
