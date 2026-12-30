// Scrob — Service Worker
// Strategy:
//   - Static assets (JS/CSS/fonts/icons): NetworkFirst, cached for offline fallback
//   - TMDB / Proxy images (posters, backdrops, rating posters): bypass service worker (native HTTP cache)
//   - /api/proxy/*: NetworkOnly — library data must always be fresh
//   - Navigation (HTML pages): NetworkFirst, offline fallback if all fail

const SHELL_CACHE  = 'scrob-shell-v2';

// ── Install ───────────────────────────────────────────────────────────────────
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then(c => c.add('/offline.html'))
  );
  self.skipWaiting();
});

// ── Activate — prune old caches ───────────────────────────────────────────────
self.addEventListener('activate', (event) => {
  const keep = [SHELL_CACHE];
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => !keep.includes(k)).map(k => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

function pushActionConfig(type) {
  switch (type) {
    case 'sequel_prompt':
      return { endpoint: 'sequel', add: 'sequel_add', dismiss: 'sequel_dismiss' };
    case 'friend_request':
      return { endpoint: 'friend-request', add: 'friend_accept', dismiss: 'friend_decline' };
    case 'friend_rewatch':
      return { endpoint: 'recommendation', add: 'recommendation_accept', dismiss: 'recommendation_decline' };
    default:
      return null;
  }
}

self.addEventListener('push', (event) => {
  let body = 'You have a new notification.';
  let actionPayload = null;
  let actionConfig = null;
  if (event.data) {
    try {
      const payload = event.data.json();
      if (typeof payload.body === 'string') body = payload.body;
      const config = pushActionConfig(payload.type);
      if (config && Number.isSafeInteger(payload.notification_id)
          && payload.notification_id > 0 && typeof payload.add_label === 'string'
          && typeof payload.dismiss_label === 'string') {
        actionPayload = payload;
        actionConfig = config;
      }
    } catch (error) {
      console.error('[SW] Invalid push payload', error);
    }
  }
  const options = {
    body,
    icon: '/web-app-manifest-192x192.png',
    badge: '/web-app-manifest-192x192.png',
  };
  if (actionPayload) {
    options.data = { type: actionPayload.type, notificationId: actionPayload.notification_id };
    options.actions = [
      { action: actionConfig.add, title: actionPayload.add_label },
      { action: actionConfig.dismiss, title: actionPayload.dismiss_label },
    ];
  }
  event.waitUntil(self.registration.showNotification('Scrob', options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const data = event.notification.data;
    const config = pushActionConfig(data?.type);
    if (config && Number.isSafeInteger(data.notificationId)
        && data.notificationId > 0 && (event.action === config.add || event.action === config.dismiss)) {
      try {
        const response = await fetch(`/api/proxy/notifications/${data.notificationId}/${config.endpoint}`, {
          method: event.action === config.add ? 'POST' : 'DELETE',
          credentials: 'same-origin',
          redirect: 'error',
        });
        if (response.ok) return;
        console.error('[SW] Notification action failed', response.status);
      } catch (error) {
        console.error('[SW] Notification action failed', error);
      }
    }
    await clients.openWindow('/?notifications=1');
  })());
});

// ── Fetch ─────────────────────────────────────────────────────────────────────
self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);

  // Only handle GET — leave POST/PATCH/DELETE to the network
  if (request.method !== 'GET') return;

  // Poster/backdrop images (incl. the RPDB rating-poster proxy) use native
  // HTTP caching, not the app-shell cache.
  if (url.hostname === 'image.tmdb.org' || url.pathname.startsWith('/api/proxy/media/image/') || url.pathname.startsWith('/api/proxy/media/rating-poster/')) {
    return; // fall through to browser default (native network/disk cache)
  }

  // API calls: always network, never cache
  if (url.pathname.startsWith('/api/')) {
    return; // fall through to browser default (network)
  }

  // Web manifest: NetworkFirst to handle potential auth redirects / CORS correctly
  if (url.pathname.endsWith('.webmanifest')) {
    event.respondWith(networkFirstWithOffline(request));
    return;
  }

  // Static assets (hashed JS/CSS/fonts/icons in /_astro/): network-first so
  // content is always fresh (avoids stale cache in dev and after deploys).
  // Cache is kept as an offline fallback only.
  if (url.pathname.startsWith('/_astro/') || isStaticAsset(url.pathname)) {
    event.respondWith(networkFirstWithCache(request, SHELL_CACHE));
    return;
  }

  // Navigation (HTML pages): network-first, offline fallback
  if (request.mode === 'navigate') {
    event.respondWith(networkFirstWithOffline(request));
    return;
  }
});

// ── Strategies ────────────────────────────────────────────────────────────────

async function networkFirstWithCache(request, cacheName) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      const cache = await caches.open(cacheName);
      cache.put(request, response.clone());
    }
    return response;
  } catch {
    const cached = await caches.match(request);
    return cached ?? Response.error();
  }
}

async function networkFirstWithOffline(request) {
  try {
    const response = await fetch(request);
    return response;
  } catch {
    const cached = await caches.match(request);
    if (cached) return cached;
    return caches.match('/offline.html');
  }
}

function isStaticAsset(pathname) {
  return /\.(js|css|woff2?|ico|png|svg|webp|jpg|jpeg|webmanifest)$/.test(pathname);
}
