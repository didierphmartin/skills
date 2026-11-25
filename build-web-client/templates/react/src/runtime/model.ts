// What the client shows, as build-web-client wrote it from the approved design documents (src/generated/app.json).
import app from '../generated/app.json';
import type { Cond } from './rules';

/** A number's picture (openapi.yaml x-cobol-type): every value is a string on the wire (R40), formatted here. */
export type CobolType = { numeric: boolean; digits: number | null; scale: number; signed: boolean | null };

export type Param = {
  in: 'path' | 'query' | 'body';
  name: string;
  request: string;
  password: boolean;
  required: boolean;
  /** base64 of its bytes on the wire (contentEncoding base64): one latin-1 character per byte on the form */
  bytes: boolean;
  cobol: CobolType | null;
  field: string | null;
};

export type Operation = {
  operation: string;
  operation_id: string;
  method: string;
  path: string;
  kind: string;
  sign_on: boolean;
  session_header: boolean;
  params: Omit<Param, 'field'>[];
  cursor: boolean;
  version: boolean;
  response: string[];
  /** response fields that are base64 of their bytes: decoded to one latin-1 character per byte */
  response_bytes: string[];
  next: string | null;
  next_when: { when: unknown; form: string | null }[];
  not_available: string[];
  /** C1: the program's own confirmation message (openapi.yaml x-confirm), shown in a dialog before the call; a
   * `{NAME}` in it is filled from what was typed (the entry's confirm_values, D3) */
  confirm: { message: string | null; text: string } | null;
  /** D1: `allocated` when the program allocates the new record's key (the add sends none) */
  key_from: string | null;
  /** D4: the job the operation submits (its response carries `job_id`), or null */
  job: string | null;
};

/** D3: the literal a `{placeholder}` of the confirmation takes: the first case whose condition holds on what was
 * typed (each condition names a field of the form). */
export type ConfirmValue = { placeholder: string; cases: { when: Cond; literal: string }[] };

export type Entry = {
  name: string;
  kind: string;
  operation: string;
  screen: string | null;
  label: string;
  params: Param[];
  fill: Record<string, string[]>;
  rows: { list: string; columns: Record<string, string> } | null;
  message: boolean;
  notes: string[];
  /** D3: the values of its operation's confirmation chosen by the inputs typed on this form */
  confirm_values?: ConfirmValue[];
};

export type Field = {
  name: string;
  label: string;
  length: number;
  type: string;
  input: boolean;
  row: number;
  col: number;
  section: string | null;
  password: boolean;
  /** the keyboard it is typed on (inputMode, from its x-cobol-type, rules or map type); null: text */
  mode?: 'numeric' | 'decimal' | null;
};

export type Column = { name: string; label: string; length: number; type: string; input: boolean };
/** A row action (R31): a button on every row opening `entry` of `form` with the row's `key_from` value in `field`,
 * and each `fill` column's value in its field (the other row values the program passes along with the key). */
export type RowAction = {
  label: string; values: string[]; form: string; entry: string; key_from: string; field: string;
  fill: { column: string; field: string }[];
};
/** A list filter (C4): an input typed outside the list that the list program filters its rows by, sent as the
 * `query` parameter; `rules`: the ids of the form's rules that check it before the call (S21). */
export type Filter = { field: string; query: string; rules: string[] };
export type List = { name: string; rows: number; columns: Column[]; actions: RowAction[]; filters?: Filter[] };

export type Key = {
  aid: string;
  label: string;
  does: 'submit' | 'entry' | 'navigate' | 'back' | 'exit' | 'clear' | 'page_next' | 'page_previous';
  target: string | null;
  then: { does: 'back' | 'navigate'; target: string | null } | null;
};

export type Screen = {
  id: string | null;
  label: string;
  primary: string | null;
  fields: Field[];
  lists: List[];
  keys: Key[];
  buttons: string[];
};

export type NavItem = { label: string; option: string | null; to: string; entry: string | null };
export type Unavailable = { option: string; label: string };

export type Form = {
  name: string;
  title: string;
  kind: 'form' | 'menu' | 'login';
  resource: string | null;
  sections: { name: string; title: string | null }[];
  screens: Screen[];
  entries: Record<string, Entry>;
  default_entry: string | null;
  navigation: NavItem[];
  unavailable: Unavailable[];
};

export type Login = {
  form: string;
  operation: string;
  user_id_field: string;
  password_field: string;
  role_claim: string | null;
  roles: Record<string, string>;
  access: Record<string, string[]>;
  next: string | null;
  next_when: { claim: string | null; values: string[] | null; unknown: boolean; form: string | null }[];
};

/** D5: the routes of the submitted jobs (the jobs page): the caller's list, one job, an output to download; the
 * roles that may call them (none: everyone signed on); the jobs the application submits. */
export type Jobs = { list: string; status: string; output: string; roles: string[]; names: string[] };

/** A submitted job as GET /jobs gives it (design/openapi.yaml Job). */
export type Job = {
  id: string; job: string; status: 'held' | 'running' | 'ended' | 'jcl_error'; submitted: string;
  steps: { name: string; condition_code: string | null }[];
  error: { statement: string; reason: string } | null;
  outputs: { dd: string; step: string }[];
};

export type Model = {
  title: string;
  login: Login | null;
  session: { scope: string; claim: string | null };
  landing: string | null;
  forms: Form[];
  operations: Record<string, Operation>;
  jobs: Jobs | null;
};

export const model = app as unknown as Model;

export function formNamed(name: string | undefined): Form | undefined {
  return model.forms.find((f) => f.name === name);
}

/** The screen an entry shows (a form with no screen has one, id null). */
export function screenOf(form: Form, entry: string | null): Screen {
  const id = entry && form.entries[entry] ? form.entries[entry].screen : null;
  return form.screens.find((s) => s.id === id) ?? form.screens[0];
}

/** The jobs page's route (a form name never holds a `-`). */
export const JOBS_ROUTE = '/submitted-jobs';

export function routeOf(form: string, entry?: string | null): string {
  return entry ? `/${form}/${entry}` : `/${form}`;
}
