// The routes: `/` (the start), `/<form>` and `/<form>/<entry>` for every form of design/screens.json.
import { Route, Routes } from 'react-router-dom';
import { FormRoute, NotFound, Start } from './components/FormRoute';
import { Layout } from './components/Layout';

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Start />} />
        <Route path=":form/:entry?" element={<FormRoute />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
