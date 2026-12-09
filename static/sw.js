// Service worker mínimo: no cachea nada, solo deja pasar las peticiones.
// Su único propósito es cumplir el requisito de los navegadores para poder
// instalar la app en el escritorio ("Agregar ADN CRM como aplicación").
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (event) => event.respondWith(fetch(event.request)));
