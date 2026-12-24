/* Rumo Financeiro · service worker.
   Sempre tenta a rede primeiro: dados e páginas vêm frescos quando há conexão.
   Sem conexão, mostra a última versão guardada; a data da coleta aparece no topo. */
const CACHE = 'rumo-v2';
const BASE = ['rumo-financeiro.html', 'projecao.html', 'css/rumo.css', 'js/rumo-comum.js',
  'imagens/rumo-financeiro-logo.svg', 'imagens/rumo-financeiro-logo-claro.svg', 'imagens/favicon.svg',
  'imagens/icone-192.png', 'manifest.webmanifest'];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(BASE)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  const chave = u.pathname.endsWith('mercado.json') ? new Request(u.origin + u.pathname) : e.request;
  e.respondWith(
    fetch(e.request).then(r => {
      if (r.ok) { const c = r.clone(); caches.open(CACHE).then(k => k.put(chave, c)); }
      return r;
    }).catch(() => caches.match(chave))
  );
});
