// The order list end to end (no login form): the application opens on its form without signing on and runs its
// count action (R10: what ORDLIST does; it shows no rows), each call carrying the tab's session id. The count the
// program writes to its TD queue is checked in the backend's log by test_e2e.py.
import { expect, test, type Page } from '@playwright/test';

async function fits(page: Page) {
  const [scroll, width] = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(scroll, 'no horizontal scroll').toBeLessThanOrEqual(width);
}

test('the order app opens without login and runs its count', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveURL(/\/orders$/);
  await expect(page.getByRole('heading', { name: 'Orders' })).toBeVisible();
  await expect(page.getByLabel('User ID')).toHaveCount(0);
  await fits(page);

  const ids: string[] = [];
  for (let i = 0; i < 2; i++) {
    const counted = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith('/api/orders/count'));
    await page.getByRole('button', { name: 'Count' }).click();
    const r = await counted;
    expect(r.status()).toBe(200);
    expect(r.request().headers().authorization).toBeUndefined();
    ids.push(r.request().headers()['x-session-id']);
    await expect(page.getByRole('status')).toHaveText('Count: done');
  }
  expect(ids[0]).toBeTruthy();
  expect(ids[1]).toBe(ids[0]);
  await fits(page);
});
