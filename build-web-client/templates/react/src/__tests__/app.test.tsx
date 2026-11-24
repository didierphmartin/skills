// The routes of this application: with a login form, every other form is guarded by the JWT; without one there
// is no guard and every call carries the tab's session id. Nothing here calls a backend (fetch is mocked).
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { request } from '../runtime/http';
import { model, routeOf } from '../runtime/model';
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

function rowsOf(form: (typeof model.forms)[number]) {
  const e = form.entries[form.default_entry!];
  const columns = form.screens.flatMap((s) => s.lists).flatMap((l) => l.columns);
  // a row's values fill the target's fields (a key, the values passed with it): one digit repeated to the column's
  // length, distinct per column, so the field's length and digit checks pass
  return [Object.fromEntries(Object.entries(e.rows!.columns).map(([to, column], i) => {
    const length = columns.find((c) => c.name === column)?.length || 2;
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
