/**
 * @template {{tmdb_id: number | null}} T
 * @param {T[]} recommended
 * @param {T[]} friends
 * @returns {T[]}
 */
export function combineMovieRecommendations(recommended, friends) {
  const seen = new Set(recommended.map((item) => item.tmdb_id));
  return [...friends.filter((item) => !seen.has(item.tmdb_id)), ...recommended];
}

/**
 * @template T
 * @param {T[]} items
 * @param {() => number} [random]
 * @returns {T[]}
 */
export function shuffleRecommendations(items, random = Math.random) {
  const shuffled = [...items];
  for (let i = shuffled.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
  }
  return shuffled;
}
