import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const home = await readFile(path.join(root, "src/pages/index.astro"), "utf8");
const settings = await readFile(path.join(root, "src/pages/settings.astro"), "utf8");

test("homepage skips Next Up fetching when hidden and fetches by default", async () => {
  const expression = home.match(/settings\?\.show_next_up_home !== false\s*\? api\.history\.nextUp\(token, 10\)\s*: Promise\.resolve\(\{ next_up: \[\] \}\)/)?.[0];
  assert.ok(expression);
  const select = new Function("settings", "api", "token", `return ${expression}`);
  let calls = 0;
  const api = { history: { nextUp: async () => { calls++; return { next_up: ["episode"] }; } } };
  assert.deepEqual(await select({ show_next_up_home: false }, api, "token"), { next_up: [] });
  assert.equal(calls, 0);
  for (const value of [true, undefined]) {
    assert.deepEqual(await select({ show_next_up_home: value }, api, "token"), { next_up: ["episode"] });
  }
  assert.equal(calls, 2);
  assert.match(home, /nextUp\.length > 0 && settings\?\.minimalist_next_up/);
  assert.match(home, /nextUp\.length > 0 && !settings\?\.minimalist_next_up/);
});

test("visibility setting persists changes, restores failed changes, and links to Next Up", () => {
  assert.match(settings, /checked=\{settings\.show_next_up_home !== false\}/);
  assert.match(settings, /JSON\.stringify\(\{ show_next_up_home: selected \}\)/);
  assert.match(settings, /if \(!res\.ok\) throw new Error\(m\.common_save_failed\(\)\)/);
  assert.match(settings, /showNextUpHomeToggle\.checked = !selected/);
  assert.match(settings, /<a href="\/next-up"/);
});

test("visibility toggle saves both values and rolls back a failed save", async () => {
  const body = settings.match(/showNextUpHomeToggle\.addEventListener\('change', async \(\) => \{([\s\S]*?)\n    \}\);/)?.[1];
  assert.ok(body);
  const handler = new Function(
    "showNextUpHomeToggle", "document", "fetch", "showMessage", "m",
    `return async () => { ${body.replace(" as HTMLElement | null", "")} }`,
  );
  const toggle = { checked: false, disabled: false };
  const document = { getElementById: () => ({ dataset: { token: "token" } }) };
  const messages = [];
  const calls = [];
  let success = true;
  const fetch = async (url, options) => {
    assert.equal(toggle.disabled, true);
    calls.push({ url, options });
    return { ok: success };
  };
  const onChange = handler(toggle, document, fetch, (...args) => messages.push(args), {
    common_save_failed: () => "Failed to save",
  });

  await onChange();
  assert.deepEqual(JSON.parse(calls[0].options.body), { show_next_up_home: false });
  assert.equal(toggle.checked, false);
  assert.equal(toggle.disabled, false);

  toggle.checked = true;
  await onChange();
  assert.deepEqual(JSON.parse(calls[1].options.body), { show_next_up_home: true });
  assert.equal(toggle.checked, true);

  success = false;
  toggle.checked = false;
  await onChange();
  assert.equal(toggle.checked, true);
  assert.equal(toggle.disabled, false);
  assert.deepEqual(messages, [["Failed to save", "error"]]);
});
