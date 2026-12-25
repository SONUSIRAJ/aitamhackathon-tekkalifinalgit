import { store } from './services/store.js';
import { initPwa } from './pwa.js?v=23';
import { renderSidebarMarkup, bindSidebarEvents } from './components/Sidebar.js?v=23';
import { renderTopHeader } from './components/TopHeader.js?v=27';
import { openEmergencySosModal } from './components/SosModal.js';
import { checkDueMedicineReminders } from './services/reminderEngine.js';
import { showToast, icon } from './utils/dom.js';
import {
  animatePageEnter,
  cleanupPageMotion,
  consumeProfileLandingMode,
  forceTopbarVisible,
  initGlobalHoverMotion,
  prefersReducedMotion,
  refreshPageMotion,
  resetMotionState,
  setProfileLandingMode,
  setSidebarTransitioning
} from './utils/motion.js?v=24';
import { scrollToProfileContent, syncHeartIntroGreeting } from './components/HeartIntroStage.js?v=23';

import { renderPatientProfilePage, bindPatientProfilePage, bindPatientProfileContent } from './pages/PatientProfilePage.js?v=28';
import { renderAboutSubRosaPage, bindAboutSubRosaPage } from './pages/AboutSubRosaPage.js?v=21';
import { renderHealthRecordsPage, bindHealthRecordsPage } from './pages/HealthRecordsPage.js';
import { renderMedicalDocumentsPage, bindMedicalDocumentsPage } from './pages/MedicalDocumentsPage.js?v=30';
import { renderSymptomsHistoryPage, bindSymptomsHistoryPage } from './pages/SymptomsHistoryPage.js';
import { renderClinicalReviewPage, bindClinicalReviewPage } from './pages/ClinicalReviewPage.js?v=20';
import { renderTouchlessScannerPage, bindTouchlessScannerPage, cleanupTouchlessScannerPage, isPulseStudioMounted, updateTouchlessScannerHistory } from './rppg/heartbeat/TouchlessScannerPage.js?v=33';
import { renderSmartwatchPage, bindSmartwatchPage, cleanupSmartwatchPage } from './smartwatch/SmartwatchPage.js?v=23';
import { renderCalorieCalculatorPage, bindCalorieCalculatorPage } from './pages/CalorieCalculatorPage.js';
import { renderPrescriptionScannerPage, bindPrescriptionScannerPage } from './pages/PrescriptionScannerPage.js?v=2';
import { renderPrescriptionSummaryPage, bindPrescriptionSummaryPage } from './pages/PrescriptionSummaryPage.js?v=2';
import { renderLabReportsPage, bindLabReportsPage } from './pages/LabReportsPage.js';
import { renderMedicalReportsPage, bindMedicalReportsPage } from './pages/MedicalReportsPage.js';
import { renderAiAssistantPage, bindAiAssistantPage, cleanupAiAssistantPage } from './pages/AiAssistantPage.js?v=23';
import { renderFollowUpPage, bindFollowUpPage } from './pages/FollowUpPage.js';
import { getUiCopy } from './utils/i18n.js';
import { renderNotificationsPage, bindNotificationsPage } from './pages/NotificationsPage.js';
import { renderSettingsPage, bindSettingsPage } from './pages/SettingsPage.js?v=20';
import { renderHelpSupportPage, bindHelpSupportPage, cleanupHelpSupportPage } from './pages/HelpSupportPage.js?v=21';
import { renderQrViewPage, bindQrViewPage } from './pages/QrViewPage.js';
import { renderAuthPage, renderAuthLoading, bindAuthPage } from './pages/AuthPage.js';

const ROUTES = {
  profile: { title: 'My Profile', section: 'Main', render: renderPatientProfilePage, bind: bindPatientProfilePage },
  records: { title: 'Health Records', section: 'My Health', render: renderHealthRecordsPage, bind: bindHealthRecordsPage },
  documents: { title: 'Medical Records', section: 'Main', render: renderMedicalDocumentsPage, bind: bindMedicalDocumentsPage },
  symptoms: { title: 'Symptoms', section: 'My Health', render: renderSymptomsHistoryPage, bind: bindSymptomsHistoryPage },
  'clinical-review': { title: 'Clinician Review', section: 'Health Tools', render: renderClinicalReviewPage, bind: bindClinicalReviewPage },
  'rppg-scanner': { title: 'Pulse Scan', section: 'Health Tools', render: renderTouchlessScannerPage, bind: bindTouchlessScannerPage, cleanup: cleanupTouchlessScannerPage },
  smartwatch: { title: 'Smartwatch', section: 'Health Tools', render: renderSmartwatchPage, bind: bindSmartwatchPage, cleanup: cleanupSmartwatchPage },
  'calorie-calculator': { title: 'Nutrition AI', section: 'Health Tools', titleKey: 'navNutrition', sectionKey: 'sectionHealthTools', render: renderCalorieCalculatorPage, bind: bindCalorieCalculatorPage },
  'prescription-scanner': { title: 'Scan Prescription', section: 'My Health', render: renderPrescriptionScannerPage, bind: bindPrescriptionScannerPage },
  prescriptions: { title: 'Medicines', section: 'My Health', render: renderPrescriptionSummaryPage, bind: bindPrescriptionSummaryPage },
  'lab-reports': { title: 'Lab Reports', section: 'My Health', render: renderLabReportsPage, bind: bindLabReportsPage },
  reports: { title: 'Medical Reports', section: 'Health Tools', render: renderMedicalReportsPage, bind: bindMedicalReportsPage },
  assistant: { title: 'Health Assistant', section: 'Health Tools', render: renderAiAssistantPage, bind: bindAiAssistantPage, cleanup: cleanupAiAssistantPage },
  'follow-up': { title: 'Recommendations', section: 'Health Tools', titleKey: 'navRecommendations', sectionKey: 'sectionHealthTools', render: renderFollowUpPage, bind: bindFollowUpPage },
  notifications: { title: 'Notifications', section: 'Account', render: renderNotificationsPage, bind: bindNotificationsPage },
  settings: { title: 'Settings', section: 'Account', render: renderSettingsPage, bind: bindSettingsPage },
  about: { title: 'About Inochi', section: 'Account', render: renderAboutSubRosaPage, bind: bindAboutSubRosaPage },
  help: { title: 'Help & Safety', section: 'Account', render: renderHelpSupportPage, bind: bindHelpSupportPage, cleanup: cleanupHelpSupportPage },
  'qr-view': { title: 'QR Medical Access', section: 'My Health', render: renderQrViewPage, bind: bindQrViewPage }
};

const ROUTE_ALIASES = {
  overview: 'profile',
  'early-risk': 'follow-up',
  recommendations: 'follow-up',
  'risk-plan': 'follow-up',
  nutrition: 'calorie-calculator',
  'nutrition-ai': 'calorie-calculator'
};

let lastRoute = null;
let authMode = 'login';
let lastAuthRenderKey = null;
let wasAuthenticated = false;
let lastRenderedSidebarCollapsed = null;
let lastRenderedProfilePresent = false;
let postLoginRefreshTimer = null;

let sidebarRefreshTimer = null;
let sidebarTransitionHandler = null;
let sidebarTransitionTarget = null;

function clearPostLoginRefresh() {
  if (postLoginRefreshTimer !== null) {
    window.clearTimeout(postLoginRefreshTimer);
    postLoginRefreshTimer = null;
  }
}

function getRawHashRoute() {
  const raw = window.location.hash.replace(/^#\/?/, '').trim();
  return raw.split('?')[0];
}

function getRouteKey() {
  const raw = window.location.hash.replace(/^#\/?/, '').trim();
  const [hashPart, queryPart] = raw.split('?');
  if (!hashPart) {
    window.history.replaceState(null, '', `#/profile${queryPart ? `?${queryPart}` : ''}`);
    return 'profile';
  }
  const canonical = ROUTE_ALIASES[hashPart] || hashPart;
  if (ROUTE_ALIASES[hashPart]) {
    const nextHash = `#/${canonical}${queryPart ? `?${queryPart}` : ''}`;
    window.history.replaceState(null, '', nextHash);
  }
  return ROUTES[canonical] ? canonical : 'profile';
}

function scheduleScrollTriggerRefreshAfterSidebar(shell) {
  if (sidebarRefreshTimer !== null) {
    window.clearTimeout(sidebarRefreshTimer);
    sidebarRefreshTimer = null;
  }
  if (sidebarTransitionTarget && sidebarTransitionHandler) {
    sidebarTransitionTarget.removeEventListener('transitionend', sidebarTransitionHandler);
    sidebarTransitionTarget = null;
    sidebarTransitionHandler = null;
  }
  const runRefresh = () => {
    setSidebarTransitioning(false);
    if (sidebarRefreshTimer !== null) {
      window.clearTimeout(sidebarRefreshTimer);
      sidebarRefreshTimer = null;
    }
    if (sidebarTransitionTarget && sidebarTransitionHandler) {
      sidebarTransitionTarget.removeEventListener('transitionend', sidebarTransitionHandler);
      sidebarTransitionTarget = null;
      sidebarTransitionHandler = null;
    }
    try {
      window.ScrollTrigger?.refresh();
    } catch {
      // ignore if ScrollTrigger is unavailable
    }
  };
  const workspaceCol = shell?.querySelector('.workspace-column') || shell;
  const dur = workspaceCol ? window.getComputedStyle(workspaceCol).transitionDuration : '0s';
  const hasTransition = dur.split(',').some((part) => parseFloat(part) > 0);
  if (!hasTransition) {
    setSidebarTransitioning(false);
    window.requestAnimationFrame(runRefresh);
    return;
  }
  setSidebarTransitioning(true);
  const onEnd = (e) => {
    if (
      (e.target === workspaceCol || e.target === shell) &&
      (e.propertyName === 'padding-inline-start' ||
        e.propertyName === 'padding-left' ||
        e.propertyName === 'grid-template-columns')
    ) {
      runRefresh();
    }
  };
  sidebarTransitionTarget = workspaceCol;
  sidebarTransitionHandler = onEnd;
  workspaceCol?.addEventListener('transitionend', onEnd);
  sidebarRefreshTimer = window.setTimeout(runRefresh, 320);
}

function handleMenuToggle() {
  if (window.innerWidth > 900) {
    store.toggleSidebarCollapse();
    return;
  }
  openMobileDrawer();
}

function openMobileDrawer() {
  const drawer = document.getElementById('mobile-drawer');
  const panel = document.getElementById('mobile-drawer-panel');
  if (!drawer || !panel) return;
  const routeKey = getRouteKey();
  panel.innerHTML = renderSidebarMarkup(store.getState(), routeKey, { isMobile: true });
  bindSidebarEvents(panel, store, () => drawer.close());
  panel.querySelector('[data-mobile-close]')?.addEventListener('click', () => drawer.close());
  if (!drawer.open) drawer.showModal();
}

function syncSidebarCollapseDom(shell, sidebarEl, collapsed) {
  const hadFocusInSidebar = collapsed && Boolean(sidebarEl?.contains(document.activeElement));
  if (collapsed) {
    document.querySelectorAll('.sidebar-tooltip').forEach((el) => el.remove());
  }
  shell?.classList.toggle('is-collapsed', collapsed);
  if (sidebarEl) sidebarEl.inert = collapsed;

  const menuBtn = document.getElementById('mobile-menu-open');
  if (menuBtn) {
    menuBtn.setAttribute('aria-expanded', String(!collapsed));
    menuBtn.setAttribute('aria-label', collapsed ? 'Open navigation sidebar' : 'Close navigation sidebar');
    if (hadFocusInSidebar) {
      menuBtn.focus({ preventScroll: true });
    }
  }

  const collapseBtn = document.getElementById('sidebar-collapse-btn');
  if (collapseBtn) {
    collapseBtn.setAttribute('aria-expanded', String(!collapsed));
    collapseBtn.setAttribute('aria-label', collapsed ? 'Open sidebar' : 'Close sidebar');
    collapseBtn.setAttribute('title', collapsed ? 'Open sidebar' : 'Close sidebar');
    collapseBtn.innerHTML = icon(collapsed ? 'expand' : 'collapse', 'nav-link__icon');
  }
}

function teardownToAuthScreen() {
  clearPostLoginRefresh();
  if (lastRoute && ROUTES[lastRoute]?.cleanup) {
    ROUTES[lastRoute].cleanup();
  }
  const pageRoot = document.getElementById('page-root');
  resetMotionState(pageRoot);
  if (pageRoot) pageRoot.innerHTML = '';
  document.querySelectorAll('.sidebar-tooltip').forEach((el) => el.remove());
  lastRoute = null;
  wasAuthenticated = false;
  lastRenderedSidebarCollapsed = null;
  lastRenderedProfilePresent = false;
}

function renderApp() {
  const state = store.getState();
  const rootHtml = document.documentElement;
  rootHtml.setAttribute('data-theme', state.themeMode || 'light');
  rootHtml.setAttribute('data-font-size', state.fontSize || 'standard');
  rootHtml.setAttribute('data-reduced-motion', state.reducedMotion ? 'true' : 'false');
  rootHtml.setAttribute('data-contrast', state.highContrast ? 'high' : 'normal');

  const authRoot = document.getElementById('auth-root');
  const shell = document.getElementById('app-shell');
  const rawRoute = getRawHashRoute();
  const isAuthenticated = Boolean(state.authToken && state.authUser);

  if (state.authChecking) {
    if (wasAuthenticated || lastRoute !== null) {
      teardownToAuthScreen();
    }
    if (shell) shell.hidden = true;
    if (authRoot) {
      authRoot.hidden = false;
      const key = 'loading';
      if (lastAuthRenderKey !== key) {
        authRoot.innerHTML = renderAuthLoading();
        lastAuthRenderKey = key;
      }
    }
    document.title = 'Inochi — Detect to Protect';
    return;
  }

  if (!isAuthenticated) {
    teardownToAuthScreen();
    if (rawRoute === 'signup' || rawRoute === 'register') {
      authMode = 'signup';
    } else if (rawRoute === 'login' || rawRoute === 'signin') {
      authMode = 'login';
    } else {
      window.history.replaceState(null, '', authMode === 'signup' ? '#/signup' : '#/login');
    }

    if (shell) shell.hidden = true;
    if (authRoot) {
      authRoot.hidden = false;
      const key = `${authMode}:${state.backendOnline ? 'online' : 'offline'}`;
      if (lastAuthRenderKey !== key) {
        authRoot.innerHTML = renderAuthPage(authMode, { backendOnline: state.backendOnline });
        bindAuthPage(authRoot, store, (nextMode) => {
          authMode = nextMode;
          lastAuthRenderKey = null;
          window.location.hash = nextMode === 'signup' ? '#/signup' : '#/login';
          renderApp();
        });
        lastAuthRenderKey = key;
      }
    }
    document.title = `${authMode === 'signup' ? 'Create Account' : 'Sign In'} — Inochi`;
    return;
  }

  // Authenticated handoff — reveal #app-shell cleanly BEFORE initializing motion/ScrollTrigger
  const justAuthenticated = !wasAuthenticated;
  lastAuthRenderKey = null;
  if (authRoot) {
    authRoot.hidden = true;
    authRoot.innerHTML = '';
  }

  if (justAuthenticated) {
    wasAuthenticated = true;
    // Left sidebar CLOSED by default on every fresh login / signup / load
    store.state.sidebarCollapsed = true;
    // AuthPage navigates to #/overview on login/signup — send straight to #/profile hero at scroll 0
    if (
      !rawRoute ||
      rawRoute === 'login' ||
      rawRoute === 'signin' ||
      rawRoute === 'signup' ||
      rawRoute === 'register' ||
      rawRoute === 'overview'
    ) {
      setProfileLandingMode('intro');
      window.history.replaceState(null, '', '#/profile');
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
  } else if (rawRoute === 'login' || rawRoute === 'signin' || rawRoute === 'signup' || rawRoute === 'register') {
    setProfileLandingMode('intro');
    window.history.replaceState(null, '', '#/profile');
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  const routeKey = getRouteKey();
  const routeMeta = ROUTES[routeKey];
  const t = getUiCopy(state.preferredLanguage);
  const pageTitle = routeMeta.titleKey ? t[routeMeta.titleKey] : routeMeta.title;
  document.title = `${pageTitle} — Inochi`;

  const routeChanged = lastRoute !== routeKey;
  if (lastRoute && routeChanged && ROUTES[lastRoute]?.cleanup) {
    ROUTES[lastRoute].cleanup();
  }
  lastRoute = routeKey;

  const isCollapsed = Boolean(state.sidebarCollapsed);
  const sidebarChangedOnly =
    !justAuthenticated &&
    !routeChanged &&
    lastRenderedSidebarCollapsed !== null &&
    lastRenderedSidebarCollapsed !== isCollapsed &&
    lastRenderedProfilePresent === Boolean(state.fullProfile);

  // Reveal #app-shell and commit layout so GSAP/ScrollTrigger measure real heights (never 0px)
  if (shell) {
    shell.hidden = false;
    shell.classList.toggle('is-collapsed', isCollapsed);
  }
  document.body.classList.toggle('is-compact', Boolean(state.compactDensity));

  const sidebarEl = document.getElementById('sidebar');
  if (sidebarEl) {
    syncSidebarCollapseDom(shell, sidebarEl, isCollapsed);
    sidebarEl.innerHTML = renderSidebarMarkup(state, routeKey);
    bindSidebarEvents(sidebarEl, store);
  }

  if (sidebarChangedOnly) {
    lastRenderedSidebarCollapsed = isCollapsed;
    scheduleScrollTriggerRefreshAfterSidebar(shell);
    return;
  }

  renderTopHeader(state, routeMeta, handleMenuToggle, store);
  if (routeKey !== 'profile') {
    forceTopbarVisible();
  }

  if (justAuthenticated) {
    initGlobalHoverMotion();
    if (shell) {
      // Force synchronous layout flush after unhiding #app-shell
      void shell.offsetHeight;
    }
  }

  const pageRoot = document.getElementById('page-root');
  if (pageRoot) {
    if (prefersReducedMotion()) {
      cleanupPageMotion(pageRoot);
    }
    try {
      const replacedInner = !(routeKey === 'rppg-scanner' && !routeChanged && isPulseStudioMounted(pageRoot));
      const canPreserveHeartStage =
        routeKey === 'profile' &&
        !routeChanged &&
        !justAuthenticated &&
        Boolean(pageRoot.querySelector('#heart-intro-stage')) &&
        Boolean(pageRoot.querySelector('#mp-profile-content'));

      if (!replacedInner) {
        updateTouchlessScannerHistory(pageRoot, state);
      } else if (canPreserveHeartStage) {
        // Keep the live beating heart, rings, ECG sweep, and ScrollTrigger running smoothly across backend updates
        syncHeartIntroGreeting(pageRoot, state);
        const tpl = document.createElement('template');
        tpl.innerHTML = routeMeta.render(state);
        const nextContent = tpl.content.querySelector('#mp-profile-content');
        const liveContent = pageRoot.querySelector('#mp-profile-content');
        if (nextContent && liveContent) {
          liveContent.innerHTML = nextContent.innerHTML;
          bindPatientProfileContent(liveContent, store);
          try {
            window.ScrollTrigger?.refresh();
          } catch {
            // ignore
          }
        }
      } else {
        cleanupPageMotion(pageRoot, {
          preserveTopbar: routeKey === 'profile' && (window.scrollY || 0) < 24 && !justAuthenticated
        });
        pageRoot.innerHTML = routeMeta.render(state);
        if (routeMeta.bind) {
          routeMeta.bind(pageRoot, store);
        }
      }

      if (routeChanged || justAuthenticated) {
        window.scrollTo({ top: 0, behavior: 'instant' });
        const handledByGsap = animatePageEnter(pageRoot, routeKey);
        if (!handledByGsap) {
          pageRoot.classList.remove('is-entering');
          void pageRoot.offsetWidth;
          pageRoot.classList.add('is-entering');
        } else {
          pageRoot.classList.remove('is-entering');
        }
        if (routeKey === 'profile') {
          const landingMode = consumeProfileLandingMode();
          if (landingMode === 'content' && !justAuthenticated) {
            window.requestAnimationFrame(() => {
              window.setTimeout(() => scrollToProfileContent(false), 70);
            });
          }
        }
      } else if (replacedInner && !canPreserveHeartStage) {
        refreshPageMotion(pageRoot, routeKey);
      }

      if (justAuthenticated) {
        clearPostLoginRefresh();
        window.requestAnimationFrame(() => {
          try {
            window.ScrollTrigger?.refresh();
          } catch {
            // ignore
          }
        });
        postLoginRefreshTimer = window.setTimeout(() => {
          postLoginRefreshTimer = null;
          try {
            window.ScrollTrigger?.refresh();
          } catch {
            // ignore
          }
        }, 220);
      }
    } catch (err) {
      cleanupPageMotion(pageRoot);
      console.error('Inochi render error:', err);
      pageRoot.innerHTML = `<section class="surface-card"><h1 class="card-title">Unable to render view</h1><p class="card-subtitle">${String(err?.message || err)}</p></section>`;
    }
  }

  lastRenderedSidebarCollapsed = isCollapsed;
  lastRenderedProfilePresent = Boolean(state.fullProfile);

  const footerEl = document.getElementById('app-footer');
  if (footerEl) {
    footerEl.innerHTML = `
      <div>
        <strong>Inochi</strong> — <em>Detect to Protect</em> • v1.0 • Team Inochi, MVGR College of Engineering • Organizes health information for clinician review; does not diagnose or prescribe.
      </div>
      <div class="app-footer__links">
        <a href="#/about">About</a>
        <a href="#/help">Privacy &amp; Consent</a>
        <a href="#/help">Help &amp; Safety</a>
      </div>
    `;
  }
}

document.getElementById('mobile-drawer')?.addEventListener('click', (e) => {
  const panel = document.getElementById('mobile-drawer-panel');
  const path = typeof e.composedPath === 'function' ? e.composedPath() : [];
  const insidePanel = panel && (path.length ? path.includes(panel) : panel.contains(e.target));
  if (panel && !insidePanel) {
    e.currentTarget.close();
  }
});

document.addEventListener('click', (e) => {
  if (window.innerWidth <= 900) return;
  const state = store.getState();
  if (!state.authToken || !state.authUser) return;
  if (state.sidebarCollapsed) return;
  const sidebarEl = document.getElementById('sidebar');
  const menuBtn = document.getElementById('mobile-menu-open');
  const modal = document.getElementById('app-modal');
  const drawer = document.getElementById('mobile-drawer');
  if (modal?.open || drawer?.open) return;
  const path = typeof e.composedPath === 'function' ? e.composedPath() : [];
  const inSidebar = sidebarEl && (path.length ? path.includes(sidebarEl) : sidebarEl.contains(e.target));
  const inMenuBtn = menuBtn && (path.length ? path.includes(menuBtn) : menuBtn.contains(e.target));
  if (inSidebar || inMenuBtn) return;
  store.toggleSidebarCollapse();
});

window.addEventListener('subrosa:open-sos', () => {
  openEmergencySosModal(store);
});

window.addEventListener('subrosa:language-change', (e) => {
  if (e?.detail && typeof store.setLanguage === 'function') {
    store.setLanguage(e.detail);
  } else if (e?.detail) {
    store.state.preferredLanguage = e.detail;
    renderApp();
  }
});

window.addEventListener('subrosa:sign-out', async () => {
  teardownToAuthScreen();
  const shell = document.getElementById('app-shell');
  if (shell) shell.hidden = true;
  await store.logoutSession();
  window.scrollTo({ top: 0, behavior: 'instant' });
  window.location.hash = '#/login';
  showToast('Signed out securely.');
});

window.addEventListener('hashchange', renderApp);
store.subscribe(renderApp);
renderApp();
store.initBackendSync();
initPwa();

setInterval(() => {
  checkDueMedicineReminders(store.getState(), (dose) => {
    showToast(`Time for your medicine: ${dose.hide_name_on_lockscreen ? 'Scheduled dose' : dose.medicine_name}`);
  });
}, 30000);
