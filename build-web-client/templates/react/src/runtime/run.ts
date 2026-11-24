// Running an entry: the API input from the form's values, and what the response puts back on the form.
import type { AnyInput } from './http';
import type { Entry, Operation } from './model';

export type Row = Record<string, string>;

export type FormState = {
  fields: Record<string, string>;
  rows: Row[];
  list: string | null;
  message: string | null;
  error: string | null;
  errors: Record<string, string>;
  cursor: { next: string | null; previous: string | null };
  version: string | null;
};

export const emptyState = (): FormState => ({
  fields: {},
  rows: [],
  list: null,
  message: null,
  error: null,
  errors: {},
  cursor: { next: null, previous: null },
  version: null,
});

/** The call's input: each API input from the form field it is typed in, the list cursor and the version token. */
export function buildInput(entry: Entry, op: Operation, state: FormState, cursor: string | null): AnyInput {
  const path: Record<string, string> = {};
  const query: Record<string, string> = {};
  const body: Record<string, unknown> = {};
  for (const p of entry.params) {
    if (!p.field) continue;
    const value = state.fields[p.field] ?? '';
    if (p.in === 'path') path[p.name] = value;
    else if (p.in === 'query') query[p.name] = value;
    else body[p.name] = value;
  }
  if (op.params.some((p) => p.in === 'path')) {
    for (const p of op.params) if (p.in === 'path' && !(p.name in path)) path[p.name] = '';
  }
  if (cursor && op.cursor) query.cursor = cursor;
  if (op.version && state.version) body.version = state.version;
  const input: AnyInput = {};
  if (Object.keys(path).length) input.path = path;
  if (Object.keys(query).length) input.query = query;
  if (op.params.some((p) => p.in === 'body') || op.version) input.body = body;
  return input;
}

/** The form after a successful call: response fields into their form fields, rows into the list, the message as
 * returned, the cursors and the version token; and the form the program went to (null: it stays). */
export function applyResult(entry: Entry, op: Operation, state: FormState, data: unknown): { state: FormState; next: string | null } {
  const d = (data && typeof data === 'object' ? data : {}) as Record<string, unknown>;
  const fields = { ...state.fields };
  for (const [to, names] of Object.entries(entry.fill)) {
    if (to in d) for (const n of names) fields[n] = d[to] === null || d[to] === undefined ? '' : String(d[to]);
  }
  let { rows, list, cursor, version } = state;
  if (entry.rows && Array.isArray(d.rows)) {
    list = entry.rows.list;
    rows = (d.rows as Record<string, unknown>[]).map((r) => {
      const row: Row = {};
      for (const [to, column] of Object.entries(entry.rows!.columns)) row[column] = r[to] === null || r[to] === undefined ? '' : String(r[to]);
      return row;
    });
  }
  if ('next_cursor' in d || 'previous_cursor' in d) {
    cursor = {
      next: typeof d.next_cursor === 'string' ? d.next_cursor : null,
      previous: typeof d.previous_cursor === 'string' ? d.previous_cursor : null,
    };
  }
  if (typeof d.version === 'string') version = d.version;
  // the program's message as returned; an operation whose response has no message says it ran
  const message = entry.message ? (typeof d.message === 'string' ? d.message : null) : `${entry.label}: done`;
  const next = op.response.includes('next') ? (typeof d.next === 'string' ? d.next : null) : op.next;
  return { state: { ...state, fields, rows, list, cursor, version, message, error: null, errors: {} }, next };
}

/** A refusal's field messages placed on the form fields they concern (by API name or request name); the rest
 * stay with the message. */
export function fieldErrors(entry: Entry, fields: Record<string, string>): { placed: Record<string, string>; rest: string[] } {
  const placed: Record<string, string> = {};
  const rest: string[] = [];
  for (const [name, message] of Object.entries(fields)) {
    const p = entry.params.find((x) => x.name === name || x.request === name);
    if (p?.field) placed[p.field] = message;
    else rest.push(`${name}: ${message}`);
  }
  return { placed, rest };
}
