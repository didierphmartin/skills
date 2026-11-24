// The page frame: the application's name, sign off (with a login form), and the current form. A JWT dropped
// anywhere (signed off, expired, refused with a 401) takes the user back to the login form with the notice.
import { useEffect } from 'react';
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { model, routeOf } from '../runtime/model';
import { currentToken, dropExpired, home, onSignedOut, signOut } from '../runtime/session';
import css from './Layout.module.css';

export function Layout() {
  const navigate = useNavigate();
  const location = useLocation();
  useEffect(() => {
    document.title = model.title;
    const login = model.login;
    return login
      ? onSignedOut((notice) => navigate(routeOf(login.form), { replace: true, state: notice ? { notice } : null }))
      : undefined;
  }, [navigate]);
  useEffect(() => {
    dropExpired();
  }, [location.key]);
  const start = model.login ? (currentToken() ? home() : model.login.form) : model.landing;
  return (
    <div className={css.app}>
      <header className={css.bar}>
        <Link to={start ? routeOf(start) : '/'} className={css.name}>{model.title}</Link>
        {model.login && currentToken() && (
          <button type="button" className={css.signOut} onClick={() => signOut()}>Sign off</button>
        )}
      </header>
      <main className={css.main}>
        <Outlet />
      </main>
    </div>
  );
}
