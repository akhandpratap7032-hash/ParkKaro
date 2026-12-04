const CACHE_NAME = 'parkkaro-v2026-32';
const ASSETS_TO_CACHE = [
  '/',
  '/manifest.json',
  '/static/tab-session.js?v=1',
  '/static/favicon.png?v=4',
  '/static/parkkaro-splash-logo.jpg?v=1',
  '/static/parkkaro-logo.png?v=3',
  '/static/parkkaro-logo-light.png?v=3',
  'https://cdn.tailwindcss.com',
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css',
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js',
  'https://unpkg.com/lucide@latest'
];

self.addEventListener('install', (event) => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keyList) => {
      return Promise.all(
        keyList.map((key) => caches.delete(key))
      );
    })
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  // Never intercept mutating requests (POST, PUT, DELETE)
  if (event.request.method !== 'GET') {
    return;
  }

  // Always network-first for API calls
  if (event.request.url.includes('/api/')) {
    event.respondWith(
      fetch(event.request).catch(() => {
        if (event.request.url.includes('/spots') || event.request.url.includes('/bookings')) {
          return new Response(JSON.stringify([]), {
            headers: { 'Content-Type': 'application/json' }
          });
        }
        return new Response(JSON.stringify({ status: 'offline' }), {
          headers: { 'Content-Type': 'application/json' }
        });
      })
    );
    return;
  }

  // Network-first for HTML pages (bypass HTTP cache; never cache access-restricted pages)
  if (event.request.mode === 'navigate' || event.request.destination === 'document') {
    const reqUrl = new URL(event.request.url);
    const isRestrictedPage =
      reqUrl.pathname.startsWith('/attendant') ||
      reqUrl.pathname.startsWith('/guard') ||
      reqUrl.pathname.startsWith('/dev-dashboard') ||
      reqUrl.pathname.startsWith('/dashboard');

    if (isRestrictedPage) {
      event.respondWith(fetch(new Request(event.request, { cache: 'no-store' })));
      return;
    }

    event.respondWith(
      fetch(new Request(event.request, { cache: 'no-store' }))
        .then((networkRes) => {
          return caches.open(CACHE_NAME).then((cache) => {
            cache.put(event.request, networkRes.clone());
            return networkRes;
          });
        })
        .catch(() => caches.match(event.request))
    );
    return;
  }

  // Cache-first for static assets
  event.respondWith(
    caches.match(event.request).then((cached) => {
      return cached || fetch(event.request).then((networkRes) => {
        return caches.open(CACHE_NAME).then((cache) => {
          cache.put(event.request, networkRes.clone());
          return networkRes;
        });
      });
    })
  );
});
