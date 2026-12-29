import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import { upcomingMovies, upcomingSeasons } from "../src/lib/upcomingReleases.ts";
import { loadUpcomingMovies, loadUpcomingSeasons } from "../src/lib/searchUpcomingSeasons.ts";

test("shows upcoming regular seasons without treating old undated seasons as new", () => {
  const seasons = [
    { season_number: 0, air_date: null },
    { season_number: 1, air_date: null },
    { season_number: 2, air_date: "2025-01-01" },
    { season_number: 3, air_date: "2027-01-01" },
    { season_number: 4, air_date: null },
    { season_number: 5, air_date: "invalid" },
  ];
  assert.deepEqual(upcomingSeasons(seasons, "2026-01-01").map((s) => s.season_number), [3, 4]);
  assert.deepEqual(upcomingSeasons([{ season_number: 1, air_date: null }], "2026-01-01").map((s) => s.season_number), [1]);
  assert.deepEqual(upcomingSeasons([{ season_number: 1, air_date: "2026-01-01" }], "2026-01-01"), []);
});

test("shows future and explicitly unreleased movies, deduplicating the current movie", () => {
  const current = { tmdb_id: 1, title: "Current", release_date: "2027-05-01" };
  const parts = [
    current,
    { tmdb_id: 2, title: "Announced", release_date: null, status: "Planned" },
    { tmdb_id: 3, title: "Older", release_date: null, status: "Released" },
    { tmdb_id: 4, title: "Released today", release_date: "2026-01-01" },
    { tmdb_id: 5, title: "Bad date", release_date: "2026-02-30", status: "Planned" },
    { tmdb_id: 6, title: "Canceled", release_date: "2027-01-01", status: "Canceled" },
  ];
  assert.deepEqual(upcomingMovies(current, parts, "2026-01-01").map((m) => m.tmdb_id), [1, 2]);
  assert.deepEqual(upcomingMovies({ tmdb_id: 9, title: "Unscheduled", status: "Post Production" }, [], "2026-01-01").map((m) => m.tmdb_id), [9]);
});

test("search results use a compact poster badge without release details", async () => {
  const search = await readFile(new URL("../src/pages/search.astro", import.meta.url), "utf8");
  const card = await readFile(new URL("../src/components/MediaCard.astro", import.meta.url), "utf8");
  assert.match(search, /slot="poster-overlay" hidden data-upcoming-provider=\{item\.type === "movie" \? "movie" : "tmdb"\}[^>]*absolute top-2 right-2/);
  assert.match(search, /data-upcoming-provider="tvdb"[^>]*absolute top-2 right-2/);
  assert.match(search, /loadUpcomingSeasons\('tmdb', content, signal, \{ show: m\.search_show_soon\(\), season: m\.search_new_season_soon\(\) \}, token\)/);
  assert.doesNotMatch(search, /m\.upcoming_release_date/);
  assert.match(card, /<slot name="poster-overlay" \/>[\s\S]*?<\/div>\s*<\/a>/);
});

test("upcoming badges load only for announced seasons and ignore stale results", async (t) => {
  const badge = (id, isConnected = true) => ({ dataset: { upcomingId: id }, isConnected, hidden: true, textContent: "" });
  const upcoming = badge("1");
  const aired = badge("2");
  const removed = badge("3", false);
  const invalid = badge("invalid");
  const futureShow = badge("4");
  const undatedShow = badge("5");
  const existingShow = badge("6");
  const existingWithoutSeasons = badge("7");
  const plannedShow = badge("8");
  const container = { querySelectorAll: () => [upcoming, aired, removed, invalid, futureShow, undatedShow, existingShow, existingWithoutSeasons, plannedShow] };
  let url;
  t.mock.method(globalThis, "fetch", async (request, options) => {
    url = new URL(request, "http://localhost");
    assert.equal(options.headers.Authorization, "Bearer token");
    return { ok: true, json: async () => ({
      1: { first_air_date: "2000-01-01", seasons: [{ season_number: 2, air_date: "2999-01-01" }] },
      2: { first_air_date: "2000-01-01", seasons: [{ season_number: 1, air_date: "2000-01-01" }] },
      3: { first_air_date: "2000-01-01", seasons: [{ season_number: 2, air_date: null }] },
      4: { first_air_date: "2999-01-01", seasons: [] },
      5: { first_air_date: null, seasons: [{ season_number: 1, air_date: null }] },
      6: { first_air_date: "2000-01-01", seasons: [{ season_number: 1, air_date: null }, { season_number: 2, air_date: null }] },
      7: { first_air_date: "2000-01-01", seasons: [{ season_number: 1, air_date: null }] },
      8: { first_air_date: null, status: "Planned", seasons: [] },
    }) };
  });
  const labels = { show: "TV show coming soon", season: "New season soon" };
  await loadUpcomingSeasons("tmdb", container, new AbortController().signal, labels, "token");
  assert.deepEqual(url.searchParams.getAll("ids"), ["1", "2", "3", "4", "5", "6", "7", "8"]);
  assert.equal(upcoming.textContent, "New season soon");
  assert.equal(upcoming.hidden, false);
  assert.equal(aired.hidden, true);
  assert.equal(removed.hidden, true);
  assert.equal(invalid.hidden, true);
  assert.equal(futureShow.textContent, "TV show coming soon");
  assert.equal(undatedShow.textContent, "TV show coming soon");
  assert.equal(existingShow.textContent, "New season soon");
  assert.equal(existingWithoutSeasons.hidden, true);
  assert.equal(plannedShow.textContent, "TV show coming soon");

  const stale = badge("1");
  const controller = new AbortController();
  controller.abort();
  await loadUpcomingSeasons("tmdb", { querySelectorAll: () => [stale] }, controller.signal, labels, "token");
  assert.equal(stale.hidden, true);
});

test("navigation previews show badges for movies and shows and allow anonymous lookup", async () => {
  const preview = await readFile(new URL("../src/layouts/Base.astro", import.meta.url), "utf8");
  const middleware = await readFile(new URL("../src/middleware.ts", import.meta.url), "utf8");
  assert.match(preview, /it\.type === 'series' \|\| it\.type === 'movie'/);
  assert.match(preview, /loadUpcomingSeasons\('tmdb', panel, request\.signal, \{ show: m\.search_show_soon\(\), season: m\.search_new_season_soon\(\) \}\)/);
  assert.match(preview, /loadUpcomingMovies\(panel, request\.signal, \{ current: m\.search_movie_soon\(\), collection: m\.search_new_movie_soon\(\) \}\)/);
  assert.match(middleware, /search\(\?:-tvdb\|-upcoming-seasons\|-upcoming-movies\)\?/);
});

test("movie badges cover unreleased movies and collection follow-ups", async (t) => {
  const badge = (id) => ({ dataset: { upcomingId: id }, isConnected: true, hidden: true, textContent: "" });
  const current = badge("1");
  const sequel = badge("2");
  const released = badge("3");
  const canceled = badge("4");
  const both = badge("6");
  const container = { querySelectorAll: (selector) => {
    assert.match(selector, /"movie"/);
    return [current, sequel, released, canceled, both];
  } };
  t.mock.method(globalThis, "fetch", async (url) => {
    assert.match(url, /search-upcoming-movies/);
    return { ok: true, json: async () => ({
      1: { current: { tmdb_id: 1, title: "Future", release_date: "2999-01-01" }, parts: [] },
      2: { current: { tmdb_id: 2, title: "Released", release_date: "2000-01-01" }, parts: [{ tmdb_id: 5, title: "Follow-up", status: "Planned" }] },
      3: { current: { tmdb_id: 3, title: "Released", release_date: "2000-01-01" }, parts: [] },
      4: { current: { tmdb_id: 4, title: "Canceled", release_date: "2999-01-01", status: "Canceled" }, parts: [] },
      6: { current: { tmdb_id: 6, title: "Future", release_date: "2999-02-01" }, parts: [{ tmdb_id: 7, title: "Earlier", release_date: "2999-01-01" }] },
    }) };
  });
  await loadUpcomingMovies(container, new AbortController().signal, { current: "Movie coming soon", collection: "New movie soon" });
  assert.equal(current.textContent, "Movie coming soon");
  assert.equal(sequel.hidden, false);
  assert.equal(sequel.textContent, "New movie soon");
  assert.equal(both.textContent, "Movie coming soon");
  assert.equal(released.hidden, true);
  assert.equal(canceled.hidden, true);
});
