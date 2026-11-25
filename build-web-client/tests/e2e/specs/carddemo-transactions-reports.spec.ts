// CardDemo end to end, slice 3 (transactions, bill payment, reports): a regular user lists, pages and views
// transactions, adds one (the program's confirmation), pays a bill (the balance is then zero, the payment is in the
// list), orders a monthly report and follows it on the jobs page to its end and its download; the operator's batch
// window closes the application (the maintenance page) and reopens it (Retry); the admin is offered none of it (R12).
// Inputs, shown values and messages come from the written cases, through the scenario file test_e2e.py writes
// (E2E_SCENARIO); labels and routes are the approved design's; the operator's command is the scenario's `operator`.
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';

type Input = Record<string, string>;
type Row = Record<string, string>;
type Scenario = {
  regular: Input; regular_form: string; admin: Input; admin_form: string; map_names: string[]; routes: string[];
  transactions_api: string; transactions_form: string; tran_columns: Record<string, string>;
  first_page: Row[]; next_page: Row[]; next_message: string; previous_page: Row[]; previous_message: string;
  start_at: Input; start_at_page: Row[]; start_at_message: string; start_at_param: string;
  view: { key: Input; shown: Input };
  add: Input; add_confirm: string; add_message: string;
  added: { trnid: string; tdesc: string }; paid: { trnid: string; tdesc: string };
  pay_form: string; accounts_api: string;
  balance: { key: Input; shown: Input; message: string }; pay_confirm: string; pay_message: string;
  nothing_message: string; account_form: string; account: Input;
  report_form: string; report: Input; report_confirm: string; report_message: string; jobs_api: string;
  job: string; steps: string[]; report_step: string; report_dd: string; report_holds: string[]; report_lacks: string[];
  operator: { argv: string[]; cwd: string; env: Record<string, string> };
};
const S: Scenario = JSON.parse(readFileSync(process.env.E2E_SCENARIO as string, 'utf8'));

/** The page never scrolls sideways (the phone width included), and shows no map name as a label (R33). */
async function fits(page: Page) {
  const [scroll, width] = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(scroll, 'no horizontal scroll').toBeLessThanOrEqual(width);
  for (const name of S.map_names) await expect(page.getByText(name, { exact: true }), name).toHaveCount(0);
  // P22: no function key shown, on a button or anywhere else (a key legend of the screen is never rendered)
  await expect(page.locator('kbd')).toHaveCount(0);
  await expect(page.locator('body'), 'no function key')
    .not.toContainText(/\b(?:P?F\d{1,2}|PA[1-3])\b|\b(?:ENTER|CLEAR)=/);
}

const field = (page: Page, name: string) => page.locator(`[name="${name.toLowerCase()}"]`);

async function type(page: Page, input: Input) {
  for (const [name, value] of Object.entries(input)) await field(page, name).fill(value);
}

async function shows(page: Page, shown: Input) {
  for (const [name, value] of Object.entries(shown)) await expect(field(page, name), name).toHaveValue(value);
}

/** A text as a literal in a RegExp. */
const esc = (t: string) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** A shown amount's value: sign, digits and point only. */
const amount = (text: string) => Number(text.replace(/[^0-9.-]/g, ''));

async function signOn(page: Page, who: Input, form: string): Promise<string> {
  await expect(page).toHaveURL(/\/sign_on$/);
  await page.getByLabel('User ID').fill(who.USERID);
  await page.getByLabel('Password').fill(who.PASSWD);
  const signed = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith('/api/session'));
  await page.getByRole('button', { name: 'Sign on' }).click();
  const r = await signed;
  expect(r.status()).toBe(200);
  await expect(page).toHaveURL(new RegExp(`/${form}$`));
  return (await r.json()).token;
}

const status = (page: Page) => page.getByRole('status');
const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const answer = (page: Page, method: string, path: RegExp) =>
  page.waitForResponse((r) => r.request().method() === method && path.test(new URL(r.url()).pathname));

/** The transaction list's rows as shown: per row, each column (by its design label) the expected rows name. */
async function rowsShown(page: Page, like: Row[]): Promise<Row[]> {
  const names = Object.keys(like[0] ?? {});
  const out: Row[] = [];
  for (const tr of await page.locator('tbody tr').all()) {
    const row: Row = {};
    for (const n of names) row[n] = (await tr.locator(`td[data-label="${S.tran_columns[n]}"]`).textContent()) ?? '';
    out.push(row);
  }
  return out;
}

/** From the user's start form, a menu item. */
async function fromMenu(page: Page, to: string) {
  await page.goto(`/${S.regular_form}`);
  const link = page.locator(`nav a[href="/${to}"]`);
  await expect(link).toHaveCount(1);
  await link.click();
  await expect(page).toHaveURL(new RegExp(`/${to}$`));
}

/** The operator's batch window command (python -m app.batch window <action>): its JSON answer (also printed, for
 * the run's log). */
function operator(action: string): { state: string } {
  const [cmd, ...args] = S.operator.argv;
  const out = execFileSync(cmd, [...args, action], { cwd: S.operator.cwd, env: { ...process.env, ...S.operator.env },
    encoding: 'utf8', timeout: 120_000 });
  console.log(`operator: window ${action} -> ${out.trim()}`);
  return JSON.parse(out.trim().split('\n').pop() as string);
}

test('a regular user lists, adds, pays and reports; the batch window closes and reopens; the admin is not offered them',
  async ({ page }) => {
    await page.goto('/');
    await signOn(page, S.regular, S.regular_form);
    await fits(page);

    // ---- the transaction list: the first page, forward and back, started at a typed id
    const listed = answer(page, 'GET', new RegExp(`^${S.transactions_api}$`));
    await fromMenu(page, `${S.transactions_form}/list`);
    expect((await listed).status()).toBe(200);
    await expect.poll(() => rowsShown(page, S.first_page)).toEqual(S.first_page);
    await expect(button(page, 'Previous page')).toBeDisabled();
    await fits(page);
    await button(page, 'Next page').click();
    await expect(status(page)).toContainText(S.next_message);
    await expect.poll(() => rowsShown(page, S.next_page)).toEqual(S.next_page);
    await expect(button(page, 'Next page')).toBeDisabled();
    await fits(page);
    await button(page, 'Previous page').click();
    await expect(status(page)).toContainText(S.previous_message);
    await expect.poll(() => rowsShown(page, S.previous_page)).toEqual(S.previous_page);
    await type(page, S.start_at);
    const started = answer(page, 'GET', new RegExp(`^${S.transactions_api}$`));
    await button(page, 'Search').click();
    const st = await started;
    expect(new URL(st.url()).searchParams.get(S.start_at_param)).toBe(S.start_at.TRNIDIN);
    await expect.poll(() => rowsShown(page, S.start_at_page)).toEqual(S.start_at_page);
    await expect(status(page)).toContainText(S.start_at_message);

    // ---- S: the transaction's view, read-only
    const read = answer(page, 'GET', new RegExp(`^${S.transactions_api}/${S.view.key.TRNIDIN}$`));
    await button(page, `View ${S.view.key.TRNIDIN}`).click();
    expect((await read).status()).toBe(200);
    await expect(page).toHaveURL(new RegExp(`/${S.transactions_form}/read$`));
    await shows(page, S.view.shown);
    for (const name of Object.keys(S.view.shown).filter((n) => !(n in S.view.key)))
      await expect(field(page, name), `${name} is shown only`).toHaveAttribute('readonly', '');
    await fits(page);

    // ---- the add: no key typed, the program's confirmation, its message with the id it allocated
    await page.getByRole('navigation', { name: /views$/ }).getByRole('link', { name: 'Add' }).click();
    await expect(page).toHaveURL(new RegExp(`/${S.transactions_form}/create$`));
    await type(page, S.add);
    await fits(page);
    const posts: string[] = [];
    page.on('request', (r) => {
      if (r.method() === 'POST' && r.url().endsWith(S.transactions_api)) posts.push(r.url());
    });
    await button(page, 'Add').click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog).toContainText(S.add_confirm);
    await fits(page);
    await dialog.getByRole('button', { name: 'Cancel' }).click();
    await expect(dialog).toHaveCount(0);
    expect(posts, 'Cancel sent nothing').toEqual([]);
    await button(page, 'Add').click();
    const added = answer(page, 'POST', new RegExp(`^${S.transactions_api}$`));
    await dialog.getByRole('button', { name: 'Add' }).click();
    expect((await added).status()).toBe(200);
    expect(posts).toHaveLength(1);
    await expect(status(page)).toContainText(S.add_message);
    await expect(status(page)).toContainText(S.added.trnid);

    // ---- the bill payment: the balance, the program's confirmation, its message with the payment's id
    await fromMenu(page, S.pay_form);
    await type(page, S.balance.key);
    const key = S.balance.key.ACTIDIN;
    let bal = answer(page, 'GET', new RegExp(`^${S.accounts_api}/${key}/read_balance$`));
    await button(page, 'Show balance').click();
    expect((await bal).status()).toBe(200);
    await shows(page, S.balance.shown);
    await expect(status(page)).toContainText(S.balance.message);
    await fits(page);
    await button(page, 'Pay').click();
    await expect(dialog).toContainText(S.pay_confirm);
    const paid = answer(page, 'POST', new RegExp(`^${S.accounts_api}/${key}/pay$`));
    await dialog.getByRole('button', { name: 'Pay' }).click();
    expect((await paid).status()).toBe(200);
    await expect(status(page)).toContainText(S.pay_message);
    // nothing is left to pay: the program says so, and the account's view shows a zero balance
    bal = answer(page, 'GET', new RegExp(`^${S.accounts_api}/${key}/read_balance$`));
    await button(page, 'Show balance').click();
    await bal;
    await expect(page.getByText(S.nothing_message)).toBeVisible();
    await fromMenu(page, `${S.account_form}/read`);
    await type(page, S.account);
    const acct = answer(page, 'GET', new RegExp(`^${S.accounts_api}/${S.account.ACCTSID}$`));
    await button(page, 'View').click();
    expect((await acct).status()).toBe(200);
    await expect.poll(async () => amount(await field(page, 'ACURBAL').inputValue())).toBe(0);
    await expect(field(page, 'ACURBAL')).not.toHaveValue('');

    // ---- the add and the payment are in the list, started at the added id: the list's opening load (its first
    // page) has ended before the id is typed, and the search sends that id
    const opened = answer(page, 'GET', new RegExp(`^${S.transactions_api}$`));
    await fromMenu(page, `${S.transactions_form}/list`);
    expect(new URL((await opened).url()).searchParams.get(S.start_at_param)).toBeNull();
    await expect.poll(() => rowsShown(page, S.first_page)).toEqual(S.first_page);
    await expect(button(page, 'Search')).toBeEnabled();
    await type(page, { TRNIDIN: S.added.trnid });
    const mineListed = page.waitForResponse((r) => r.request().method() === 'GET'
      && new URL(r.url()).pathname === S.transactions_api && new URL(r.url()).searchParams.has(S.start_at_param));
    await button(page, 'Search').click();
    const ml = await mineListed;
    expect(ml.status()).toBe(200);
    expect(new URL(ml.url()).searchParams.get(S.start_at_param)).toBe(S.added.trnid);
    const mine = [S.added, S.paid];
    await expect.poll(() => rowsShown(page, mine)).toEqual(mine);
    await fits(page);

    // ---- a monthly report: the confirmation names it, the job's id, the jobs page, its end, its report
    await fromMenu(page, S.report_form);
    await type(page, S.report);
    await button(page, 'Submit report').click();
    await expect(dialog).toContainText(S.report_confirm);
    await fits(page);
    const submitted = answer(page, 'POST', new RegExp(`^${S.jobs_api}/${S.job}$`));
    await dialog.getByRole('button', { name: 'Submit report' }).click();
    const sub = await submitted;
    expect(sub.status()).toBe(200);
    const jobId: string = (await sub.json()).job_id;
    expect(jobId).toBeTruthy();
    await expect(status(page)).toContainText(S.report_message);
    await page.getByRole('link', { name: `Follow the job ${jobId}` }).click();
    await expect(page).toHaveURL(/\/submitted-jobs$/);
    const row = page.locator('tbody tr').filter({ has: page.locator('td[data-label="Job"]', { hasText: jobId }) });
    await expect(row).toHaveCount(1);
    await expect(row.locator('td[data-label="Name"]')).toHaveText(S.job);
    await expect.poll(async () => {
      const now = (await row.locator('td[data-label="Status"]').textContent()) ?? '';
      if (now !== 'ended') await button(page, 'Refresh').click();
      return now;
    }, { timeout: 180_000, intervals: [1_000] }).toBe('ended');
    // each step's line, exactly: its name and its condition code
    await expect(row.locator('td[data-label="Steps"] > div')).toHaveText(S.steps.map((x) => new RegExp(`^${esc(x)}$`)));
    await fits(page);
    const download = page.waitForEvent('download');
    const fetched = answer(page, 'GET', new RegExp(`^${S.jobs_api}/${jobId}/output/`));
    await row.getByRole('button', { name: `Download ${S.report_dd} of ${S.report_step} (${jobId})` }).click();
    expect((await fetched).status()).toBe(200);
    const report = readFileSync(await (await download).path(), 'latin1');
    for (const id of S.report_holds) expect(report, `the report lists ${id}`).toContain(id);
    for (const id of S.report_lacks) expect(report, `the report leaves out ${id}`).not.toContain(id);
    await expect(status(page)).toContainText(`${S.report_dd} of ${S.report_step} downloaded`);

    // ---- the batch window: the operator starts it, every call is answered 503 maintenance, the page says so
    expect(operator('start').state).toBe('closed');
    expect(operator('status').state).toBe('closed');
    const closed = answer(page, 'GET', new RegExp(`^${S.jobs_api}$`));
    await button(page, 'Refresh').click();
    const c = await closed;
    expect(c.status()).toBe(503);
    const body = await c.json();
    expect(body.error).toBe('maintenance');
    await expect(page.getByRole('heading', { name: 'Maintenance' })).toBeVisible();
    await expect(status(page)).toContainText(body.message);
    await fits(page);
    // still closed: Retry calls again and stays on the maintenance page
    const again = answer(page, 'GET', new RegExp(`^${S.jobs_api}$`));
    await button(page, 'Retry').click();
    expect((await again).status()).toBe(503);
    await expect(page.getByRole('heading', { name: 'Maintenance' })).toBeVisible();
    // the operator ends it: Retry shows the page again, and the work carries on
    expect(operator('end').state).toBe('open');
    expect(operator('status').state).toBe('open');
    const open = answer(page, 'GET', new RegExp(`^${S.jobs_api}$`));
    await button(page, 'Retry').click();
    expect((await open).status()).toBe(200);
    await expect(page.getByRole('heading', { name: 'Maintenance' })).toHaveCount(0);
    await expect(row.locator('td[data-label="Status"]')).toHaveText('ended');
    await fromMenu(page, `${S.transactions_form}/list`);
    await expect.poll(() => rowsShown(page, S.first_page)).toEqual(S.first_page);
    await button(page, 'Back').click();
    await expect(page).toHaveURL(new RegExp(`/${S.regular_form}$`));
    await page.getByRole('region').getByRole('button', { name: 'Sign off' }).click();  // the form's key
    await expect(page).toHaveURL(/\/sign_on$/);

    // ---- the admin (R12): no transaction, payment, report or jobs page offered; their API answers 403
    const admin = await signOn(page, S.admin, S.admin_form);
    await fits(page);
    for (const form of S.routes) {
      await expect(page.locator(`a[href^="/${form}"]`)).toHaveCount(0);
      await page.goto(`/${form}`);
      await expect(page).toHaveURL(new RegExp(`/${S.admin_form}$`));
    }
    await expect(page.locator('a[href="/submitted-jobs"]')).toHaveCount(0);
    await page.goto('/submitted-jobs');
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(page.locator('tbody tr')).toHaveCount(0);
    const refused = await page.evaluate(async ({ jwt, calls }) => {
      const out: number[] = [];
      const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
      for (const [method, path] of calls)
        out.push((await fetch(path, { method, headers, body: method === 'POST' ? '{}' : undefined })).status);
      return out;
    }, { jwt: admin, calls: [['GET', S.transactions_api], ['GET', `${S.accounts_api}/${key}/read_balance`],
      ['POST', S.transactions_api], ['POST', `${S.accounts_api}/${key}/pay`],
      ['POST', `${S.jobs_api}/${S.job}`], ['GET', S.jobs_api]] });
    expect(refused).toEqual([403, 403, 403, 403, 403, 403]);
  });
