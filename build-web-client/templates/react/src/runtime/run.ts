// Running an entry: the API input from the form's values, and what the response puts back on the form.
import type { AnyInput } from './http';
import { routeOf, type Entry, type Form, type Key, type Operation } from './model';
import { holds } from './rules';

export type Row = Record<string, string>;

export type FormState = {
  fields: Record<string, string>;
  rows: Row[];
  list: string | null;
  message: string | null;
  /** the program's information line as returned (`info_message`, S14) */
  info: string | null;
  error: string | null;
  errors: Record<string, string>;
  cursor: { next: string | null; previous: string | null };
  version: string | null;
  /** the bytes a response gave a field, as text (one latin-1 character per byte, NULs kept): sent back as they
   * came while the field shows them unedited (S24) */
  raw: Record<string, string>;
  /** the job a submission started (`job_id`, D4): the page links to the jobs page */
  job: string | null;
};

export const emptyState = (): FormState => ({
  fields: {},
  rows: [],
  list: null,
  message: null,
  info: null,
  error: null,
  errors: {},
  cursor: { next: null, previous: null },
  version: null,
  raw: {},
  job: null,
});

/** Bytes as the form shows them: a NUL (X'00', never-set bytes) as a blank. */
export const shownBytes = (text: string): string => text.replace(/\u0000/g, ' ');

/** What a field sends: the bytes it came with while it shows them unedited, else what is typed. */
export function sentValue(state: FormState, field: string): string {
  const typed = state.fields[field] ?? '';
  const raw = state.raw?.[field];
  return raw !== undefined && typed === shownBytes(raw) ? raw : typed;
}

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
      toBase64(sentValue(state, p.field));
    } catch {
      out[p.field] = 'Only characters of one byte (latin-1)';
    }
  }
  return out;
}

/** The call's input: each API input from the form field it is typed in (a string, as typed: R40; a bytes field as
 * the base64 of its bytes; a field showing bytes a response gave it, unedited, sends those bytes: S24), the list
 * cursor and the version token. */
export function buildInput(entry: Entry, op: Operation, state: FormState, cursor: string | null): AnyInput {
  const path: Record<string, string> = {};
  const query: Record<string, string> = {};
  const body: Record<string, unknown> = {};
  for (const p of entry.params) {
    if (!p.field) continue;
    const typed = sentValue(state, p.field);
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

/** The form after a successful call: response fields into their form fields (bytes as text, a NUL shown as a
 * blank, the bytes kept to send back: S24), rows into the list, the message and the information line as returned,
 * the cursors and the version token; and the form the program went to (null: it stays). */
export function applyResult(entry: Entry, op: Operation, state: FormState, data: unknown): { state: FormState; next: string | null } {
  const d = { ...((data && typeof data === 'object' ? data : {}) as Record<string, unknown>) };
  const bytes = new Set(op.response_bytes ?? []);
  for (const name of bytes) if (typeof d[name] === 'string') d[name] = fromBase64(d[name] as string);
  const fields = { ...state.fields };
  const raw = { ...(state.raw ?? {}) };
  for (const [to, names] of Object.entries(entry.fill)) {
    if (!(to in d)) continue;
    const text = d[to] === null || d[to] === undefined ? '' : String(d[to]);
    for (const n of names) {
      fields[n] = bytes.has(to) ? shownBytes(text) : text;
      if (bytes.has(to)) raw[n] = text;
      else delete raw[n];
    }
  }
  let { rows, list, cursor, version } = state;
  if (entry.rows && Array.isArray(d.rows)) {
    list = entry.rows.list;
    rows = (d.rows as Record<string, unknown>[]).map((r) => {
      const row: Row = {};
      for (const [to, column] of Object.entries(entry.rows!.columns)) row[column] = r[to] === null || r[to] === undefined ? '' : shownBytes(String(r[to]));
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
  const job = op.job && typeof d.job_id === 'string' ? d.job_id : null;
  // the program's message and information line as returned; an operation whose response has neither says it ran
  const lines = op.response.includes('info_message');
  const info = lines && typeof d.info_message === 'string' && d.info_message.trim() ? d.info_message : null;
  const message = entry.message ? (typeof d.message === 'string' ? d.message : null) : lines ? null : `${entry.label}: done`;
  return {
    state: { ...state, fields, raw, rows, list, cursor, version, message, info, error: null, errors: {}, job },
    next: nextForm(op, data),
  };
}

/** The program's confirmation as the dialog shows it (C1): each `{NAME}` the entry's confirm_values give is the
 * literal of the first case whose condition holds on what was typed (D3), as the program's EVALUATE takes its first
 * true WHEN; null when none holds or a `{NAME}` is left (S13: the client never shows a text it cannot fill). */
export function confirmText(entry: Entry, op: Operation, fields: Record<string, string>): string | null {
  if (!op.confirm) return null;
  let text = op.confirm.text;
  for (const v of entry.confirm_values ?? []) {
    const chosen = v.cases.find((c) => holds(c.when, fields));
    if (!chosen) return null;
    text = text.split(`{${v.placeholder}}`).join(chosen.literal);
  }
  return /\{[A-Za-z0-9][A-Za-z0-9_-]*\}/.test(text) ? null : text;
}

/** A program text as shown (P23): each terminal key it names ("PF5", "F5", "PF5 key") becomes the label of the
 * button that key is bound to on the form, in quotes, since the web form has buttons, not function keys. A key no
 * button of the form is bound to stays as written; the API's text is unchanged. */
export function shownText(text: string, keys: Key[]): string {
  return text.replace(/\bP?F(\d{1,2})(?: [Kk][Ee][Yy])?\b/g, (named, n: string) => {
    const key = keys.find((k) => k.aid === `PF${Number(n)}`);
    return key ? `'${key.label}'` : named;
  });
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
