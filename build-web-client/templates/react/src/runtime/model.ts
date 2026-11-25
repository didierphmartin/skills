// What the client shows, as build-web-client wrote it from the approved design documents (src/generated/app.json).
import app from '../generated/app.json';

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
  /** C1: the program's own confirmation message (openapi.yaml x-confirm), shown in a dialog before the call */
  confirm: { message: string | null; text: string } | null;
};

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

export type Model = {
  title: string;
  login: Login | null;
  session: { scope: string; claim: string | null };
  landing: string | null;
  forms: Form[];
  operations: Record<string, Operation>;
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

export function routeOf(form: string, entry?: string | null): string {
  return entry ? `/${form}/${entry}` : `/${form}`;
}
