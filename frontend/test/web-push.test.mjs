import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { runInNewContext } from "node:vm";
import test from "node:test";

const source = await readFile(new URL("../public/sw.js", import.meta.url), "utf8");

test("push displays a notification and tapping it opens the notification bell", async () => {
  const handlers = {};
  const shown = [];
  const opened = [];
  const self = {
    addEventListener(name, callback) { handlers[name] = callback; },
    registration: { showNotification: async (...args) => shown.push(args) },
  };
  runInNewContext(source, {
    self, console,
    clients: { openWindow: async url => opened.push(url) },
  });
  let pending;
  handlers.push({
    data: { json: () => ({ body: "A friend sent a request." }) },
    waitUntil(promise) { pending = promise; },
  });
  await pending;
  assert.equal(shown[0][0], "Scrob");
  assert.equal(shown[0][1].body, "A friend sent a request.");
  let closed = false;
  handlers.notificationclick({
    notification: { close() { closed = true; } },
    waitUntil(promise) { pending = promise; },
  });
  await pending;
  assert.equal(closed, true);
  assert.deepEqual(opened, ["/?notifications=1"]);
});
