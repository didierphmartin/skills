// One web form of design/screens.json: its screens (one per entry group, as tabs), fields, list, keys and
// messages. Entries run their operation; a list shows its first page on opening, as the program's first show
// does; menus pick their navigation item; the keys are buttons named by what they do (no function keys, P22);
// server messages show as returned, a terminal key they name shown as the label of its button (P23); an operation
// the program asks to confirm (C1) asks first, in the program's words (a value it names chosen by what was typed,
// D3), and its confirm button stays off while the call runs: one call per confirmation, however often it is pressed.
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { operations } from '../api/operations';
import { ApiError } from '../runtime/http';
import { JOBS_ROUTE, model, routeOf, screenOf, type Form, type Key, type RowAction } from '../runtime/model';
import { rulesFor, validate, type Rule } from '../runtime/rules';
import { ConfirmDialog } from './ConfirmDialog';
import {
  applyResult, badBytes, buildInput, confirmText, emptyKeys, emptyState, fieldErrors, menuChoice, nextForm, pickKey,
  shownText, without, type FormState, type Row,
} from '../runtime/run';
import { home, mayOpen, signIn, signOut } from '../runtime/session';
import { validators } from '../validation';
import { Fields } from './Fields';
import { ListTable } from './ListTable';
import { Navigation } from './Navigation';
import css from './FormPage.module.css';

/** What a navigation brings: a notice (e.g. after a 401), fields to fill and an entry to run (a row action). */
type Arrival = { notice?: string; fill?: Record<string, string>; run?: string } | null;

export function FormPage({ form, entry }: { form: Form; entry: string | null }) {
  const navigate = useNavigate();
  const location = useLocation();
  const arrival = location.state as Arrival;
  const [state, setState] = useState<FormState>(() => ({ ...emptyState(), message: arrival?.notice ?? null }));
  const [touched, setTouched] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const current = useRef(state);
  current.current = state;
  const shown = entry ?? form.default_entry;
  const screen = screenOf(form, shown);
  const rules: Rule[] = validators[form.name] ?? [];
  const screenOps = useMemo(
    () => Object.values(form.entries).filter((e) => e.screen === screen.id).map((e) => e.operation),
    [form, screen],
  );
  const listInputs = useMemo(
    () => screen.lists.flatMap((l) => l.columns.filter((c) => c.input).map((c) => c.name)),
    [screen],
  );
  const inputs = useMemo(
    () => new Set([...screen.fields.filter((f) => f.input).map((f) => f.name), ...listInputs]),
    [screen, listInputs],
  );
  const filters = useMemo(() => screen.lists.flatMap((l) => l.filters ?? []), [screen]);
  const [asking, setAsking] = useState<{ text: string; ok: string; answer: (yes: boolean) => void; sending?: boolean } | null>(null);
  /** a call is running: another run waits for it (a double press sends once) */
  const inFlight = useRef(false);

  /** The rules that run before `operation`: the screen's (R13), and before a list's operation the rules its
   * filters name (S21: the filter field's own map checks run as the field's). */
  const check = (s: FormState, operation: string | null | undefined) => {
    const rows: Record<string, Record<string, string>> = {};
    for (const c of listInputs) rows[c] = Object.fromEntries(s.rows.map((r, i) => [i, r[c] ?? '']));
    const active = rulesFor(rules, { screen: screen.id, operation, screenOperations: screenOps });
    const lister = operation ? Object.values(form.entries).find((e) => e.screen === screen.id && e.operation === operation
      && e.rows && screen.lists.some((l) => l.name === e.rows!.list && (l.filters ?? []).length)) : undefined;
    const named = new Set(lister ? screen.lists.filter((l) => l.name === lister.rows!.list)
      .flatMap((l) => (l.filters ?? []).flatMap((x) => x.rules)) : []);
    const extra = rules.filter((r) => !active.includes(r) && (r.ids ?? []).some((id) => named.has(id)));
    return validate([...active, ...extra], { fields: s.fields, rows }, inputs, s.rows.length);
  };

  // The fields typed on this screen: an input no entry of the screen sends is shown only (a view's record), and
  // once a record is read for an update the fields that update does not send are shown only (S19: they come back
  // from the version token, as the program's protected fields do).
  const locked = useMemo(() => {
    const here = Object.values(form.entries).filter((e) => e.screen === screen.id);
    if (here.length === 0) return new Set<string>();
    const sent = (es: typeof here) => new Set(es.flatMap((e) => e.params.map((p) => p.field).filter(Boolean)));
    const all = sent(here);
    const versioned = here.filter((e) => model.operations[e.operation]?.version);
    const update = state.version !== null && versioned.length ? sent(versioned) : null;
    return new Set(screen.fields.filter((f) => f.input && (!all.has(f.name) || (update && !update.has(f.name))))
      .map((f) => f.name));
  }, [form, screen, state.version]);

  /** The program's confirmation (C1): resolves true when the user confirms, false on cancel. */
  const confirmed = (text: string, ok: string) => new Promise<boolean>((resolve) => setAsking({ text, ok, answer: resolve }));

  const goBack = () => {
    const idx = (window.history.state as { idx?: number } | null)?.idx ?? 0;
    if (idx > 0) navigate(-1);
    else {
      const to = home();
      if (to) navigate(routeOf(to));
    }
  };

  const exit = () => {
    if (model.login) signOut();          // the layout takes the user to the login form
    else if (model.landing) navigate(routeOf(model.landing));
  };

  /** Runs an entry: its validators, its key, the call; the response back on the form (functional updates: the
   * user may type while it runs). `base` is the state to start from when it was just set (an arrival). */
  const run = async (name: string, key: Key | null, cursor: string | null = null, base?: FormState) => {
    const en = form.entries[name];
    if (!en) return;
    const op = model.operations[en.operation];
    const from = base ?? current.current;
    if (inFlight.current) return;
    const errors = { ...check(from, en.operation), ...emptyKeys(en, from), ...badBytes(en, from) };
    if (Object.keys(errors).length) {
      setTouched((t) => new Set([...t, ...Object.keys(errors)]));
      setState((s) => ({ ...s, errors, error: null }));
      return;
    }
    // the program's own confirmation before the call that runs its save, its values chosen by what was typed
    const asked = op.confirm ? confirmText(en, op, from.fields) : null;
    if (op.confirm && asked === null) {
      setState((s) => ({ ...s, errors: {}, message: null, info: null,
        error: "The program's confirmation names a value none of what is typed chooses: nothing was sent." }));
      return;
    }
    inFlight.current = true;
    setBusy(true);
    try {
      if (asked !== null && !(await confirmed(asked, key?.label ?? en.label))) return;    // cancel: nothing is sent
      const data = await operations[en.operation](buildInput(en, op, from, cursor));
      if (op.sign_on) {
        const d = data as { token: string; next: string | null };
        signIn(d.token, d.next ?? null);
        const to = d.next && mayOpen(d.next) ? d.next : home();
        navigate(to ? routeOf(to) : '/', { replace: true });
        return;
      }
      setState((s) => applyResult(en, op, s, data).state);
      const next = nextForm(op, data);
      if (next && next !== form.name) navigate(routeOf(next));
      else if (key?.then?.does === 'back') goBack();
      else if (key?.then?.does === 'navigate' && key.then.target) navigate(routeOf(key.then.target));
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      if (e.status === 401 && model.login && !op.sign_on) return;     // http.ts signed out: the login form shows it
      const { placed, rest } = fieldErrors(en, e.fields);
      const text = [e.message, ...rest].join(' ') + (e.abend ? ` (abend ${e.abend})` : '');
      setState((s) => ({ ...s, errors: placed, error: text, message: null, info: null }));
    } finally {
      inFlight.current = false;
      setBusy(false);
      setAsking(null);
    }
  };

  // Opening a screen: a new screen starts empty, as its map is sent fresh (each map's fields are its own: a value
  // typed on another screen of the form, a password included, is not carried, nor its list, messages, errors or
  // version token); a row action's fields are filled and its entry run; a list runs on opening (the program's
  // first show sends its first page). Once per visit (location.key), StrictMode included.
  const visit = useRef<{ key: string | null; screen: string | null | undefined }>({ key: null, screen: undefined });
  useEffect(() => {
    if (visit.current.key === location.key) return;
    const first = visit.current.key === null;
    const changed = !first && visit.current.screen !== screen.id;
    visit.current = { key: location.key, screen: screen.id };
    let s = current.current;
    if (changed) {
      s = emptyState();
      setTouched(new Set());
    }
    // a row action's values go into their fields; one with no field on this screen stops the run, named
    const lost = Object.keys(arrival?.fill ?? {}).filter((n) => !screen.fields.some((f) => f.name === n && f.input));
    if (arrival?.fill) s = { ...s, fields: { ...s.fields, ...arrival.fill } };
    if (lost.length) s = { ...s, error: `The selected row's values have no field here: ${lost.join(', ')}` };
    if (s !== current.current) {
      current.current = s;
      setState(s);
    }
    if (lost.length) return;
    const target = arrival?.run ?? (shown && form.entries[shown]?.kind === 'list' ? shown : null);
    if (target && form.entries[target]) void run(target, null, null, s);
    // run, arrival and shown are read for this visit only
  }, [location.key]);

  /** A menu's submit: the navigation item whose option is typed in the menu's input field. */
  const pick = () => {
    const errors = check(current.current, null);
    if (Object.keys(errors).length) {
      setState((s) => ({ ...s, errors, error: null }));
      return;
    }
    const field = screen.fields.find((f) => f.input);
    const choice = menuChoice(form, field ? (current.current.fields[field.name] ?? '') : '', mayOpen);
    if (choice.to) navigate(choice.to);
    else setState((s) => ({ ...s, errors: {}, message: null, error: choice.error }));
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

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const enter = screen.keys.find((k) => k.aid === 'ENTER');
    if (enter) press(enter);
    else if (screen.primary) void run(screen.primary, null);
  };

  const recheck = (s: FormState, key: string): FormState =>
    ({ ...s, errors: { ...without(s.errors, key), ...pickKey(check(s, undefined), key) } });
  const setField = (name: string, value: string) => {
    setState((s) => {
      const next = { ...s, fields: { ...s.fields, [name]: value } };
      return touched.has(name) ? recheck(next, name) : next;
    });
  };
  const blurField = (name: string) => {
    setTouched((t) => new Set([...t, name]));
    setState((s) => recheck(s, name));
  };
  const setCell = (row: number, column: string, value: string) => {
    setState((s) => recheck({ ...s, rows: s.rows.map((r, i) => (i === row ? { ...r, [column]: value } : r)) },
      `${column}.${row}`));
  };
  const rowAction = (a: RowAction, row: Row) => {
    const fill: Record<string, string> = { [a.field]: row[a.key_from] ?? '' };
    for (const x of a.fill ?? []) fill[x.field] = row[x.column] ?? '';
    navigate(routeOf(a.form, a.entry), { state: { fill, run: a.entry } });
  };
  const filterFields = screen.fields.filter((f) => filters.some((x) => x.field === f.name));
  const otherFields = screen.fields.filter((f) => !filterFields.includes(f));

  const disabled = (k: Key) =>
    busy || (k.does === 'page_next' && !state.cursor.next) || (k.does === 'page_previous' && !state.cursor.previous);

  const enterKey = screen.keys.find((k) => k.aid === 'ENTER');
  // a program text naming a terminal key names the button bound to it: this screen's first, then the form's
  const formKeys = useMemo(() => [...screen.keys, ...form.screens.flatMap((s) => s.keys)], [form, screen]);
  const display = (text: string) => shownText(text, formKeys);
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
        {(state.message || state.info) && (
          <div className={css.message} role="status">
            {state.info && <p className={css.line}>{display(state.info)}</p>}
            {state.message && <p className={css.line}>{display(state.message)}</p>}
          </div>
        )}
        {state.error && <p className={css.error} role="alert">{display(state.error)}</p>}
        {state.job && (
          <p className={css.line}><Link to={JOBS_ROUTE}>Follow the job {state.job}</Link></p>
        )}
        {filterFields.length > 0 && (
          <div role="search" aria-label="Filters" className={css.filters}>
            <Fields form={form} fields={filterFields} values={state.fields} errors={state.errors} locked={locked}
              onChange={setField} onBlur={blurField} />
          </div>
        )}
        <Fields form={form} fields={otherFields} values={state.fields} errors={state.errors} locked={locked}
          onChange={setField} onBlur={blurField} />
        {screen.lists.map((l) => (state.list === l.name || l.columns.some((c) => c.input)) && (
          <ListTable key={l.name} form={form.name} list={l} rows={state.list === l.name ? state.rows : []}
            errors={state.errors} busy={busy} onCell={setCell} onAction={rowAction} />
        ))}
        {form.kind === 'menu' && <Navigation form={form} />}
        <div className={css.keys}>
          {screen.keys.map((k) => (
            <button key={`${k.aid}-${k.label}`} type={k === enterKey ? 'submit' : 'button'} disabled={disabled(k)}
              className={k === enterKey ? css.primary : css.key} onClick={k === enterKey ? undefined : () => press(k)}>
              {k.label}
            </button>
          ))}
          {screen.buttons.map((name) => (
            <button key={name} type={!enterKey && name === screen.primary ? 'submit' : 'button'} disabled={busy}
              className={css.primary} onClick={!enterKey && name === screen.primary ? undefined : () => void run(name, null)}>
              {form.entries[name].label}
            </button>
          ))}
          {!enterKey && !screen.buttons.includes(screen.primary ?? '') && (
            <button type="submit" className={css.hidden} tabIndex={-1} aria-hidden="true" />
          )}
        </div>
      </form>
      {asking && (
        <ConfirmDialog text={display(asking.text)} ok={asking.ok} sending={asking.sending ?? false}
          onAnswer={(yes) => {
            if (asking.sending) return;
            asking.answer(yes);
            // confirmed: the dialog stays, its buttons off, until the call ends (run closes it)
            setAsking(yes ? { ...asking, sending: true } : null);
          }} />
      )}
    </section>
  );
}
