// The page frame: the application's name, the submitted jobs (when the design submits any), sign off (with a login
// form), and the current form. A JWT dropped anywhere (signed off, expired, refused with a 401) takes the user back
// to the login form with the notice. While the API is closed for the batch window (503 maintenance, D6) the frame
// shows the maintenance page instead; its retry shows the page again from its start. A theme's logo (index.html
// <html data-logo>, a file of public/) goes before the name.
import { useEffect, useState } from 'react';
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { maintenance, onMaintenance } from '../runtime/http';
import { JOBS_ROUTE, model, routeOf } from '../runtime/model';
import { currentToken, dropExpired, home, onSignedOut, signOut } from '../runtime/session';
import { mayOpenJobs } from './JobsPage';
import { MaintenancePage } from './MaintenancePage';
import css from './Layout.module.css';

/** the theme's logo (a path under public/), if it has one */
const LOGO = document.documentElement.dataset.logo;

export function Layout() {
  const navigate = useNavigate();
  const location = useLocation();
  const [closed, setClosed] = useState<string | null>(maintenance());
  const [round, setRound] = useState(0);
  useEffect(() => onMaintenance((message) => {
    setClosed(message);
    if (message === null) setRound((n) => n + 1);       // the page mounts again: its first show runs again
  }), []);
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
        <Link to={start ? routeOf(start) : '/'} className={css.name}>
          {LOGO && <img src={import.meta.env.BASE_URL + LOGO} alt="" className={css.logo} />}
          {model.title}
        </Link>
        <nav className={css.links} aria-label="Application">
          {mayOpenJobs() && <Link to={JOBS_ROUTE}>Submitted jobs</Link>}
          {model.login && currentToken() && (
            <button type="button" className={css.signOut} onClick={() => signOut()}>Sign off</button>
          )}
        </nav>
      </header>
      <main className={css.main}>
        {closed !== null ? <MaintenancePage message={closed} /> : <Outlet key={round} />}
      </main>
    </div>
  );
}
