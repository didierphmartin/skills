// CardDemo end to end (the application with a login form): the admin's Users form (list, paging, add, edit,
// delete) and the regular user's refusal. Inputs and expected messages come from the written cases, through the
// scenario file test_e2e.py writes (E2E_SCENARIO); labels are the approved design's.
import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';

type Input = Record<string, string>;
type Scenario = {
  admin: Input; admin_form: string; regular: Input; regular_form: string;
  users: string[]; page: number; next_message: string; previous_message: string;
  add_invalid: Input; add_invalid_message: string; add: Input; add_message: string;
  edit_read_message: string; edit: Input; edit_message: string; edit_sign_on: Input; edit_form: string;
  delete: string; delete_read_message: string; delete_message: string; map_names: string[];
};
const S: Scenario = JSON.parse(readFileSync(process.env.E2E_SCENARIO as string, 'utf8'));
/** The list's pages of these user ids (the store's key order: the ids are of one length and case). */
const pages = (ids: string[]) => {
  const sorted = [...ids].sort();
  const out: string[][] = [];
  for (let i = 0; i < sorted.length; i += S.page) out.push(sorted.slice(i, i + S.page));
  return out;
};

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

/** Each map field of a case's input typed into the form field of that name. */
async function type(page: Page, input: Input) {
  for (const [field, value] of Object.entries(input)) await page.locator(`[name="${field.toLowerCase()}"]`).fill(value);
}

/** Signs on; returns the JWT the sign-on answered with. */
async function signOn(page: Page, who: Input, form: string): Promise<string> {
  await expect(page).toHaveURL(/\/sign_on$/);
  await page.getByLabel('User ID').fill(who.USERID);
  await page.getByLabel('Password').fill(who.PASSWD);
  await fits(page);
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
const userIds = (page: Page) => page.locator('tbody td[data-label="User ID"]').allTextContents();

/** Opens the list (a menu item or the List tab) and waits for its first page, the first of these ids. */
async function openList(page: Page, ids: string[], open: () => Promise<void>) {
  const listed = page.waitForResponse((r) => r.request().method() === 'GET' && /\/api\/users(\?|$)/.test(r.url()));
  await open();
  expect((await listed).status()).toBe(200);
  await expect(page).toHaveURL(/\/users\/list$/);
  await expect.poll(() => userIds(page)).toEqual(pages(ids)[0]);
}

test('the admin manages users; a regular user is not offered them', async ({ page }) => {
  const posts: string[] = [];
  page.on('request', (r) => { if (r.method() === 'POST' && r.url().includes('/api/users')) posts.push(r.url()); });

  await page.goto('/');
  await signOn(page, S.admin, S.admin_form);
  await fits(page);

  // the list, a page forward and back
  const [page1, page2] = pages(S.users);
  await openList(page, S.users, () => page.getByRole('link', { name: 'User List (Security)' }).click());
  await fits(page);
  await expect(page.getByRole('button', { name: 'Previous page' })).toBeDisabled();
  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(status(page)).toHaveText(S.next_message);
  await expect.poll(() => userIds(page)).toEqual(page2);
  await expect(page.getByRole('button', { name: 'Next page' })).toBeDisabled();
  await page.getByRole('button', { name: 'Previous page' }).click();
  await expect(status(page)).toHaveText(S.previous_message);
  await expect.poll(() => userIds(page)).toEqual(page1);

  // add: the client's message on an empty last name (no call), then the program's
  await page.getByRole('link', { name: 'Add', exact: true }).click();
  await expect(page).toHaveURL(/\/users\/create$/);
  await type(page, S.add_invalid);
  await page.getByRole('button', { name: 'Add user' }).click();
  await expect(page.getByLabel('Last Name')).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByText(S.add_invalid_message)).toBeVisible();
  expect(posts, 'the client refused it before any call').toEqual([]);
  await fits(page);
  await type(page, S.add);
  await page.getByRole('button', { name: 'Add user' }).click();
  await expect(status(page)).toHaveText(S.add_message);
  expect(posts).toHaveLength(1);

  // the added user is in the list, on its page
  const added = [...S.users, S.add.USERID];
  await openList(page, added, () => page.getByRole('link', { name: 'List', exact: true }).click());
  const at = pages(added).findIndex((p) => p.includes(S.add.USERID));
  expect(at).toBeGreaterThanOrEqual(0);
  for (let k = 1; k <= at; k++) {
    await page.getByRole('button', { name: 'Next page' }).click();
    await expect.poll(() => userIds(page)).toEqual(pages(added)[k]);
  }
  expect(await userIds(page)).toContain(S.add.USERID);
  await fits(page);

  // edit from the list's row action, the password left empty
  await openList(page, added, () => page.getByRole('link', { name: 'List', exact: true }).click());
  await page.getByRole('button', { name: `Update ${S.edit.USRIDIN}`, exact: true }).click();
  await expect(page).toHaveURL(/\/users\/read_for_update$/);
  await expect(page.locator('[name="usridin"]')).toHaveValue(S.edit.USRIDIN);
  await expect(status(page)).toHaveText(S.edit_read_message);
  await expect(page.getByLabel('Password')).toHaveValue('');
  await expect(page.getByLabel('Password')).toHaveAttribute('type', 'password');
  await type(page, S.edit);
  await fits(page);
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(status(page)).toHaveText(S.edit_message);
  await page.getByRole('button', { name: 'Cancel' }).click();
  await expect(page).toHaveURL(new RegExp(`/${S.admin_form}$`));
  await signOff(page);

  // the edited user still signs on with its password
  await signOn(page, S.edit_sign_on, S.edit_form);
  await signOff(page);

  // delete from the list's row action
  await signOn(page, S.admin, S.admin_form);
  await openList(page, added, () => page.getByRole('link', { name: 'User List (Security)' }).click());
  const row = page.locator('tbody tr').filter({ has: page.locator('td[data-label="User ID"]', { hasText: S.edit.USRIDIN }) });
  await expect(row.locator('td[data-label="Last Name"]')).toHaveText(S.edit.LNAME);
  await page.getByRole('button', { name: `Delete ${S.delete}`, exact: true }).click();
  await expect(page).toHaveURL(/\/users\/read_for_delete$/);
  await expect(page.locator('[name="usridin"]')).toHaveValue(S.delete);
  // the delete program's own read (R36): its message, not the update program's
  await expect(status(page)).toHaveText(S.delete_read_message);
  await fits(page);
  await page.getByRole('button', { name: 'Delete', exact: true }).click();
  await expect(status(page)).toHaveText(S.delete_message);
  const listed = page.waitForResponse((r) => r.request().method() === 'GET' && /\/api\/users(\?|$)/.test(r.url()));
  await page.getByRole('link', { name: 'List', exact: true }).click();
  await listed;
  await expect.poll(() => userIds(page)).toEqual(pages(added.filter((id) => id !== S.delete))[0]);
  await page.getByRole('button', { name: 'Back' }).click();
  await expect(page).toHaveURL(new RegExp(`/${S.admin_form}$`));
  await signOff(page);

  // a regular user: Users is not offered, its route goes to the user's start form, its API answers 403
  const token = await signOn(page, S.regular, S.regular_form);
  await fits(page);
  await expect(page.locator('a[href^="/users"]')).toHaveCount(0);
  await page.goto('/users/list');
  await expect(page).toHaveURL(new RegExp(`/${S.regular_form}$`));
  const refused = await page.evaluate(async (jwt) => {
    const r = await fetch('/api/users', { headers: { Authorization: `Bearer ${jwt}` } });
    return [r.status, (await r.json()).code];
  }, token);
  expect(refused).toEqual([403, 'forbidden']);
});
