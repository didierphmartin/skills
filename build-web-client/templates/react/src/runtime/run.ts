// Running an entry: the API input from the form's values, and what the response puts back on the form.
import type { AnyInput } from './http';
import { routeOf, type Entry, type Form, type Operation } from './model';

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

/** A bytes value on the wire (R40): the base64 of its bytes, one latin-1 character per byte on the form. */
export function toBase64(text: string): string {
  let bytes = '';
  for (const ch of text) {
    const code = ch.codePointAt(0) ?? 0;
    if (code > 0xff) throw new RangeError(`${ch} is not one byte`);
    bytes += String.fromCharCode(code);
  }
  return btoa(bytes);
}

/** A bytes value from the wire: its bytes as text (one latin-1 character each); a value that is not base64 as is. */
export function fromBase64(text: string): string {
  try {
    return atob(text);
  } catch {
    return text;
  }
}

/** The fields whose value cannot go as bytes (a character beyond one byte): the call is refused on the form. */
export function badBytes(entry: Entry, state: FormState): Record<string, string> {
  const out: Record<string, string> = {};
  for (const p of entry.params) {
    if (!p.bytes || !p.field) continue;
    try {
      toBase64(state.fields[p.field] ?? '');
    } catch {
      out[p.field] = 'Only characters of one byte (latin-1)';
    }
  }
  return out;
}

/** The call's input: each API input from the form field it is typed in (a string, as typed: R40; a bytes field as
 * the base64 of its bytes), the list cursor and the version token. */
export function buildInput(entry: Entry, op: Operation, state: FormState, cursor: string | null): AnyInput {
  const path: Record<string, string> = {};
  const query: Record<string, string> = {};
  const body: Record<string, unknown> = {};
  for (const p of entry.params) {
    if (!p.field) continue;
    const typed = state.fields[p.field] ?? '';
    const value = p.bytes ? toBase64(typed) : typed;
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
  const d = { ...((data && typeof data === 'object' ? data : {}) as Record<string, unknown>) };
  for (const name of op.response_bytes ?? []) if (typeof d[name] === 'string') d[name] = fromBase64(d[name] as string);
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
  return { state: { ...state, fields, rows, list, cursor, version, message, error: null, errors: {} }, next: nextForm(op, data) };
}

/** The form the program went to: the response's `next` (a conditional transfer; null: it stays), else the
 * operation's unconditional `x-next`. */
export function nextForm(op: Operation, data: unknown): string | null {
  const d = (data && typeof data === 'object' ? data : {}) as Record<string, unknown>;
  return op.response.includes('next') ? (typeof d.next === 'string' ? d.next : null) : op.next;
}

/** The key fields an entry's route needs that are blank: the call is refused (no `/<resource>/` request). */
export function emptyKeys(entry: Entry, state: FormState): Record<string, string> {
  const out: Record<string, string> = {};
  for (const p of entry.params) {
    if (p.in === 'path' && p.field && !(state.fields[p.field] ?? '').trim()) out[p.field] = 'Required';
  }
  return out;
}

/** A menu's typed option: the route of the item it opens, or the message saying why none opens. */
export function menuChoice(form: Form, typed: string, mayOpen: (form: string) => boolean): { to: string | null; error: string | null } {
  const t = typed.trim();
  if (!t) return { to: null, error: 'Type an option.' };
  const same = (o: string) => o.trim() === t || (/^\d+$/.test(o.trim()) && /^\d+$/.test(t) && Number(o) === Number(t));
  const item = form.navigation.find((n) => n.option !== null && same(n.option));
  if (item) return mayOpen(item.to) ? { to: routeOf(item.to, item.entry), error: null } : { to: null, error: `Option ${t} is not offered to you.` };
  const off = form.unavailable.find((u) => same(u.option));
  if (off) return { to: null, error: `Option ${t} (${off.label}) is not available.` };
  return { to: null, error: `There is no option ${t}.` };
}

export function without(errors: Record<string, string>, key: string): Record<string, string> {
  const rest = { ...errors };
  delete rest[key];
  return rest;
}

export function pickKey(errors: Record<string, string>, key: string): Record<string, string> {
  return key in errors ? { [key]: errors[key] } : {};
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
