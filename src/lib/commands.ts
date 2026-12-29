import { z } from 'zod';

const body = z.string().trim().min(1).max(8000);
const name = z.string().trim().min(1).max(160);
const ref = { id: z.string().min(1), version: z.string() };
export const commandSchema = z.discriminatedUnion('type', [
	z.object({ type: z.literal('connect'), url: z.string().min(1).max(2048) }),
	z.object({ type: z.literal('disconnect') }),
	z.object({ type: z.literal('swarm'), enabled: z.boolean() }),
	z.object({ type: z.literal('guide'), text: body }),
	z.object({ type: z.literal('decision'), project: name.nullable(), text: body }),
	z.object({ type: z.literal('mark'), ...ref, action: z.enum(['handle', 'snooze', 'reopen']) }),
	z.object({
		type: z.literal('create'),
		project: name,
		title: name,
		brief: body,
		urgent: z.boolean(),
		target: name.optional()
	}),
	z.object({
		type: z.literal('update'),
		...ref,
		state: z.enum(['doing', 'waiting', 'review', 'done', 'open', 'dropped']),
		text: body,
		asks: z.boolean().optional(),
		agent: z.boolean().optional()
	}),
	z.object({ type: z.literal('dispatch'), ...ref }),
	z.object({
		type: z.literal('answer'),
		...ref,
		answers: z.record(z.string(), z.union([body, z.array(body).min(1)])),
		decision: z.boolean()
	}),
	z.object({
		type: z.literal('reply'),
		...ref,
		text: body,
		decision: z.boolean(),
		notify: z.boolean().optional()
	}),
	z.object({ type: z.literal('report'), ...ref })
]);
export type Command = z.infer<typeof commandSchema>;
