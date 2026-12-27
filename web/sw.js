/* Marvis Fusion Service Worker：静态壳缓存 + 离线兜底 + 通知点击聚焦；API/推理请求永不缓存 */
const CACHE = 'fusion-shell-v28';
const SHELL = ['/manifest.webmanifest', '/icon-192.png', '/ui-kit.js', '/picker.js', '/speed-suite.js', '/overlay.js', '/compare.js', '/lab.js', '/arsenal.js', '/geek.js', '/login-widget.js', '/qrcode.js', '/hotkeys.js', '/guard.js'];

self.addEventListener('install', (ev) => {
  self.skipWaiting();
  ev.waitUntil(caches.open(CACHE).then((c) => Promise.allSettled(SHELL.map((u) => c.add(new Request(u, { cache: 'reload' }))))).catch(() => {}));
});

self.addEventListener('activate', (ev) => {
  ev.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)));
    await self.clients.claim();
  })());
});

function isBypass(url) {
  const p = url.pathname;
  return p.startsWith('/api/') || p.startsWith('/v1/') || p === '/health' || p === '/sw.js' || p === '/' || p === '/index.html' || p.startsWith('/ui/') || p === '/guide' || p === '/guide.html';
}

self.addEventListener('fetch', (ev) => {
  const req = ev.request;
  if (req.method !== 'GET') return;
  let url;
  try { url = new URL(req.url); } catch (e) { return; }
  if (url.origin !== self.location.origin || isBypass(url)) return;
  // 静态资源：网络优先，失败回退缓存
  ev.respondWith((async () => {
    try {
      const resp = await fetch(req);
      if (resp && resp.ok) {
        const c = await caches.open(CACHE);
        c.put(req, resp.clone()).catch(() => {});
      }
      return resp;
    } catch (e) {
      const hit = await caches.match(req);
      if (hit) return hit;
      return new Response('/* offline */', { status: 503, headers: { 'Content-Type': 'application/javascript' } });
    }
  })());
});

self.addEventListener('notificationclick', (ev) => {
  ev.notification.close();
  ev.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const c of all) { if ('focus' in c) { try { await c.focus(); return; } catch (e) {} } }
    try { await self.clients.openWindow('/'); } catch (e) {}
  })());
});

self.addEventListener('message', (ev) => {
  if (ev.data && ev.data.type === 'skipWaiting') self.skipWaiting();
});
