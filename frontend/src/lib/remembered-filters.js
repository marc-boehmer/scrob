/**
 * @param {string} userId
 * @param {string} path
 * @param {string} context
 */
export function filterStorageKey(userId, path, context = "") {
  return `scrob:filters:${JSON.stringify([userId, path, context])}`;
}

/**
 * @param {Storage} storage
 * @param {string} key
 * @param {URLSearchParams} params
 * @param {string[]} filterKeys
 */
export function saveRememberedFilters(storage, key, params, filterKeys) {
  const allowed = new Set(filterKeys);
  const selected = new URLSearchParams();
  for (const [name, value] of params) {
    if (allowed.has(name) && value) selected.append(name, value);
  }
  if (selected.size) storage.setItem(key, selected.toString());
  else storage.removeItem(key);
}

/**
 * Explicit filter parameters replace the saved selection; otherwise restore it.
 * @param {Storage} storage
 * @param {string} key
 * @param {URL} url
 * @param {string[]} filterKeys
 * @returns {URL | null}
 */
export function restoreRememberedFilters(storage, key, url, filterKeys) {
  if (filterKeys.some((name) => url.searchParams.has(name))) {
    saveRememberedFilters(storage, key, url.searchParams, filterKeys);
    return null;
  }

  const saved = new URLSearchParams(storage.getItem(key) ?? "");
  const allowed = new Set(filterKeys);
  const restored = new URL(url.href);
  let changed = false;
  for (const [name, value] of saved) {
    if (allowed.has(name) && value) {
      restored.searchParams.append(name, value);
      changed = true;
    }
  }
  return changed ? restored : null;
}
