<div align="center">
  <img src="frontend/public/scrob.png" alt="Scrob Logo" width="120" />
  <h1>Scrob</h1>
  <p>Open-source, self-hosted media tracking - your personal Letterboxd + Trakt.</p>

  [![GitHub Stars](https://img.shields.io/github/stars/ellite/scrob?style=flat-square)](https://github.com/ellite/scrob/stargazers)
  [![Docker Pulls](https://img.shields.io/docker/pulls/bellamy/scrob?style=flat-square)](https://hub.docker.com/r/bellamy/scrob)
  [![GitHub Contributors](https://img.shields.io/github/contributors/ellite/scrob?style=flat-square)](https://github.com/ellite/scrob/graphs/contributors)
  [![GitHub Sponsors](https://img.shields.io/github/sponsors/ellite?style=flat-square)](https://github.com/sponsors/ellite)
  [![Latest Release](https://img.shields.io/github/v/release/ellite/scrob?style=flat-square)](https://github.com/ellite/scrob/releases/latest)
  [![Build](https://github.com/ellite/scrob/actions/workflows/release.yml/badge.svg?branch=main)](https://github.com/ellite/scrob/actions/workflows/release.yml)
</div>

---

Scrob syncs your libraries from **Jellyfin**, **Plex**, **Emby**, **Nuvio**, **ARVIO**, and **Stremio**, tracks your watch history, ratings, and personal lists, and can push watched activity back to connected providers - all from a clean, app-like web interface that installs as a PWA on any device.

## Table of Contents

- [What this fork does differently](#what-this-fork-does-differently)
- [Features](#features)
- [Screenshots](#screenshots)
- [Getting Started](#getting-started)
  - [Docker Compose](#docker-compose)
  - [Omnibus (single container)](#omnibus-single-container)
  - [Docker Run](#docker-run)
  - [First Setup](#first-setup)
  - [Updating](#updating)
- [Configuration](#configuration)
  - [TheTVDB metadata](#thetvdb-metadata)
  - [RPDB rating posters](#rpdb-rating-posters)
- [ARVIO Cloud Synchronization](#arvio-cloud-synchronization)
- [Nuvio Cloud Synchronization](#nuvio-cloud-synchronization)
  - [Connect Nuvio](#connect-nuvio)
  - [Synchronization Directions](#synchronization-directions)
  - [Scheduling and Limitations](#scheduling-and-limitations)
- [Trakt Synchronization](#trakt-synchronization)
- [Yamtrack / Floppy Import](#yamtrack--floppy-import)
- [Stremio Synchronization](#stremio-synchronization)
  - [Connect Stremio](#connect-stremio)
  - [Stremio Synchronization Directions](#stremio-synchronization-directions)
  - [Scheduling, Full Resync, and Limitations](#scheduling-full-resync-and-limitations)
- [Simkl Synchronization](#simkl-synchronization)
- [MDBList Synchronization](#mdblist-synchronization)
- [Watchlist](#watchlist)
- [Webhooks](#webhooks-real-time-scrobbling)
  - [Jellyfin](#jellyfin)
  - [Plex](#plex)
  - [Emby](#emby)
  - [Kodi](#kodi)
- [OIDC / Single Sign-On](#oidc--single-sign-on)
- [Email Validation & SMTP](#email-validation--smtp)
- [Contributing](#contributing)
- [Contributors](#contributors)
- [Development](#development)
- [License](#license)

## What this fork does differently

This is a fork of [ellite/scrob](https://github.com/ellite/scrob) that adds a social layer on top of the upstream tracker:

- **Friends instead of just follows**: search for people by display name or username and send friend requests directly from the **Friends** page; requests can be accepted or declined there. Follows remain as a one-way option for public profiles.
- **Profile privacy levels**: each profile is **Public**, **Friends only** or **Private** (new accounts default to *Friends only*); lists and ratings respect it.
- **Friends' ratings**: movie, show, season and episode pages show how your friends and followed users rated the title.
- **Notifications**: a bell in the top bar for incoming friend requests (accept/decline inline) and for first-time ratings by friends or followed users.
- **Share movies and shows**: use **Share** on a movie or show details page to send selected friends an in-app notification (and, if enabled in their email settings, an email), optionally with a comment; or share a link through your device's share sheet, email, or copy link.
- **Recommendations from friends**: choose **Recommend** when sharing with friends. Unwatched movies and shows go into separate private lists under **Lists**, showing who recommended each title. Previously watched titles prompt the recipient before being added for a rewatch. Dismiss titles you don't want to watch; marking a movie or any episode watched directly in Scrob removes it from the recommendation list. Watches synced from connected services do not remove recommendations.
- **Watchlist**: a personal "want to watch" list for movies, shows, seasons and episodes, available from cards and detail pages.
- **Watchlist alerts**: a daily check notifies you (bell and, with SMTP configured, email) when a watchlist title's release date is reached or it newly appears on a streaming service you selected under **User settings → Streaming Services** (none selected = any service in your country). Toggle "Release dates & follow-ups" and "Streaming" in **Settings → Email notifications**.

## Features

- **Multi-source sync**: Import libraries, watched status, and playback progress from Jellyfin, Plex, Emby, Nuvio, and Stremio.
- **Keep providers in sync**: Keep collection membership, watched status, and playback progress synchronized between media servers, Nuvio, and Stremio. Supports multiple server instances and Nuvio profiles.
- **Real-time scrobbling**: Webhooks from Jellyfin, Plex, Emby, and Kodi update your watch state as you play - no manual sync needed.
- **Manual scrobble**: Start a watching session directly from any movie or episode page. Pause, resume, stop, or mark as watched - session progress shows live on the home screen.
- **Trakt integration**: Sync your watched history, ratings, and lists from Trakt, and push Scrob activity back to Trakt automatically. Connecting live requires a Trakt VIP subscription (a recent Trakt-side restriction) - everyone else can still import via a Trakt data export, no VIP needed. See [Trakt Synchronization](#trakt-synchronization).
- **Simkl integration**: Sync your watched history and ratings from Simkl, and push Scrob activity back to Simkl automatically.
- **MDBList integration**: Pull watched history, ratings, and watchlist items from MDBList, and optionally push Scrob changes back using an MDBList API key.
- **Bingebase integration**: Push watch history and live scrobbles to your Bingebase account via personal Webhook URL.
- **Watch history & ratings**: Track every movie and episode you've watched, including multiple plays with individual timestamps. Daily history totals and statistics include repeated plays and use available title runtime data; watched movies and episodes with a missing runtime are filled in from TMDB shortly after startup. Log plays manually with a custom date, or remove individual entries - all from the watched button on any movie or episode page. Rate them on a 10-point scale with optional reviews; movie and show ratings can also mark the title watched, with the checkbox default controlled in **Settings**. Existing top-level movie and show ratings are backfilled into watch history using the rating date; show backfills cover aired episodes already in the local catalog.
- **Season ratings**: Rate individual seasons separately from the overall show.
- **Rewatches**: Start a rewatch on any show and Scrob tracks progress for that cycle separately, without touching your original watch history.
- **Watchlist**: One watchlist that Plex, Trakt, MDBList and Simkl all sync with, so a title added on any of them shows up once and reaches the others. See [Watchlist](#watchlist).
- **Personal lists**: Create and curate lists of movies and shows. Mark them public to share with other users on the same instance, or copy public and friends-only lists shared with you into your own private lists.
- **Bulk list actions**: Select multiple items in a list to add them to your Watchlist, move them to another list, or remove them together.
- **Comments**: Leave comments on movies, shows, seasons, and episodes.
- **Social**: Follow other users and see their activity. Following is one-way and only available for public profiles.
- **Friends**: Search for people by display name or username and send friend requests directly from the **Friends** page, or send a request from a profile or user search. The other person accepts (or declines) on the **Friends** page in the user menu. Friends are mutual and can see each other's friends-only profile, lists and ratings.
- **Profile privacy**: Each profile is **Public**, **Friends only** or **Private**. New accounts default to *Friends only*. Anyone who isn't allowed to see a profile (including friends of a *Private* profile) only sees the name and a notice that it is private or friends-only, but can still find the user in search and send a friend request.
- **Friends' ratings**: Movie, show, season and episode pages include a section showing how your friends - and public profiles you follow - rated the title, in separate **Friends** and **Follows** tabs (a tab only appears when it has ratings; visible according to each user's privacy level). When logged-out browsing is enabled, visitors can also see ratings from public profiles.
- **Notifications**: A bell in the top bar shows an unread badge and a dropdown of your latest notifications: incoming friend requests (which you can accept or decline right from the dropdown), first-time ratings by friends or followed users, watchlist alerts, rating reminders, and in-app release announcements. Rating reminders appear once, at least one day after a new unrated movie watch or catching up on a show, and can be disabled in settings. Previously watched titles and watches while reminders are disabled are not included. Show completion uses the available episode metadata and excludes specials. Click a release announcement to read its changes in a popup. Admins can add announcements through a database migration; notifications are sent to existing users when that migration runs. The announcement version comes from the image's baked `/app/VERSION` file (falling back to `APP_VERSION`), so updaters that carry over a stale `APP_VERSION` still deliver new notes.
- **Push notifications**: In **Settings → Push notifications**, opt in separately on each device to receive new bell notifications even when Scrob is closed. HTTPS, a supported browser and notification permission are required; on Android, install the PWA from Chrome first for an app-like experience. Where supported, sequel suggestions offer add and dismiss buttons, friend requests offer accept and decline, and recommendations of already watched titles offer add and dismiss. Sequel pushes show the movie title; friend request and recommendation prompts show the sender's name, and recommendation prompts also show the title, including on the lock screen. Other notifications generally show the activity type without personal details. Tap a notification to open the bell. An action that cannot be completed opens Scrob instead; an active Scrob session is required. Delivery depends on the device's browser push service and internet connectivity. Scrob stores subscriptions and its push signing key in its database, so include the database in backups. Disable push on shared devices before signing out. Currently supported push services are Chrome/FCM, Firefox and Safari's Web Push service. Set `WEB_PUSH_CONTACT` to a contact URI for the server operator, for example `mailto:admin@example.com` (the default is `mailto:scrob@localhost`).
- **Watchlist (want to watch)**: Add movies, shows, seasons and episodes to your personal **Watchlist** from cards and detail pages, reorder them there, and open it directly from the desktop navigation or mobile bottom navigation.
- **Watchlist alerts**: Once a day (at the digest time), Scrob checks every watchlist movie and show. It sends a bell notification, plus an email if SMTP is configured and your address is confirmed, when the theatrical release date is reached or the title newly becomes available to stream (flatrate) in your profile country. Only services selected under **User settings → Streaming Services** count; with none selected, every service counts. The first check only records what is already available, so no email is sent for existing availability. The movie detail page's **Status** button shows the production status and release schedule.
- **Season and movie follow-ups**: The daily check also sends bell and email alerts for newly listed or upcoming seasons (excluding season 1 and specials) of watched or watchlisted shows, and for upcoming movies in a watched or watchlisted movie's TMDB collection. It alerts again when their TMDB air or release date arrives. Already-released follow-ups are not announced on the first check. TMDB must list the season or collection relationship, so not every spin-off is detectable; dates reflect TMDB and may not match your local release. A TMDB API key is required. The **Release dates & follow-ups** toggle controls these alerts.
- **Follow movie people**: Follow or unfollow actors, directors and other cast or crew from their person pages. The daily TMDB check sends bell alerts and, when SMTP is configured and your address is confirmed, emails for newly listed movie credits and again on release. Existing credits are recorded when you follow: they do not generate announcement alerts, but upcoming movies can still generate release alerts. Alerts require a TMDB API key and the **Release dates & follow-ups** setting. Credits and release dates depend on TMDB and can differ by region.
- **Next movie suggestions**: After a newly recorded movie watch, Scrob checks its TMDB collection and asks in the notification bell whether to add the next movie in release-date order to your in-app watchlist. Suggestions are checked roughly every five minutes and require a TMDB API key. Movies already watched or on your in-app watchlist are not suggested; older imported watches and collection entries without release dates are skipped.
- **Upcoming banners**: Search results and navigation search previews distinguish upcoming shows and movies from new seasons and movie collection follow-ups. Show and movie pages show details, with release dates where available. Information depends on the metadata provider and dates may differ by region.
- **Release schedule**: Movie pages show the full release schedule - theatrical, digital, and physical dates - sourced from TMDB.
- **TMDB integration**: Rich metadata for every title - posters, backdrops, cast, crew, trailers, collections, and more.
- **RPDB rating posters**: Optionally use RatingPosterDB movie and show posters with embedded ratings. Configure your own key and customize the artwork and rating sources through RPDB.
- **Metadata language**: Set a preferred display language per profile - titles, overviews, and episode names show translated where available, independent of the rest of the UI's language.
- **Search**: Search TMDB across movies, shows, people, and collections, merged with your local library data. Exact title matches rank ahead of partial matches, while other results keep the metadata provider's relevance order. If a TV search has no results, Scrob retries a limited set of adjacent-letter swaps to catch typos such as “one peice” for “One Piece.” The nav search box shows a live preview of the top movie and show matches as you type (typo-tolerant via TMDB), so you can jump straight to a result; press Enter for the full results page.
- **Release year range filter**: In the Year filter on browse and collection pages, type a **From** and/or **To** year to select a whole time span at once (e.g. 1990–1999); individual years can still be toggled.
- **Translated UI, saved filters and stats**: Choose English, German, French or Portuguese in Profile Settings → Interface language. Some fork-specific labels may still appear in English. Filter-panel selections are remembered per account and page in this browser when you navigate away and return, until cleared; filters can also be saved as named presets and can exclude genres/languages. Statistics and item pages are richer.
- **Watch history dates and times**: Dates follow the interface language and viewer's region. Watch-history times respect the account's 24-hour time setting, including on a new device.
- **Notification language**: Notification labels and supported Watchlist alerts follow the interface language, including alerts already received. Known release notes are available in German; unrecognized or custom release notes remain in their original language.
- **Email language**: Account and notification emails use the recipient's interface language (English, German, French or Portuguese). Registration uses the language selected on the registration page. For password resets without a saved preference, Scrob uses the language selected on the reset page; other emails default to English.
- **Pick a Movie / Pick a Show**: Get a suggestion on what to watch next from your library or your streaming services based on your preferences.
- **Trending & Airing Today**: Daily trending movies and shows from TMDB, plus episodes airing today filtered to your collection.
- **Episode calendar**: A 15-day episode-by-episode schedule for shows you've collected or are watching.
- **Continue Watching & Next Up**: Dashboard cards showing in-progress items and the next episode to watch in each series. Next Up also lists the next released, unwatched movie after the latest watched or highly rated part of a TMDB collection, once per collection; it needs a TMDB API key. Use the button on a movie card in Next Up to drop the movie or to never show that collection in Next Up. Turn off **Show Next Up on homepage** in Settings to hide that section, or use a show's hide button on the Next Up page and choose **Hide from homepage Next Up** to remove just that show from the homepage (it stays on the Next Up page, where the same button shows it on the homepage again); the Next Up page remains accessible from Settings.
- **Personalized homepage recommendations**: Get separate movie and TV show suggestions based on your highest-rated titles and recent watches, plus sections for your most-watched movie and show genres. Movie and show suggestions each draw on up to 10 distinct rated or recently watched titles; see the sources on their respective **See All** pages. There you can exclude or restore individual sources and refresh the selection; refresh cycles through eligible rated or watched titles when alternatives are available. These account-specific choices affect personalized recommendations on both the homepage and the full lists, not friend-rated or genre-based suggestions. The movie and show recommendation rows randomly select from their **See All** lists each time the homepage loads. Movies rated 7 or higher by accepted friends appear in a separate **Highly rated by friends** section and in the movie **See All** list. Genre rankings count completed plays and require stored TMDB genre data. Already watched, collected, or dropped titles are excluded.
- **Statistics**: A per-user stats page - watch time, activity charts, ratings breakdown, and most-watched people/networks - filterable by all-time, year, month, week, or a custom period.
- **Year in Review**: Open a yearly rewind from a profile's Statistics page to see movies, shows, episodes, watch time, monthly activity, top titles, and favorite genres for any year.
- **Season & episode tracking**: Detailed season views with per-episode watched state and progress.
- **Episode ordering**: Watch a show in an alternate episode order - DVD, absolute, alternate or regional order from TheTVDB, or any TMDB episode group (story arc, production, digital). Chosen per show from the **Episode order** control on the show page; every surface the show's episodes appear on - show, season and episode pages, Next Up, Now Playing, the calendar, history and cards - renumbers to match. Season navigation follows the selected order, including shows outside the local library and shows whose first display season is greater than 1. Unique distinctive episode titles can match across different TMDB and TVDB broadcast dates. Forcing an episode-order refresh rebuilds both the TMDB–TVDB mapping and the selected order’s display positions. TheTVDB-sourced orders need a TheTVDB key; TMDB episode groups don't.
- **Cast & crew pages**: Full filmography for any person, linked to your library.
- **Radarr & Sonarr integration**: Add movies and shows to Radarr/Sonarr directly from the Scrob UI.
- **Plex watchlist automation**: Automatically send items from your Plex watchlist (and selected friends' watchlists) to Radarr or Sonarr.
- **Two-Factor Authentication**: TOTP-based 2FA with backup codes, managed from the settings page.
- **OIDC / SSO**: Authenticate with any OpenID Connect provider (Authelia, Authentik, Keycloak, etc.).
- **Logged-out browsing (opt-in)**: Public profiles, lists, and ratings from public profiles require an account to view by default. An admin can enable **Allow browsing without an account** in the admin panel to let visitors browse without signing in.
- **Progressive Web App**: Install Scrob on any device - Android, iOS, or desktop - for a native app feel.
- **Single container**: Frontend and backend ship as one image on one port. No separate services to manage.
- **API documentation**: Full interactive OpenAPI docs at `/docs` (Swagger UI) and `/redoc` (ReDoc), useful if you're scripting against Scrob directly.

## Screenshots

<img src="docs/screenshots/scrobss.png" alt="Scrob" width="800">

<details>
<summary>View more screenshots</summary>

**Dashboard**
<img src="docs/screenshots/scrob-dashboard-dark.png" alt="Dashboard" width="800" />

**Explore**
<img src="docs/screenshots/scrob-explore-light.png" alt="Explore" width="800" />

**Movie**
<img src="docs/screenshots/scrob-movie-light.png" alt="Movie" width="800" />

**Show**
<img src="docs/screenshots/scrob-show-dark.png" alt="Show" width="800" />

**Season**
<img src="docs/screenshots/scrob-season-dark.png" alt="Season" width="800" />

**Episode**
<img src="docs/screenshots/scrob-episode-dark.png" alt="Episode" width="800" />

**Search**
<img src="docs/screenshots/scrob-search-light.png" alt="Search" width="800" />

**History (mobile)**
<img src="docs/screenshots/scrob-history-dark-mobile.png" alt="History mobile" width="800" />

**Lists (mobile)**
<img src="docs/screenshots/scrob-lists-light-mobile.png" alt="Lists mobile" width="800" />

**Settings**
<img src="docs/screenshots/scrob-settings-dark.png" alt="Settings" width="800" />


</details>

## Getting Started

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and [Docker Compose](https://docs.docker.com/compose/install/)
- A [TMDB Read Access Token](https://www.themoviedb.org/settings/api) (free) - used for metadata, search, and images

### Docker Compose

> Images are hosted on **Docker Hub** (`bellamy/scrob`). A mirror is also available on GHCR (`ghcr.io/ellite/scrob`) if you prefer.

1. Download the compose file:

```bash
curl -o docker-compose.yaml https://raw.githubusercontent.com/ellite/scrob/main/docker-compose.yaml
```

2. Edit `docker-compose.yaml` and replace the required values:

```yaml
services:
  scrob-db:
    container_name: scrob-db
    image: postgres:16-alpine
    restart: unless-stopped
    environment:
      POSTGRES_USER: scrob
      POSTGRES_PASSWORD: changeme        # ← change this
      POSTGRES_DB: scrob
    volumes:
      - db_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U scrob -d scrob"]
      interval: 5s
      timeout: 5s
      retries: 10

  scrob:
    container_name: scrob
    image: bellamy/scrob:latest
    restart: unless-stopped
    depends_on:
      scrob-db:
        condition: service_healthy
    ports:
      - "7330:7330"
    environment:
      DATABASE_URL: postgresql+asyncpg://scrob:changeme@scrob-db:5432/scrob   # ← match password above
      SECRET_KEY: changeme               # ← generate with: openssl rand -hex 32
      TZ: UTC
    volumes:
      - scrob_data:/app/backend/data

volumes:
  db_data:
  scrob_data:
```

3. Start:

```bash
docker compose up -d
```

### Omnibus (single container)

The omnibus image bundles PostgreSQL inside the container - no separate database service needed. It's the simplest way to get started, especially on platforms like Unraid or Portainer where managing multiple containers is cumbersome.

> **Image tags:** `bellamy/scrob:latest-omnibus` / `ghcr.io/ellite/scrob:latest-omnibus`

1. Download the omnibus compose file:

```bash
curl -o docker-compose.yml https://raw.githubusercontent.com/ellite/scrob/main/docker-compose.omnibus.yml
```

2. Edit it and set your `SECRET_KEY`:

```yaml
SECRET_KEY: changeme   # ← generate with: openssl rand -hex 32
```

3. Start:

```bash
docker compose up -d
```

That's it - no database container, no `DATABASE_URL` to configure. PostgreSQL is initialised automatically on first run and persisted in the `scrob_db` volume.

**Switching to an external database later:** set `DATABASE_URL` in the environment and the embedded PostgreSQL will be skipped entirely. The omnibus image behaves identically to the standard image when `DATABASE_URL` is provided.

> **Note:** The embedded PostgreSQL major version is pinned by the image (currently PostgreSQL 17, from Alpine's `postgresql17` package). Major version upgrades of the bundled database require a manual data migration. If you anticipate needing to control the database version independently, use the standard two-container setup instead.

### Docker Run

**Standard image** (requires a separate PostgreSQL container):

```bash
# Create a dedicated network
docker network create scrob-net

# Start the database
docker run -d \
  --name scrob-db \
  --network scrob-net \
  --restart unless-stopped \
  -e POSTGRES_USER=scrob \
  -e POSTGRES_PASSWORD=changeme \
  -e POSTGRES_DB=scrob \
  -v scrob_db:/var/lib/postgresql/data \
  postgres:16-alpine

# Start Scrob
docker run -d \
  --name scrob \
  --network scrob-net \
  --restart unless-stopped \
  -p 7330:7330 \
  -e DATABASE_URL="postgresql+asyncpg://scrob:changeme@scrob-db:5432/scrob" \
  -e SECRET_KEY="$(openssl rand -hex 32)" \
  -e TZ=UTC \
  -v scrob_data:/app/backend/data \
  bellamy/scrob:latest
```

**Omnibus image** (PostgreSQL included - no separate container needed):

```bash
docker run -d \
  --name scrob \
  --restart unless-stopped \
  -p 7330:7330 \
  -e SECRET_KEY="$(openssl rand -hex 32)" \
  -e TZ=UTC \
  -v scrob_data:/app/backend/data \
  -v scrob_db:/app/postgres/data \
  bellamy/scrob:latest-omnibus
```

### First Setup

1. Open `http://localhost:7330` and create your account.
2. Go to **Settings → General** to add your TMDB Read Access Token, then open **Connections → Media Players** to connect Jellyfin, Plex, Emby, Nuvio, or Stremio.
3. Select which libraries and synchronization directions to enable, then trigger your first sync.

For Nuvio, sign in and select one of the returned profiles. For Stremio, select **Connect Stremio**, then authorize the generated Link code or QR code in your Stremio account. See [Nuvio Cloud Synchronization](#nuvio-cloud-synchronization) and [Stremio Synchronization](#stremio-synchronization) for provider-specific behavior and limitations.

### Updating

```bash
docker compose pull && docker compose up -d
```

Database migrations run automatically on startup, including a repair for a missing Next Up collection-hiding setting - no manual steps required.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | - | **Required.** JWT signing key. Generate with `openssl rand -hex 32`. |
| `DATABASE_URL` | - | **Required** (standard image). PostgreSQL connection string (`postgresql+asyncpg://...`). Optional on the omnibus image - if omitted, the embedded database is used. |
| `ENABLE_REGISTRATIONS` | `false` | Allow new users to register. The first user can always register regardless of this setting. |
| `REGISTRATION_MAX_ALLOWED_USERS` | `0` | Maximum number of registered users. `0` = unlimited. |
| `SESSION_REMEMBER_DAYS` | `30` | How long a login lasts when **Stay logged in** is ticked on the login page, for password and SSO logins. Without it a login lasts 7 days. |
| `WEB_PUSH_CONTACT` | `mailto:scrob@localhost` | Contact URI for the server operator included with web push requests; set it to a valid `mailto:` address or HTTPS origin. |
| `LIST_IMPORT_MAX_ITEMS` | `10000` | Maximum number of items imported from a TMDB, TVDB, IMDb or MDBList list. Imports run in the background; a list longer than this is cut off and the import dialog says so. |
| `TZ` | `UTC` | Container timezone (e.g. `Europe/Lisbon`). |
| `PUID` | `1000` | User ID to run the process as. |
| `PGID` | `1000` | Group ID to run the process as. |
| `BACKEND_PORT` | `7331` | Internal port the backend binds to. Override only if `7331` conflicts on bare metal. |
| `LOG_LEVEL` | `INFO` | Log verbosity: `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. Setting `WARNING` or higher hides the per-request access log entirely. |
| `ACCESS_LOG_EXCLUDE` | webhooks and polled endpoints | Comma-separated path prefixes whose successful requests (status below 400) are not access-logged. Failed requests are always logged. Defaults to `/webhooks/,/auth/me,/auth/settings,/auth/session/renew,/sync/status,/history/now-playing,/admin/requests/pending-count`. Set it to an empty value to log every request. |
| `OIDC_ENABLED` | `false` | Enable OIDC login. |
| `OIDC_DISCOVERY_URL` | - | OpenID discovery document URL. When set, Scrob validates `id_token` signatures (JWKS), issuer, audience, and nonce. |
| `OIDC_DISABLE_PASSWORD_LOGIN` | `false` | Enforce OIDC-only login (disables username/password). |

#### Reducing log noise

By default Scrob does not log the successful webhook calls (media servers post on every playback progress tick) or the endpoints the web UI polls. To go further:

```yaml
environment:
  LOG_LEVEL: WARNING                                   # no per-request lines at all
  # ACCESS_LOG_EXCLUDE: "/webhooks/,/history/"         # or choose your own noisy prefixes
  # ACCESS_LOG_EXCLUDE: ""                             # or log every request again
```

See `docker-compose.yaml` for the full list of OIDC variables and other variables.

### Docker secrets

Any setting can be read from a file instead of an environment variable by adding the `_FILE` suffix to its name, which is how Docker Compose secrets are mounted under `/run/secrets`. This works for every variable in the table above, including `SECRET_KEY`, `POSTGRES_PASSWORD`, `SMTP_PASSWORD` and `OIDC_CLIENT_SECRET`. If both `NAME` and `NAME_FILE` are set, `NAME` wins. A trailing newline in the file is ignored, and Scrob refuses to start if a `_FILE` path cannot be read.

```yaml
services:
  scrob:
    environment:
      SECRET_KEY_FILE: /run/secrets/scrob_secret_key
      POSTGRES_PASSWORD_FILE: /run/secrets/scrob_db_password
    secrets:
      - scrob_secret_key
      - scrob_db_password

secrets:
  scrob_secret_key:
    file: ./secrets/scrob_secret_key.txt
  scrob_db_password:
    file: ./secrets/scrob_db_password.txt
```

### Reverse proxy

Scrob listens on port `7330`. Place a reverse proxy (Caddy, Nginx, Traefik) in front for HTTPS - required for the PWA install prompt on non-localhost addresses.

```
# Caddyfile
scrob.yourdomain.com {
    reverse_proxy localhost:7330
}
```

### External PostgreSQL

Remove the `scrob-db` service and set `DATABASE_URL` to your existing instance:

```yaml
DATABASE_URL: postgresql+asyncpg://user:password@your-db-host:5432/scrob
```

### TheTVDB metadata

TMDB covers the great majority of titles. A **TheTVDB** key is optional and only affects TVDB-specific paths:

- shows and episodes that exist on TheTVDB but not on TMDB;
- alternate episode orderings from TheTVDB - DVD, absolute (common for anime), alternate, regional - plus TVDB season metadata, selectable per show under **Episode order** (TMDB episode groups work without a key);
- matching otherwise-unmatched local episodes through TheTVDB.

With no key configured, all of the above fall back to TMDB-only behaviour; nothing else is affected.

**Which credential to get.** TheTVDB v4 has two key types:

| Type | Where | Auth | Notes |
|---|---|---|---|
| Free **project** key | [thetvdb.com/api-information](https://thetvdb.com/api-information) | API key only | Free for projects under the revenue threshold in TheTVDB's terms. Requires attribution — Scrob displays a "Metadata provided by TheTVDB" link on every TVDB-sourced page and in **About**. |
| **Subscriber-supported** key | TheTVDB dashboard | API key **+ subscriber PIN** | Enter both the key and the PIN in Scrob. |

Configure it per-user in **Settings → General → TVDB API Key** (with the **Subscriber PIN** field for a subscriber key), or server-wide in **Admin → Settings → TVDB** as a fallback for all users. Use **Test key** to verify the pair before saving.

**Rotation / revocation.** Scrob caches the TheTVDB login token in memory for up to 29 days per key. After changing or removing the key or PIN in settings, the new credential takes effect on the next lookup; a stale token for the old credential is discarded on restart.

### RPDB rating posters

To enable [RatingPosterDB](https://ratingposterdb.com/) posters, enter your RPDB API key in **Settings → General → RPDB API Key**, test it, and save. This is a personal display preference: it applies only to your browsing, including when viewing another user's public profile or list. Clear the key and save to return to the original artwork.

Choose poster styles and rating sources in the [RPDB manager](https://manager.ratingposterdb.com/); available customizations depend on your RPDB plan. Scrob uses RPDB's account-default posters and falls back to the original artwork when an RPDB image cannot load. Movie and show portraits, including parent-show portraits in history and Next Up, can use RPDB. Episode stills, season-specific artwork, backdrops, people and collection artwork stay unchanged.

Rating posters are fetched server-side through the same image proxy as TMDB and TheTVDB artwork, so your key stays on the server and is never placed in the page. It is not written into shared media metadata, and data exports include it only when you explicitly select **API Keys**. Existing metadata and the server's image cache are unchanged.

## ARVIO Cloud Synchronization

Scrob supports pull synchronization from **ARVIO Cloud** (`https://auth.arvio.tv/.netlify/functions`), importing watched movies, watched episodes, and continue watching playback progress per profile.

### Connect ARVIO

1. Go to **Connections → Media Players** and select **ARVIO**.
2. Sign in with your ARVIO Cloud email and password (or enter an existing ARVIO refresh token directly).
3. Select the ARVIO profile to synchronize.

### Configuration

| Variable | Default | Description |
|---|---|---|
| `ARVIO_APP_ANON_KEY` | *(Official embedded key)* | Public anon API key for `auth.arvio.tv`. The official key is embedded by default. |

### CI Key Verification Guardrail

The GitHub Actions workflow (`.github/workflows/docker-x64.yml`) automatically validates the embedded `ARVIO_APP_ANON_KEY` against `auth.arvio.tv` during every container build, ensuring builds fail immediately with a GitHub workflow error if the public key is ever rotated.

## Nuvio Cloud Synchronization

Scrob connects to the [Nuvio public Cloud API](https://nuvio.tv/docs) at `https://api.nuvio.tv` by default and also supports self-hosted Nuvio backends. A TMDB Read Access Token must be configured in Scrob so Nuvio content identifiers can be matched to movies and shows.

### Connect Nuvio

1. Open **Connections → Media Players** and select **Add Connection**.
2. Choose **Nuvio**, then enter a connection name, your Nuvio email, and your Nuvio password. To use a self-hosted backend, replace the default Cloud API URL with its Supabase project URL.
3. Select **Test** to authenticate and load the profiles attached to the account.
4. Select the Nuvio profile to synchronize, choose the pull and push options, then select **Add**.

Scrob exchanges the email and password for a refresh token. The password is never persisted. Refresh-token rotation is handled automatically during connection checks and synchronization.

Each connection targets one Nuvio profile. Add another connection if you need to synchronize another profile from the same account.

### Self-hosted Backends

Set `NUVIO_APP_ANON_KEY` to the anon/public key for your self-hosted Nuvio Supabase project, then enter that project's URL in the editable **Cloud API URL** field when adding the connection. If the variable is unset, Scrob continues to use the official Nuvio publishable key.

### Synchronization Directions

| Direction | Setting | Behavior |
|---|---|---|
| Nuvio → Scrob | **Collection status** | Imports the profile's library movies and series. |
| Nuvio → Scrob | **Watched status** | Imports watched movies and episodes with their latest watch timestamps. |
| Nuvio → Scrob | **Playback progress** | Imports position and duration into Continue Watching. |
| Scrob → Nuvio | **Collection status** | Adds or removes library membership while preserving unrelated Nuvio items. |
| Scrob → Nuvio | **Watched status** | Pushes watched and unwatched changes made in Scrob or imported from another connected provider. |
| Scrob → Nuvio | **Playback progress** | Pushes current playback positions into Nuvio's Continue Watching state as non-destructive upserts. |

**Sync now** runs an inbound synchronization using the enabled Nuvio → Scrob settings. **Push** sends the enabled collection, watched-history, and playback-progress data from Scrob to Nuvio. Pushes use merge semantics and preserve unrelated remote items.

Ratings are not synchronized with Nuvio.

### Scheduling and Limitations

**Auto Pull** and **Auto Push** can run independently every 15 minutes, 30 minutes, 1 hour, 3 hours, 6 hours, 12 hours, 24 hours, or 48 hours. Nuvio synchronization is polling-based; Nuvio does not use the media-server webhook URLs documented below.

For Plex, Jellyfin, Emby and Nuvio, an Auto Push only sends what changed since the previous push: ratings and watched status the server already received with the same value are skipped, and items that were not found on the server are not searched for again for 24 hours. The **Push** button always reconciles everything, and Auto Push does the same once a week, so a value edited directly on the server is put back within a week at most.

Inbound Nuvio identifiers are normalized to TMDB for Scrob's internal matching. Before an outbound push, Scrob resolves those TMDB identifiers to Nuvio-compatible bare IMDb identifiers (`tt...`) and caches the mapping. Unsupported identifiers are skipped rather than attached to the wrong title.

## Trakt Synchronization

Trakt now requires a **Trakt VIP** subscription to create a new API application (the client ID/secret used below) - a restriction Trakt introduced on their end, not a Scrob limitation. There are two ways to get your Trakt data into Scrob depending on whether you have VIP:

| | Requires VIP | Imports | Pushes Scrob → Trakt |
|---|---|---|---|
| **OAuth connection** | Yes (to create the API app) | Watched history, ratings, lists - kept in sync automatically | Yes - watched status, ratings, collection, lists, live "now watching" |
| **Export import** | No | Watched history, ratings (including per-episode), lists - one-time snapshot per upload | No - pull only |

### OAuth connection (VIP)

1. Go to [trakt.tv/oauth/applications/new](https://trakt.tv/oauth/applications/new) and create an application to get a Client ID and Client Secret.
2. Open **Connections → Media Trackers → Trakt**, paste them in, and select **Connect Trakt**.
3. Enter the code shown at the provided URL to authorize, on trakt.tv.
4. Choose what to import under **Trakt → Scrob**, then select **Pull** (incremental) or **Full resync**.
5. Enable the desired **Scrob → Trakt** options to push watched status, ratings, collection, lists, or live scrobbling back to Trakt.

### Export import (no VIP required)

1. On trakt.tv, go to **Settings → Data** and select **Export now** to download your export zip.
2. In Scrob, open **Connections → Import**, select the **Trakt** tab, then drop the zip on the upload box (or click it to browse).
3. Choose what to import - Watched History, Ratings (including per-episode), and/or Lists, all preselected by default - then confirm. This is a one-shot, per-upload choice, independent of the **Trakt → Scrob** preferences used by the OAuth pull.

Re-uploading a newer export is safe to do any time you want to catch up on new activity - imported watch plays and ratings are deduplicated, so nothing is imported twice.

**Auto Pull** and **Auto Push** apply only to the OAuth connection and can run independently every 15 minutes, 30 minutes, 1 hour, 3 hours, 6 hours, 12 hours, 24 hours, or 48 hours.

## Yamtrack / Floppy Import

Scrob can import a one-time CSV export from [Yamtrack](https://github.com/FuzzyGrim/Yamtrack) or its fork [Floppy](https://github.com/dannyvfilms/Floppy).

1. Export your data from Yamtrack or Floppy (their respective **Export** page).
2. In Scrob, open **Connections → Import**, select the **Yamtrack** tab, then drop the `.csv` file on the upload box.
3. Choose what to import - watched history, ratings, and comments are always available. Collection and lists are only populated by a **Floppy** export; a vanilla Yamtrack export doesn't include them, so those options add nothing.

This is a pull-only, one-shot import, like the Trakt export path above - there's no ongoing sync or connection left behind afterward. Re-uploading a newer export is safe; imported items are deduplicated. Requires a TMDB Read Access Token configured in Scrob.

## Stremio Synchronization

Scrob uses Stremio's account datastore API at `https://api.strem.io`, the official Link flow at `https://link.stremio.com`, and Cinemeta episode metadata. Configure a TMDB Read Access Token in Scrob before synchronizing so Stremio IMDb identifiers can be mapped to Scrob media.

### Connect Stremio

1. Open **Connections → Media Players** and select **Add Connection**.
2. Choose **Stremio**, enter a connection name, and select **Connect Stremio**.
3. Open the generated authorization link or scan its QR code, then approve the connection in Stremio.
4. Return to Scrob. The page detects the authorization and creates the connection automatically.

Scrob never asks for or stores your Stremio password. The Link flow returns an account authorization key, which is stored server-side and redacted from frontend API responses. Deleting the connection logs out that Stremio session. Each Scrob user can have one Stremio connection.

Authorization links expire in the Scrob interface after 10 minutes. Select **Connect Stremio** again to generate a fresh code.

### Stremio Synchronization Directions

| Direction | Setting | Behavior |
|---|---|---|
| Stremio → Scrob | **Collection status** | Imports active Stremio library movies and series. |
| Stremio → Scrob | **Watched status** | Imports watched movies and episodes. Series episode state is decoded from Stremio's watched bitfield using Cinemeta episode order. |
| Stremio → Scrob | **Playback progress** | Imports the current movie or episode position and duration into Continue Watching. |
| Scrob → Stremio | **Collection status** | Adds local collection items and removes only items previously pushed by this Scrob connection. Items created directly in Stremio are preserved. |
| Scrob → Stremio | **Watched status** | Merges movie and episode watched state into the existing Stremio record. |
| Scrob → Stremio | **Playback progress** | Merges the current playback position, duration, and episode identifier into Stremio. |

**Sync now** performs an inbound pull. The first pull reads the complete Stremio library; later pulls use Stremio modification metadata with a five-minute overlap window. **Push** sends the complete set of enabled outbound data. Changes imported from another provider are also forwarded to Stremio when the corresponding outbound option is enabled.

Outbound writes first fetch the current Stremio record and preserve unknown fields, addon metadata, and unrelated remote items. No-op records are skipped. Ratings and Stremio addons are not synchronized.

### Scheduling, Full Resync, and Limitations

**Auto Pull** and **Auto Push** use separate schedules and can run every 15 minutes, 30 minutes, 1 hour, 3 hours, 6 hours, 12 hours, 24 hours, or 48 hours.

Use **Full resync** when the incremental cursor must be rebuilt. It reads the complete Stremio library and reconciles only collection sources owned by that Stremio connection; collection entries still backed by Jellyfin, Plex, Emby, Nuvio, or another source remain in Scrob.

Stremio exposes a current watched state rather than Scrob's complete per-play history. For series, Stremio stores a watched-episode bitfield and one `lastWatched` timestamp for the item, so repeated episode plays and their individual timestamps cannot be reconstructed exactly. Playback progress represents one current movie or episode per library item.

## Simkl Synchronization

1. Open **Connections → Media Trackers → Simkl** and select **Connect Simkl**. There is no app to register or Client ID to enter.
2. Go to the shown URL and enter the displayed PIN to authorize, on simkl.com.
3. Choose what to import under **Simkl → Scrob**, then select **Pull**.
4. Enable the desired **Scrob → Simkl** options to push watched status, ratings, or live scrobbling back to Simkl.

Scrob signs in with Simkl's AUTH V2 device flow through its own Simkl app, and refreshes the short-lived tokens automatically in the background. Connections made earlier through Simkl's retiring AUTH V1 keep working until Simkl switches it off (expected around April 2027); disconnect and connect again to move to V2.

| Direction | Setting | Behavior |
|---|---|---|
| Simkl → Scrob | **Watched history** | Imports watched movies and episodes. |
| Simkl → Scrob | **Ratings** | Imports ratings. |
| Simkl → Scrob | **Lists / Watchlist** | Syncs "plan to watch" items into the [Watchlist](#watchlist): new ones are added, ones removed on Simkl are removed. |
| Simkl → Scrob | **Dropped shows** | Marks shows you dropped on Simkl as dropped in Scrob. Only shows Scrob already knows are marked, and a show un-dropped on Simkl is not un-dropped in Scrob. Off by default. |
| Scrob → Simkl | **Watched status** | Pushes watched and unwatched changes made in Scrob or imported from another connected provider. |
| Scrob → Simkl | **Ratings** | Pushes rating changes. |
| Scrob → Simkl | **Dropped shows** | Moves shows you drop in Scrob to Simkl's Dropped list, and the manual **Push** or **Auto Push** adds any that are missing. Un-dropping in Scrob moves a show that is still in Simkl's Dropped list to **Completed** (ended and fully watched), **Watching** (some episodes watched) or **On Hold** (nothing watched). A show you have since moved to another list on Simkl is left alone. Off by default. |
| Scrob → Simkl | **Live scrobbling** | Pushes playback start/stop events from webhooks and manual scrobble sessions in real time. |

The manual **Push** action sends the complete enabled watched-history and ratings snapshot, in batches of 50 items per request. Collection membership and the Simkl watchlist are not pushed back to Simkl.

**Auto Pull** and **Auto Push** can run independently every 15 minutes, 30 minutes, 1 hour, 3 hours, 6 hours, 12 hours, 24 hours, or 48 hours.

## MDBList Synchronization

1. Open **Connections → Media Trackers → MDBList**.
2. Copy the API key from [MDBList Preferences](https://mdblist.com/preferences), paste it into Scrob, and select **Save Changes**.
3. Choose the data to import under **MDBList → Scrob**, then select **Pull**. MDBList pulls run only when this button is selected.
4. To send changes back, enable the required **Scrob → MDBList** options. Watched-state and rating edits are pushed as they happen; edits to the [Watchlist](#watchlist) are pushed to the MDBList watchlist.

The manual **Push** action sends the complete enabled watched or ratings snapshot and reconciles the watchlist. MDBList pagination follows `next_cursor` and requests the documented maximum of 1,000 items per page.

**Auto Pull** and **Auto Push** can run independently every 15 minutes, 30 minutes, 1 hour, 3 hours, 6 hours, 12 hours, 24 hours, or 48 hours.

## Watchlist

Every user has one in-app **Watchlist**, separate from **Lists**. Plex, Trakt, MDBList and Simkl all sync their watchlist with it, instead of each filling a list of its own, so Scrob works as the hub between them:

- A title added on one service lands on the Watchlist once, and goes out to every other service with watchlist push enabled on its next sync.
- A title removed on a service is removed from the Watchlist, and then from the other services with push enabled.
- A title added or removed in Scrob is pushed to those services right away.

Each service remembers what its watchlist looked like after its last sync, so it can tell a removal from a title that was never there. A service that only pulls (Simkl, or any service with push off) adds and removes only what changed on that service, and never removes titles that came from somewhere else. A sync that would remove more than half of a watchlist of 10 or more titles is skipped as a probably broken fetch.

| Service | Pull setting | Push setting |
|---|---|---|
| Plex | **Watchlist** under the connection's import options | **Watchlist** under its push options |
| Trakt | **Lists** | **Lists** |
| MDBList | **Watchlist** | **Watchlist** |
| Simkl | **Lists / Watchlist** | none (Simkl has no watchlist push) |

Only whole movies and shows take part in service sync. Seasons and episodes stay in Scrob, where you can also order your watchlist.

API clients use `/api/proxy/watchlist` and its `/items` and `/order` endpoints.

On upgrade, the former Lists Watchlist is merged into the in-app watchlist and removed from Lists. Existing movies, shows, seasons, episodes and list order are preserved; people entries are not transferred. Service baselines reset so the first sync is additive.
Back up the database before upgrading; this consolidation migration cannot be downgraded.

## Webhooks (Real-time Scrobbling)

Webhooks update your watch history and Continue Watching in real time. Each user's webhook URL is shown in **Connections** next to the relevant integration.

```
# Jellyfin, Plex, Emby - connection_id is shown in Connections next to each server
https://your-scrob-url/api/proxy/webhooks/{jellyfin|plex|emby}/{connection_id}?api_key=YOUR_API_KEY

# Kodi - no connection, just the API key
https://your-scrob-url/api/proxy/webhooks/kodi?api_key=YOUR_API_KEY
```

### Jellyfin

1. In Jellyfin, go to **Dashboard → Plugins → Catalogue**, install **Webhook**, then restart.
2. Go to **Dashboard → Plugins → Webhook → Add Generic Destination**.
3. Paste your Scrob Jellyfin webhook URL.
4. Enable notification types: `Playback Start`, `Playback Progress`, `Playback Stop`, `User Data Saved` (this is what fires when you manually mark something watched/unwatched - the plugin has no separate "Mark Played" event), `Item Added`, and `Item Deleted` (keeps your Scrob collection in sync with your library without waiting for playback or a full resync).
5. Enable item types: `Movies` and `Episodes`.
6. **Leave the Template field blank** and check **"Send all properties (ignore templates)"**.

> Do not use a custom template - Jellyfin's template engine produces invalid JSON. "Send all properties" sends a well-formed payload that Scrob parses correctly.

### Plex

Plex webhooks require a **Plex Pass** subscription.

1. Go to [plex.tv/account](https://www.plex.tv/account/) → **Webhooks → Add Webhook**.
2. Paste your Scrob Plex webhook URL.
3. In Scrob → Connections, enter your **Plex username** so events are attributed to the right account.

#### Playback progress to Plex

Turn on **Scrob → Plex → Playback progress** on a Plex connection to send Scrob's Continue Watching to Plex, so a movie or episode you stopped part way on another player (Kodi, Jellyfin, Emby, or an app using Scrob's player webhook) shows as in progress in Plex and resumes there.

- **Push** and **Auto Push** write every resume point to Plex, looking titles up in the Plex libraries when Scrob hasn't seen them on that server yet. Auto Push skips positions it already sent.
- A stop from a player other than Plex is sent right away, without waiting for Auto Push, for titles Scrob has already seen on that Plex server. Others follow on the next push.
- Scrob never moves Plex backwards: a title Plex played more recently than Scrob recorded its position is left alone.

Like the other Plex pushes, this uses the connection's token, so it sets the resume point of the Plex account that token belongs to.

### Emby

1. In Emby, go to **Dashboard → Notifications → Add Notification → Webhook**.
2. Paste your Scrob Emby webhook URL.
3. Enable events: `Playback Start`, `Playback Stop`, `Item Added`, `Item Deleted`.

> Emby's webhook plugin has no separate "playback progress" event, so the Now Playing bar's live progress instead comes from Scrob polling Emby's own Sessions API in the background - no extra configuration needed.

### Kodi

Kodi scrobbling uses the **[scrob-kodi](https://github.com/ellite/scrob-kodi)** add-on - no manual webhook configuration needed.

1. Install the **scrob-kodi** add-on from the [scrob-kodi repository](https://github.com/ellite/scrob-kodi).
2. In the add-on settings, enter your Scrob URL, then either:
   - **Authorize with Scrob** (recommended) - the add-on shows a short code; open `your-scrob-url/link` in a browser, sign in, and approve. This works with 2FA accounts, never exposes your password, and the device can be revoked on its own from **Connections → Connected Apps**.
   - or paste your **API key** (found in **Connections → API Key**) - still fully supported, and the only option if your Scrob instance predates device linking.
3. The add-on will automatically send playback events to Scrob as you watch.

The `POST /api/proxy/webhooks/kodi` endpoint (and the `kodi/history`, `kodi/ratings`, `kodi/rating` helpers the add-on uses for library sync) accept either an `Authorization: Bearer` device token or the `?api_key=` query parameter.

## OIDC / Single Sign-On

Scrob supports any standards-compliant OpenID Connect provider (Authelia, Authentik, Keycloak, Google, etc.). Login flow is authorization-code with PKCE; when discovery is configured the `id_token` is signature-verified (JWKS) and identity is bound on the IdP's stable `(issuer, sub)` pair so a changed email never breaks the account.

### Prerequisites

- Register Scrob as a client at your IdP with redirect URI `https://scrob.yourdomain.com/oidc-callback`.

### Minimal config

Add these to the `environment:` section of the `scrob` service in your `docker-compose.yaml` (or `docker-compose.yml` for the omnibus image), or to your `.env` file if you run from source — same place as `DATABASE_URL`, `SECRET_KEY`, and the SMTP vars.

```yaml
OIDC_ENABLED: "true"
OIDC_PROVIDER_NAME: "Authentik"
OIDC_CLIENT_ID: "scrob"
OIDC_CLIENT_SECRET: "your-secret"
OIDC_AUTH_URL: "https://auth.yourdomain.com/application/o/authorize/"
OIDC_TOKEN_URL: "https://auth.yourdomain.com/application/o/token/"
OIDC_USERINFO_URL: "https://auth.yourdomain.com/application/o/userinfo/"
OIDC_REDIRECT_URL: "https://scrob.yourdomain.com/oidc-callback"
# Recommended — enables id_token signature verification and (issuer, sub) binding:
OIDC_DISCOVERY_URL: "https://auth.yourdomain.com/application/o/scrob/.well-known/openid-configuration"
# Optional — enables RP-initiated SSO logout (populated from discovery when unset):
# OIDC_LOGOUT_URL: "https://auth.yourdomain.com/application/o/scrob/end-session/"
# OIDC_SCOPES: "openid email profile"     # default shown
# OIDC_IDENTIFIER_FIELD: "email"          # userinfo field used only in compat mode
# OIDC_ISSUER / OIDC_JWKS_URL             # explicit fallbacks when discovery isn't available
OIDC_AUTO_CREATE_USERS: "true"
# OIDC_DISABLE_PASSWORD_LOGIN: "true"  # uncomment to enforce SSO-only
```

### What users see

- The login page shows a **Login with {OIDC_PROVIDER_NAME}** button. If `OIDC_DISABLE_PASSWORD_LOGIN=true`, the password form is hidden and the registration link is removed.
- First SSO login creates a Scrob account automatically unless `OIDC_AUTO_CREATE_USERS=false`. In that case only pre-existing accounts (matched by verified email) can sign in via SSO.
- Settings → Security shows the linked SSO provider and offers an **Unlink** button. Unlink is refused when it would lock the user out (no password set, SSO-only mode on, and the identity is the only one).

### MFA, logout, and account linking

- SSO uses the IdP's MFA (number-matching push, passkey, TOTP, etc.). Scrob's own TOTP only runs on password logins.
- If `OIDC_LOGOUT_URL` is set (or `end_session_endpoint` is present in your discovery document), logging out of Scrob also ends the IdP session. Otherwise Scrob just clears its own cookie — leave it unset for providers that don't offer RP-initiated logout (e.g. Google).
- Existing local accounts with the same **verified** email as the SSO user are linked automatically on first SSO login - the account, library, and TOTP all stay. Scrob never links to an account whose IdP marks `email_verified: false`.

### Notes

- Setting `OIDC_DISCOVERY_URL` (or both `OIDC_ISSUER` and `OIDC_JWKS_URL`) enables `id_token` signature verification and `(issuer, sub)` identity binding. Without them, Scrob matches users by the `OIDC_IDENTIFIER_FIELD` userinfo claim and logs a warning on first login.
- The first account created on an empty Scrob instance becomes admin, whether that happens via local registration or SSO. Group and role claims from the IdP are ignored.

## Email Validation & SMTP

Scrob can require new users to verify their email address before logging in. Providing SMTP settings also enables the **forgot password** link on the login page and lets signed-in users change their account email from **Profile** settings after confirming the new address.

```yaml
REQUIRE_EMAIL_VALIDATION: "true"
SERVER_URL: "https://scrob.yourdomain.com"
SMTP_ADDRESS: "smtp.gmail.com"
SMTP_PORT: "587"
SMTP_ENCRYPTION: "tls"
SMTP_USERNAME: "myemail@gmail.com"
SMTP_PASSWORD: "your-app-password"
FROM_EMAIL: "myemail@gmail.com"
```

| Variable | Default | Description |
|---|---|---|
| `REQUIRE_EMAIL_VALIDATION` | `false` | Require new users to verify their email before logging in. |
| `SERVER_URL` | - | Public URL of your Scrob instance, used to build the validation link in emails. |
| `SMTP_ADDRESS` | - | SMTP server hostname. |
| `SMTP_PORT` | `587` | SMTP server port. |
| `SMTP_ENCRYPTION` | `tls` | Encryption method - `tls` or `ssl`. |
| `SMTP_USERNAME` | - | SMTP login username. |
| `SMTP_PASSWORD` | - | SMTP login password (use an app password if using Gmail). |
| `FROM_EMAIL` | - | Address emails are sent from. |

## Contributing

Contributions are welcome - whether it's a bug report, a feature request, or a pull request.

- **Issues**: Open an issue for bugs, questions, or feature ideas.
- **Pull Requests**: Fork the repo, create a branch, and submit a PR. Please follow the existing code style (Astro components for UI, FastAPI for backend) and make sure all browser-initiated API calls go through `/api/proxy/`.

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/) - `feat:`, `fix:`, `chore:` - as GitHub releases and their changelogs are generated automatically from them. In-app release announcements are separate: they are written to the `release_announcements` table and delivered by a database migration.

For feature and bug-fix contributions, update this README with the user-visible change. Before implementation, ask whether the user wants an in-app release announcement; only add one when approved, using a new migration that creates the announcement and notifications.

## Contributors

<a href="https://github.com/ellite/scrob/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=ellite/scrob" />
</a>

## Development

<details>
<summary>View instructions</summary>

### Requirements

- Python 3.12+, [uv](https://docs.astral.sh/uv/)
- Node.js 22+
- PostgreSQL 16 (via Docker is easiest)

### Setup

```bash
git clone https://github.com/ellite/scrob.git
cd scrob

# Start a local database
docker compose -f docker-compose-test-db.yaml up -d

# Copy and fill in the environment file
cp .env.example .env
# Edit .env - set POSTGRES_* and SECRET_KEY at minimum
```

### Backend

```bash
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn main:app --reload --port 7331
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

The frontend dev server starts on `http://localhost:4321` and proxies API calls to the backend on `7331`.

### UI text and translations

User-facing text lives in message catalogs in `frontend/messages/`, compiled by [Paraglide JS](https://inlang.com/m/gerre34r/library-inlang-paraglideJs). New text goes into `en.json`; the other catalogs hold its translations, and a string missing from one shows in English.

1. Add a key to `frontend/messages/en.json`, prefixed with the page or area (`history_empty`). Reuse a `common_*` key when one fits.
2. Call it in frontmatter or in a `<script>`: `import { m } from "../paraglide/messages.js"`, then `m.history_empty()`, or `m.episodes_left({ count })` with parameters. A key that doesn't exist fails `npm run build`.
3. Format dates and numbers with the helpers in `frontend/src/lib/format.ts` (`formatDate`, `formatNumber`, ...) rather than `toLocaleString()`, so they follow the UI language and the viewer's region.

In VS Code, the [Sherlock](https://marketplace.visualstudio.com/items?itemName=inlang.vs-code-extension) extension shows each message's English text next to its `m.*()` call, and extracts selected text into a new key.

Plurals use the variant format (see `episodes_left` in `en.json`), with a `=*` catch-all. A message rendered with `set:html` may contain markup: pass every interpolated value through `escapeHtml` from `format.ts`.

#### Adding a language

1. Add its code to `locales` in `frontend/project.inlang/settings.json`, for example `["en", "fr", "de"]`. A regional variant is a tag such as `pt-PT` (European Portuguese, shipped); the file is then `pt-PT.json`.
2. Create `frontend/messages/<code>.json` (copy `en.json` as a starting point) and translate the values. A key left out shows in English, so a partial translation works.
3. Rebuild the frontend (restart the dev server if it is running).

The language shows up in the pickers (Settings and the signed-out pages) on its own: English comes first, the rest follow in order of language code, and each is labelled in its own language ("Deutsch", "Français"), generated from the browser's built-in language data. The backend needs no change: it only checks that a saved code looks like a language code, and a code that isn't shipped falls back to English. English is the default, so a user only sees another language after picking it.

</details>

## License

Scrob is licensed under the [GNU General Public License v3.0](LICENSE.md).

You are free to use, modify, and distribute Scrob, provided that any derivative works are also released under the GPLv3.

## Links

- The author: [henrique.pt](https://henrique.pt)
- Scrob Landingpage: [scrob.app](https://scrob.app)
- Join the conversation: [Discord Server](https://discord.gg/anex9GUrPW)
