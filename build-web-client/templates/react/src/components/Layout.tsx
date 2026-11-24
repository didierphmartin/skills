// The page frame: the application's name, sign off (with a login form), and the current form. A JWT dropped
// anywhere (expired, refused) takes the user back to the login form.
import { useEffect } from 'react';
import { Link, Outlet, useNavigate } from 'react-router-dom';
import { model, routeOf } from '../runtime/model';
import { currentToken, home, onSignedOut, signOut } from '../runtime/session';
import css from './Layout.module.css';

export function Layout() {
  const navigate = useNavigate();
  useEffect(() => {
    document.title = model.title;
    const login = model.login;
    return login ? onSignedOut(() => navigate(routeOf(login.form), { replace: true })) : undefined;
  }, [navigate]);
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
