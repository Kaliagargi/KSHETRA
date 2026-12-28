import { readFileSync } from "node:fs";
import { test, expect } from "@playwright/test";

test("chilli check opens separately and requires both consents",async ({page})=>{
  const passwords = Object.fromEntries(readFileSync(process.env.E2E_PASSWORDS ?? "../.local/demo-passwords.txt","utf8")
    .split("\n").map(line=>line.split(" ")));
  await page.goto("/");
  await page.getByRole("link",{name:"Chilli check"}).click();
  await page.waitForURL(/\/login\?next=/);
  await page.getByRole("link",{name:"Log in"}).click();
  await page.getByLabel("Username").fill("farmer_demo");
  await page.getByLabel("Password").fill(passwords.farmer_demo!);
  await page.getByRole("button",{name:"Log in"}).click();
  await page.waitForURL(/\/chilli$/);
  await expect(page.getByRole("heading",{name:"Chilli check"})).toBeVisible();
  await expect(page.getByRole("button",{name:/Analyse and save/})).toBeDisabled();
  await expect(page.getByRole("button",{name:"Research"})).toHaveCount(0);
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.locator(".ck-stats")).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.getByLabel("Language",{exact:true}).selectOption("2");
  await expect(page.getByText("મરચાંની તપાસ")).toBeVisible();
  await page.getByRole("link",{name:/KSHETRA/}).click();
  await page.waitForURL(/\/fields$/);
});
