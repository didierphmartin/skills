// Who is signed on: the JWT the sign-on issued (kept in memory and in this tab's sessionStorage), its claims, the
// form the sign-on went to; without a login form, the random id this tab sends as X-Session-Id.
import { model } from './model';

const TOKEN = 'token';
const HOME = 'home';
const TAB = 'session_id';

let token: string | null = read(TOKEN);
const listeners = new Set<(notice: string | null) => void>();

function read(key: string): string | null {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, value);
  } catch {
    /* storage refused: the value stays in memory only */
  }
}

/** The claims of a JWT (its signature is the server's to check). */
export function decode(jwt: string): Record<string, unknown> | null {
  try {
    const part = jwt.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
    const text = decodeURIComponent(
      Array.from(atob(part.padEnd(part.length + ((4 - (part.length % 4)) % 4), '=')))
        .map((c) => '%' + c.charCodeAt(0).toString(16).padStart(2, '0'))
        .join(''),
    );
    const claims = JSON.parse(text);
    return claims && typeof claims === 'object' ? claims : null;
  } catch {
    return null;
  }
}

function expired(jwt: string): boolean {
  const exp = decode(jwt)?.exp;
  return typeof exp === 'number' && exp * 1000 <= Date.now();
}

/** The JWT when there is one that has not expired (a pure check: safe while rendering). */
export function currentToken(): string | null {
  return token && !expired(token) ? token : null;
}

/** Signs out when the kept JWT has expired (from an effect or a call, never while rendering); true if it did. */
export function dropExpired(): boolean {
  if (token && expired(token)) {
    signOut('Your session has expired: sign on again.');
    return true;
  }
  return false;
}

export function claims(): Record<string, unknown> {
  const t = currentToken();
  return (t && decode(t)) || {};
}

export function signIn(jwt: string, next: string | null): void {
  token = jwt;
  write(TOKEN, jwt);
  write(HOME, next);
}

/** Forgets the JWT; listeners (the layout) take the user to the login form, showing `notice` there. */
export function signOut(notice: string | null = null): void {
  token = null;
  write(TOKEN, null);
  write(HOME, null);
  listeners.forEach((l) => l(notice));
}

export function onSignedOut(listener: (notice: string | null) => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The role name of the signed-on user (auth.json roles), or null when the login has no role. */
export function role(): string | null {
  const login = model.login;
  if (!login?.role_claim) return null;
  const value = claims()[login.role_claim];
  // compared as the value it holds (R37: the server reads claims back with trailing spaces dropped; trimmed here too)
  if (typeof value !== 'string') return null;
  const stored = Object.keys(login.roles).find((k) => k.replace(/ +$/, '') === value.replace(/ +$/, ''));
  return stored === undefined ? null : login.roles[stored];
}

/** May the signed-on user open this form (auth.json access; no access list: every form)? */
export function mayOpen(form: string): boolean {
  const login = model.login;
  if (!login || form === login.form || Object.keys(login.access).length === 0) return true;
  const r = role();
  return r !== null && (login.access[r] ?? []).includes(form);
}

/** Where a signed-on user starts: the form the sign-on went to, else the sign-on's conditional next evaluated on
 * the claims, else the first form the user may open. */
export function home(): string | null {
  const login = model.login;
  if (!login) return model.landing;
  const stored = read(HOME);
  if (stored && mayOpen(stored)) return stored;
  const c = claims();
  for (const n of login.next_when) {
    if (n.unknown) break;
    const held = n.claim === null ? '' : String(c[n.claim] ?? '').replace(/ +$/, '');
    if (n.claim === null || (n.values ?? []).some((v) => v.replace(/ +$/, '') === held)) {
      if (n.form && mayOpen(n.form)) return n.form;
      break;
    }
  }
  if (login.next && mayOpen(login.next)) return login.next;
  return model.forms.find((f) => f.name !== login.form && mayOpen(f.name))?.name ?? null;
}

/** This tab's session id (no login form): made once per tab, kept in sessionStorage. */
export function tabId(): string {
  let id = read(TAB);
  if (!id) {
    id = typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : Math.random().toString(36).slice(2) + Date.now().toString(36);
    write(TAB, id);
  }
  return id;
}

/** Test hook: drop the in-memory token too. */
export function reset(): void {
  token = null;
  try {
    sessionStorage.clear();
  } catch {
    /* nothing kept */
  }
}
