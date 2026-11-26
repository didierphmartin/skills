// The routes: `/` (the start), `/<form>` and `/<form>/<entry>` for every form of design/screens.json, and the
// submitted jobs (`/submitted-jobs`) when the design submits jobs.
import { Route, Routes } from 'react-router-dom';
import { FormRoute, NotFound, Start } from './components/FormRoute';
import { JobsPage } from './components/JobsPage';
import { Layout } from './components/Layout';
import { JOBS_ROUTE, model } from './runtime/model';

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Start />} />
        {model.jobs && <Route path={JOBS_ROUTE} element={<JobsPage />} />}
        <Route path=":form/:entry?" element={<FormRoute />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
