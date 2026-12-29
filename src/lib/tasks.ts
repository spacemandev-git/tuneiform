import type { Board, Task } from './types.ts';

const QUIET_MS = 2 * 60 * 60 * 1000;

export function projectTitle(board: Board, name: string): string {
	return board.projects.find((p) => p.name === name)?.title ?? name;
}

/** In work, but without a sign of life for two hours. */
export function isQuiet(t: Task, now: number): boolean {
	return t.state === 'doing' && now - t.changed > QUIET_MS;
}

export function taskUrl(board: Board, t: Task): string {
	if (t.thread) return t.thread.url ?? '';
	if (t.local) {
		if (!t.linkedThread || !t.machineId) return '';
		return (
			t.linkedUrl ??
			board.tasks.find(
				(other) => other.thread?.machineId === t.machineId && other.thread?.id === t.linkedThread
			)?.thread?.url ??
			''
		);
	}
	if (!board.url) return '';
	return `${board.url}/#${encodeURIComponent(t.id)}`;
}

/** Agents write a little Markdown. This leaves only the words. */
export function plain(markdown: string): string {
	return markdown
		.replace(/^\s*(#+|[-*]|\d+[.)])\s+/gm, '')
		.replace(/\*\*|`/g, '')
		.replace(/\s+/g, ' ')
		.trim();
}
