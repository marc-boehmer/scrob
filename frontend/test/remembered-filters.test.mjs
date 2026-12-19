import assert from "node:assert/strict";
import test from "node:test";
import {
  filterStorageKey,
  restoreRememberedFilters,
  saveRememberedFilters,
} from "../src/lib/remembered-filters.js";

function memoryStorage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  };
}

const keys = ["genre", "exclude_genre", "year"];
const url = (query = "") => new URL(`https://scrob.test/movies${query}`);

test("returning to a page restores its filters without changing other URL parameters", () => {
  const storage = memoryStorage();
  const key = filterStorageKey("7", "/movies");
  const initial = url("?genre=Action&genre=Comedy&exclude_genre=Horror&year=2020&category=popular&page=3");
  assert.equal(restoreRememberedFilters(storage, key, initial, keys), null);

  const restored = restoreRememberedFilters(storage, key, url("?category=top_rated#results"), keys);
  assert.deepEqual(restored.searchParams.getAll("genre"), ["Action", "Comedy"]);
  assert.deepEqual(restored.searchParams.getAll("exclude_genre"), ["Horror"]);
  assert.deepEqual(restored.searchParams.getAll("year"), ["2020"]);
  assert.equal(restored.searchParams.get("category"), "top_rated");
  assert.equal(restored.searchParams.has("page"), false);
  assert.equal(restored.hash, "#results");
});

test("explicit filter URLs replace remembered filters, and clearing stays cleared", () => {
  const storage = memoryStorage();
  const key = filterStorageKey("7", "/movies");
  restoreRememberedFilters(storage, key, url("?genre=Action"), keys);
  assert.equal(restoreRememberedFilters(storage, key, url("?year=2021"), keys), null);
  assert.equal(restoreRememberedFilters(storage, key, url(), keys).search, "?year=2021");

  saveRememberedFilters(storage, key, new URLSearchParams("category=popular"), keys);
  assert.equal(restoreRememberedFilters(storage, key, url(), keys), null);
  restoreRememberedFilters(storage, key, url("?genre=Action"), keys);
  assert.equal(restoreRememberedFilters(storage, key, url("?genre="), keys), null);
  assert.equal(restoreRememberedFilters(storage, key, url(), keys), null);
});

test("remembered filters are isolated by account, page, and studio media type", () => {
  const storage = memoryStorage();
  const key = filterStorageKey("7", "/studio/1", "movie");
  saveRememberedFilters(storage, key, new URLSearchParams("genre=Action"), keys);
  for (const other of [
    filterStorageKey("8", "/studio/1", "movie"),
    filterStorageKey("7", "/studio/2", "movie"),
    filterStorageKey("7", "/studio/1", "series"),
  ]) {
    assert.equal(restoreRememberedFilters(storage, other, url(), keys), null);
  }
});

test("obsolete stored parameters are not restored", () => {
  const storage = memoryStorage();
  const key = filterStorageKey("7", "/movies");
  storage.setItem(key, "genre=Action&unrelated=1");
  const restored = restoreRememberedFilters(storage, key, url(), keys);
  assert.equal(restored.search, "?genre=Action");
});
