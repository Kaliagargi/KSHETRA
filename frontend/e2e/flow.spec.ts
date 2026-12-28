import { expect, test, type Browser, type Page } from '@playwright/test';

/** A drawn stand-in for a leaf: green with texture, or plain and therefore blurry. */
async function leaf(page: Page, sharp = true) {
  const url = await page.evaluate((sharp) => {
    const c = document.createElement('canvas');
    c.width = 1600; c.height = 1200;
    const g = c.getContext('2d')!;
    g.fillStyle = '#3c8c32'; g.fillRect(0, 0, 1600, 1200);
    if (sharp) for (let i = 0; i < 60000; i++) { g.fillStyle = `rgb(${40 + Math.random() * 60},${100 + Math.random() * 90},${30 + Math.random() * 40})`; g.fillRect(Math.random() * 1600, Math.random() * 1200, 7, 7); }
    return c.toDataURL('image/jpeg', 0.95);
  }, sharp);
  return { name: 'leaf.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(url.split(',')[1], 'base64') };
}
const button = (page: Page, name: string | RegExp) => page.getByRole('button', { name, exact: typeof name === 'string' });

async function open(page: Page) {
  await page.goto('/');
  await button(page, 'English').click();
  await button(page, /Report a crop problem/).click();
}
async function field(page: Page) {
  await page.getByLabel('District').selectOption('Anand');
  await button(page, 'Next').click();
}
async function story(page: Page) {
  await button(page, '1 to 2 weeks').click();
  await button(page, 'New leaves').click();
  await button(page, 'A few plants').click();
  await button(page, 'Sprayed').click();
  await button(page, 'Spray').click();
  await button(page, 'Yes').click();
  await button(page, 'Next').click();
}
async function staff(browser: Browser, login: string) {
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  await page.goto('/#/staff');
  await page.getByLabel('Login').fill(login);
  await page.getByLabel('Password').fill('browser-tests');
  await button(page, 'Sign in').click();
  await expect(page.getByRole('heading', { name: /^Cases/ })).toBeVisible();
  return page;
}

/** Phone storage that takes a while, so that "Saved on this phone" must not show too early. */
const slowStorage = (page: Page) => page.addInitScript(() => {
  const put = IDBObjectStore.prototype.put;
  IDBObjectStore.prototype.put = function (value, key) {
    const request = put.call(this, value, key), end = Date.now() + 700;
    const hold = () => { if (Date.now() < end) this.count().onsuccess = hold; };
    hold();
    return request;
  };
});

test('a real report: photos, questions, blind review, export, withdrawal', async ({ page, browser }) => {
  await slowStorage(page);
  await open(page);
  await expect(button(page, 'Start my report')).toBeDisabled();
  await page.getByLabel(/A specialist may see/).check();
  await page.getByLabel(/for research and to teach/).check();
  await page.getByLabel(/Keep my unfinished report/).check();
  await button(page, 'Start my report').click();
  await field(page);
  await story(page);

  const good = await leaf(page), plain = await leaf(page, false);
  await page.getByTestId('camera-leaf_top').setInputFiles(plain);
  await expect(page.getByText('The photo is blurry')).toBeVisible();
  await page.getByTestId('camera-leaf_top').setInputFiles(good);
  await expect(page.getByText('The photo is blurry')).toBeHidden();
  const under = page.getByRole('region', { name: 'The same leaf, from below' });
  await under.getByRole('button', { name: 'I can’t take this one' }).click();
  await under.getByRole('button', { name: 'No time' }).click();
  await expect(page.getByText('Saved on this phone')).toBeVisible();

  // The phone is closed and opened again.
  await page.reload();
  await page.goto('/');
  await button(page, /Continue your unfinished report/).click();
  await expect(page.getByText('Skipped: No time')).toBeVisible();
  await button(page, 'Next').click();

  await expect(page.getByText('How many times have you sprayed')).toBeVisible();
  await button(page, 'Twice').click();
  await page.locator('.question').getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Turn a leaf over')).toBeVisible();
  await page.locator('.question').getByRole('button', { name: 'I don’t know' }).click();
  await page.locator('.question').getByRole('button', { name: 'Save' }).click();
  await expect(page.locator('.question')).toBeHidden(); // two questions at most
  await button(page, 'Next').click();
  await expect(page.getByText('Before spending more')).toBeVisible();
  await expect(page.getByText('The cause is still uncertain')).toBeVisible();
  await button(page, 'Send to a specialist').click();
  await expect(page.getByRole('heading', { name: 'Your report was sent' })).toBeVisible();
  const code = (await page.locator('.code').textContent())!;
  expect(code).toMatch(/^KS-/);

  const other = await (await browser.newContext()).newPage();
  await button(page, 'Next').click();
  const link = page.url();
  await other.goto(link);
  await expect(other.locator('.alert')).toBeVisible();
  await expect(other.getByText('1 થી 2 અઠવાડિયાં')).toHaveCount(0);

  const reviewer = await staff(browser, 'reviewer');
  await reviewer.getByRole('link', { name: code }).click();
  await expect(reviewer.getByText('They stay hidden until you save')).toBeVisible();
  await expect(reviewer.getByText('Repeat spray planned')).toHaveCount(0);
  await expect(reviewer.getByText('Photo: the same leaf, from below (no time)')).toBeVisible();
  await expect(reviewer.locator('.photos img')).toHaveCount(1, { timeout: 20000 });
  await reviewer.getByLabel('Upward curl').check();
  await reviewer.getByLabel('Thrips').check();
  await reviewer.getByLabel(/Based on/).selectOption('photo_review');
  await reviewer.getByLabel(/How sure/).selectOption('low');
  await reviewer.getByLabel(/Does someone need/).selectOption('yes');
  await reviewer.getByLabel(/Why is an inspection/).fill('Look for insects under the leaves');
  await reviewer.getByLabel(/Next step for the grower/).fill('Wait for a field visit before spraying');
  await button(reviewer, 'Save assessment').click();
  await expect(reviewer.getByText('Repeat spray planned')).toBeVisible();

  await page.reload();
  await expect(page.getByText('Wait for a field visit before spraying')).toBeVisible();
  await expect(page.getByText('An opinion from photos only')).toBeVisible();

  const curator = await staff(browser, 'curator');
  await button(curator, /^All/).click();
  await curator.getByRole('link', { name: code }).click();
  await expect(curator.locator('.checks input')).toHaveCount(4);
  for (const box of await curator.locator('.checks input').all()) await box.check();
  await button(curator, 'Save checks').click();
  await expect(curator.getByText('The case can be exported')).toBeVisible();
  await curator.getByRole('link', { name: 'Exports' }).click();
  await button(curator, 'Make export').click();
  await expect(curator.getByText('Export 1 holds 1 case.')).toBeVisible();

  await page.getByRole('button', { name: /^Take back: My report may be used/ }).click();
  await expect(page.getByRole('button', { name: /^Take back: My report may be used/ })).toHaveCount(0);
  await button(curator, 'Make export').click();
  await expect(curator.getByText('Export 2 holds 0 cases.')).toBeVisible();
  await expect(curator.getByText(`Do not use: ${code} withdrawn since`)).toBeVisible();
});

test('the connection drops, the report waits, and one case arrives', async ({ page, context, browser }) => {
  await open(page);
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.getByLabel(/A specialist may see/).check();
  await page.getByLabel(/Keep my unfinished report/).check();
  await button(page, 'Start my report').click();
  await field(page);
  await story(page);
  const photo = await leaf(page);
  // The first piece gets through, then the signal is lost.
  let pieces = 0;
  await context.route('**/chunks/*', (r) => (++pieces === 2 ? r.abort() : r.continue()));
  await page.getByTestId('camera-leaf_top').setInputFiles(photo);
  await page.getByTestId('camera-whole_plant').setInputFiles(await leaf(page));
  await context.setOffline(true);
  await button(page, 'Next').click();
  await expect(page.getByText('There is no signal, so we skipped')).toBeVisible();
  await button(page, 'Next').click();
  await button(page, 'Send to a specialist').click();
  await expect(page.getByText('Waiting to send')).toBeVisible();
  await expect(page.getByText('Your report was sent')).toHaveCount(0);

  // Closed and opened with no signal: the app still opens and says the truth.
  await page.goto('/');
  await expect(page.getByText('Waiting to send')).toBeVisible();
  await context.setOffline(false);
  await expect(page.locator('.tag.submitted')).toHaveCount(1, { timeout: 30000 });
  await expect(page.getByText('Waiting to send')).toBeHidden();
  const code = (await page.locator('.rows small').first().textContent())!;

  const reviewer = await staff(browser, 'reviewer');
  await expect(reviewer.getByRole('link', { name: code })).toHaveCount(1);
  await reviewer.getByRole('link', { name: code }).click();
  await expect(reviewer.locator('.photos img')).toHaveCount(2, { timeout: 20000 });
  await expect(reviewer.getByText('Weather (no permission)')).toBeVisible();
});

test('practice stays apart from real cases', async ({ page, browser }) => {
  await open(page);
  await button(page, 'Try a practice report first').click();
  await expect(page.getByText('It is not a real report')).toBeVisible();
  await field(page);
  await story(page);
  await button(page, 'Next').click();
  await button(page, 'Next').click();
  await button(page, 'Send to a specialist').click();
  const code = (await page.locator('.code').textContent())!;
  expect(code).toMatch(/^DEMO-/);
  const real = await staff(browser, 'reviewer');
  await button(real, /^All/).click();
  await expect(real.getByRole('link', { name: code })).toHaveCount(0);
  const practice = await staff(browser, 'practice');
  await expect(practice.getByRole('link', { name: code })).toBeVisible();
});

test('a voice note is recorded and reaches the reviewer', async ({ page, browser }) => {
  await open(page);
  await page.getByLabel(/A specialist may see/).check();
  await button(page, 'Start my report').click();
  await field(page);
  await button(page, /Record a voice note/).click();
  await page.waitForTimeout(1500);
  await button(page, /Stop/).click();
  await expect(page.locator('audio')).toBeVisible();
  await story(page);
  await button(page, 'Next').click();
  await button(page, 'Next').click();
  await button(page, 'Send to a specialist').click();
  const code = (await page.locator('.code').textContent())!;
  const reviewer = await staff(browser, 'reviewer');
  await reviewer.getByRole('link', { name: code }).click();
  await expect(reviewer.locator('audio')).toBeVisible();
});

test('every step fits a small phone in all three languages', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  for (const [name, start, next] of [['ગુજરાતી', 'રિપોર્ટ શરૂ કરો', 'આગળ'], ['हिंदी', 'रिपोर्ट शुरू करें', 'आगे'], ['English', 'Start my report', 'Next']]) {
    await page.goto('/');
    await button(page, name).click();
    await page.locator('.hero').click();
    const fits = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
    await fits();
    await page.locator('.consent input').first().check();
    await button(page, start).click();
    await fits();
    await page.locator('select').first().selectOption('Anand');
    for (let i = 0; i < 4; i++) { await button(page, next).click(); await page.waitForTimeout(300); await fits(); }
    await expect(page.locator('.nextstep')).toBeVisible();
    await fits();
  }
});

test('a specialist asks for more, and the grower answers a follow-up', async ({ page, browser }) => {
  await open(page);
  await page.getByLabel(/ask me again after 7/).check();
  await button(page, 'Try a practice report first').click();
  await field(page);
  await story(page);
  await button(page, 'Next').click();
  await button(page, 'Next').click();
  await button(page, 'Send to a specialist').click();
  const code = (await page.locator('.code').textContent())!;
  await button(page, 'Next').click();

  const reviewer = await staff(browser, 'practice');
  await reviewer.getByRole('link', { name: code }).click();
  await reviewer.getByText('Ask the grower for more instead').click();
  await reviewer.getByLabel('What do you need?').fill('Please show the underside');
  await button(reviewer, 'Send request').click();
  await expect(reviewer.getByText('Waiting for the grower')).toBeVisible();

  await page.reload();
  await expect(page.getByText('Please show the underside')).toBeVisible();
  await page.getByTestId('camera-leaf_under').setInputFiles(await leaf(page));
  await button(page, 'Send the extra details').click();
  await expect(page.locator('.tag.submitted')).toBeVisible();

  await button(page, 'Worse').click();
  await page.getByRole('group', { name: /Did you buy/ }).getByRole('button', { name: 'Yes' }).click();
  await page.getByLabel(/How many rupees did it cost/).fill('0');
  await expect(button(page, 'Save')).toBeDisabled(); // a zero has to be confirmed
  await page.getByLabel(/it cost nothing/).check();
  await button(page, 'Save').click();
  await expect(page.getByText('Your answer is saved')).toBeVisible();
});
