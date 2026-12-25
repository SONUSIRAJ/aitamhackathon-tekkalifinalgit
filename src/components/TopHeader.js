import { escapeHtml, icon } from '../utils/dom.js';
import { getUiCopy } from '../utils/i18n.js';
import { getInitials } from '../utils/format.js';
import { openModal, closeModal } from './Modal.js';
import { getWatchStatusSnapshot, subscribeWatchStatus } from '../smartwatch/SmartwatchPage.js?v=23';

let watchStatusBound = false;
let globalMenuListenersBound = false;
let activeStoreRef = null;

function getWatchPillMeta(snap) {
  const status = snap?.status || 'disconnected';
  if (status === 'connected') {
    const dev = snap.deviceName || 'Smartwatch';
    const bat = snap.batteryLevel !== null && snap.batteryLevel !== undefined ? ` • Battery ${snap.batteryLevel}%` : '';
    return {
      cls: 'is-connected',
      title: `Watch connected: ${dev}${bat} — Click to open Smartwatch`
    };
  }
  if (status === 'connecting') {
    return {
      cls: 'is-connecting',
      title: 'Watch connecting... — Click to open Smartwatch'
    };
  }
  if (status === 'reconnecting') {
    return {
      cls: 'is-reconnecting',
      title: 'Watch reconnecting... — Click to open Smartwatch'
    };
  }
  return {
    cls: 'is-disconnected',
    title: 'Watch disconnected — Click to connect on Smartwatch page'
  };
}

function updateTopbarWatchPill(snap) {
  const pill = document.getElementById('topbar-watch-pill');
  if (!pill) return;
  const meta = getWatchPillMeta(snap);
  pill.className = `topbar-watch-pill ${meta.cls}`;
  pill.setAttribute('title', meta.title);
  pill.setAttribute('aria-label', meta.title);
}

function closeProfilePopover({ returnFocus = false } = {}) {
  const btn = document.getElementById('profile-menu-btn');
  const dropdown = document.getElementById('profile-menu-dropdown');
  if (!dropdown || !btn) return;
  const wasOpen = !dropdown.hidden;
  dropdown.hidden = true;
  btn.setAttribute('aria-expanded', 'false');
  if (wasOpen && returnFocus) {
    btn.focus({ preventScroll: true });
  }
}

function closeSearchPopover({ returnFocus = false } = {}) {
  const btn = document.getElementById('global-search-toggle');
  const popover = document.getElementById('global-search-popover');
  const resultsBox = document.getElementById('global-search-results');
  if (resultsBox) resultsBox.hidden = true;
  if (!popover || !btn) return;
  const wasOpen = !popover.hidden;
  popover.hidden = true;
  btn.setAttribute('aria-expanded', 'false');
  if (wasOpen && returnFocus) {
    btn.focus({ preventScroll: true });
  }
}

function openAccountModal(store) {
  if (!store) return;
  const s = store.getState();
  const u = s.authUser || {};
  const p = s.patient || {};
  openModal({
    title: 'Account Information',
    bodyHtml: `
      <p class="card-subtitle">Signed in with an authenticated database session.</p>
      <div class="surface-card surface-card--subtle" style="margin-block-start:var(--space-3);display:grid;gap:6px;font-size:var(--text-sm);">
        <p><strong>Full Name:</strong> ${escapeHtml(u.name || u.full_name || p.name || p.fullName || '—')}</p>
        <p><strong>Email:</strong> ${escapeHtml(u.email || p.email || '—')}</p>
        <p><strong>Patient ID:</strong> ${escapeHtml(s.patientId || p.id || '—')}</p>
        <p><strong>Date of Birth:</strong> ${escapeHtml(p.dateOfBirth || u.date_of_birth || '—')}</p>
        <p><strong>Age:</strong> ${escapeHtml(String(p.age ?? u.age ?? '—'))}</p>
        <p><strong>Sex:</strong> ${escapeHtml(p.sex || u.sex_at_birth || '—')}</p>
      </div>
    `,
    footerHtml: `
      <button type="button" class="btn btn--danger btn--sm" id="account-signout-btn">Sign Out</button>
      <button type="button" class="btn btn--sm" data-modal-close>Close</button>
    `
  });
  document.getElementById('account-signout-btn')?.addEventListener('click', () => {
    closeModal();
    window.dispatchEvent(new CustomEvent('subrosa:sign-out'));
  });
}

function ensureGlobalMenuListeners() {
  if (globalMenuListenersBound) return;
  globalMenuListenersBound = true;

  document.addEventListener('click', (e) => {
    const searchWrap = document.querySelector('.global-search-wrap');
    const wrap = document.querySelector('.profile-menu-wrap');
    const path = typeof e.composedPath === 'function' ? e.composedPath() : [];
    const inSearchWrap = searchWrap && (path.length ? path.includes(searchWrap) : searchWrap.contains(e.target));
    const inProfileWrap = wrap && (path.length ? path.includes(wrap) : wrap.contains(e.target));

    if (!inSearchWrap) {
      closeSearchPopover();
    }
    if (!inProfileWrap) {
      closeProfilePopover();
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    const dropdown = document.getElementById('profile-menu-dropdown');
    if (dropdown && !dropdown.hidden) {
      const wrap = document.querySelector('.profile-menu-wrap');
      const hadFocusInside = Boolean(wrap?.contains(document.activeElement));
      closeProfilePopover({ returnFocus: hadFocusInside });
    }
    const searchPopover = document.getElementById('global-search-popover');
    if (searchPopover && !searchPopover.hidden) {
      const searchWrap = document.querySelector('.global-search-wrap');
      const hadFocusInside = Boolean(searchWrap?.contains(document.activeElement));
      closeSearchPopover({ returnFocus: hadFocusInside });
    }
  });

  window.addEventListener('hashchange', () => {
    closeProfilePopover();
    closeSearchPopover();
  });
}

export function renderTopHeader(state, meta, onOpenMobileMenu, store = null) {
  const topbar = document.getElementById('topbar');
  if (!topbar) return;
  if (store) activeStoreRef = store;

  if (!watchStatusBound) {
    watchStatusBound = true;
    subscribeWatchStatus(updateTopbarWatchPill);
  }
  ensureGlobalMenuListeners();

  const t = getUiCopy(state.preferredLanguage);
  const unreadCount = state.notifications.filter((n) => !n.read).length;
  const activeUser = state.role === 'clinician' ? state.clinicianUser : state.patient;
  const watchMeta = getWatchPillMeta(getWatchStatusSnapshot());

  const displayName =
    state.authUser?.name ||
    state.authUser?.full_name ||
    activeUser?.name ||
    activeUser?.fullName ||
    'Account';
  const displayEmail =
    state.authUser?.email ||
    activeUser?.email ||
    (state.role === 'clinician' ? 'Clinician View' : 'Patient View');
  const patientId = state.patientId || state.patient?.id || '';
  const avatarInitials = getInitials(displayName);

  topbar.innerHTML = `
    <div class="topbar__left">
      <button type="button" class="mobile-menu-btn" id="mobile-menu-open" aria-label="${state.sidebarCollapsed ? 'Open navigation sidebar' : 'Close navigation sidebar'}" aria-expanded="${!state.sidebarCollapsed}" aria-controls="sidebar">
        ${icon('menu', 'nav-link__icon')}
      </button>
    </div>

    <div class="topbar__right">
      <div class="global-search-wrap">
        <button type="button" class="icon-btn" id="global-search-toggle" aria-label="Search records, documents, and pages" aria-expanded="false" aria-controls="global-search-popover" title="Search">
          ${icon('search', 'ui-ico', 18)}
        </button>
        <div id="global-search-popover" class="search-popover" hidden>
          <div class="global-search">
            ${icon('search', 'global-search__icon')}
            <label for="global-search-input" class="sr-only">Search records, documents, and pages</label>
            <input id="global-search-input" class="global-search__input" type="search" placeholder="Search docs, symptoms, pages..." autocomplete="off">
          </div>
          <div id="global-search-results" class="search-dropdown search-dropdown--inline" hidden></div>
        </div>
      </div>

      <a href="#/smartwatch"
         id="topbar-watch-pill"
         class="topbar-watch-pill ${watchMeta.cls}"
         title="${escapeHtml(watchMeta.title)}"
         aria-label="${escapeHtml(watchMeta.title)}">
        <svg class="topbar-watch-pill__ico" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <rect x="7" y="6" width="10" height="12" rx="2.5"/>
          <path d="M9 6V3h6v3M9 18v3h6v-3"/>
        </svg>
        <span class="topbar-watch-pill__dot" aria-hidden="true"></span>
      </a>

      <a href="#/notifications" class="icon-btn" aria-label="Notifications (${unreadCount} unread)" title="Notifications">
        ${icon('bell', 'ui-ico', 18)}
        ${unreadCount > 0 ? '<span class="icon-btn__dot" aria-hidden="true"></span>' : ''}
      </a>

      <button type="button" class="btn btn--danger btn--sm" id="header-sos-btn" aria-label="Emergency SOS" title="Emergency SOS">
        SOS
      </button>

      <div class="profile-menu-wrap">
        <button type="button" class="icon-btn" id="profile-menu-btn" aria-label="Account menu for ${escapeHtml(displayName)}" aria-haspopup="menu" aria-expanded="false" aria-controls="profile-menu-dropdown" title="${escapeHtml(displayName)}">
          ${icon('user', 'ui-ico', 18)}
        </button>
        <div id="profile-menu-dropdown" class="profile-dropdown" role="menu" aria-label="Account menu" hidden>
          <div class="profile-dropdown__header">
            <div class="profile-dropdown__avatar" aria-hidden="true">${escapeHtml(avatarInitials)}</div>
            <div class="profile-dropdown__identity">
              <div class="profile-dropdown__name">${escapeHtml(displayName)}</div>
              <div class="profile-dropdown__email">${escapeHtml(displayEmail)}</div>
              ${patientId ? `<span class="profile-dropdown__pid">${escapeHtml(patientId)}</span>` : ''}
            </div>
          </div>
          <div class="profile-dropdown__divider" role="separator"></div>
          <div class="profile-dropdown__actions">
            <button type="button" class="profile-dropdown__item" id="topbar-account-btn" role="menuitem">
              ${icon('user', 'ui-ico', 16)}
              <span>Account</span>
            </button>
            <button type="button" class="profile-dropdown__item profile-dropdown__item--danger" id="topbar-signout-btn" role="menuitem">
              <svg class="ui-ico" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>
                <polyline points="16 17 21 12 16 7"/>
                <line x1="21" y1="12" x2="9" y2="12"/>
              </svg>
              <span>Sign Out</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  `;

  topbar.querySelector('#mobile-menu-open')?.addEventListener('click', onOpenMobileMenu);
  topbar.querySelector('#header-sos-btn')?.addEventListener('click', () => {
    window.dispatchEvent(new CustomEvent('subrosa:open-sos'));
  });

  const searchToggle = topbar.querySelector('#global-search-toggle');
  const searchPopover = topbar.querySelector('#global-search-popover');
  const searchInput = topbar.querySelector('#global-search-input');
  const resultsBox = topbar.querySelector('#global-search-results');

  if (searchToggle && searchPopover && searchInput) {
    searchToggle.addEventListener('click', (e) => {
      e.stopPropagation();
      closeProfilePopover();
      const willOpen = searchPopover.hidden;
      searchPopover.hidden = !willOpen;
      searchToggle.setAttribute('aria-expanded', String(willOpen));
      if (willOpen) {
        requestAnimationFrame(() => searchInput.focus());
      } else if (resultsBox) {
        resultsBox.hidden = true;
      }
    });
  }
  if (searchInput && resultsBox) {
    const runSearch = () => {
      const q = searchInput.value.trim().toLowerCase();
      if (!q) {
        resultsBox.hidden = true;
        resultsBox.innerHTML = '';
        return;
      }
      const matches = [];
      state.documents.forEach((doc) => {
        if (doc.name.toLowerCase().includes(q) || doc.category.toLowerCase().includes(q)) {
          matches.push({ title: doc.name, meta: `Document • ${doc.category}`, route: 'documents' });
        }
      });
      state.symptomsAndHistory.forEach((sym) => {
        if (sym.title.toLowerCase().includes(q)) {
          matches.push({ title: sym.title, meta: 'Symptom / History', route: 'symptoms' });
        }
      });
      state.prescriptions.forEach((rx) => {
        if (rx.medication.toLowerCase().includes(q)) {
          matches.push({ title: rx.medication, meta: 'Medicine', route: 'prescriptions' });
        }
      });
      const routeCatalog = [
        { title: 'My Profile', route: 'profile', meta: 'Page • Main' },
        { title: 'Medical Records', route: 'documents', meta: 'Page • Main' },
        { title: 'Lab Reports', route: 'lab-reports', meta: 'Page • My Health' },
        { title: 'Medicines', route: 'prescriptions', meta: 'Page • My Health' },
        { title: 'Symptoms', route: 'symptoms', meta: 'Page • My Health' },
        { title: 'Health Assistant', route: 'assistant', meta: 'Page • Health Tools' },
        { title: t.navRecommendations, route: 'follow-up', meta: `Page • ${t.sectionHealthTools}`, keywords: ['risk', 'early risk', 'screening', 'recommendations', 'follow-up', 'next steps', 'action plan', 'diabetes', 'hypertension'] },
        { title: 'Pulse Scan', route: 'rppg-scanner', meta: 'Page • Health Tools' },
        { title: t.navNutrition, route: 'calorie-calculator', meta: `Page • ${t.sectionHealthTools}`, keywords: ['nutrition', 'food', 'calories', 'diet', 'meal plan', 'diary'] },
        { title: 'Settings', route: 'settings', meta: 'Page • Account' },
        { title: 'About Inochi', route: 'about', meta: 'Page • Account', keywords: ['about', 'overview', 'welcome', 'features', 'how to use', 'guide'] },
        { title: 'Help & Safety', route: 'help', meta: 'Page • Account' }
      ];
      routeCatalog.forEach((p) => {
        const titleHit = p.title.toLowerCase().includes(q);
        const keywordHit = (p.keywords || []).some((k) => k.includes(q));
        if (titleHit || keywordHit) {
          matches.push(p);
        }
      });
      if (matches.length === 0) {
        resultsBox.innerHTML = `<div class="card-subtitle" style="padding:var(--space-2);">No matching records or pages for "${escapeHtml(q)}".</div>`;
      } else {
        resultsBox.innerHTML = matches
          .slice(0, 6)
          .map(
            (m) => `
            <button type="button" class="search-dropdown__item" data-jump-route="${m.route}">
              <span style="font-size:var(--text-sm);font-weight:600;color:var(--color-navy-900);">${escapeHtml(m.title)}</span>
              <span class="search-dropdown__meta">${escapeHtml(m.meta)}</span>
            </button>`
          )
          .join('');
      }
      resultsBox.hidden = false;
      resultsBox.querySelectorAll('[data-jump-route]').forEach((btn) => {
        btn.addEventListener('click', () => {
          window.location.hash = `#/${btn.getAttribute('data-jump-route')}`;
          closeSearchPopover();
          searchInput.value = '';
        });
      });
    };

    searchInput.addEventListener('input', runSearch);
  }

  const profileBtn = topbar.querySelector('#profile-menu-btn');
  const profileDropdown = topbar.querySelector('#profile-menu-dropdown');
  if (profileBtn && profileDropdown) {
    profileBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      closeSearchPopover();
      const willOpen = profileDropdown.hidden;
      profileDropdown.hidden = !willOpen;
      profileBtn.setAttribute('aria-expanded', String(willOpen));
    });
    profileDropdown.querySelector('#topbar-account-btn')?.addEventListener('click', () => {
      closeProfilePopover();
      openAccountModal(activeStoreRef);
    });
    profileDropdown.querySelector('#topbar-signout-btn')?.addEventListener('click', () => {
      closeProfilePopover();
      window.dispatchEvent(new CustomEvent('subrosa:sign-out'));
    });
  }
}
