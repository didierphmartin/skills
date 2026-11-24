// /<form> and /<form>/<entry>: the form of design/screens.json. With a login form every other form is guarded:
// no JWT → the login form; a role not offered the form (auth.json access) → the user's start form.
import { Navigate, useLocation, useParams } from 'react-router-dom';
import { formNamed, model, routeOf } from '../runtime/model';
import { currentToken, home, mayOpen } from '../runtime/session';
import { FormPage } from './FormPage';

export function FormRoute() {
  const { form: name, entry } = useParams();
  const location = useLocation();
  const form = formNamed(name);
  if (!form || (entry && !form.entries[entry])) return <NotFound />;
  const login = model.login;
  if (login && form.name !== login.form) {
    if (!currentToken()) return <Navigate to={routeOf(login.form)} replace state={{ from: location.pathname }} />;
    if (!mayOpen(form.name)) {
      const to = home();
      return to && to !== form.name ? <Navigate to={routeOf(to)} replace /> : <NotFound />;
    }
  }
  const notice = (location.state as { notice?: string } | null)?.notice ?? null;
  return <FormPage key={form.name} form={form} entry={entry ?? null} notice={notice} />;
}

/** `/`: the login form, or the signed-on user's start form; without a login form, the first menu or form. */
export function Start() {
  const login = model.login;
  const to = login ? (currentToken() ? home() : login.form) : model.landing;
  return to ? <Navigate to={routeOf(to)} replace /> : <NotFound />;
}

export function NotFound() {
  return <p role="alert">This page does not exist.</p>;
}
