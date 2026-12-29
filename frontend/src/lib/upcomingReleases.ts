interface Season {
  season_number: number;
  air_date?: string | null;
}

interface Movie {
  tmdb_id: number | null;
  title: string;
  release_date?: string | null;
  status?: string | null;
}

export function validDate(value: string | null | undefined): value is string {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

const unreleasedStatuses = new Set(["Planned", "In Production", "Post Production"]);

export function upcomingSeasons(seasons: Season[], today = new Date().toISOString().slice(0, 10)): Season[] {
  const lastAired = Math.max(0, ...seasons
    .filter((s) => s.season_number > 0 && validDate(s.air_date) && s.air_date <= today)
    .map((s) => s.season_number));
  return seasons.filter((s) =>
    s.season_number > 0 && (
      validDate(s.air_date) ? s.air_date > today : !s.air_date && s.season_number > lastAired
    )
  ).sort((a, b) => a.season_number - b.season_number);
}

export function upcomingMovies(current: Movie, parts: Movie[], today = new Date().toISOString().slice(0, 10)): Movie[] {
  const seen = new Set<number | null>();
  return [current, ...parts].filter((movie) => {
    if (movie.tmdb_id == null || seen.has(movie.tmdb_id)) return false;
    seen.add(movie.tmdb_id);
    if (movie.status === "Canceled" || movie.status === "Cancelled") return false;
    if (validDate(movie.release_date)) return movie.release_date > today;
    return !movie.release_date && unreleasedStatuses.has(movie.status ?? "");
  }).sort((a, b) => (a.release_date || "9999").localeCompare(b.release_date || "9999"));
}
