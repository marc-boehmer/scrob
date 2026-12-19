import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { combineMovieRecommendations, shuffleRecommendations } from "../src/lib/recommendations.js";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const home = await readFile(path.join(root, "src/pages/index.astro"), "utf8");
const page = await readFile(path.join(root, "src/pages/recommendations/[type].astro"), "utf8");

test("homepage separates recommendations and links each row to its full list", () => {
  assert.match(home, /recommended\.filter\(\(item\) => item\.type === "movie"\)/);
  assert.match(home, /recommended\.filter\(\(item\) => item\.type === "series"\)/);
  assert.match(home, /combineMovieRecommendations\(recommended\.filter\(\(item\) => item\.type === "movie"\), friendRecommended\)/);
  assert.match(home, /shuffleRecommendations\(recommended\.filter\(\(item\) => item\.type === "series"\)\)/);
  assert.match(home, /items=\{recommendedMovies\.slice\(0, 12\)\}[\s\S]*?href="\/recommendations\/movies"/);
  assert.match(home, /items=\{recommendedShows\.slice\(0, 12\)\}[\s\S]*?href="\/recommendations\/shows"/);
});

test("full lists use the same source, filter by type and render every result", () => {
  assert.match(page, /api\.media\.recommended\(token, mediaType === "movie", mediaType === "series"\)/);
  assert.match(page, /type === "movies" \? "movie" : "series"/);
  assert.match(page, /items = data\.results\.filter\(\(item\) => item\.type === mediaType\)/);
  assert.match(page, /combineMovieRecommendations\(items, friends\.results\)/);
  assert.match(page, /items\.map\(\(item\) => <MediaCard item=\{item\} \/>/);
  assert.doesNotMatch(page, /items\.slice\(/);
  assert.match(page, /recommendations_load_failed\(\)/);
});

test("recommendation pages display source movies and shows", () => {
  assert.match(page, /sources = mediaType === "movie" \? data\.movie_sources : data\.show_sources/);
  assert.match(page, /!loadFailed && genreParam === null/);
  assert.match(page, /sources\.map\(\(source\)/);
  assert.match(page, /\/media\/movie\/\$\{source\.tmdb_id\}/);
  assert.match(page, /\/show\/\$\{source\.tmdb_id\}/);
});

test("source controls allow refresh, exclusion and restoration", () => {
  assert.match(page, /api\.media\.recommendationSources\(mediaType, token\)/);
  assert.match(page, /data-source-action="refresh"/);
  assert.match(page, /data-source-action="exclude"/);
  assert.match(page, /data-source-action="restore"/);
  assert.match(page, /if \(!response\.ok\) throw/);
});

test("movie pool includes friend recommendations without duplicating personal recommendations", () => {
  const recommended = [{ tmdb_id: 1 }, { tmdb_id: 2 }];
  const friends = [{ tmdb_id: 2 }, { tmdb_id: 3 }];
  assert.deepEqual(combineMovieRecommendations(recommended, friends).map((item) => item.tmdb_id), [3, 1, 2]);
});

test("homepage shuffle samples beyond the first twelve without changing the full list", () => {
  const items = Array.from({ length: 20 }, (_, i) => i);
  const shuffled = shuffleRecommendations(items, () => 0);
  assert.ok(shuffled.slice(0, 12).some((item) => item >= 12));
  assert.equal(new Set(shuffled).size, items.length);
  assert.deepEqual(items, Array.from({ length: 20 }, (_, i) => i));
  assert.deepEqual(shuffleRecommendations([], () => 0), []);
  assert.deepEqual(shuffleRecommendations([1], () => 0), [1]);
});

test("genre rows link to the matching complete genre section", () => {
  assert.match(home, /api\.media\.watchedGenreRecommendations\(token\)/);
  assert.match(home, /genreSections\.map/);
  assert.match(home, /section\.results\.slice\(0, 12\)/);
  assert.match(home, /\?genre=\$\{section\.genre_id\}/);
  assert.match(page, /api\.media\.watchedGenreRecommendations\(token\)/);
  assert.match(page, /entry\.type === mediaType && String\(entry\.genre_id\) === genreParam/);
  assert.match(page, /items = section\.results/);
});
