// The submitted jobs (D5): the user's submissions as GET /jobs gives them (all of them without a login form), each
// with its status, its steps' condition codes or the JCL error, and its outputs to download. Shown when the design
// submits jobs; with a login form only to a role the job routes are offered to.
import { useEffect, useState } from 'react';
import { Navigate } from 'react-router-dom';
import { ApiError, send } from '../runtime/http';
import { model, routeOf, type Job } from '../runtime/model';
import { currentToken, role } from '../runtime/session';
import css from './FormPage.module.css';
import table from './ListTable.module.css';

/** May the signed-on user see the jobs (the job routes' roles; none listed, or no login form: everyone)? */
export function mayOpenJobs(): boolean {
  const jobs = model.jobs;
  if (!jobs) return false;
  if (!model.login) return true;
  if (!currentToken()) return false;
  const r = role();
  return jobs.roles.length === 0 || (r !== null && jobs.roles.includes(r));
}

const outputName = (o: { step: string; dd: string }) => `${o.step}.${o.dd}`;

export function JobsPage() {
  const jobs = model.jobs;
  const [list, setList] = useState<Job[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    if (!jobs || !mayOpenJobs()) return;
    setBusy(true);
    try {
      const data = (await send({ method: 'GET', path: jobs.list, session: !model.login })) as { jobs?: Job[] };
      setList(data.jobs ?? []);
      setError(null);
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    void load();
    // once per visit
  }, []);

  if (!jobs) return <p role="alert">This page does not exist.</p>;
  if (model.login && !currentToken()) return <Navigate to={routeOf(model.login.form)} replace />;
  if (!mayOpenJobs()) return <p role="alert">The submitted jobs are not offered to you.</p>;

  const download = async (job: Job, o: { step: string; dd: string }) => {
    setNotice(null);
    try {
      const path = jobs.output.replace('{id}', encodeURIComponent(job.id)).replace('{dd}', encodeURIComponent(outputName(o)));
      const blob = (await send({ method: 'GET', path, session: !model.login, binary: true })) as Blob;
      if (typeof URL.createObjectURL === 'function') {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${job.id}-${outputName(o)}.txt`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      }
      setNotice(`${o.dd} of ${o.step} downloaded`);
      setError(null);
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      setError(e.message);
    }
  };

  return (
    <section className={css.page} aria-labelledby="title-jobs">
      <h1 id="title-jobs" className={css.title}>Submitted jobs</h1>
      <div className={css.form}>
        {notice && <div className={css.message} role="status"><p className={css.line}>{notice}</p></div>}
        {error && <p className={css.error} role="alert">{error}</p>}
        {list !== null && list.length === 0 && <p className={css.line}>No job submitted yet.</p>}
        {list !== null && list.length > 0 && (
          <table className={table.table}>
            <thead>
              <tr>
                <th scope="col">Job</th><th scope="col">Name</th><th scope="col">Submitted</th>
                <th scope="col">Status</th><th scope="col">Steps</th><th scope="col">Outputs</th>
              </tr>
            </thead>
            <tbody>
              {list.map((j) => (
                <tr key={j.id}>
                  <td data-label="Job">{j.id}</td>
                  <td data-label="Name">{j.job}</td>
                  <td data-label="Submitted">{j.submitted}</td>
                  <td data-label="Status">{j.status}</td>
                  <td data-label="Steps">
                    {j.error
                      ? <span>{j.error.statement}: {j.error.reason}</span>
                      : j.steps.map((s) => <div key={s.name}>{s.name}: {s.condition_code ?? '-'}</div>)}
                  </td>
                  <td data-label="Outputs">
                    <div className={table.outputs}>
                      {j.outputs.map((o) => (
                        <button key={outputName(o)} type="button" className={table.action}
                          aria-label={`Download ${o.dd} of ${o.step} (${j.id})`} onClick={() => void download(j, o)}>
                          {o.dd}
                        </button>
                      ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className={css.keys}>
          <button type="button" className={css.key} disabled={busy} onClick={() => void load()}>Refresh</button>
        </div>
      </div>
    </section>
  );
}
