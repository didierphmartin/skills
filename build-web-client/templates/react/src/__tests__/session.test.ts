// The JWT's expiry: a pure check while rendering; signing out happens outside a render (an effect or a call).
import { afterEach, describe, expect, it, vi } from 'vitest';
import { model } from '../runtime/model';
import { currentToken, dropExpired, onSignedOut, reset, role, signIn } from '../runtime/session';

const b64 = (o: object) => btoa(JSON.stringify(o)).replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_');
const jwt = (exp: number) => `${b64({ alg: 'HS256' })}.${b64({ exp })}.sig`;

afterEach(() => reset());

describe('an expired JWT', () => {
  it('reads as none without signing out', () => {
    const heard = vi.fn();
    const off = onSignedOut(heard);
    signIn(jwt(Date.now() / 1000 - 10), null);
    expect(currentToken()).toBeNull();
    expect(heard).not.toHaveBeenCalled();
    expect(dropExpired()).toBe(true);
    expect(heard).toHaveBeenCalledWith('Your session has expired: sign on again.');
    off();
  });
  it('a valid one is kept', () => {
    const t = jwt(Date.now() / 1000 + 60);
    signIn(t, null);
    expect(currentToken()).toBe(t);
    expect(dropExpired()).toBe(false);
  });
});

describe('a claim', () => {
  it.skipIf(!model.login?.role_claim)('is compared as the value it holds (trailing spaces dropped: R37)', () => {
    const login = model.login!;
    const [stored, name] = Object.entries(login.roles)[0];
    const now = Date.now() / 1000 + 60;
    signIn(`${b64({ alg: 'HS256' })}.${b64({ exp: now, [login.role_claim!]: stored + '  ' })}.sig`, null);
    expect(role()).toBe(name);
    signIn(`${b64({ alg: 'HS256' })}.${b64({ exp: now, [login.role_claim!]: stored.replace(/ +$/, '') })}.sig`, null);
    expect(role()).toBe(name);
  });
});
