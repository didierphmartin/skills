// One web form of design/screens.json: its screens (one per entry group, as tabs), fields, list, keys and
// messages. Entries run their operation; menus pick their navigation item; server messages show as returned.
import { useCallback, useMemo, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { operations } from '../api/operations';
import { ApiError } from '../runtime/http';
import { shortcutLabel, useShortcuts } from '../runtime/keys';
import { model, routeOf, screenOf, type Form, type Key } from '../runtime/model';
import { rulesFor, validate, type Rule } from '../runtime/rules';
import { applyResult, buildInput, emptyState, fieldErrors, type FormState } from '../runtime/run';
import { home, mayOpen, signIn, signOut } from '../runtime/session';
import { validators } from '../validation';
import { Fields } from './Fields';
import { ListTable } from './ListTable';
import { Navigation } from './Navigation';
import css from './FormPage.module.css';

function sameOption(a: string, b: string): boolean {
  const x = a.trim();
  const y = b.trim();
  return x === y || (/^\d+$/.test(x) && /^\d+$/.test(y) && Number(x) === Number(y));
}

export function FormPage({ form, entry, notice }: { form: Form; entry: string | null; notice?: string | null }) {
  const navigate = useNavigate();
  const [state, setState] = useState<FormState>(() => ({ ...emptyState(), message: notice ?? null }));
  const [touched, setTouched] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const screen = screenOf(form, entry ?? form.default_entry);
  const rules: Rule[] = validators[form.name] ?? [];
  const screenOps = useMemo(
    () => Object.values(form.entries).filter((e) => e.screen === screen.id).map((e) => e.operation),
    [form, screen],
  );
  const inputs = useMemo(() => {
    const s = new Set<string>();
    screen.fields.filter((f) => f.input).forEach((f) => s.add(f.name));
    screen.lists.forEach((l) => l.columns.filter((c) => c.input).forEach((c) => s.add(c.name)));
    return s;
  }, [screen]);
  const listInputs = useMemo(
    () => screen.lists.flatMap((l) => l.columns.filter((c) => c.input).map((c) => c.name)),
    [screen],
  );

  const values = (s: FormState) => {
    const rows: Record<string, Record<string, string>> = {};
    for (const c of listInputs) rows[c] = Object.fromEntries(s.rows.map((r, i) => [i, r[c] ?? '']));
    return { fields: s.fields, rows };
  };

  const check = (s: FormState, operation: string | null | undefined) =>
    validate(rulesFor(rules, { screen: screen.id, operation, screenOperations: screenOps }), values(s), inputs, s.rows.length);

  const goBack = useCallback(() => {
    const idx = (window.history.state as { idx?: number } | null)?.idx ?? 0;
    if (idx > 0) navigate(-1);
    else {
      const to = home();
      if (to) navigate(routeOf(to));
    }
  }, [navigate]);

  const exit = useCallback(() => {
    if (model.login) {
      signOut();
      navigate(routeOf(model.login.form), { replace: true });
    } else if (model.landing) navigate(routeOf(model.landing));
  }, [navigate]);

  const run = async (name: string, key: Key | null, cursor: string | null = null) => {
    const en = form.entries[name];
    if (!en) return;
    const op = model.operations[en.operation];
    const errors = check(state, en.operation);
    if (Object.keys(errors).length) {
      setTouched(new Set([...touched, ...Object.keys(errors)]));
      setState({ ...state, errors, error: null });
      return;
    }
    setBusy(true);
    try {
      const data = await operations[en.operation](buildInput(en, op, state, cursor));
      if (op.sign_on) {
        const d = data as { token: string; next: string | null };
        signIn(d.token, d.next ?? null);
        const to = d.next && mayOpen(d.next) ? d.next : home();
        navigate(to ? routeOf(to) : '/', { replace: true });
        return;
      }
      const { state: after, next } = applyResult(en, op, state, data);
      setState(after);
      if (next && next !== form.name) navigate(routeOf(next));
      else if (key?.then?.does === 'back') goBack();
      else if (key?.then?.does === 'navigate' && key.then.target) navigate(routeOf(key.then.target));
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      if (e.status === 401 && model.login && !op.sign_on) {
        signOut();
        navigate(routeOf(model.login.form), { replace: true, state: { notice: e.message } });
        return;
      }
      const { placed, rest } = fieldErrors(en, e.fields);
      const text = [e.message, ...rest].join(' ') + (e.abend ? ` (abend ${e.abend})` : '');
      setState({ ...state, errors: placed, error: text, message: null });
    } finally {
      setBusy(false);
    }
  };

  /** A menu's submit: the navigation item whose option is typed in the menu's input field. */
  const pick = () => {
    const errors = check(state, null);
    if (Object.keys(errors).length) {
      setState({ ...state, errors, error: null });
      return;
    }
    const field = screen.fields.find((f) => f.input);
    const typed = field ? (state.fields[field.name] ?? '') : '';
    const item = form.navigation.find((n) => n.option !== null && sameOption(n.option, typed) && mayOpen(n.to));
    if (item) {
      navigate(routeOf(item.to, item.entry));
      return;
    }
    const off = form.unavailable.find((u) => u.option !== null && sameOption(u.option, typed));
    setState({ ...state, errors: {}, error: off ? `${off.label}: not available (${off.reason})` : null });
  };

  const press = (key: Key) => {
    if (busy) return;
    switch (key.does) {
      case 'entry':
        if (key.target) void run(key.target, key);
        break;
      case 'submit':
        if (screen.primary) void run(screen.primary, key);
        else pick();
        break;
      case 'navigate':
        if (key.target) navigate(routeOf(key.target));
        break;
      case 'back':
        goBack();
        break;
      case 'exit':
        exit();
        break;
      case 'clear':
        setState(emptyState());
        setTouched(new Set());
        break;
      case 'page_next':
      case 'page_previous': {
        const list = Object.values(form.entries).find((e) => e.screen === screen.id && e.kind === 'list');
        const c = key.does === 'page_next' ? state.cursor.next : state.cursor.previous;
        if (list && c) void run(list.name, key, c);
        break;
      }
    }
  };
  useShortcuts(screen.keys, press);

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const enter = screen.keys.find((k) => k.aid === 'ENTER');
    if (enter) press(enter);
    else if (screen.primary) void run(screen.primary, null);
  };

  const setField = (name: string, value: string) => {
    const s = { ...state, fields: { ...state.fields, [name]: value } };
    setState(touched.has(name) ? { ...s, errors: { ...without(s.errors, name), ...pickKey(check(s, undefined), name) } } : s);
  };
  const blurField = (name: string) => {
    setTouched(new Set([...touched, name]));
    setState({ ...state, errors: { ...without(state.errors, name), ...pickKey(check(state, undefined), name) } });
  };
  const setCell = (row: number, column: string, value: string) => {
    const rows = state.rows.map((r, i) => (i === row ? { ...r, [column]: value } : r));
    const s = { ...state, rows };
    const key = `${column}.${row}`;
    setState({ ...s, errors: { ...without(s.errors, key), ...pickKey(check(s, undefined), key) } });
  };

  const disabled = (k: Key) =>
    busy || (k.does === 'page_next' && !state.cursor.next) || (k.does === 'page_previous' && !state.cursor.previous);

  const enterKey = screen.keys.find((k) => k.aid === 'ENTER');
  return (
    <section className={css.page} aria-labelledby={`title-${form.name}`}>
      <h1 id={`title-${form.name}`} className={css.title}>{form.title}</h1>
      {form.screens.length > 1 && (
        <nav className={css.tabs} aria-label={`${form.title} views`}>
          {form.screens.filter((s) => s.primary).map((s) => (
            <Link key={s.id ?? ''} to={routeOf(form.name, s.primary)} aria-current={s.id === screen.id ? 'page' : undefined}
              className={s.id === screen.id ? css.tabOn : css.tab}>
              {s.label}
            </Link>
          ))}
        </nav>
      )}
      <form className={css.form} onSubmit={onSubmit} noValidate>
        {state.message && <p className={css.message} role="status">{state.message}</p>}
        {state.error && <p className={css.error} role="alert">{state.error}</p>}
        <Fields form={form} fields={screen.fields} values={state.fields} errors={state.errors}
          onChange={setField} onBlur={blurField} />
        {screen.lists.map((l) => (state.list === l.name || l.columns.some((c) => c.input)) && (
          <ListTable key={l.name} list={l} rows={state.list === l.name ? state.rows : []} errors={state.errors} onCell={setCell} />
        ))}
        {form.kind === 'menu' && <Navigation form={form} />}
        <div className={css.keys}>
          {screen.keys.map((k) => (
            <button key={`${k.aid}-${k.label}`} type={k === enterKey ? 'submit' : 'button'} disabled={disabled(k)}
              className={k === enterKey ? css.primary : css.key} onClick={k === enterKey ? undefined : () => press(k)}>
              {shortcutLabel(k.aid) && <kbd className={css.kbd}>{shortcutLabel(k.aid)}</kbd>} {k.label}
            </button>
          ))}
          {screen.buttons.map((name) => (
            <button key={name} type={!enterKey && name === screen.primary ? 'submit' : 'button'} disabled={busy}
              className={css.primary} onClick={!enterKey && name === screen.primary ? undefined : () => void run(name, null)}
              title={form.entries[name].notes.join(' ') || undefined}>
              {form.entries[name].label}
            </button>
          ))}
          {!enterKey && !screen.buttons.includes(screen.primary ?? '') && (
            <button type="submit" className={css.hidden} tabIndex={-1} aria-hidden="true" />
          )}
        </div>
      </form>
    </section>
  );
}

function without(errors: Record<string, string>, key: string): Record<string, string> {
  const { [key]: _drop, ...rest } = errors;
  void _drop;
  return rest;
}

function pickKey(errors: Record<string, string>, key: string): Record<string, string> {
  return key in errors ? { [key]: errors[key] } : {};
}
