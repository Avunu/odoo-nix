// The stub Odoo echoes the headers nginx sent it: the run reached it under the
// public name, over the loopback listener, and nginx said https.
import {expect, test} from "@playwright/test";

test("the public name reaches Odoo over the loopback listener @prod", async ({page}) => {
  await page.goto("/");
  expect(new URL(page.url()).origin).toBe("https://erp.example.test");
  const headers = JSON.parse(await page.locator("body").innerText());
  expect(headers["x-forwarded-proto"]).toBe("https");
  expect(headers["host"]).toBe("erp.example.test");
});

test("so does the test process @prod", async ({request}) => {
  const headers = await (await request.get("/web/health")).json();
  expect(headers["x-forwarded-proto"]).toBe("https");
});

test("not a production test: never runs here", async () => {
  expect(true).toBe(false);
});
