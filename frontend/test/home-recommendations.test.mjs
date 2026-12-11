import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const home = await readFile(path.join(root, "src/pages/index.astro"), "utf8");
const page = await readFile(path.join(root, "src/pages/recommendations/[type].astro"), "utf8");

test("homepage separates recommendations and links each row to its full list", () => {
  assert.match(home, /recommended\.filter\(\(item\) => item\.type === "movie"\)/);
  assert.match(home, /recommended\.filter\(\(item\) => item\.type === "series"\)/);
  assert.match(home, /items=\{recommendedMovies\.slice\(0, 12\)\}[\s\S]*?href="\/recommendations\/movies"/);
  assert.match(home, /items=\{recommendedShows\.slice\(0, 12\)\}[\s\S]*?href="\/recommendations\/shows"/);
});

test("full lists use the same source, filter by type and render every result", () => {
  assert.match(page, /api\.media\.recommended\(token\)/);
  assert.match(page, /type === "movies" \? "movie" : "series"/);
  assert.match(page, /items = data\.results\.filter\(\(item\) => item\.type === mediaType\)/);
  assert.match(page, /items\.map\(\(item\) => <MediaCard item=\{item\} \/>/);
  assert.doesNotMatch(page, /items\.slice\(/);
  assert.match(page, /recommendations_load_failed\(\)/);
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
