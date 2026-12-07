/* Cache only deliberately public assets. All API/session/routing traffic stays online. */
'use strict';
const CACHE_PREFIX = 'dublinquest-public-';
const CACHE_NAME = CACHE_PREFIX + '{{ version }}';
const PUBLIC_ASSETS = {{ assets_json|safe }};
const ALLOWED_PATHS = new Set(PUBLIC_ASSETS);
const OFFLINE_URL = '/offline/';

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    // Fetch everything successfully before installing a new cache. Omit cookies
    // and reject redirects/private responses rather than accidentally saving login HTML.
    const responses = await Promise.all(PUBLIC_ASSETS.map(async url => {
      const response = await fetch(url, {credentials: 'omit', cache: 'reload'});
      if (!response.ok || response.redirected || response.type !== 'basic' ||
          /private|no-store/i.test(response.headers.get('Cache-Control') || '') ||
          /cookie/i.test(response.headers.get('Vary') || '')) {
        throw new Error('Public asset unavailable');
      }
      return response;
    }));
    const cache = await caches.open(CACHE_NAME);
    await Promise.all(PUBLIC_ASSETS.map((url, index) => cache.put(url, responses[index])));
    // Do not skipWaiting automatically: an existing quest keeps its current version.
  })());
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter(name => name.startsWith(CACHE_PREFIX) && name !== CACHE_NAME)
      .map(name => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener('message', event => {
  // The page sends this only after the user accepts the update/reload notice.
  if (event.data?.type === 'SKIP_WAITING') event.waitUntil(self.skipWaiting());
});

self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin || request.headers.has('Authorization')) return;

  // Never save online HTML. Only the app entry page gets a generic offline fallback;
  // admin/login/API navigations and every mutation bypass this worker entirely.
  if (request.mode === 'navigate' && (url.pathname === '/' || url.pathname === OFFLINE_URL)) {
    event.respondWith(fetch(request).catch(async () => {
      const cache = await caches.open(CACHE_NAME);
      return (await cache.match(OFFLINE_URL)) || Response.error();
    }));
    return;
  }

  if (!url.search && ALLOWED_PATHS.has(url.pathname)) {
    event.respondWith((async () => {
      const cache = await caches.open(CACHE_NAME);
      // No runtime cache writes: only installation can populate the allowlist.
      return (await cache.match(url.pathname)) || fetch(request);
    })());
  }
});
