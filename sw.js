const CACHE_NAME = 'subrosa-pwa-v50';

const APP_SHELL_ASSETS = [
  '/',
  '/index.html',
  '/manifest.webmanifest',
  '/public/favicon.svg',
  '/public/icons/icon-192.png',
  '/public/icons/icon-512.png',
  '/public/icons/apple-touch-icon.png',
  '/src/styles/tokens.css?v=21',
  '/src/styles/base.css?v=20',
  '/src/styles/layout.css?v=26',
  '/src/styles/heart-intro.css?v=24',
  '/src/styles/auth-page.css?v=21',
  '/src/styles/components.css?v=21',
  '/src/styles/profile-page.css?v=27',
  '/src/styles/records-page.css?v=20',
  '/src/styles/settings-page.css?v=20',
  '/src/styles/about-page.css?v=20',
  '/src/styles/assistant-page.css?v=22',
  '/src/styles/overview-page.css?v=21',
  '/src/styles/calorie-calculator.css?v=20',
  '/src/styles/follow-up-page.css?v=20',
  '/src/smartwatch/smartwatch.css?v=20',
  '/src/utils/i18n.js',
  '/src/utils/format.js',
  '/src/utils/dom.js',
  '/src/utils/motion.js?v=24',
  '/src/components/HeartIntroStage.js?v=23',
  '/src/components/ActiveScheduleVitalsSection.js?v=25',
  '/src/components/HealthTrendsCard.js?v=27',
  '/src/components/Sidebar.js?v=23',
  '/src/components/TopHeader.js?v=27',
  '/src/pages/AboutSubRosaPage.js?v=21',
  '/src/pages/PatientProfilePage.js?v=28',
  '/src/pages/MedicalDocumentsPage.js?v=30',
  '/src/main.js?v=44',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL_ASSETS).catch(() => {}))
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // Never cache authenticated patient/clinical API responses or huge binary ML/WASM assets
  if (url.pathname.startsWith('/api/')) return;
  if (url.pathname.endsWith('.wasm') || url.pathname.endsWith('.task')) return;

  event.respondWith(
    fetch(request)
      .then((response) => {
        if (response && response.status === 200 && response.type === 'basic') {
          const clone = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
        }
        return response;
      })
      .catch(async () => {
        const cached = await caches.match(request);
        if (cached) return cached;
        if (request.mode === 'navigate') {
          return caches.match('/index.html');
        }
        return new Response('Offline', { status: 503, statusText: 'Offline' });
      })
  );
});
