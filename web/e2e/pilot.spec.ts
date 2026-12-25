import { readFileSync } from "node:fs";
import { type Browser, expect, type Page, test } from "@playwright/test";

/** One season in short: every kind of user, in the order the pilot will happen. */
test.describe.configure({ mode: "serial" });

const passwords = Object.fromEntries(
  readFileSync(process.env.E2E_PASSWORDS ?? "../.local/demo-passwords.txt", "utf8")
    .split("\n")
    .map((line) => line.split(" ")),
);
const SHOTS = process.env.E2E_SHOTS;
const FIELD = `Test field ${Date.now()}`;
const PLACE = { latitude: 26.4, longitude: 80.2 };
let farmer: Page;
let centre: Page;
let admin: Page;
const problems: string[] = [];

async function logIn(browser: Browser, username: string): Promise<Page> {
  const context = await browser.newContext({ geolocation: PLACE, permissions: ["geolocation"] });
  const page = await context.newPage();
  page.on("pageerror", (error) => problems.push(`${username}: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error" && /Content Security|Refused/.test(message.text())) {
      problems.push(`${username}: ${message.text()}`);
    }
  });
  await page.goto("/fields");
  await page.waitForURL(/\/login\?next=/);
  await page.getByRole("link", { name: "Log in" }).click();
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(passwords[username]!);
  await page.getByRole("button", { name: "Log in" }).click();
  await page.waitForURL(/\/fields$/);
  return page;
}

async function shot(page: Page, name: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
  // Nothing may be wider than the phone.
  const extra = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(extra, name).toBeLessThanOrEqual(0);
}

test.beforeAll(async ({ browser }) => {
  farmer = await logIn(browser, "farmer_demo");
  centre = await logIn(browser, "centre_demo");
  admin = await logIn(browser, "kshetra_admin");
});
test.afterAll(() => expect(problems).toEqual([]));

test("a farmer draws a field and gets a first result", async () => {
  await farmer.goto("/");
  await shot(farmer, "home");
  await farmer.goto("/fields/new");
  await farmer.getByRole("button", { name: "Go to where I am" }).click();
  const map = farmer.getByRole("application");
  await farmer.waitForTimeout(1500);
  for (const [x, y] of [[60, 60], [300, 70], [310, 330], [70, 320]] as const) {
    await map.click({ position: { x, y } });
  }
  await expect(farmer.locator("output")).toContainText("ha");
  await farmer.getByLabel("Name of the field").fill(FIELD);
  await farmer.getByLabel("Which crop?").fill("chikpea");
  await farmer.getByRole("button", { name: "chickpea" }).click();
  await expect(farmer.getByText("We will use: chickpea")).toBeVisible();
  await farmer.getByLabel("State").selectOption("Uttar Pradesh");
  await shot(farmer, "new-field");
  await farmer.getByRole("button", { name: "Save this field" }).click();
  await expect(farmer.getByText("Checking your field")).toBeVisible();
  await expect(farmer.getByText("Made-up test data.")).toBeVisible({ timeout: 45_000 });
  await expect(farmer.getByText("Drier than the rest")).toBeVisible();
  await shot(farmer, "first-result");
});

test("the centre fills in the crop and the admin approves it", async () => {
  await centre.goto("/centre");
  await centre.getByRole("button", { name: /^chickpea/ }).click();
  const values = {
    "Crop factor (Kc), start": 0.4,
    "Crop factor (Kc), middle": 1,
    "Crop factor (Kc), end": 0.35,
    "Days: start stage": 20,
    "Days: growing stage": 30,
    "Days: middle stage": 40,
    "Days: late stage": 20,
    "Largest root depth, m": 0.6,
    "Share of water used before stress (p)": 0.5,
  };
  for (const [name, value] of Object.entries(values)) {
    await centre.getByLabel(name, { exact: true }).fill(String(value));
    await centre.getByLabel(`Source of: ${name}`).fill("https://example.org/test-only");
  }
  await shot(centre, "crop-values");
  await centre.getByRole("button", { name: "Save as a new version" }).first().click();

  await admin.goto("/centre");
  await admin.getByRole("button", { name: /^chickpea/ }).click();
  const approve = admin.getByRole("button", { name: /^Approve version/ });
  await approve.click();
  await expect(approve).toBeHidden();
  await expect(admin.getByRole("button", { name: /^chickpea Approved/ })).toBeVisible();
});

test("with a sowing date and approved crop the farmer gets advice", async () => {
  await farmer.goto("/fields");
  await farmer.getByRole("link", { name: FIELD }).click();
  await farmer.getByLabel("I know the day").check();
  const day = new Date(Date.now() - 50 * 86_400_000).toISOString().slice(0, 10);
  await farmer.locator('input[type="date"]').fill(day);
  await farmer.getByRole("button", { name: "Save", exact: true }).click();
  await expect(farmer.getByRole("radio", { name: "I know the day" })).toBeHidden();

  await farmer.getByRole("link", { name: "Irrigation record" }).click();
  await farmer.getByLabel("Amount of water").fill("301");
  await farmer.getByRole("button", { name: "Save" }).click();
  await expect(farmer.getByText("Saved.")).toBeHidden(); // the browser refuses 301 mm
  await farmer.getByLabel("Amount of water").fill("");
  await farmer.getByLabel("Day").fill(day);
  await farmer.getByRole("button", { name: "Save" }).click();
  await expect(farmer.getByText("Amount not known")).toBeVisible();
  await shot(farmer, "irrigation");
  await farmer.getByRole("link", { name: "Check again" }).click();
  await expect(farmer.getByText("Checking your field")).toBeVisible();
  await expect(farmer.getByText(/Soil around the roots/)).toBeVisible({ timeout: 45_000 });
  await shot(farmer, "advice");
});

test("sharing works both ways", async () => {
  await centre.goto("/fields");
  await expect(centre.getByRole("link", { name: FIELD })).toBeHidden();
  await farmer.getByText("Share with the research centre").click();
  await farmer.getByRole("button", { name: "Yes, share this field" }).click();
  await expect(farmer.getByText("Shared with the research centre")).toBeVisible();
  await centre.reload();
  await centre.getByRole("link", { name: FIELD }).click();
  await expect(centre.getByText(/Soil around the roots/)).toBeVisible();
  await expect(centre.getByText("Delete the field")).toBeHidden();
  await expect(centre.getByRole("button", { name: "Check again" })).toBeHidden();

  await centre.goto("/centre");
  await centre.getByLabel("Field", { exact: true }).selectOption({ label: FIELD });
  await centre.getByRole("button", { name: "Go to where I am" }).click();
  await centre.getByLabel("Taken on").fill(
    new Date(Date.now() + 5.5 * 3_600_000 - 60_000).toISOString().slice(0, 16),
  );
  await centre.getByLabel("Water, %").fill("14");
  await centre.getByLabel("Method").fill("oven");
  await centre.locator("form.panel").getByRole("button", { name: "Save" }).click();
  await expect(centre.getByText("The sample is saved.")).toBeVisible();
  await expect(centre.getByText("No sample can be compared yet")).toBeVisible(); // test data only
  await shot(centre, "centre");
});

test("settings, Hindi and logging out", async () => {
  await farmer.goto("/settings");
  const ask = farmer.getByRole("switch");
  await expect(ask).toBeChecked();
  await ask.click();
  await expect(ask).not.toBeChecked();
  await farmer.reload();
  await expect(ask).not.toBeChecked();
  await ask.click();
  await farmer.getByRole("button", { name: "हिन्दी" }).click();
  await expect(farmer.getByRole("heading", { name: "सेटिंग" })).toBeVisible();
  await shot(farmer, "settings-hindi");
  await farmer.goto("/fields");
  await shot(farmer, "fields-hindi");
  await farmer.getByRole("link", { name: FIELD }).click();
  await expect(farmer.getByText("नकली टेस्ट डेटा।")).toBeVisible();
  await shot(farmer, "advice-hindi");
  await farmer.goto("/settings");
  await farmer.getByRole("button", { name: "English" }).click();
  await farmer.getByRole("button", { name: "Log out" }).click();
  await farmer.waitForURL(/3000\/$/);
  expect(await farmer.evaluate(() => Object.keys(localStorage))).toEqual([]);
  await farmer.goto("/fields");
  await farmer.waitForURL(/\/login/);
});

test("the admin adds a person", async () => {
  await admin.goto("/admin");
  const name = `person_${Date.now() % 1e8}`;
  await admin.getByLabel("Username").fill(name);
  await admin.getByLabel("Name", { exact: true }).fill("New person");
  await admin.getByRole("button", { name: "Create account" }).click();
  await expect(admin.getByText(`First password for ${name}`)).toBeVisible();
  await shot(admin, "admin");
});
