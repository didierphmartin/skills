// A menu's items: links to the forms the user may open; the options the translation cannot reach are shown
// disabled (focusable, so their label is read), with the design's label.
import { Link } from 'react-router-dom';
import { routeOf, type Form } from '../runtime/model';
import { mayOpen } from '../runtime/session';
import css from './Navigation.module.css';

export function Navigation({ form }: { form: Form }) {
  const items = form.navigation.filter((n) => n.option !== null && mayOpen(n.to));
  const other = form.navigation.filter((n) => n.option === null && mayOpen(n.to));
  return (
    <nav aria-label={form.title} className={css.nav}>
      <ul className={css.items}>
        {items.map((n) => (
          <li key={`${n.option}-${n.to}`}>
            <Link to={routeOf(n.to, n.entry)} className={css.item}>
              <span className={css.option}>{n.option}</span> {n.label}
            </Link>
          </li>
        ))}
        {form.unavailable.map((u) => (
          <li key={`na-${u.option}`}>
            <span className={css.off} role="link" aria-disabled="true" tabIndex={0}
              aria-label={`${u.option} ${u.label} (not available)`}>
              <span className={css.option}>{u.option}</span> {u.label}
              <small className={css.why}>not available</small>
            </span>
          </li>
        ))}
      </ul>
      {other.length > 0 && (
        <ul className={css.other}>
          {other.map((n) => (
            <li key={`o-${n.to}-${n.label}`}><Link to={routeOf(n.to, n.entry)}>{n.label}</Link></li>
          ))}
        </ul>
      )}
    </nav>
  );
}
