import { upcomingMovies, upcomingSeasons, validDate } from "./upcomingReleases.ts";

async function loadBadges<T>(
  provider: "tmdb" | "tvdb" | "movie",
  container: ParentNode,
  signal: AbortSignal,
  token: string,
  endpoint: string,
  getLabel: (data: T | undefined) => string | null,
): Promise<void> {
  const badges = [...container.querySelectorAll<HTMLElement>(`[data-upcoming-provider="${provider}"][data-upcoming-id]`)];
  const ids = [...new Set(badges.map((badge) => badge.dataset.upcomingId).filter((id): id is string => !!id && /^[1-9]\d*$/.test(id)))];
  for (let offset = 0; offset < ids.length; offset += 60) {
    const params = new URLSearchParams(provider === "movie" ? {} : { provider });
    ids.slice(offset, offset + 60).forEach((id) => params.append("ids", id));
    try {
      const res = await fetch(`/api/proxy/media/${endpoint}?${params}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        signal,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const results: Record<string, T> = await res.json();
      if (signal.aborted) return;
      badges.forEach((badge) => {
        if (!badge.isConnected) return;
        const label = getLabel(results[badge.dataset.upcomingId ?? ""]);
        if (!label) return;
        badge.textContent = label;
        badge.hidden = false;
      });
    } catch (error) {
      if (!(error instanceof DOMException && error.name === "AbortError")) {
        console.error("Could not load upcoming releases for search results:", error);
      }
      return;
    }
  }
}

export function loadUpcomingSeasons(
  provider: "tmdb" | "tvdb", container: ParentNode, signal: AbortSignal,
  labels: { show: string; season: string }, token = "",
): Promise<void> {
  return loadBadges<{
    first_air_date: string | null;
    status: string | null;
    seasons: { season_number: number; air_date: string | null }[];
  }>(
    provider, container, signal, token, "search-upcoming-seasons",
    (data) => {
      if (!data) return null;
      const today = new Date().toISOString().slice(0, 10);
      const upcoming = upcomingSeasons(data.seasons, today).filter((season) =>
        !(season.season_number === 1 && validDate(data.first_air_date) && data.first_air_date <= today)
      );
      if (validDate(data.first_air_date)) {
        if (data.first_air_date > today) return labels.show;
      } else {
        const hasAired = data.seasons.some((season) =>
          season.season_number > 0 && validDate(season.air_date) && season.air_date <= today
        );
        const upcomingPremiere = upcoming.some((season) => season.season_number === 1)
          || (!data.seasons.some((season) => season.season_number > 0)
              && ["Planned", "Pilot", "In Production"].includes(data.status ?? ""));
        if (!hasAired && upcomingPremiere
            && data.status !== "Ended" && data.status !== "Canceled" && data.status !== "Cancelled") return labels.show;
      }
      return upcoming.length > 0 ? labels.season : null;
    },
  );
}

interface Movie {
  tmdb_id: number | null;
  title: string;
  release_date?: string | null;
  status?: string | null;
}

export function loadUpcomingMovies(
  container: ParentNode, signal: AbortSignal, labels: { current: string; collection: string }, token = "",
): Promise<void> {
  return loadBadges<{ current: Movie; parts: Movie[] }>(
    "movie", container, signal, token, "search-upcoming-movies",
    (data) => {
      if (!data) return null;
      const upcoming = upcomingMovies(data.current, data.parts);
      if (upcoming.some((movie) => movie.tmdb_id === data.current.tmdb_id)) return labels.current;
      return upcoming.length > 0 ? labels.collection : null;
    },
  );
}
