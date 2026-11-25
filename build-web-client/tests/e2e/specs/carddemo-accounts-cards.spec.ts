// CardDemo end to end, slice 2 (accounts and cards): a regular user views and updates an account (the program's
// confirmation; a change made through the API between the read and the save), lists the cards (a filter, paging),
// views one and updates its expiry month; the admin is offered none of them (R12). Inputs, shown values and messages
// come from the written cases, through the scenario file test_e2e.py writes (E2E_SCENARIO); labels and routes are
// the approved design's.
import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';

type Input = Record<string, string>;
type Row = Record<string, string>;
type Shown = { input: Input; shown: Input; info: string };
type Scenario = {
  regular: Input; regular_form: string; admin: Input; admin_form: string; map_names: string[]; routes: string[];
  account_form: string; accounts_api: string; cards_api: string;
  view: Shown; fetch: Shown; change: Input; confirm: string;
  saved: { shown: Input; info: string }; save_body: Input;
  other: { column_value: string; field: string }; other_message: string;
  cards_form: string; card_columns: Record<string, string>;
  first_page: Row[]; first_info: string; next_page: Row[]; next_message: string;
  previous_page: Row[]; previous_message: string; filter: Input; filtered: Row[];
  card_view_form: string; card_view: { key: Input; shown: Input; info: string };
  card_update_form: string; card_fetch: { key: Input; shown: Input; info: string };
  bad_month: Input; bad_month_message: string; good_month: Input; card_confirm: string; card_saved_info: string;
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

/** Each map field of a case's input typed into the form field of that name. */
async function type(page: Page, input: Input) {
  for (const [name, value] of Object.entries(input)) await field(page, name).fill(value);
}

/** Each shown value of a case in the form field of that name (as the program shows it, spaces kept). */
async function shows(page: Page, shown: Input) {
  for (const [name, value] of Object.entries(shown)) await expect(field(page, name), name).toHaveValue(value);
}

/** A shown amount's value: sign, digits and point only. */
const amount = (text: string) => Number(text.replace(/[^0-9.-]/g, ''));

/** Signs on; returns the JWT the sign-on answered with. */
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

async function signOff(page: Page) {
  await page.getByRole('region').getByRole('button', { name: 'Sign off' }).click();  // the form's key
  await expect(page).toHaveURL(/\/sign_on$/);
}

const status = (page: Page) => page.getByRole('status');
const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
/** The answer to the next call of this method on this API path. */
const answer = (page: Page, method: string, path: RegExp) =>
  page.waitForResponse((r) => r.request().method() === method && path.test(new URL(r.url()).pathname));

/** The list's rows as shown: per row, each column (by the design's column label) the case's rows name. */
async function rowsShown(page: Page, like: Row[]): Promise<Row[]> {
  const names = Object.keys(like[0] ?? {});
  const out: Row[] = [];
  for (const tr of await page.locator('tbody tr').all()) {
    const row: Row = {};
    for (const n of names) row[n] = (await tr.locator(`td[data-label="${S.card_columns[n]}"]`).textContent()) ?? '';
    out.push(row);
  }
  return out;
}

async function menuItem(page: Page, to: string) {
  const link = page.locator(`nav a[href="/${to}"]`);
  await expect(link).toHaveCount(1);
  await link.click();
}

test('a regular user views and updates an account and its cards; the admin is not offered them', async ({ page }) => {
  const puts: string[] = [];
  page.on('request', (r) => { if (r.method() === 'PUT') puts.push(r.url()); });

  await page.goto('/');
  const token = await signOn(page, S.regular, S.regular_form);
  await fits(page);

  // ---- the account view, by its id
  await menuItem(page, `${S.account_form}/read`);
  await expect(page).toHaveURL(new RegExp(`/${S.account_form}/read$`));
  await type(page, S.view.input);
  let read = answer(page, 'GET', new RegExp(`^${S.accounts_api}/${S.view.input.ACCTSID}$`));
  await button(page, 'View').click();
  expect((await read).status()).toBe(200);
  await shows(page, S.view.shown);
  await expect(status(page)).toContainText(S.view.info);
  for (const name of Object.keys(S.view.shown).filter((n) => !(n in S.view.input)))
    await expect(field(page, name), `${name} is shown only`).toHaveAttribute('readonly', '');
  await fits(page);
  await button(page, 'Back').click();
  await expect(page).toHaveURL(new RegExp(`/${S.regular_form}$`));

  // ---- the account update: read, change a field, the program's confirmation, save, the saved value
  await menuItem(page, `${S.account_form}/read_for_update`);
  await expect(page).toHaveURL(new RegExp(`/${S.account_form}/read_for_update$`));
  const fetchAccount = async () => {
    await type(page, S.fetch.input);
    const r = answer(page, 'GET', new RegExp(`/${S.fetch.input.ACCTSID}/read_for_update$`));
    await button(page, 'Fetch').click();
    expect((await r).status()).toBe(200);
  };
  await fetchAccount();
  await shows(page, S.fetch.shown);
  await expect(status(page)).toContainText(S.fetch.info);
  await fits(page);
  await type(page, S.change);
  // the confirmation step: Cancel sends nothing
  await button(page, 'Save').click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText(S.confirm);
  await expect(dialog, 'a key the program names shows as its button').not.toContainText(/\bP?F\d{1,2}\b/);
  await fits(page);
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  await expect(dialog).toHaveCount(0);
  expect(puts, 'Cancel sent nothing').toEqual([]);
  // confirmed: one PUT, the program's information line, the saved value
  await button(page, 'Save').click();
  let saved = answer(page, 'PUT', new RegExp(`^${S.accounts_api}/${S.fetch.input.ACCTSID}$`));
  await dialog.getByRole('button', { name: /Save/ }).click();
  expect((await saved).status()).toBe(200);
  expect(puts).toHaveLength(1);
  await expect(status(page)).toContainText(S.saved.info);
  await shows(page, S.change);          // the update answers with no field: the form keeps what was typed
  // read again: the saved value is the stored one, as the program shows it
  await page.goto(`/${S.account_form}/read_for_update`);
  await fetchAccount();
  await shows(page, S.saved.shown);

  // ---- a change made through the API between the form's read and its save: the program's own message
  const key = S.fetch.input.ACCTSID;
  const other = await page.evaluate(async ({ api, jwt, key, body, field, value }) => {
    const h = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
    const r = await fetch(`${api}/${key}/read_for_update`, { headers: h });
    const { version } = await r.json();
    const u = await fetch(`${api}/${key}`, {
      method: 'PUT', headers: h, body: JSON.stringify({ ...body, [field.toLowerCase()]: value, version }) });
    return [r.status, u.status, (await u.json()).info_message];
  }, { api: S.accounts_api, jwt: token, key, body: S.save_body, field: S.other.field, value: S.other.column_value });
  expect(other).toEqual([200, 200, S.saved.info]);
  // the form still holds the record as it read it; the user types the changed field back as it was read, saves
  await expect(field(page, S.other.field)).toHaveValue(S.fetch.shown[S.other.field]);
  const back = Object.fromEntries(Object.keys(S.change).map((k) => [k, S.fetch.shown[k]]));
  await type(page, back);
  await button(page, 'Save').click();
  saved = answer(page, 'PUT', new RegExp(`^${S.accounts_api}/${key}$`));
  await dialog.getByRole('button', { name: /Save/ }).click();
  expect((await saved).status()).toBe(200);
  await expect(status(page)).toContainText(S.other_message);
  await fits(page);
  // nothing of the form's was written: the API's change is the one stored
  await page.goto(`/${S.account_form}/read_for_update`);
  await fetchAccount();
  expect(amount(await field(page, S.other.field).inputValue())).toBe(amount(S.other.column_value));
  for (const k of Object.keys(S.change)) await expect(field(page, k)).toHaveValue(S.saved.shown[k]);
  await button(page, 'Back').click();
  await expect(page).toHaveURL(new RegExp(`/${S.regular_form}$`));

  // ---- the card list: the first page, forward and back, a filter by account
  const listed = answer(page, 'GET', new RegExp(`^${S.cards_api}$`));
  await menuItem(page, S.cards_form);
  expect((await listed).status()).toBe(200);
  await expect.poll(() => rowsShown(page, S.first_page)).toEqual(S.first_page);
  await expect(status(page)).toContainText(S.first_info);
  await expect(page.getByRole('search', { name: 'Filters' })).toBeVisible();
  await expect(button(page, 'Previous')).toBeDisabled();
  await fits(page);
  await button(page, 'Next').click();
  await expect(status(page)).toContainText(S.next_message);
  await expect.poll(() => rowsShown(page, S.next_page)).toEqual(S.next_page);
  await expect(button(page, 'Next')).toBeDisabled();
  await fits(page);
  await button(page, 'Previous').click();
  await expect(status(page)).toContainText(S.previous_message);
  await expect.poll(() => rowsShown(page, S.previous_page)).toEqual(S.previous_page);
  await expect(button(page, 'Previous')).toBeDisabled();
  await type(page, S.filter);
  const filtered = answer(page, 'GET', new RegExp(`^${S.cards_api}$`));
  await button(page, 'Search').click();
  const f = await filtered;
  expect(new URL(f.url()).searchParams.get('acctsid')).toBe(S.filter.ACCTSID);
  await expect.poll(() => rowsShown(page, S.filtered)).toEqual(S.filtered);
  await fits(page);
  // clear the filter: the card to view and update is on the first page again
  await type(page, Object.fromEntries(Object.keys(S.filter).map((k) => [k, ''])));
  await button(page, 'Search').click();
  await expect.poll(() => rowsShown(page, S.first_page)).toEqual(S.first_page);

  // ---- S: the card's view, with the row's account and card, read-only
  read = answer(page, 'GET', new RegExp(`^${S.cards_api}/${S.card_view.key.CARDSID}$`));
  await button(page, `View ${S.card_view.key.CARDSID}`).click();
  expect((await read).status()).toBe(200);
  await expect(page).toHaveURL(new RegExp(`/${S.card_view_form}/read$`));
  await shows(page, S.card_view.shown);
  await expect(status(page)).toContainText(S.card_view.info);
  for (const name of Object.keys(S.card_view.shown).filter((n) => !(n in S.card_view.key)))
    await expect(field(page, name), `${name} is shown only`).toHaveAttribute('readonly', '');
  await fits(page);
  await button(page, 'Back').click();

  // ---- U: the card's update, an invalid expiry month first (the client's message, no call), then a valid one
  await expect(page).toHaveURL(new RegExp(`/${S.cards_form}(/list)?$`));
  await expect.poll(() => rowsShown(page, S.first_page)).toEqual(S.first_page);
  read = answer(page, 'GET', new RegExp(`^${S.cards_api}/${S.card_fetch.key.CARDSID}/read_for_update$`));
  await button(page, `Update ${S.card_fetch.key.CARDSID}`).click();
  expect((await read).status()).toBe(200);
  await expect(page).toHaveURL(new RegExp(`/${S.card_update_form}/read_for_update$`));
  await shows(page, S.card_fetch.shown);
  await expect(status(page)).toContainText(S.card_fetch.info);
  // S19: the update takes the account from the read's version: once read, the account is shown only
  await expect(field(page, 'ACCTSID')).toHaveAttribute('readonly', '');
  await fits(page);
  const before = puts.length;
  await type(page, S.bad_month);
  await button(page, 'Save').click();
  const month = Object.keys(S.bad_month)[0];
  await expect(field(page, month)).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByText(S.bad_month_message)).toBeVisible();
  await expect(page.getByRole('alertdialog')).toHaveCount(0);
  expect(puts.length, 'the client refused it before any call').toBe(before);
  await fits(page);
  await type(page, S.good_month);
  await button(page, 'Save').click();
  await expect(dialog).toContainText(S.card_confirm);
  saved = answer(page, 'PUT', new RegExp(`^${S.cards_api}/${S.card_fetch.key.CARDSID}$`));
  await dialog.getByRole('button', { name: /Save/ }).click();
  expect((await saved).status()).toBe(200);
  await expect(status(page)).toContainText(S.card_saved_info);
  await shows(page, S.good_month);
  // the card's view reads the new month back
  await page.goto(`/${S.card_view_form}/read`);
  await type(page, S.card_view.key);
  read = answer(page, 'GET', new RegExp(`^${S.cards_api}/${S.card_view.key.CARDSID}$`));
  await button(page, 'View').click();
  expect((await read).status()).toBe(200);
  await shows(page, S.good_month);
  await button(page, 'Back').click();
  await signOff(page);

  // ---- the admin (R12): no account or card form offered, their routes go to the admin's start form, 403
  const admin = await signOn(page, S.admin, S.admin_form);
  await fits(page);
  for (const form of S.routes) {
    await expect(page.locator(`a[href^="/${form}"]`)).toHaveCount(0);
    await page.goto(`/${form}`);
    await expect(page).toHaveURL(new RegExp(`/${S.admin_form}$`));
  }
  const refused = await page.evaluate(async ({ jwt, paths }) => {
    const out: number[] = [];
    for (const p of paths) out.push((await fetch(p, { headers: { Authorization: `Bearer ${jwt}` } })).status);
    return out;
  }, { jwt: admin, paths: [`${S.accounts_api}/${key}`, S.cards_api] });
  expect(refused).toEqual([403, 403]);
});
