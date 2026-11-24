// Who is signed on: the JWT the sign-on issued (kept in memory and in this tab's sessionStorage), its claims, the
// form the sign-on went to; without a login form, the random id this tab sends as X-Session-Id.
import { model } from './model';

const TOKEN = 'token';
const HOME = 'home';
const TAB = 'session_id';

let token: string | null = read(TOKEN);
const listeners = new Set<() => void>();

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

/** The JWT when there is one that has not expired. */
export function currentToken(): string | null {
  if (!token) return null;
  const exp = decode(token)?.exp;
  if (typeof exp === 'number' && exp * 1000 <= Date.now()) {
    signOut();
    return null;
  }
  return token;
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

/** Forgets the JWT; listeners (the layout) take the user to the login form. */
export function signOut(): void {
  const had = token !== null;
  token = null;
  write(TOKEN, null);
  write(HOME, null);
  if (had) listeners.forEach((l) => l());
}

export function onSignedOut(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The role name of the signed-on user (auth.json roles), or null when the login has no role. */
export function role(): string | null {
  const login = model.login;
  if (!login?.role_claim) return null;
  const value = claims()[login.role_claim];
  return typeof value === 'string' ? (login.roles[value] ?? null) : null;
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
    if (n.claim === null || (n.values ?? []).includes(String(c[n.claim] ?? ''))) {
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
