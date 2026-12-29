export interface Question {
	id: string;
	question: string;
	options: { label: string; description?: string; value?: string }[];
	multiSelect?: boolean;
	minSelections?: number;
	allowCustomAnswer?: boolean;
}
export interface ThreadInfo {
	readOnly?: boolean;
	parentEnvironment?: string;
	link?: string;
	settled?: boolean;
	waitingForInput?: boolean;
	projectId?: string;
	provider?: string;
	branch?: string | null;
	parent?: string | null;
	relationship?: string | null;
	review?: number;
	status?: string;
	request?: { kind: string; id: string; text: string | null; questions?: Question[] } | null;
	title: string;
	project: string | null;
	model: string | null;
	updatedAt: string;
	/** Status of the active run, or null when the thread is idle. */
	run: string | null;
	runStartedAt: string | null;
}

export interface Service {
	name: string;
	transport: 'HTTP' | 'stdio';
	enabled: boolean;
}

export interface Sample {
	mcp?: boolean;
	cpuCount?: number;
	cpuUnknown?: boolean;
	diskFreeGb?: number | null;
	pressure?: Record<string, string>;
	projects?: { id: string; title: string }[];
	environmentId?: string | null;
	model: string;
	os: string;
	memTotal: number;
	memUsed: number;
	t3Version: string | null;
	t3Error: string | null;
	threads: Record<string, ThreadInfo>;
	services: Service[];
}

/** Time in ms, busy cores and memory in use (bytes). */
export type Point = [number, number, number];

export interface MachineState {
	id: string;
	label: string;
	status: 'connecting' | 'live' | 'down';
	error: string | null;
	sample: Sample | null;
}

/** A task of the task board. Times are in ms. */
export interface Task {
	local?: boolean;
	t3Project?: string;
	linkedThread?: string;
	linkedUrl?: string;
	log?: { at: number; who: string; text: string }[];
	machineId?: string | null;
	brief?: string;
	needs?: { id: string; done: boolean }[];
	canReply?: boolean;
	thread?: {
		id: string;
		url: string | null;
		status: string;
		request?: ThreadInfo['request'];
		provider?: string;
		parent?: string | null;
		machineId: string;
		parentEnvironment?: string;
		projectId?: string;
		readOnly?: boolean;
		model: string | null;
		startedAt: string | null;
	};
	id: string;
	project: string;
	title: string;
	state: 'open' | 'doing' | 'waiting' | 'review' | 'done' | 'dropped';
	urgent: boolean;
	/** The agent that has it. */
	who: string | null;
	/** The machine that agent works on. */
	on: string | null;
	branch: string | null;
	changed: number;
	/** Why nobody can take it now. Empty if somebody can. */
	why: string;
	/** It waits for an answer from the user. */
	asks: boolean;
	replies: number;
	/** The newest reply, in Markdown. Long ones are cut. */
	last: { at: number; who: string; text: string } | null;
}

export interface Decision {
	at: number;
	project: string | null;
	task: string | null;
	text: string;
}
export interface WorkspaceData {
	guidance: string;
	targets: {
		id: string;
		title: string;
		machineId: string;
		projectId: string;
		project: string;
		machine: string;
	}[];
	decisions: Decision[];
	dispatch: boolean;
	swarm: boolean;
	slots: Record<string, number>;
	marks: Record<string, { version: string; until: number }>;
}

export interface Board {
	workspace?: WorkspaceData;
	rules?: string;
	remoteProjects?: { name: string; title: string }[];
	inbox?: { id: string; reason: string; state: 'Snoozed' | 'Open' | 'Handled' }[];
	demo?: boolean;
	connection?: {
		status: 'disconnected' | 'connecting' | 'authorizing' | 'connected' | 'error';
		host?: string;
		error?: string;
		updated?: number;
		canLaunch?: boolean;
		canSend?: boolean;
	};

	operator?: string;

	/** Its own page. */
	url: string;
	/** False until it has answered once. */
	loaded: boolean;
	/** Why the tasks may be old. */
	error: string | null;
	/** Only the ones that have tasks. */
	projects: { name: string; title: string }[];
	tasks: Task[];
}

export type StreamEvent =
	| { type: 'ping' }
	| { type: 'snapshot'; machines: (MachineState & { history: Point[] })[]; board: Board }
	| { type: 'board'; board: Board }
	| { type: 'update'; machine: Omit<MachineState, 'sample'>; sample?: Sample; point?: Point };
