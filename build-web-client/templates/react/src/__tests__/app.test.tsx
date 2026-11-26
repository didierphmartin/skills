// The routes of this application: with a login form, every other form is guarded by the JWT; without one there
// is no guard and every call carries the tab's session id. Nothing here calls a backend (fetch is mocked).
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { request } from '../runtime/http';
import { model, routeOf, screenOf, type Entry, type Form, type Screen } from '../runtime/model';
import { checkRule, rulesFor, validate, type Cond, type Rule } from '../runtime/rules';
import { shownText } from '../runtime/run';
import { validators } from '../validation';
import { currentToken, reset, signIn } from '../runtime/session';

const b64 = (o: object) => btoa(JSON.stringify(o)).replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_');
const jwt = (claims: object) => `${b64({ alg: 'HS256', typ: 'JWT' })}.${b64({ ...claims, exp: Date.now() / 1000 + 3600 })}.sig`;

function show(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

function mockFetch(status = 200, body: unknown = { message: null }) {
  const fetch = vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }));
  vi.stubGlobal('fetch', fetch);
  return fetch;
}

beforeEach(() => {
  reset();
  mockFetch();          // nothing reaches a network: a test that expects a call mocks its answer
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const login = model.login;

describe.runIf(login !== null)('with a login form', () => {
  // collected even when skipped: nothing here may assume the login exists until a test runs
  const L = (login ?? { form: '', access: {}, roles: {}, role_claim: null, operation: '' }) as NonNullable<typeof login>;
  const loginTitle = () => model.forms.find((f) => f.name === L.form)!.title;
  const guarded = model.forms.filter((f) => f.name !== L.form && login !== null);
  /** Claims of a user who may open `form` (auth.json access). */
  const claimsFor = (form: string): Record<string, string> => {
    if (!L.role_claim || Object.keys(L.access).length === 0) return {};
    const role = Object.keys(L.access).find((r) => L.access[r].includes(form));
    const value = Object.keys(L.roles).find((v) => L.roles[v] === role);
    return value === undefined ? {} : { [L.role_claim]: value };
  };

  it('starts on the login form', () => {
    show('/');
    expect(screen.getByRole('heading', { level: 1, name: loginTitle() })).toBeTruthy();
  });

  for (const form of guarded) {
    it(`redirects ${form.name} to the login form without a token`, () => {
      show(routeOf(form.name));
      expect(screen.getByRole('heading', { level: 1, name: loginTitle() })).toBeTruthy();
    });

    it(`lets ${form.name} through with a token`, () => {
      signIn(jwt(claimsFor(form.name)), null);
      show(routeOf(form.name));
      expect(screen.getByRole('heading', { level: 1, name: form.title })).toBeTruthy();
    });
  }

  const signOnRules = () => (login ? validators[L.form] : []).filter(
    (r) => r.origin === 'program' && r.operations?.includes(L.operation) && r.kind === 'required');
  it.skipIf(signOnRules().length === 0)('checks the login form before submitting it and sends nothing while a rule fails', () => {
    const fetch = mockFetch();
    show(routeOf(L.form));
    fireEvent.submit(screen.getByRole('heading', { level: 1 }).parentElement!.querySelector('form')!);
    expect(screen.getByText(signOnRules()[0].message)).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });

  it('a 401 on any call but the sign-on shows the login form with the server message', async () => {
    const form = guarded.find((f) => f.default_entry && f.entries[f.default_entry].kind === 'list');
    if (!form) return;
    signIn(jwt(claimsFor(form.name)), null);
    mockFetch(401, { code: 'unauthenticated', message: 'The token has expired: sign on again' });
    show(routeOf(form.name));
    expect(await screen.findByText('The token has expired: sign on again')).toBeTruthy();
    expect(screen.getByRole('heading', { level: 1, name: loginTitle() })).toBeTruthy();
    expect(currentToken()).toBeNull();
  });

  it('signs on and goes to the form the sign-on returns', async () => {
    const form = model.forms.find((f) => f.name === L.form)!;
    const next = L.next_when.find((n) => n.form)?.form ?? L.next ?? guarded[0]?.name;
    if (!next) return;
    const fetch = mockFetch(200, { token: jwt(claimsFor(next)), next });
    show(routeOf(L.form));
    const label = (name: string) => form.screens[0].fields.find((f) => f.name === name)!.label;
    fireEvent.change(screen.getByLabelText(label(L.user_id_field)), { target: { value: 'u1' } });
    fireEvent.change(screen.getByLabelText(label(L.password_field)), { target: { value: 'p1' } });
    expect((screen.getByLabelText(label(L.password_field)) as HTMLInputElement).type).toBe('password');
    fireEvent.submit(screen.getByLabelText(label(L.user_id_field)).closest('form')!);
    const title = model.forms.find((f) => f.name === next)!.title;
    expect(await screen.findByRole('heading', { level: 1, name: title })).toBeTruthy();
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(url.endsWith(model.operations[L.operation].path)).toBe(true);
    expect(Object.values(JSON.parse(String(init.body)))).toEqual(expect.arrayContaining(['u1', 'p1']));
    expect(currentToken()).not.toBeNull();
  });

  it('sends the JWT on every call but the sign-on, and a 401 drops it', async () => {
    const other = Object.values(model.operations).find((o) => !o.sign_on);
    const signOn = model.operations[L.operation];
    signIn(jwt({}), null);
    const fetch = mockFetch();
    await request(signOn.operation, { body: {} });
    expect((fetch.mock.calls[0] as unknown as [string, RequestInit])[1].headers).not.toHaveProperty('Authorization');
    if (!other) return;
    await request(other.operation, other.params.some((p) => p.in === 'path') ? { path: { key: 'k' } } : {});
    expect((fetch.mock.calls[1] as unknown as [string, RequestInit])[1].headers).toHaveProperty('Authorization');
    mockFetch(401, { code: 'unauthenticated', message: 'sign on again' });
    await expect(request(other.operation, {})).rejects.toMatchObject({ status: 401, message: 'sign on again' });
    expect(currentToken()).toBeNull();
  });
});

describe.runIf(login === null)('without a login form', () => {
  it('has no login form and no guard: every form opens without a token', () => {
    expect(model.forms.some((f) => f.kind === 'login')).toBe(false);
    for (const form of model.forms) {
      show(routeOf(form.name));
      expect(screen.getByRole('heading', { level: 1, name: form.title })).toBeTruthy();
      cleanup();
    }
  });

  it('starts on the first menu or form', () => {
    show('/');
    const first = model.forms.find((f) => f.name === model.landing)!;
    expect(screen.getByRole('heading', { level: 1, name: first.title })).toBeTruthy();
  });

  it('an entry button runs its operation and shows that it ran', async () => {
    const form = model.forms.find((f) => f.screens.some((s) => s.buttons.length))
    if (!form) return;
    const sc = form.screens.find((s) => s.buttons.length)!;
    const entry = form.entries[sc.buttons[0]];
    const fetch = mockFetch(200, {});
    show(routeOf(form.name, entry.name));
    fireEvent.click(screen.getByRole('button', { name: entry.label }));
    expect(await screen.findByRole('status')).toBeTruthy();
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(url.endsWith(model.operations[entry.operation].path)).toBe(true);
    expect((init.headers as Record<string, string>)['X-Session-Id']).toBeTruthy();
  });

  it('sends the same per-tab session id with every call, and no JWT', async () => {
    const fetch = mockFetch();
    const op = Object.values(model.operations)[0];
    await request(op.operation, {});
    await request(op.operation, {});
    const [a, b] = fetch.mock.calls.map((c) => (c as unknown as [string, RequestInit])[1].headers as Record<string, string>);
    expect(a['X-Session-Id']).toBeTruthy();
    expect(b['X-Session-Id']).toBe(a['X-Session-Id']);
    expect(a).not.toHaveProperty('Authorization');
  });
});

const listForms = model.forms.filter((f) => f.default_entry && f.entries[f.default_entry].kind === 'list'
  && f.entries[f.default_entry].rows);

function claimsOf(form: string): Record<string, string> {
  const L = model.login;
  if (!L || !L.role_claim || Object.keys(L.access).length === 0) return {};
  const role = Object.keys(L.access).find((r) => L.access[r].includes(form));
  const value = Object.keys(L.roles).find((v) => L.roles[v] === role);
  return value === undefined ? {} : { [L.role_claim]: value };
}

// ---------------------------------------------------------------- values the design's rules accept (generic)

const TOKENS = /CCYY|YYYY|YY|MM|DD/g;
const DATE_PART: Record<string, string> = { CCYY: '2024', YYYY: '2024', YY: '24', MM: '01', DD: '15' };

function rulesOn(form: Form, sc: Screen, operation: string): Rule[] {
  return rulesFor(validators[form.name] ?? [], { screen: sc.id, operation });
}

/** A value of `field` (at most its length) that every rule on it accepts before `operation` (and the `extra`
 * rules): drawn from the rules' own params (values, bounds, a date part) and plain digits or letters; null if none. */
function validValue(form: Form, sc: Screen, field: string, operation: string, extra: Rule[] = []): string | null {
  const n = sc.fields.find((f) => f.name === field)?.length ?? 1;
  const rules = [...rulesOn(form, sc, operation), ...extra];
  const own = rules.filter((r) => r.field === field && !r.parts?.length);
  const candidates: string[] = [];
  for (const r of rules) {
    const p = (r.params ?? {}) as Record<string, unknown>;
    if (r.parts?.length) {
      // a part of a date first: a value its own rules accept may make no date (a month 0)
      const token = (String(p.format ?? '').match(TOKENS) ?? [])[r.parts.indexOf(field)];
      if (token) candidates.unshift(DATE_PART[token]);
    }
    if (r.field !== field) continue;
    if (Array.isArray(p.values)) candidates.push(...(p.values as string[]));
    if (r.kind === 'range') candidates.push(String(p.min), String(p.max));
    if (r.kind === 'decimal') candidates.push('0');
    if (r.kind === 'pattern' && typeof p.example === 'string') candidates.unshift(p.example);   // S29: it accepts it
    if (r.kind === 'date' && !r.parts?.length) {
      candidates.push(String(p.format ?? '').replace(TOKENS, (t) => DATE_PART[t]));
    }
  }
  candidates.push('1'.repeat(n), 'A'.repeat(n), '1', 'A');
  return candidates.find((v) => v.length <= n && own.every((r) => checkRule(r, v) === null)) ?? null;
}

/** Every input of the screen typed with a value its rules accept before `operation`; the values, checked whole. */
function validValues(form: Form, sc: Screen, operation: string): Record<string, string> {
  const values: Record<string, string> = {};
  for (const f of sc.fields.filter((x) => x.input)) values[f.name] = validValue(form, sc, f.name, operation) ?? '';
  expect(validate(rulesOn(form, sc, operation), { fields: values, rows: {} },
    new Set(Object.keys(values)), 0)).toEqual({});
  return values;
}

const input = (form: Form, field: string) => document.getElementById(`${form.name}-${field}`) as HTMLInputElement;
const type = (form: Form, field: string, value: string) => fireEvent.change(input(form, field), { target: { value } });
const typeAll = (form: Form, values: Record<string, string>) => {
  for (const [field, value] of Object.entries(values)) type(form, field, value);
};

/** Presses what runs `entry` on its screen: its key (ENTER is the form's submit), else its button. */
function pressEntry(form: Form, sc: Screen, entry: string) {
  const key = sc.keys.find((k) => k.does === 'entry' && k.target === entry)
    ?? (sc.primary === entry ? sc.keys.find((k) => k.does === 'submit') : undefined);
  const page = document.querySelector('main form, form') as HTMLFormElement;
  if (key && key.aid !== 'ENTER') {
    fireEvent.click(screen.getByRole('button', { name: key.label }));
  } else if (!key && sc.buttons.includes(entry)) {
    fireEvent.click(screen.getByRole('button', { name: form.entries[entry].label }));
  } else {
    fireEvent.submit(page);
  }
}

/** Answers the program's confirmation, when the operation asks for one. */
async function confirmIfAsked(entry: Entry) {
  if (!model.operations[entry.operation].confirm) return;
  const dialog = await screen.findByRole('alertdialog');
  fireEvent.click(within(dialog).getAllByRole('button').find((b) => b.textContent !== 'Cancel')!);
}

type Calls = { mock: { calls: unknown[][] } };
const callsOf = (fetch: unknown) => (fetch as Calls).mock.calls as unknown as [string, RequestInit][];

function rowsOf(form: (typeof model.forms)[number]) {
  const e = form.entries[form.default_entry!];
  const columns = form.screens.flatMap((s) => s.lists).flatMap((l) => l.columns);
  const actions = form.screens.flatMap((s) => s.lists).flatMap((l) => l.actions);
  // a row's values fill the target's fields (a key, the values passed with it): a value the target field's rules
  // accept before its entry runs; any other column one digit repeated to its length, distinct per column
  return [Object.fromEntries(Object.entries(e.rows!.columns).map(([to, column], i) => {
    const length = columns.find((c) => c.name === column)?.length || 2;
    for (const a of actions) {
      const field = a.key_from === column ? a.field : a.fill.find((x) => x.column === column)?.field;
      const target = model.forms.find((f) => f.name === a.form);
      const en = target?.entries[a.entry];
      if (!field || !target || !en) continue;
      const v = validValue(target, screenOf(target, en.name), field, en.operation);
      if (v !== null) return [to, v];
    }
    return [to, String((i + 1) % 10).repeat(length)];
  }))];
}

describe.skipIf(listForms.length === 0)('a list form', () => {
  for (const form of listForms) {
    const entry = form.entries[form.default_entry!];
    const op = model.operations[entry.operation];

    it(`opening ${form.name} calls its list operation and renders its rows (the first show)`, async () => {
      if (model.login) signIn(jwt(claimsOf(form.name)), null);
      const rows = rowsOf(form);
      const fetch = mockFetch(200, { message: null, rows, next_cursor: null, previous_cursor: null });
      show(routeOf(form.name));
      expect((await screen.findAllByText(Object.values(rows[0])[0])).length).toBeGreaterThan(0);
      const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
      expect(new URL(url, 'http://x').pathname.endsWith(op.path)).toBe(true);
      expect(init.method).toBe(op.method);
    });

    const actions = form.screens.flatMap((s) => s.lists).flatMap((l) => l.actions);
    for (const a of actions) {
      it(`row action ${a.label} opens ${a.form}/${a.entry} with the row's key and reads it`, async () => {
        if (model.login) signIn(jwt(claimsOf(a.form)), null);
        const rows = rowsOf(form);
        const keyTo = Object.entries(entry.rows!.columns).find(([, column]) => column === a.key_from)![0];
        mockFetch(200, { message: null, rows, next_cursor: null, previous_cursor: null });
        show(routeOf(form.name));
        const button = await screen.findByRole('button', { name: `${a.label} ${rows[0][keyTo]}` });
        const target = model.forms.find((f) => f.name === a.form)!.entries[a.entry];
        mockFetch(200, { message: 'read' });
        fireEvent.click(button);
        await waitFor(() => expect((globalThis.fetch as unknown as { mock: { calls: unknown[] } }).mock.calls.length).toBe(1));
        const [url] = (globalThis.fetch as unknown as { mock: { calls: [string][] } }).mock.calls[0];
        const path = model.operations[target.operation].path.replace(/\{[^}]+\}/, encodeURIComponent(rows[0][keyTo]));
        expect(new URL(url, 'http://x').pathname.endsWith(path)).toBe(true);
        const field = model.forms.find((f) => f.name === a.form)!.screens.find((s) => s.id === target.screen)!
          .fields.find((f) => f.name === a.field)!;
        expect((screen.getByLabelText(field.label) as HTMLInputElement).value).toBe(rows[0][keyTo]);
        for (const x of a.fill) {
          const to = Object.entries(entry.rows!.columns).find(([, column]) => column === x.column)![0];
          const filled = model.forms.find((f) => f.name === a.form)!.screens.find((s) => s.id === target.screen)!
            .fields.find((f) => f.name === x.field)!;
          expect((screen.getByLabelText(filled.label) as HTMLInputElement).value).toBe(rows[0][to]);
        }
        expect(await screen.findByText('read')).toBeTruthy();
      });
    }
    if (actions.length) {
      it(`the selection column of ${form.name} turns into its row actions`, async () => {
        if (model.login) signIn(jwt(claimsOf(form.name)), null);
        mockFetch(200, { message: null, rows: rowsOf(form), next_cursor: null, previous_cursor: null });
        show(routeOf(form.name));
        await screen.findAllByRole('button', { name: new RegExp(`^${actions[0].label} `) });
        expect(screen.queryAllByRole('textbox', { name: /1$/ })).toEqual([]);
      });
    }
  }
});

// Two screens of one form with an input field of the same name (a form merging several maps).
const shared = model.forms.flatMap((form) => {
  const tabs = form.screens.filter((s) => s.primary);
  return tabs.flatMap((a) => tabs.filter((b) => b !== a).flatMap((b) => a.fields
    .filter((x) => x.input && b.fields.some((y) => y.input && y.name === x.name))
    .map((x) => ({ form, a, b, field: x.name }))));
});

describe.skipIf(shared.length === 0)('the screens of a merged form', () => {
  it('a screen starts with its own fields empty: a value typed on another screen is not carried', async () => {
    const { form, a, b, field } = shared[0];
    if (model.login) signIn(jwt(claimsOf(form.name)), null);
    mockFetch(200, { message: null, rows: [], next_cursor: null, previous_cursor: null });
    show(routeOf(form.name, a.primary));
    const input = () => document.getElementById(`${form.name}-${field}`) as HTMLInputElement;
    fireEvent.change(input(), { target: { value: 'TYPED' } });
    expect(input().value).toBe('TYPED');
    fireEvent.click(screen.getByRole('link', { name: b.label }));
    await waitFor(() => expect(screen.getByRole('link', { name: b.label }).getAttribute('aria-current')).toBe('page'));
    expect(input().value).toBe('');
  });
});

// ---------------------------------------------------------------- slice 2: checks, confirmation, filters, views

type At = { form: Form; sc: Screen; en: Entry };
const entriesWhere = (want: (rules: Rule[], en: Entry, sc: Screen) => boolean): At[] =>
  model.forms.flatMap((form) => Object.values(form.entries).flatMap((en) => {
    const sc = screenOf(form, en.name);
    return want(rulesOn(form, sc, en.operation), en, sc) ? [{ form, sc, en }] : [];
  }));
const signedDecimal = (r: Rule) => r.kind === 'decimal' && (r.params as { signed?: boolean } | undefined)?.signed === true;
const splitDate = (r: Rule) => r.kind === 'date' && (r.parts?.length ?? 0) > 1;
const signInFor = (form: string) => { if (model.login) signIn(jwt(claimsOf(form)), null); };
const paramOf = (en: Entry, field: string) => en.params.find((p) => p.field === field);

const decimalAndDate = entriesWhere((rules) => rules.some(signedDecimal) && rules.some(splitDate));

describe.skipIf(decimalAndDate.length === 0)('data-entry checks the program makes', () => {
  it('test_signed_decimal_and_date_rules_block_the_call', async () => {
    const { form, sc, en } = decimalAndDate[0];
    const rules = rulesOn(form, sc, en.operation);
    const amount = rules.find(signedDecimal)!;
    const day = rules.find(splitDate)!;
    signInFor(form.name);
    const fetch = mockFetch(200, { message: null });
    show(routeOf(form.name, en.name));
    typeAll(form, validValues(form, sc, en.operation));
    const before = callsOf(fetch).length;

    // an amount the program's test refuses: its message, no call
    type(form, amount.field, '12,34x.5');
    pressEntry(form, sc, en.name);
    expect(await screen.findByText(amount.message)).toBeTruthy();
    expect(callsOf(fetch).length).toBe(before);

    // a signed amount in the program's form is taken; a date the program names a failure of gives its message
    const p = amount.params as { precision: number; scale: number; format?: string | null };
    const decimals = p.scale ? `.${'5'.repeat(p.scale)}` : '';
    const signed = p.format === 'numval-c' && p.precision - p.scale >= 4 ? `-$1,000${decimals}` : `-1${decimals}`;
    type(form, amount.field, signed);
    const format = String((day.params as { format: string }).format);
    const tokens = format.match(TOKENS) ?? [];
    const set = (y: string, m: string, d: string) => day.parts!.forEach((field, i) => type(form, field,
      tokens[i] === 'MM' ? m : tokens[i] === 'DD' ? d : tokens[i] === 'YY' ? y.slice(-2) : y));
    set('2024', '02', '30');
    pressEntry(form, sc, en.name);
    const messages = ((day.params as { messages?: Record<string, string> }).messages) ?? {};
    expect(await screen.findByText(messages.february_30 ?? day.message)).toBeTruthy();
    expect(screen.queryByText(amount.message)).toBeNull();
    expect(callsOf(fetch).length).toBe(before);

    // both right: the call goes, the amount as typed (R40)
    set('2024', '02', '28');
    pressEntry(form, sc, en.name);
    await confirmIfAsked(en);
    await waitFor(() => expect(callsOf(fetch).length).toBe(before + 1));
    const [, init] = callsOf(fetch)[before];
    const sent = paramOf(en, amount.field);
    if (sent?.in === 'body') expect(JSON.parse(String(init.body))[sent.name]).toBe(signed);
  });
});

const confirming = entriesWhere((_, en) => model.operations[en.operation].confirm !== null
  && model.operations[en.operation].confirm !== undefined);

describe.skipIf(confirming.length === 0)("the program's confirmation", () => {
  it("the update asks the program's confirmation before sending", async () => {
    const { form, sc, en } = confirming[0];
    const op = model.operations[en.operation];
    signInFor(form.name);
    const fetch = mockFetch(200, { message: null });
    show(routeOf(form.name, en.name));
    typeAll(form, validValues(form, sc, en.operation));
    const before = callsOf(fetch).length;
    pressEntry(form, sc, en.name);
    const dialog = await screen.findByRole('alertdialog');
    expect(within(dialog).getByText(shownText(op.confirm!.text, [...sc.keys, ...form.screens.flatMap((x) => x.keys)])))
      .toBeTruthy();
    expect(callsOf(fetch).length).toBe(before);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(callsOf(fetch).length).toBe(before);           // cancel sends nothing
    pressEntry(form, sc, en.name);
    await confirmIfAsked(en);
    await waitFor(() => expect(callsOf(fetch).length).toBe(before + 1));
    const [url, init] = callsOf(fetch)[before];
    expect(init.method).toBe(op.method);
    expect(new URL(url, 'http://x').pathname).toMatch(new RegExp(`${op.path.replace(/\{[^}]+\}/g, '[^/]+')}$`));
  });

  it("a refusal of the confirmed call shows the program's message as returned", async () => {
    const { form, sc, en } = confirming[0];
    signInFor(form.name);
    show(routeOf(form.name, en.name));
    typeAll(form, validValues(form, sc, en.operation));
    mockFetch(422, { code: 'not_confirmed', message: 'The program refused the change as it said' });
    pressEntry(form, sc, en.name);
    await confirmIfAsked(en);
    expect((await screen.findByRole('alert')).textContent).toBe('The program refused the change as it said');
  });
});

// a terminal key's name: PF1-PF24 and F1-F24, PA1-PA3, and ENTER or CLEAR written as the key's own name
const TERMINAL_KEY = /\b(?:P?F\d{1,2}|PA[1-3])\b|^(?:ENTER|CLEAR)$/;
const keyedForm = model.forms.find((f) => f.name !== model.login?.form && f.screens.some((x) => x.keys.length > 0));
const keyedEntries = entriesWhere((_, en, sc) => !model.operations[en.operation].sign_on
  && sc.keys.some((k) => /^PF\d+$/.test(k.aid)) && (en.kind === 'edit' || sc.primary === en.name));

describe('terminal keys (P22, P23)', () => {
  it('no key of any form is labelled with a terminal key', () => {
    for (const f of model.forms) for (const x of f.screens) for (const k of x.keys) expect(k.label).not.toMatch(TERMINAL_KEY);
  });

  it.skipIf(!keyedForm)('a form shows its keys as buttons named by what they do, no function key', async () => {
    const form = keyedForm!;
    signInFor(form.name);
    mockFetch(200, { message: null });
    show(routeOf(form.name));
    await screen.findByRole('heading', { name: form.title });
    expect(document.querySelector('kbd')).toBeNull();
    const labels = screen.getAllByRole('button').map((b) => (b.textContent ?? '').trim());
    for (const k of screenOf(form, form.default_entry).keys) expect(labels).toContain(k.label);
    for (const text of labels) expect(text).not.toMatch(TERMINAL_KEY);
  });

  it.skipIf(keyedEntries.length === 0)("a program message naming a key shows the label of that key's button", async () => {
    const { form, sc, en } = keyedEntries[0];
    const key = sc.keys.find((k) => /^PF\d+$/.test(k.aid))!;
    signInFor(form.name);
    show(routeOf(form.name, en.name));
    typeAll(form, validValues(form, sc, en.operation));
    mockFetch(422, { code: 'refused', message: `Press ${key.aid} key to go on` });
    pressEntry(form, sc, en.name);
    await confirmIfAsked(en);
    expect((await screen.findByRole('alert')).textContent).toBe(`Press '${key.label}' to go on`);
  });
});

const filtered = model.forms.flatMap((form) => form.screens.flatMap((sc) => sc.lists.flatMap((l) =>
  (l.filters ?? []).map((filter) => ({ form, sc, list: l, filter })))));

describe.skipIf(filtered.length === 0)('list filters', () => {
  it('filters are sent as query parameters and their rules run first', async () => {
    const { form, sc, list, filter } = filtered.find((x) => x.filter.rules.length) ?? filtered[0];
    const en = Object.values(form.entries).find((e) => e.screen === sc.id && e.rows?.list === list.name)!;
    const op = model.operations[en.operation];
    const param = paramOf(en, filter.field)!;
    expect([param.in, param.name]).toEqual(['query', filter.query]);
    signInFor(form.name);
    const fetch = mockFetch(200, { message: null, rows: [], next_cursor: null, previous_cursor: null });
    show(routeOf(form.name, en.name));
    await waitFor(() => expect(callsOf(fetch).length).toBe(1));          // the first show
    const named = (validators[form.name] ?? []).filter((r) => (r.ids ?? []).some((id) => filter.rules.includes(id)));
    const n = sc.fields.find((f) => f.name === filter.field)!.length;
    const bad = ['x', 'x'.repeat(n), '1', '0'.repeat(n)]
      .find((v) => v.length <= n && named.some((r) => checkRule(r, v) !== null));
    if (bad !== undefined) {
      type(form, filter.field, bad);
      pressEntry(form, sc, en.name);
      await waitFor(() => expect(named.some((r) => screen.queryByText(r.message) !== null)).toBe(true));
      expect(callsOf(fetch).length).toBe(1);                            // refused before any call
    }
    const good = validValue(form, sc, filter.field, en.operation, named)!;
    type(form, filter.field, good);
    pressEntry(form, sc, en.name);
    await waitFor(() => expect(callsOf(fetch).length).toBe(2));
    const url = new URL(callsOf(fetch)[1][0], 'http://x');
    expect(url.pathname.endsWith(op.path)).toBe(true);
    expect(url.searchParams.get(filter.query)).toBe(good);
  });
});

const crossActions = listForms.flatMap((form) => form.screens.flatMap((s) => s.lists).flatMap((l) => l.actions)
  .filter((a) => a.form !== form.name).map((a) => ({ form, a })));

describe.skipIf(crossActions.length === 0)('row actions across forms', () => {
  it('a row action opens another form with the key and runs its read', async () => {
    const { form, a } = crossActions.find((x) => x.a.fill.length) ?? crossActions[0];
    const entry = form.entries[form.default_entry!];
    const target = model.forms.find((f) => f.name === a.form)!;
    const read = target.entries[a.entry];
    signInFor(form.name);
    signInFor(a.form);
    const rows = rowsOf(form);
    const valueOf = (column: string) => rows[0][Object.entries(entry.rows!.columns).find(([, c]) => c === column)![0]];
    mockFetch(200, { message: null, rows, next_cursor: null, previous_cursor: null });
    show(routeOf(form.name));
    const button = await screen.findByRole('button', { name: `${a.label} ${valueOf(a.key_from)}` });
    const fetch = mockFetch(200, { message: 'read as asked' });
    fireEvent.click(button);
    expect(await screen.findByRole('heading', { level: 1, name: target.title })).toBeTruthy();
    expect(await screen.findByText('read as asked')).toBeTruthy();
    expect(callsOf(fetch).length).toBe(1);
    const url = new URL(callsOf(fetch)[0][0], 'http://x');
    for (const [field, column] of [[a.field, a.key_from], ...a.fill.map((x) => [x.field, x.column])]) {
      const p = paramOf(read, field)!;
      expect(p, field).toBeTruthy();
      if (p.in === 'path') expect(url.pathname.split('/').map(decodeURIComponent)).toContain(valueOf(column));
      else if (p.in === 'query') expect(url.searchParams.get(p.name)).toBe(valueOf(column));
      expect(input(target, field).value).toBe(valueOf(column));
    }
  });
});

const views = model.forms.flatMap((form) => form.screens.flatMap((sc) => {
  const here = Object.values(form.entries).filter((e) => e.screen === sc.id);
  return here.length && here.every((e) => e.kind === 'view') ? [{ form, sc, en: here[0] }] : [];
}));

/** A response of `entry` with a value for every field it fills (bytes as base64) and the `extra` fields. */
function responseOf(at: At, values: (field: string) => string, extra: Record<string, unknown> = {}) {
  const op = model.operations[at.en.operation];
  const body: Record<string, unknown> = { message: null, ...extra };
  for (const [to, names] of Object.entries(at.en.fill)) {
    const v = values(names[0]);
    body[to] = (op.response_bytes ?? []).includes(to) ? btoa(v) : v;
  }
  return body;
}

describe.skipIf(views.length === 0)('view entries', () => {
  it('a view entry has no input', async () => {
    for (const at of views) {
      const { form, sc, en } = at;
      signInFor(form.name);
      const keys = Object.fromEntries(en.params.filter((p) => p.field).map((p) =>
        [p.field!, validValue(form, sc, p.field!, en.operation) ?? '1']));
      const shownOnly = Object.values(en.fill).flat().filter((n) => !(n in keys));
      const fetch = mockFetch(200, responseOf(at, (f) => keys[f] ?? 'V'));
      show(routeOf(form.name, en.name));
      typeAll(form, keys);
      pressEntry(form, sc, en.name);
      await waitFor(() => expect(callsOf(fetch).length).toBe(1));
      if (shownOnly.length) await waitFor(() => expect(input(form, shownOnly[0]).value).toBe('V'));
      // what the view shows is read only; the only inputs are what it reads by (its key)
      for (const el of Array.from(document.querySelectorAll('form input')) as HTMLInputElement[]) {
        if (!el.readOnly) expect(Object.keys(keys), el.name).toContain(el.name);
      }
      for (const n of shownOnly) expect(input(form, n).readOnly, n).toBe(true);
      cleanup();
      reset();
    }
  });
});

const updates = model.forms.flatMap((form) => form.screens.flatMap((sc) => {
  const here = Object.values(form.entries).filter((e) => e.screen === sc.id);
  const upd = here.find((e) => model.operations[e.operation].version);
  const read = here.find((e) => e !== upd && model.operations[e.operation].response.includes('version'));
  return upd && read ? [{ form, sc, upd, read }] : [];
}));
type Update = (typeof updates)[number];

/** The record read for an update (every field a value the update's rules accept, version token "v1"). */
async function readForUpdate(u: Update, value: (field: string) => string | null = () => null) {
  const { form, sc, upd, read } = u;
  signInFor(form.name);
  const valid = validValues(form, sc, upd.operation);
  const keys = Object.fromEntries(read.params.filter((p) => p.field).map((p) =>
    [p.field!, validValue(form, sc, p.field!, read.operation) ?? valid[p.field!] ?? '1']));
  const fetch = mockFetch(200, responseOf({ form, sc, en: read },
    (f) => value(f) ?? keys[f] ?? valid[f] ?? 'A', { version: 'v1' }));
  show(routeOf(form.name, read.name));
  typeAll(form, keys);
  pressEntry(form, sc, read.name);
  await waitFor(() => expect(callsOf(fetch).length).toBe(1));
  const shown = Object.values(read.fill).flat().find((n) => !(n in keys));
  if (shown) await waitFor(() => expect(input(form, shown).value).not.toBe(''));
}

describe.skipIf(updates.length === 0)('an update after its read', () => {
  const u = updates.find((x) => model.operations[x.upd.operation].confirm) ?? updates[0];

  it("a changed-since-read answer shows the program's message", async () => {
    await readForUpdate(u);
    // the token no longer matches what is stored: the server's 409 message, as returned
    let fetch = mockFetch(409, { code: 'stale_version', message: 'Read again: the record changed since it was read' });
    pressEntry(u.form, u.sc, u.upd.name);
    await confirmIfAsked(u.upd);
    expect((await screen.findByRole('alert')).textContent).toBe('Read again: the record changed since it was read');
    expect(JSON.parse(String(callsOf(fetch)[0][1].body)).version).toBe('v1');
    // the program found the record changed by someone else: its own message and information line, as returned
    const op = model.operations[u.upd.operation];
    fetch = mockFetch(200, { message: 'Someone else changed it first', info_message: 'Review what is shown' });
    pressEntry(u.form, u.sc, u.upd.name);
    await confirmIfAsked(u.upd);
    if (op.response.includes('message')) expect(await screen.findByText('Someone else changed it first')).toBeTruthy();
    if (op.response.includes('info_message')) expect(await screen.findByText('Review what is shown')).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(callsOf(fetch).length).toBe(1);
  });

  const unsent = (x: Update) => x.sc.fields.filter((f) => f.input && !x.upd.params.some((p) => p.field === f.name));
  const s19 = updates.find((x) => unsent(x).length);
  it.skipIf(!s19)('a field the update does not send is shown only once the record is read', async () => {
    const x = s19!;
    signInFor(x.form.name);
    show(routeOf(x.form.name, x.read.name));
    for (const f of unsent(x)) expect(input(x.form, f.name).readOnly).toBe(false);     // typed for the read
    cleanup();
    await readForUpdate(x);
    for (const f of unsent(x)) expect(input(x.form, f.name).readOnly, f.name).toBe(true);
  });

  const bytes = updates.flatMap((x) => Object.entries(x.read.fill)
    .filter(([to]) => (model.operations[x.read.operation].response_bytes ?? []).includes(to))
    .flatMap(([, names]) => names.filter((n) => paramOf(x.upd, n)).map((field) => ({ x, field }))));
  it.skipIf(bytes.length === 0)('a bytes value shows as text and goes back as it came unless edited', async () => {
    const { x, field } = bytes[0];
    const n = x.sc.fields.find((f) => f.name === field)!.length;
    const came = '\u0000'.repeat(n);
    await readForUpdate(x, (f) => (f === field ? came : null));
    expect(input(x.form, field).value).toBe(' '.repeat(n));               // NULs shown as blanks
    const p = paramOf(x.upd, field)!;
    const wire = (v: string) => (p.bytes ? btoa(v) : v);
    let fetch = mockFetch(200, { message: null });
    pressEntry(x.form, x.sc, x.upd.name);
    await confirmIfAsked(x.upd);
    await waitFor(() => expect(callsOf(fetch).length).toBe(1));
    expect(JSON.parse(String(callsOf(fetch)[0][1].body))[p.name]).toBe(wire(came));
    type(x.form, field, 'B');
    fetch = mockFetch(200, { message: null });
    pressEntry(x.form, x.sc, x.upd.name);
    await confirmIfAsked(x.upd);
    await waitFor(() => expect(callsOf(fetch).length).toBe(1));
    expect(JSON.parse(String(callsOf(fetch)[0][1].body))[p.name]).toBe(wire('B'));
  });
});

// ---------------------------------------------------------------- slice 3: checks under conditions, typed
// confirmations, allocated keys, submitted jobs, the batch window

/** A value of `c.field` making the condition hold (or fail): typed, or left blank, or the literal compared with. */
function condValue(form: Form, sc: Screen, operation: string, c: Cond, hold: boolean): string {
  const typed = validValue(form, sc, c.field, operation) || 'X';
  if (c.test === 'filled') return hold ? typed : '';
  if (c.test === 'blank') return hold ? '' : typed;
  return hold ? c.value ?? '' : '';
}

/** A date typed apart that the program checks only under a condition, with that condition's checks of its month
 * part (empty, out of range): every section of the test below runs, none is optional. */
const conditionalDay = (rules: Rule[]) => rules.find((r) => r.kind === 'date' && (r.parts?.length ?? 0) > 1
  && (r.when?.length ?? 0) > 0);
const monthPart = (day: Rule) => {
  const tokens: string[] = String((day.params as { format: string }).format).match(TOKENS) ?? [];
  return day.parts![tokens.indexOf('MM')];
};
const conditionalDates = entriesWhere((rules) => {
  const day = conditionalDay(rules);
  return !!day && ['required', 'range'].every((kind) => rules.some((r) => r.kind === kind && r.field === monthPart(day)
    && (r.when?.length ?? 0) > 0));
});

describe.skipIf(conditionalDates.length === 0)('checks the program makes only when other inputs hold something', () => {
  it('test_report_dates_are_checked_before_the_call', async () => {
    const { form, sc, en } = conditionalDates[0];
    const rules = rulesOn(form, sc, en.operation);
    const day = conditionalDay(rules)!;
    signInFor(form.name);
    const fetch = mockFetch(200, { message: null });
    show(routeOf(form.name, en.name));
    const values = validValues(form, sc, en.operation);
    for (const c of day.when!) values[c.field] = condValue(form, sc, en.operation, c, true);
    typeAll(form, values);
    const before = callsOf(fetch).length;
    const tokens: string[] = String((day.params as { format: string }).format).match(TOKENS) ?? [];
    const part = (t: string) => day.parts![tokens.indexOf(t)];

    // a part of the date left empty: the program's own message for it, nothing sent
    const empty = rules.find((r) => r.kind === 'required' && r.field === part('MM') && (r.when?.length ?? 0) > 0)!;
    type(form, part('MM'), '');
    pressEntry(form, sc, en.name);
    expect(await screen.findByText(empty.message)).toBeTruthy();
    expect(callsOf(fetch).length).toBe(before);
    // a month the program refuses before its date service: its message, nothing sent
    const month = rules.find((r) => r.kind === 'range' && r.field === part('MM') && (r.when?.length ?? 0) > 0)!;
    type(form, part('MM'), '13');
    pressEntry(form, sc, en.name);
    expect(await screen.findByText(month.message)).toBeTruthy();
    expect(callsOf(fetch).length).toBe(before);
    // February 30th: the date check's message (the program's own words), nothing sent
    const set = (y: string, m: string, d: string) => day.parts!.forEach((field, i) => type(form, field,
      tokens[i] === 'MM' ? m : tokens[i] === 'DD' ? d : tokens[i] === 'YY' ? y.slice(-2) : y));
    set('2024', '02', '30');
    pressEntry(form, sc, en.name);
    const messages = ((day.params as { messages?: Record<string, string> }).messages) ?? {};
    expect(await screen.findByText(messages.february_30 ?? day.message)).toBeTruthy();
    expect(day.message.includes('{')).toBe(false);
    expect(callsOf(fetch).length).toBe(before);

    // the condition no longer holds (another input chosen): the program does not check these dates, the call goes
    const off = day.when!.find((c) => !day.parts!.includes(c.field))!;
    type(form, off.field, condValue(form, sc, en.operation, off, false));
    pressEntry(form, sc, en.name);
    await confirmIfAsked(en);
    await waitFor(() => expect(callsOf(fetch).length).toBe(before + 1));
  });
});

const allocating = model.forms.flatMap((form) => Object.values(form.entries)
  .filter((en) => en.kind === 'add' && model.operations[en.operation].key_from === 'allocated')
  .map((en) => ({ form, sc: screenOf(form, en.name), en })));

describe.skipIf(allocating.length === 0)('an add whose key the program allocates', () => {
  it("the add sends no key and shows the program's message", async () => {
    const { form, sc, en } = allocating[0];
    const op = model.operations[en.operation];
    expect(op.params.some((p) => p.in === 'path')).toBe(false);
    signInFor(form.name);
    const said = 'Added: the new key is 0000000000000042.';
    const fetch = mockFetch(200, { message: said });
    show(routeOf(form.name, en.name));
    typeAll(form, validValues(form, sc, en.operation));
    pressEntry(form, sc, en.name);
    await confirmIfAsked(en);
    expect(await screen.findByText(said)).toBeTruthy();
    expect(callsOf(fetch).length).toBe(1);
    const [url, init] = callsOf(fetch)[0];
    expect(new URL(url, 'http://x').pathname.endsWith(op.path)).toBe(true);
    expect(init.method).toBe('POST');
    const sent = Object.keys(JSON.parse(String(init.body)));
    expect(sent.every((n) => en.params.some((p) => p.in === 'body' && p.name === n))).toBe(true);
  });
});

const paying = confirming.filter((x) => x.en.kind === 'action' && !model.operations[x.en.operation].job
  && !x.en.confirm_values?.length);

describe.skipIf(paying.length === 0)('a confirmed action', () => {
  it("the payment asks the program's confirmation and sends once", async () => {
    const { form, sc, en } = paying[0];
    const op = model.operations[en.operation];
    signInFor(form.name);
    let answer: (r: Response) => void = () => undefined;
    const fetch = vi.fn(() => new Promise<Response>((resolve) => { answer = resolve; }));
    vi.stubGlobal('fetch', fetch);
    show(routeOf(form.name, en.name));
    typeAll(form, validValues(form, sc, en.operation));
    // what runs it on the page (its button, else the form's submit), pressed again later
    const button = sc.buttons.includes(en.name) ? screen.getByRole('button', { name: en.label }) : null;
    const again = () => (button ? fireEvent.click(button) : pressEntry(form, sc, en.name));
    pressEntry(form, sc, en.name);
    again();                                                        // pressed twice: one confirmation
    const dialog = await screen.findByRole('alertdialog');
    expect(within(dialog).getByText(shownText(op.confirm!.text, [...sc.keys, ...form.screens.flatMap((x) => x.keys)])))
      .toBeTruthy();
    expect(screen.getAllByRole('alertdialog').length).toBe(1);
    const ok = within(dialog).getAllByRole('button').find((b) => b.textContent !== 'Cancel')!;
    fireEvent.click(ok);
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
    expect((ok as HTMLButtonElement).disabled).toBe(true);           // in flight: the confirm button is off
    fireEvent.click(ok);
    again();
    answer(new Response(JSON.stringify({ message: 'Paid once' }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
    expect(await screen.findByText('Paid once')).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

const chosen = confirming.filter((x) => (x.en.confirm_values ?? []).length > 0);

describe.skipIf(chosen.length === 0)('a confirmation naming what was chosen', () => {
  it('the report confirmation names the chosen report', async () => {
    const { form, sc, en } = chosen[0];
    const op = model.operations[en.operation];
    const value = en.confirm_values![0];
    signInFor(form.name);
    for (let k = 0; k < value.cases.length; k++) {
      const fetch = mockFetch(200, { message: null });
      show(routeOf(form.name, en.name));
      const values = validValues(form, sc, en.operation);
      value.cases.slice(0, k).forEach((c) => { values[c.when.field] = condValue(form, sc, en.operation, c.when, false); });
      values[value.cases[k].when.field] = condValue(form, sc, en.operation, value.cases[k].when, true);
      typeAll(form, values);
      pressEntry(form, sc, en.name);
      const dialog = await screen.findByRole('alertdialog');
      const shown = op.confirm!.text.split(`{${value.placeholder}}`).join(value.cases[k].literal);
      expect(within(dialog).getByText(shown)).toBeTruthy();
      expect(dialog.textContent).not.toContain('{');
      fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
      expect(callsOf(fetch).length).toBe(0);
      cleanup();
    }
  });
});

const jobs = model.jobs;

describe.skipIf(!jobs)('the submitted jobs', () => {
  const J = jobs ?? { list: '/jobs', status: '/jobs/{id}', output: '/jobs/{id}/output/{dd}', roles: [], names: ['job'] };
  /** Claims of a user whose role may call the job routes. */
  const jobClaims = (): Record<string, string> => {
    const L = model.login;
    if (!L || !L.role_claim || J.roles.length === 0) return {};
    const value = Object.keys(L.roles).find((v) => J.roles.includes(L.roles[v]));
    return value === undefined ? {} : { [L.role_claim]: value };
  };
  const job = {
    id: 'j-1', job: J.names[0], status: 'ended', submitted: '2026-11-25T10:00:00Z',
    steps: [{ name: 'STEP1', condition_code: '0' }, { name: 'STEP2', condition_code: '4' }], error: null,
    outputs: [{ step: 'STEP2', dd: 'REPORT' }],
  };

  it("the jobs page lists the user's jobs and downloads the report", async () => {
    if (model.login) signIn(jwt(jobClaims()), null);
    const fetch = vi.fn(async (url: string) => {
      const path = new URL(url, 'http://x').pathname;
      if (path.endsWith('/output/STEP2.REPORT')) return new Response('THE REPORT\n', { status: 200, headers: { 'Content-Type': 'application/octet-stream' } });
      return new Response(JSON.stringify({ jobs: [job] }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    });
    vi.stubGlobal('fetch', fetch);
    show('/submitted-jobs');
    expect(await screen.findByRole('heading', { level: 1, name: 'Submitted jobs' })).toBeTruthy();
    expect(await screen.findByText(job.id)).toBeTruthy();
    expect(screen.getByText('ended')).toBeTruthy();
    expect(screen.getByText('STEP2: 4')).toBeTruthy();
    const [first] = callsOf(fetch)[0];
    expect(new URL(first, 'http://x').pathname.endsWith(J.list)).toBe(true);
    if (model.login) expect((callsOf(fetch)[0][1].headers as Record<string, string>).Authorization).toMatch(/^Bearer /);
    fireEvent.click(screen.getByRole('button', { name: `Download REPORT of STEP2 (${job.id})` }));
    await waitFor(() => expect(callsOf(fetch).length).toBe(2));
    const want = J.output.replace('{id}', job.id).replace('{dd}', 'STEP2.REPORT');
    expect(new URL(callsOf(fetch)[1][0], 'http://x').pathname.endsWith(want)).toBe(true);
    expect(await screen.findByText('REPORT of STEP2 downloaded')).toBeTruthy();
  });

  const submitting = entriesWhere((_, en) => !!model.operations[en.operation].job)[0];
  it.skipIf(!submitting)('a submission links to the jobs page', async () => {
    const at = submitting!;
    if (model.login) signIn(jwt({ ...claimsOf(at.form.name), ...jobClaims() }), null);
    mockFetch(200, { message: 'submitted', job_id: 'j-9' });
    show(routeOf(at.form.name, at.en.name));
    typeAll(at.form, validValues(at.form, at.sc, at.en.operation));
    pressEntry(at.form, at.sc, at.en.name);
    await confirmIfAsked(at.en);
    expect(await screen.findByText('submitted')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Follow the job j-9' }).getAttribute('href')).toBe('/submitted-jobs');
  });
});

describe('the batch window', () => {
  it('the maintenance answer shows the maintenance page', async () => {
    const form = listForms[0] ?? model.forms.find((f) => f.kind !== 'login')!;
    signInFor(form.name);
    const text = 'Closed for the nightly batch: back at 6.';
    mockFetch(503, { error: 'maintenance', message: text });
    show(routeOf(form.name));
    if (!listForms.length) await request(Object.keys(model.operations)[0], {}).catch(() => undefined);
    expect(await screen.findByRole('heading', { level: 1, name: 'Maintenance' })).toBeTruthy();
    expect(screen.getByText(text)).toBeTruthy();
    const fetch = mockFetch(200, { message: null, rows: [], next_cursor: null, previous_cursor: null });
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('heading', { level: 1, name: form.title })).toBeTruthy();
    if (listForms.length) await waitFor(() => expect(callsOf(fetch).length).toBe(1));   // its first show again
  });
});
