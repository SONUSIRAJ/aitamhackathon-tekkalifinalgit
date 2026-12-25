import { showToast } from './utils/dom.js';

export function initPwa() {
  if (typeof window === 'undefined') return;

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
    });
  }

  window.addEventListener('offline', () => {
    showToast('You are offline. Cached pages remain available; clinical data sync requires internet.');
  });
  window.addEventListener('online', () => {
    showToast('Back online.');
  });

  const isStandalone = window.matchMedia?.('(display-mode: standalone)')?.matches || window.navigator.standalone === true;
  if (isStandalone) return;

  let deferredPrompt = null;
  let bannerEl = null;
  let pendingMode = null;

  function isProfileRoute() {
    const raw = window.location.hash.replace(/^#\/?/, '').trim().split('?')[0];
    return !raw || raw === 'profile' || raw === 'overview' || raw === 'rppg-scanner' || raw === 'assistant';
  }

  function clearInstallBanner() {
    if (bannerEl) {
      bannerEl.remove();
      bannerEl = null;
    }
    const slot = document.getElementById('pwa-install-slot');
    if (slot) {
      slot.innerHTML = '';
      slot.hidden = true;
    }
  }

  function renderInstallBanner(mode) {
    pendingMode = mode;
    if (isProfileRoute()) {
      clearInstallBanner();
      return;
    }
    if (bannerEl || sessionStorage.getItem('subrosa_pwa_dismissed') === '1') return;
    const slot = document.getElementById('pwa-install-slot');
    bannerEl = document.createElement('div');
    bannerEl.id = 'pwa-install-banner';
    bannerEl.className = 'pwa-install-bar';

    if (mode === 'prompt') {
      bannerEl.innerHTML = `
        <span>Install <strong>Inochi</strong> on your device for quick offline access.</span>
        <div class="pwa-install-bar__actions">
          <button type="button" id="pwa-install-btn" class="btn btn--primary btn--sm">Install</button>
          <button type="button" id="pwa-dismiss-btn" class="btn btn--secondary btn--sm" aria-label="Dismiss install prompt">Dismiss</button>
        </div>
      `;
    } else {
      bannerEl.innerHTML = `
        <span>Install on iPhone: tap <strong>Share</strong> then <strong>Add to Home Screen</strong>.</span>
        <div class="pwa-install-bar__actions">
          <button type="button" id="pwa-dismiss-btn" class="btn btn--secondary btn--sm" aria-label="Dismiss tip">Dismiss</button>
        </div>
      `;
    }

    if (slot) {
      slot.innerHTML = '';
      slot.appendChild(bannerEl);
      slot.hidden = false;
    } else {
      document.getElementById('app-footer')?.before(bannerEl);
    }

    bannerEl.querySelector('#pwa-install-btn')?.addEventListener('click', async () => {
      if (!deferredPrompt) return;
      deferredPrompt.prompt();
      await deferredPrompt.userChoice;
      deferredPrompt = null;
      pendingMode = null;
      clearInstallBanner();
    });

    bannerEl.querySelector('#pwa-dismiss-btn')?.addEventListener('click', () => {
      sessionStorage.setItem('subrosa_pwa_dismissed', '1');
      pendingMode = null;
      clearInstallBanner();
    });
  }

  window.addEventListener('hashchange', () => {
    if (isProfileRoute()) {
      clearInstallBanner();
    } else if (pendingMode) {
      renderInstallBanner(pendingMode);
    }
  });

  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferredPrompt = e;
    renderInstallBanner('prompt');
  });

  const isIos = /iPhone|iPad|iPod/i.test(navigator.userAgent) && !window.MSStream;
  if (isIos) {
    renderInstallBanner('ios');
  }
}
