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

test("sequel push actions add or dismiss the user's notification", async () => {
  const handlers = {}, shown = [], opened = [], requests = [];
  runInNewContext(source, {
    self: {
      addEventListener(name, callback) { handlers[name] = callback; },
      registration: { showNotification: async (...args) => shown.push(args) },
    },
    console,
    clients: { openWindow: async url => opened.push(url) },
    fetch: async (url, options) => { requests.push({ url, options }); return { ok: true }; },
  });
  let pending;
  handlers.push({
    data: { json: () => ({
      body: "Add Sequel?", type: "sequel_prompt", notification_id: 42,
      add_label: "Add", dismiss_label: "No thanks",
    }) },
    waitUntil(promise) { pending = promise; },
  });
  await pending;
  const options = shown[0][1];
  assert.equal(options.body, "Add Sequel?");
  assert.equal(options.actions.length, 2);
  assert.equal(options.actions[0].action, "sequel_add");
  assert.equal(options.actions[1].action, "sequel_dismiss");
  for (const [action, method] of [["sequel_add", "POST"], ["sequel_dismiss", "DELETE"]]) {
    handlers.notificationclick({
      action, notification: { data: options.data, close() {} },
      waitUntil(promise) { pending = promise; },
    });
    await pending;
    const request = requests.at(-1);
    assert.equal(request.url, "/api/proxy/notifications/42/sequel");
    assert.equal(request.options.method, method);
    assert.equal(request.options.credentials, "same-origin");
    assert.equal(request.options.redirect, "error");
  }
  assert.deepEqual(opened, []);
});

test("friend request and rewatch actions use only their own notification endpoints", async () => {
  const handlers = {}, shown = [], opened = [], requests = [];
  runInNewContext(source, {
    self: {
      addEventListener(name, callback) { handlers[name] = callback; },
      registration: { showNotification: async (...args) => shown.push(args) },
    },
    console,
    clients: { openWindow: async url => opened.push(url) },
    fetch: async (url, options) => { requests.push({ url, options }); return { ok: true }; },
  });
  let pending;
  for (const [type, endpoint, accept, decline] of [
    ["friend_request", "friend-request", "friend_accept", "friend_decline"],
    ["friend_rewatch", "recommendation", "recommendation_accept", "recommendation_decline"],
  ]) {
    handlers.push({
      data: { json: () => ({ type, notification_id: 12, add_label: "Accept", dismiss_label: "Decline" }) },
      waitUntil(promise) { pending = promise; },
    });
    await pending;
    const options = shown.at(-1)[1];
    assert.deepEqual(Array.from(options.actions, action => action.action), [accept, decline]);
    for (const [action, method] of [[accept, "POST"], [decline, "DELETE"]]) {
      handlers.notificationclick({
        action, notification: { data: options.data, close() {} },
        waitUntil(promise) { pending = promise; },
      });
      await pending;
      const request = requests.at(-1);
      assert.equal(request.url, `/api/proxy/notifications/12/${endpoint}`);
      assert.equal(request.options.method, method);
      assert.equal(request.options.credentials, "same-origin");
      assert.equal(request.options.redirect, "error");
    }
  }
  assert.deepEqual(opened, []);
});

test("failed or unauthenticated push actions open the notification bell", async () => {
  const handlers = {}, opened = [];
  runInNewContext(source, {
    self: { addEventListener(name, callback) { handlers[name] = callback; } },
    console: { error() {} },
    clients: { openWindow: async url => opened.push(url) },
    fetch: async () => ({ ok: false, status: 401 }),
  });
  let pending;
  for (const [type, action] of [
    ["sequel_prompt", "sequel_add"],
    ["friend_request", "friend_accept"],
    ["friend_rewatch", "recommendation_decline"],
  ]) {
    handlers.notificationclick({
      action,
      notification: { data: { type, notificationId: 7 }, close() {} },
      waitUntil(promise) { pending = promise; },
    });
    await pending;
  }
  assert.deepEqual(opened, ["/?notifications=1", "/?notifications=1", "/?notifications=1"]);
});

test("malformed sequel payloads cannot produce action requests", async () => {
  const handlers = {}, shown = [], opened = [];
  runInNewContext(source, {
    self: {
      addEventListener(name, callback) { handlers[name] = callback; },
      registration: { showNotification: async (...args) => shown.push(args) },
    },
    console,
    clients: { openWindow: async url => opened.push(url) },
    fetch: async () => { throw new Error("unexpected request"); },
  });
  let pending;
  handlers.push({
    data: { json: () => ({
      type: "sequel_prompt", notification_id: "../other", add_label: "Add", dismiss_label: "No",
    }) },
    waitUntil(promise) { pending = promise; },
  });
  await pending;
  assert.equal(shown[0][1].actions, undefined);
  handlers.notificationclick({
    action: "sequel_add", notification: { data: shown[0][1].data, close() {} },
    waitUntil(promise) { pending = promise; },
  });
  await pending;
  assert.deepEqual(opened, ["/?notifications=1"]);
});

test("unrecognized or mismatched actions open Scrob without issuing requests", async () => {
  const handlers = {}, opened = [], shown = [];
  runInNewContext(source, {
    self: {
      addEventListener(name, callback) { handlers[name] = callback; },
      registration: { showNotification: async (...args) => shown.push(args) },
    },
    console,
    clients: { openWindow: async url => opened.push(url) },
    fetch: async () => { throw new Error("unexpected request"); },
  });
  let pending;
  handlers.push({
    data: { json: () => ({ type: "toString", notification_id: 1, add_label: "Add", dismiss_label: "No" }) },
    waitUntil(promise) { pending = promise; },
  });
  await pending;
  assert.equal(shown[0][1].actions, undefined);
  handlers.notificationclick({
    action: "friend_decline",
    notification: { data: { type: "friend_rewatch", notificationId: 7 }, close() {} },
    waitUntil(promise) { pending = promise; },
  });
  await pending;
  assert.deepEqual(opened, ["/?notifications=1"]);
});
