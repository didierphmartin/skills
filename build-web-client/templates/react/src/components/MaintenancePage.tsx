// The batch window (D6): while the API answers every call 503 `maintenance`, the page shows the server's message and
// a retry, which leaves maintenance and shows the page again (its first show calls the API again).
import { setMaintenance } from '../runtime/http';
import css from './FormPage.module.css';

export function MaintenancePage({ message }: { message: string }) {
  return (
    <section className={css.page} aria-labelledby="title-maintenance">
      <h1 id="title-maintenance" className={css.title}>Maintenance</h1>
      <div className={css.form}>
        <p className={css.message} role="status">{message}</p>
        <div className={css.keys}>
          <button type="button" className={css.primary} onClick={() => setMaintenance(null)}>Retry</button>
        </div>
      </div>
    </section>
  );
}
