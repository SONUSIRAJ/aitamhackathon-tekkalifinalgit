/**
 * SUB ROSA — High-Impact, gsap.com-Inspired GSAP Motion System
 * Uses global window.gsap, window.ScrollTrigger, and window.SplitText via CDN.
 * Zero npm/ES module imports for GSAP.
 *
 * Features:
 * 1. Pinned Horizontal Scroll Showcase on Overview (#ov-explore-features)
 * 2. Kinetic Masked Headline Reveals via SplitText (yPercent: 110 -> 0, expo.out)
 * 3. Crisp Directional Hash-Route Transitions (power4.out glide + stagger)
 * 4. Scroll-Scrubbed Depth on lower cards/tables + Magnetic / 3D Tilt Hover
 * 5. Smooth Progress Bars & Summary Numbers (Daily Steps, SpO2, Profile %, Macros)
 *
 * Safety:
 * - Never animates inside #pulse-studio-frame iframe, camera controls, or SOS alerts.
 * - Reverts SplitText, kills ScrollTriggers, and reverts gsap.context() on every route change.
 * - Respects both prefers-reduced-motion and app data-reduced-motion="true".
 */

const ROUTE_ORDER = [
  'profile',
  'records',
  'documents',
  'symptoms',
  'assistant',
  'follow-up',
  'rppg-scanner',
  'smartwatch',
  'calorie-calculator',
  'prescription-scanner',
  'prescriptions',
  'lab-reports',
  'reports',
  'clinical-review',
  'notifications',
  'settings',
  'about',
  'help',
  'qr-view'
];

const CARD_SELECTOR = [
  '.ov-hero',
  '.surface-card',
  '.sw-card',
  '.sw-packet-drawer',
  '.rec-risk-card',
  '.rec-item-card',
  '.mp-card',
  '.st-card',
  '.ab-card',
  '.ab-feat-card',
  '.ab-member-card',
  '.ha-side-card',
  '.ha-choice-card',
  '.nai-context-card',
  '.nai-food-card',
  '.mr-tl-card'
].join(', ');

const HEADLINE_SELECTOR = [
  '.page-hero-title',
  '.mp-hero__name',
  '.ov-hero__title',
  '#ov-features-heading',
  '.rec-header__title',
  '.ha-title',
  '#hb-sync-heading',
  '.sw-header-row h1'
].join(', ');

const TILT_CARD_SELECTOR = [
  '.ov-showcase-card',
  '.ov-step-card',
  '.surface-card.is-interactive',
  '.ab-feat-card',
  '.nai-food-card',
  '.mp-qr-tile',
  '.rec-item-card:not(.is-completed):not(.is-dismissed)',
  '.ha-choice-card',
  '.mr-tl-card'
].join(', ');

const MAGNETIC_BTN_SELECTOR = [
  '.btn--primary',
  '.btn--teal',
  '.sw-btn-emerald',
  '.sw-call-btn'
].join(', ');

const SOFT_LIFT_BTN_SELECTOR = [
  '.btn--secondary',
  '.btn--danger'
].join(', ');

let pluginsRegistered = false;
let activeContext = null;
let activeMatchMedia = null;
let activeSplits = [];
let activeObserver = null;
let activeResizeObserver = null;
let routeAnimatedKeys = new Set();
let lastRouteKey = null;
let profileLandingMode = 'intro';
let hoverBound = false;
let mediaListenerBound = false;
let activeTiltEl = null;
let activeBtnEl = null;
let refreshTimer = null;
let resizeRefreshTimer = null;
let observerRafId = null;
let sidebarTransitionActive = false;
let suppressTopbarRestore = false;

let topbarLockUntil = 0;

export function setSidebarTransitioning(active) {
  sidebarTransitionActive = Boolean(active);
}

/**
 * Immediately forces the top horizontal bar into full visibility and clears
 * any intro-scrub hidden state so it can never get stuck hidden.
 */
export function forceTopbarVisible({ lockMs = 0 } = {}) {
  topbarLockUntil = lockMs > 0 ? Date.now() + lockMs : 0;
  if (typeof document === 'undefined') return;
  const topbar = document.getElementById('topbar');
  if (!topbar) return;
  topbar.classList.remove('is-intro-scrub', 'is-intro-hidden');
  topbar.style.removeProperty('--topbar-reveal');
  topbar.style.removeProperty('--topbar-offset');
  topbar.style.opacity = '1';
  topbar.style.transform = 'translateY(0)';
  topbar.style.pointerEvents = 'auto';
}

/**
 * Controls whether arriving at #/profile shows the Beating Heart intro ('intro')
 * or glides directly to the Profile content below it ('content').
 */
export function setProfileLandingMode(mode = 'intro') {
  profileLandingMode = mode === 'content' ? 'content' : 'intro';
}

export function consumeProfileLandingMode() {
  const mode = profileLandingMode;
  profileLandingMode = 'intro';
  return mode;
}

function getGsap() {
  if (typeof window === 'undefined' || !window.gsap) return null;
  return window.gsap;
}

function getScrollTrigger() {
  if (typeof window === 'undefined' || !window.ScrollTrigger) return null;
  return window.ScrollTrigger;
}

function getSplitText() {
  if (typeof window === 'undefined' || !window.SplitText) return null;
  return window.SplitText;
}

/**
 * Determine the exact active scroll container.
 * In SUB ROSA's layout (layout.css), .app-shell uses min-block-size: 100dvh with
 * sticky .sidebar/.topbar — so window is the true scroll container unless an
 * ancestor container explicitly has overflow-y: auto|scroll and actually scrolls.
 */
export function getScrollContainer() {
  if (typeof window === 'undefined' || typeof document === 'undefined') return undefined;
  const candidates = [
    document.querySelector('.main-content'),
    document.querySelector('.workspace-column')
  ];
  for (const el of candidates) {
    if (!el) continue;
    const style = window.getComputedStyle(el);
    const scrollsY = style.overflowY === 'auto' || style.overflowY === 'scroll';
    if (scrollsY && el.scrollHeight > el.clientHeight + 2) {
      return el;
    }
  }
  return window;
}

export function prefersReducedMotion() {
  if (typeof window === 'undefined' || typeof document === 'undefined') return true;
  if (document.documentElement.getAttribute('data-reduced-motion') === 'true') return true;
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return false;
  }
}

function canHover() {
  if (typeof window === 'undefined') return false;
  try {
    return window.matchMedia('(hover: hover) and (pointer: fine)').matches;
  } catch {
    return false;
  }
}

function syncGsapFlag(enabled) {
  if (typeof document === 'undefined') return;
  if (enabled) {
    document.documentElement.setAttribute('data-gsap-ready', 'true');
  } else {
    document.documentElement.removeAttribute('data-gsap-ready');
  }
}

function ensureGsapReady() {
  const gsap = getGsap();
  if (!gsap) return null;
  if (!pluginsRegistered) {
    const plugins = [];
    const st = getScrollTrigger();
    const split = getSplitText();
    if (st) plugins.push(st);
    if (split) plugins.push(split);
    if (plugins.length) {
      try {
        gsap.registerPlugin(...plugins);
        if (st && typeof st.config === 'function') {
          st.config({ ignoreMobileResize: true });
        }
      } catch {
        // continue with core gsap if registration fails
      }
    }
    pluginsRegistered = true;
  }
  gsap.defaults({ overwrite: 'auto' });
  return gsap;
}

function isDisabledControl(el) {
  return Boolean(
    !el ||
      el.disabled ||
      el.getAttribute?.('aria-disabled') === 'true' ||
      el.closest?.('[disabled], [aria-disabled="true"]')
  );
}

function isProtectedElement(el) {
  if (!el) return true;
  if (el.closest?.('.sw-sos-banner, #sw-alert-slot, #sw-packet-log-slot')) return true;
  // Never animate or transform the Pulse Studio rPPG iframe or its wrapper card
  if (el.id === 'pulse-studio-frame' || el.querySelector?.('#pulse-studio-frame')) return true;
  return false;
}

function isPinnedShowcase(el) {
  return Boolean(
    el &&
      (el.id === 'ov-explore-features' ||
        el.id === 'heart-intro-stage' ||
        el.classList?.contains('ov-showcase') ||
        el.classList?.contains('heart-stage'))
  );
}

function getStickyTopbarHeight() {
  return 0;
}

function getRouteDirection(prevRoute, nextRoute) {
  if (!prevRoute || prevRoute === nextRoute) return 0;
  const prevIdx = ROUTE_ORDER.indexOf(prevRoute);
  const nextIdx = ROUTE_ORDER.indexOf(nextRoute);
  if (prevIdx === -1 || nextIdx === -1) return 1;
  return nextIdx >= prevIdx ? 1 : -1;
}

function getStickyTopbarOffset() {
  const topbar = document.getElementById('topbar');
  if (!topbar) return 92;
  const rect = topbar.getBoundingClientRect();
  return Math.max(76, Math.round(rect.bottom)) + 16;
}

function resetTiltElement(el = activeTiltEl) {
  if (!el) return;
  const gsap = getGsap();
  if (gsap && !prefersReducedMotion()) {
    gsap.to(el, {
      rotationX: 0,
      rotationY: 0,
      y: 0,
      duration: 0.42,
      ease: 'expo.out',
      clearProps: 'transform'
    });
  } else if (gsap) {
    gsap.killTweensOf(el);
    gsap.set(el, { clearProps: 'transform' });
  } else {
    el.style.transform = '';
  }
  el.style.removeProperty('--tilt-x');
  el.style.removeProperty('--tilt-y');
  if (el === activeTiltEl) activeTiltEl = null;
}

function resetButtonElement(el = activeBtnEl) {
  if (!el) return;
  const gsap = getGsap();
  if (gsap && !prefersReducedMotion()) {
    gsap.to(el, {
      x: 0,
      y: 0,
      duration: 0.36,
      ease: 'expo.out',
      clearProps: 'transform'
    });
  } else if (gsap) {
    gsap.killTweensOf(el);
    gsap.set(el, { clearProps: 'transform' });
  } else {
    el.style.transform = '';
  }
  if (el === activeBtnEl) activeBtnEl = null;
}

function clearTimers() {
  if (refreshTimer !== null) {
    window.clearTimeout(refreshTimer);
    refreshTimer = null;
  }
  if (resizeRefreshTimer !== null) {
    window.clearTimeout(resizeRefreshTimer);
    resizeRefreshTimer = null;
  }
}

function disconnectObservers() {
  if (observerRafId !== null) {
    window.cancelAnimationFrame(observerRafId);
    observerRafId = null;
  }
  if (activeObserver) {
    activeObserver.disconnect();
    activeObserver = null;
  }
  if (activeResizeObserver) {
    activeResizeObserver.disconnect();
    activeResizeObserver = null;
  }
}

function revertSplits() {
  if (!activeSplits.length) return;
  activeSplits.forEach((split) => {
    try {
      split.revert();
    } catch {
      // safe cleanup
    }
  });
  activeSplits = [];
}

/**
 * Clean up all SplitText wrappers, ScrollTriggers, gsap.context(), observers,
 * and lingering inline transforms/opacities so no element can get stuck hidden.
 */
export function resetMotionState(root) {
  lastRouteKey = null;
  routeAnimatedKeys = new Set();
  profileLandingMode = 'intro';
  cleanupPageMotion(root);
  forceTopbarVisible();
}

export function cleanupPageMotion(root, { preserveTopbar = false } = {}) {
  clearTimers();
  disconnectObservers();
  resetTiltElement();
  resetButtonElement();

  if (prefersReducedMotion()) {
    syncGsapFlag(false);
  }

  suppressTopbarRestore = Boolean(preserveTopbar);

  if (activeMatchMedia) {
    try {
      activeMatchMedia.revert();
    } catch {
      // safe cleanup
    }
    activeMatchMedia = null;
  }

  if (activeContext) {
    try {
      activeContext.revert();
    } catch {
      // safe cleanup
    }
    activeContext = null;
  }

  const st = getScrollTrigger();
  if (st) {
    try {
      st.getAll().forEach((trigger) => trigger.kill(true));
    } catch {
      // safe cleanup
    }
  }

  revertSplits();
  if (!preserveTopbar) {
    forceTopbarVisible();
  }
  suppressTopbarRestore = false;

  const gsap = getGsap();
  if (gsap && root) {
    const targets = root.querySelectorAll(
      `${CARD_SELECTOR}, ${HEADLINE_SELECTOR}, .ov-showcase__head, .ov-showcase__track, .ov-showcase__progress-fill, .ov-step-card, .ov-checklist__item, .progress-fill, .sw-stepbar-fill, .sw-sleep-seg, .sw-ring-fill, .hi-heart-rig, .hi-heart-beat, .hi-heart-halo, .hi-ring, .hi-reveal-layer, .hi-reveal-card, .hi-scroll-cue, .hi-scroll-progress__fill`
    );
    if (targets.length) {
      gsap.killTweensOf(targets);
      gsap.set(targets, {
        clearProps: 'opacity,visibility,transform,transition,strokeDashoffset,clipPath'
      });
    }
  }
}

function collectTopLevelCards(root) {
  const all = Array.from(root.querySelectorAll(CARD_SELECTOR));
  const picked = new Set();
  const result = [];
  for (const el of all) {
    if (isProtectedElement(el)) continue;
    let parent = el.parentElement;
    let nested = false;
    while (parent && parent !== root) {
      if (picked.has(parent) || parent.matches?.(CARD_SELECTOR)) {
        nested = true;
        break;
      }
      parent = parent.parentElement;
    }
    if (!nested) {
      picked.add(el);
      result.push(el);
    }
  }
  return result;
}

/**
 * Kinetic masked headline reveal using GSAP SplitText 3.15.1 (`mask: 'words'`).
 * Snaps each word upward out of an overflow:hidden mask with fast expo.out easing.
 */
function animateHeadlines(gsap, SplitText, root) {
  const headings = Array.from(root.querySelectorAll(HEADLINE_SELECTOR)).filter(
    (el) => !isProtectedElement(el) && (el.textContent || '').trim().length > 0
  );
  if (!headings.length) return;

  headings.forEach((el, idx) => {
    // Only split headings visible near the top so below-fold headings stay clean
    const isHeroOrTitle = idx === 0 || el.matches('.page-hero-title, .mp-hero__name, .ov-hero__title, .rec-header__title, .ha-title, #hb-sync-heading, .sw-header-row h1');
    if (SplitText && isHeroOrTitle) {
      try {
        const split = new SplitText(el, { type: 'words', mask: 'words' });
        if (split?.words?.length) {
          activeSplits.push(split);
          gsap.fromTo(
            split.words,
            { yPercent: 112 },
            {
              yPercent: 0,
              duration: 0.56,
              delay: idx * 0.05,
              stagger: 0.042,
              ease: 'expo.out',
              clearProps: 'transform'
            }
          );
          return;
        }
      } catch {
        // fall through to clean snap reveal if SplitText cannot split node
      }
    }

    gsap.fromTo(
      el,
      { y: 18, opacity: 0.2 },
      {
        y: 0,
        opacity: 1,
        duration: 0.45,
        delay: idx * 0.04,
        ease: 'expo.out',
        clearProps: 'transform,opacity'
      }
    );
  });
}

/**
 * Ultrahuman-style 1:1 scroll-controlled "Beating Heart" opening stage on #/profile.
 * Uses gsap.matchMedia() to honor prefers-reduced-motion cleanly and keeps the
 * continuous lub-dub heartbeat loop isolated on inner elements while scrolling moves
 * the outer rig aside.
 */
function initHeartIntroStage(gsap, ScrollTrigger, root) {
  const stage = root.querySelector('#heart-intro-stage');
  const shell = document.getElementById('app-shell');
  if (!stage || !ScrollTrigger || shell?.hidden || stage.getBoundingClientRect().height < 40) return;

  const rig = stage.querySelector('#hi-heart-rig');
  const beatEl = stage.querySelector('#hi-heart-beat');
  const haloEl = stage.querySelector('#hi-heart-halo');
  const ring1 = stage.querySelector('#hi-ring-1');
  const ring2 = stage.querySelector('#hi-ring-2');
  const ring3 = stage.querySelector('#hi-ring-3');
  const arcSlow = stage.querySelector('.hi-arc-spin-slow');
  const arcRev = stage.querySelector('.hi-arc-spin-rev');
  const ecgLive = stage.querySelector('#hi-ecg-live');
  const topLabel = stage.querySelector('.hi-topbar-label');
  const revealLayer = stage.querySelector('#hi-reveal-layer');
  const revealCard = stage.querySelector('#hi-reveal-card');
  const scrollCue = stage.querySelector('#hi-scroll-cue');
  const progressFill = stage.querySelector('#hi-scroll-progress-fill');
  if (!rig || !beatEl || !revealLayer) return;

  const rawBpm = Number(stage.getAttribute('data-bpm') || 76);
  const bpm = Number.isFinite(rawBpm) ? Math.min(150, Math.max(42, rawBpm)) : 76;
  const period = 60 / bpm; // exact beat period in seconds
  const scrollerEl = getScrollContainer();

  if (activeMatchMedia) {
    try {
      activeMatchMedia.revert();
    } catch {
      // ignore
    }
  }

  activeMatchMedia = gsap.matchMedia();
  activeMatchMedia.add('(prefers-reduced-motion: no-preference)', () => {
    if (document.documentElement.getAttribute('data-reduced-motion') === 'true') {
      return;
    }

    // 1. Continuous realistic double-beat ("lub-dub") pump loop synced to BPM
    gsap.set(beatEl, { scale: 1, transformOrigin: '50% 52%' });
    if (haloEl) gsap.set(haloEl, { scale: 1, opacity: 0.65 });
    const beatTl = gsap.timeline({ repeat: -1 });
    beatTl
      .to(beatEl, { scale: 1.095, duration: period * 0.09, ease: 'power2.out' }, 0)
      .to(haloEl, { scale: 1.24, opacity: 1, duration: period * 0.09, ease: 'power2.out' }, 0)
      .to(beatEl, { scale: 1.02, duration: period * 0.08, ease: 'power1.inOut' }, period * 0.09)
      .to(haloEl, { scale: 1.08, opacity: 0.78, duration: period * 0.08, ease: 'power1.inOut' }, period * 0.09)
      .to(beatEl, { scale: 1.062, duration: period * 0.075, ease: 'power2.out' }, period * 0.17)
      .to(haloEl, { scale: 1.18, opacity: 0.96, duration: period * 0.075, ease: 'power2.out' }, period * 0.17)
      .to(beatEl, { scale: 1, duration: period * 0.21, ease: 'power2.inOut' }, period * 0.245)
      .to(haloEl, { scale: 1, opacity: 0.65, duration: period * 0.21, ease: 'power2.inOut' }, period * 0.245)
      .to({}, { duration: period * 0.545 });

    // 2. Subtle counter-rotating hairline arc accents
    if (arcSlow) {
      gsap.to(arcSlow, { rotation: 360, duration: 24, repeat: -1, ease: 'none', transformOrigin: '50% 50%' });
    }
    if (arcRev) {
      gsap.to(arcRev, { rotation: -360, duration: 18, repeat: -1, ease: 'none', transformOrigin: '50% 50%' });
    }

    // 3. Minimalist ECG trace sweep synced to heartbeat period
    if (ecgLive && typeof ecgLive.getTotalLength === 'function') {
      try {
        const len = ecgLive.getTotalLength();
        if (len > 0) {
          gsap.fromTo(
            ecgLive,
            { strokeDasharray: `${len * 0.42} ${len * 1.4}`, strokeDashoffset: len * 0.55 },
            {
              strokeDashoffset: -len * 1.25,
              duration: Math.max(1.1, period * 1.55),
              repeat: -1,
              ease: 'none'
            }
          );
        }
      } catch {
        // skip if SVG path cannot be measured
      }
    }

    // 4. Master 1:1 scroll-scrubbed pinned choreography (0% -> 100%)
    const isDesktop = () => window.innerWidth >= 900;
    const topbar = document.getElementById('topbar');
    const TOPBAR_START = 0.08;
    const TOPBAR_DURATION = 0.4;
    const topbarProxy = { reveal: 0 };

    const applyTopbarReveal = (rawReveal) => {
      if (!topbar) return;
      if (Date.now() < topbarLockUntil) return;
      const clamped = Math.max(0, Math.min(1, rawReveal));
      const hidden = clamped < 0.15;
      topbar.style.opacity = '';
      topbar.style.transform = '';
      topbar.classList.add('is-intro-scrub');
      topbar.classList.toggle('is-intro-hidden', hidden);
      topbar.style.setProperty('--topbar-reveal', clamped.toFixed(4));
      topbar.style.setProperty('--topbar-offset', `${(-10 * (1 - clamped)).toFixed(2)}px`);
      topbar.style.pointerEvents = hidden ? 'none' : 'auto';
      if (hidden) {
        const pop = document.getElementById('profile-menu-dropdown');
        const btn = document.getElementById('profile-menu-btn');
        if (pop && !pop.hidden) {
          pop.hidden = true;
          btn?.setAttribute('aria-expanded', 'false');
        }
        const srch = document.getElementById('global-search-results');
        if (srch && !srch.hidden) srch.hidden = true;
      }
    };

    const revealFromProgress = (p) =>
      Math.max(0, Math.min(1, (p - TOPBAR_START) / TOPBAR_DURATION));

    const spotlightOrigin = () => (isDesktop() ? '30% 50%' : '50% 28%');

    gsap.set(revealLayer, { clipPath: `circle(0% at ${spotlightOrigin()})` });
    if (progressFill) gsap.set(progressFill, { scaleX: 0, transformOrigin: '0% 50%' });

    const keepTopbarVisible = profileLandingMode === 'content' || (window.scrollY || 0) >= 24;
    if (keepTopbarVisible) {
      forceTopbarVisible({ lockMs: profileLandingMode === 'content' ? 900 : 0 });
    } else {
      applyTopbarReveal(0);
    }

    const master = gsap.timeline({
      defaults: { ease: 'none' },
      scrollTrigger: {
        id: 'profile-heart-intro',
        trigger: stage,
        scroller: scrollerEl,
        start: () => `top ${getStickyTopbarHeight()}px`,
        end: () => `+=${Math.max(1150, Math.round(window.innerHeight * 1.85))}`,
        pin: true,
        pinSpacing: true,
        scrub: 1,
        anticipatePin: 1,
        invalidateOnRefresh: true,
        onRefresh: (self) => {
          if (Date.now() >= topbarLockUntil) {
            if (self.progress >= 0.99) {
              forceTopbarVisible();
            } else {
              applyTopbarReveal(revealFromProgress(self.progress));
            }
          }
        },
        onLeave: () => {
          forceTopbarVisible();
        },
        onEnterBack: (self) => {
          if (Date.now() >= topbarLockUntil) {
            applyTopbarReveal(revealFromProgress(self.progress));
          }
        },
        onLeaveBack: () => {
          if (Date.now() >= topbarLockUntil) {
            applyTopbarReveal(0);
          }
        }
      }
    });

    // Smoothly fade & glide the top bar in while retiring the quiet SUB ROSA kicker so they never overlap
    if (topbar) {
      master.fromTo(
        topbarProxy,
        { reveal: 0 },
        {
          reveal: 1,
          duration: TOPBAR_DURATION,
          ease: 'none',
          onUpdate: () => applyTopbarReveal(topbarProxy.reveal)
        },
        TOPBAR_START
      );
    }
    if (topLabel) {
      master.to(topLabel, { opacity: 0, y: -12, duration: 0.18, ease: 'none' }, TOPBAR_START);
    }

    // Bottom cue fades early & progress hairline tracks 0% -> 100%
    if (scrollCue) {
      master.to(scrollCue, { opacity: 0, y: -12, duration: 0.16, ease: 'none' }, 0);
    }
    if (progressFill) {
      master.to(progressFill, { scaleX: 1, duration: 1, ease: 'none' }, 0);
    }

    // Phase 1 (0% -> 45%): Rings expand outward + heart rig glides aside (center -> left)
    if (ring1) master.to(ring1, { scale: 1.24, opacity: 0.55, duration: 0.45, ease: 'none' }, 0);
    if (ring2) master.to(ring2, { scale: 1.42, opacity: 0.42, duration: 0.45, ease: 'none' }, 0);
    if (ring3) master.to(ring3, { scale: 1.62, opacity: 0.24, duration: 0.45, ease: 'none' }, 0);

    master.to(
      rig,
      {
        x: () => (isDesktop() ? -Math.min(stage.clientWidth * 0.22, 285) : 0),
        y: () => (isDesktop() ? 0 : -Math.min(stage.clientHeight * 0.21, 145)),
        scale: () => (isDesktop() ? 0.78 : 0.64),
        duration: 0.45,
        ease: 'none'
      },
      0
    );

    // Phase 2 (35% -> 80%): Ultrahuman circular spotlight blooms outward from the heart's resting center
    master.fromTo(
      revealLayer,
      { clipPath: () => `circle(0% at ${spotlightOrigin()})` },
      { clipPath: () => `circle(150% at ${spotlightOrigin()})`, duration: 0.45, ease: 'none' },
      0.35
    );

    if (revealCard) {
      master.fromTo(
        revealCard,
        { x: () => (isDesktop() ? 28 : 0), y: () => (isDesktop() ? 0 : 22), opacity: 0.25 },
        { x: 0, y: 0, opacity: 1, duration: 0.34, ease: 'none' },
        0.38
      );
    }

    // Phase 3 (80% -> 100%): Calm settle before seamless unpin into My Profile content below
    master.to(
      rig,
      {
        scale: () => (isDesktop() ? 0.74 : 0.62),
        duration: 0.2,
        ease: 'none'
      },
      0.8
    );

    return () => {
      beatTl.kill();
      if (!suppressTopbarRestore && Date.now() >= topbarLockUntil) {
        forceTopbarVisible();
      }
    };
  });
}

/**
 * Pinned Horizontal Scroll Showcase on About SUB ROSA (#ov-explore-features).
 * Locks cleanly below the sticky topbar and scrubs the card track horizontally.
 */
function initPinnedHorizontalShowcase(gsap, ScrollTrigger, root) {
  const showcase = root.querySelector('#ov-explore-features.ov-showcase');
  const viewport = root.querySelector('#ov-showcase-viewport');
  const track = root.querySelector('#ov-showcase-track');
  const progressFill = root.querySelector('#ov-showcase-progress');
  const indexEl = root.querySelector('#ov-showcase-index');
  if (!showcase || !viewport || !track || !ScrollTrigger) return;

  const cards = Array.from(track.querySelectorAll('.ov-showcase-card'));
  if (cards.length < 2) return;

  const scrollerEl = getScrollContainer();
  const getMaxScroll = () => Math.max(0, track.scrollWidth - viewport.clientWidth);

  // Subtle masked reveal on the showcase header
  const head = showcase.querySelector('.ov-showcase__head');
  if (head) {
    gsap.fromTo(
      head,
      { y: 14, opacity: 0.4 },
      {
        y: 0,
        opacity: 1,
        duration: 0.42,
        ease: 'power4.out',
        clearProps: 'transform,opacity',
        scrollTrigger: {
          trigger: showcase,
          scroller: scrollerEl,
          start: 'top 92%',
          once: true
        }
      }
    );
  }

  // Only pin when track overflows the viewport horizontally
  gsap.set(track, { x: 0 });
  if (progressFill) {
    gsap.set(progressFill, { scaleX: 0, transformOrigin: '0% 50%' });
  }

  gsap.to(track, {
    x: () => -getMaxScroll(),
    ease: 'none',
    scrollTrigger: {
      id: 'ov-horizontal-showcase',
      trigger: showcase,
      scroller: scrollerEl,
      start: () => `top ${getStickyTopbarOffset()}px`,
      end: () => `+=${Math.max(480, Math.round(getMaxScroll() * 1.15))}`,
      pin: true,
      pinSpacing: true,
      scrub: 1,
      anticipatePin: 1,
      invalidateOnRefresh: true,
      onRefresh: (self) => {
        if (progressFill) {
          gsap.set(progressFill, { scaleX: self.progress || 0 });
        }
      },
      onUpdate: (self) => {
        if (progressFill) {
          gsap.set(progressFill, { scaleX: self.progress });
        }
        if (indexEl) {
          const total = cards.length;
          const current = Math.min(total, Math.max(1, Math.floor(self.progress * (total - 0.001)) + 1));
          indexEl.textContent = String(current).padStart(2, '0');
        }
      }
    }
  });
}

/**
 * Animate numeric readouts smoothly from 0 -> target while keeping exact units/format.
 * Always restores exact original text when cancelled/reverted.
 */
function animateNumberNode(gsap, ctx, el, { key, pattern }) {
  if (!el || routeAnimatedKeys.has(key)) return;
  if (el.childNodes.length !== 1 || el.firstChild?.nodeType !== 3) return;
  const originalText = el.textContent;
  const match = originalText.trim().match(pattern);
  if (!match) return;

  const rawNum = match[1].replace(/,/g, '');
  const target = Number(rawNum);
  if (!Number.isFinite(target) || target <= 0) return;

  routeAnimatedKeys.add(key);
  const suffix = match[2] || '';
  const decimalMatch = rawNum.match(/\.(\d+)/);
  const decimals = decimalMatch ? decimalMatch[1].length : 0;
  const counter = { value: 0 };

  const renderVal = (val) => {
    const formatted = decimals > 0 ? val.toFixed(decimals) : Math.round(val).toLocaleString();
    el.textContent = `${formatted}${suffix}`;
  };

  renderVal(0);
  gsap.to(counter, {
    value: target,
    duration: 0.58,
    delay: 0.06,
    ease: 'expo.out',
    onUpdate: () => renderVal(counter.value),
    onComplete: () => {
      el.textContent = originalText;
    }
  });

  if (ctx) {
    ctx.add(() => () => {
      el.textContent = originalText;
    });
  }
}

function animateBarsAndNumbers(gsap, ctx, scope, routeKey) {
  if (!scope) return;
  const ScrollTrigger = getScrollTrigger();
  const scrollerEl = getScrollContainer();
  const foldLine = (window.innerHeight || 800) * 0.92;

  const playProgressBar = (el, { delay = 0.06, duration = 0.65 } = {}) => {
    const play = () => {
      gsap.fromTo(
        el,
        { scaleX: 0, transformOrigin: '0% 50%' },
        {
          scaleX: 1,
          duration,
          delay,
          ease: 'power3.out',
          clearProps: 'transform,transition'
        }
      );
    };
    gsap.set(el, { transition: 'none', scaleX: 0, transformOrigin: '0% 50%' });
    const rect = el.getBoundingClientRect();
    if (!ScrollTrigger || rect.top < foldLine) {
      play();
    } else {
      ScrollTrigger.create({
        trigger: el.closest('.sw-summary-block, .progress-track, .sw-stepbar-svg, .sw-sleep-bar') || el,
        scroller: scrollerEl,
        start: 'top 92%',
        once: true,
        onEnter: play
      });
    }
  };

  // 1. Standard HTML progress bars (skip SOS countdown & live measurement timers)
  scope.querySelectorAll('.progress-fill').forEach((bar, idx) => {
    if (isProtectedElement(bar)) return;
    if (bar.closest('.sw-sos-track, .sw-progress-panel')) return;
    const pct = parseFloat(bar.style.width || '');
    if (!Number.isFinite(pct) || pct <= 0) return;
    const key = `${routeKey}:progress:${bar.closest('[id]')?.id || idx}`;
    if (routeAnimatedKeys.has(key)) return;
    routeAnimatedKeys.add(key);

    playProgressBar(bar, { duration: 0.62 });
  });

  // 2. Smartwatch Daily Steps SVG bar (scroll-triggered from 0 width -> exact %)
  const stepBar = scope.querySelector('.sw-stepbar-fill');
  if (stepBar && !routeAnimatedKeys.has(`${routeKey}:stepbar`)) {
    const svgW = parseFloat(stepBar.getAttribute('width') || '0');
    if (Number.isFinite(svgW) && svgW > 0) {
      routeAnimatedKeys.add(`${routeKey}:stepbar`);
      playProgressBar(stepBar, { duration: 0.72 });
    }
  }

  // 3. Smartwatch Sleep Stacked Bar segments (scroll-triggered stagger)
  const sleepSegs = Array.from(scope.querySelectorAll('.sw-sleep-seg'));
  if (sleepSegs.length && !routeAnimatedKeys.has(`${routeKey}:sleepbar`)) {
    routeAnimatedKeys.add(`${routeKey}:sleepbar`);
    sleepSegs.forEach((seg, i) => {
      playProgressBar(seg, { delay: 0.04 + i * 0.07, duration: 0.52 });
    });
  }

  // 4. Smartwatch SpO2 Ring Gauge (scroll-triggered)
  const ringFill = scope.querySelector('.sw-ring-fill');
  if (ringFill && !routeAnimatedKeys.has(`${routeKey}:spo2ring`)) {
    const dashArray = parseFloat(ringFill.getAttribute('stroke-dasharray') || '0');
    const dashOffset = parseFloat(ringFill.getAttribute('stroke-dashoffset') || '0');
    if (Number.isFinite(dashArray) && Number.isFinite(dashOffset) && dashArray > 0 && dashOffset < dashArray) {
      routeAnimatedKeys.add(`${routeKey}:spo2ring`);
      const playRing = () => {
        gsap.fromTo(
          ringFill,
          { strokeDashoffset: dashArray },
          { strokeDashoffset: dashOffset, duration: 0.72, delay: 0.06, ease: 'power3.out', clearProps: 'transition' }
        );
      };
      gsap.set(ringFill, { transition: 'none', strokeDashoffset: dashArray });
      if (!ScrollTrigger || ringFill.getBoundingClientRect().top < foldLine) {
        playRing();
      } else {
        ScrollTrigger.create({
          trigger: ringFill.closest('.sw-card, .sw-spo2-gauge') || ringFill,
          scroller: scrollerEl,
          start: 'top 92%',
          once: true,
          onEnter: playRing
        });
      }
    }
  }

  const ringText = scope.querySelector('.sw-ring-text');
  if (ringText) {
    animateNumberNode(gsap, ctx, ringText, {
      key: `${routeKey}:spo2text`,
      pattern: /^(\d{1,3})(%)$/
    });
  }

  // 5. Smartwatch Daily Steps & Activity Summary Numbers
  scope.querySelectorAll('.sw-summary-block').forEach((block) => {
    const label = block.querySelector('.sw-summary-label')?.textContent?.trim() || '';
    if (/daily steps/i.test(label)) {
      const valEl = block.querySelector('.sw-summary-value');
      if (valEl) {
        animateNumberNode(gsap, ctx, valEl, {
          key: `${routeKey}:daily-steps`,
          pattern: /^([\d,]+)(\s*\/\s*[\d,]+)$/
        });
      }
      block.querySelectorAll('.sw-activity-meta > span').forEach((span, idx) => {
        animateNumberNode(gsap, ctx, span, {
          key: `${routeKey}:activity-meta:${idx}`,
          pattern: /^([\d.,]+)(\s*(?:km|kcal))$/i
        });
      });
    }
  });

  // 6. Profile Core Completion Badge
  scope.querySelectorAll('.badge').forEach((badge) => {
    if (/%\s*Core Complete/i.test(badge.textContent || '')) {
      animateNumberNode(gsap, ctx, badge, {
        key: `${routeKey}:profile-pct`,
        pattern: /^(\d{1,3})(% Core Complete)$/i
      });
    }
  });

  // 7. Nutrition AI Macro Summary Pills
  scope.querySelectorAll('.nai-macro-pill__val').forEach((valEl, idx) => {
    animateNumberNode(gsap, ctx, valEl, {
      key: `${routeKey}:nai-macro:${idx}`,
      pattern: /^([\d.,]+)(\s*(?:kcal|g|mg))$/i
    });
  });

  // 8. Overview miniature workspace tile counters
  scope.querySelectorAll('.ov-preview__tile-val').forEach((valEl, idx) => {
    if (/^\d+$/.test((valEl.textContent || '').trim())) {
      animateNumberNode(gsap, ctx, valEl, {
        key: `${routeKey}:ov-preview:${idx}`,
        pattern: /^(\d+)()$/
      });
    }
  });
}

function observeAsyncAndLayout(root, routeKey, ScrollTrigger) {
  disconnectObservers();
  if (!root) return;

  if (typeof MutationObserver !== 'undefined') {
    activeObserver = new MutationObserver((mutations) => {
      const hasAddedElement = mutations.some((m) =>
        Array.from(m.addedNodes).some((n) => n.nodeType === 1)
      );
      if (!hasAddedElement || observerRafId !== null) return;

      observerRafId = window.requestAnimationFrame(() => {
        observerRafId = null;
        if (prefersReducedMotion()) {
          cleanupPageMotion(root);
          return;
        }
        const gsap = ensureGsapReady();
        if (!gsap || !activeContext) return;
        activeContext.add(() => {
          animateBarsAndNumbers(gsap, activeContext, root, routeKey);
        });
      });
    });
    activeObserver.observe(root, { childList: true, subtree: true });
  }

  // Keep ScrollTrigger pin coordinates synced on sidebar collapse or viewport resize
  if (typeof ResizeObserver !== 'undefined' && ScrollTrigger) {
    const main = document.querySelector('.main-content') || root;
    let lastW = Math.round(main.getBoundingClientRect().width);
    let lastH = Math.round(main.getBoundingClientRect().height);
    activeResizeObserver = new ResizeObserver(() => {
      const nextW = Math.round(main.getBoundingClientRect().width);
      const nextH = Math.round(main.getBoundingClientRect().height);
      if (Math.abs(nextW - lastW) < 4 && Math.abs(nextH - lastH) < 12) return;
      lastW = nextW;
      lastH = nextH;
      if (sidebarTransitionActive) return;
      if (resizeRefreshTimer !== null) window.clearTimeout(resizeRefreshTimer);
      resizeRefreshTimer = window.setTimeout(() => {
        resizeRefreshTimer = null;
        try {
          ScrollTrigger.refresh();
        } catch {
          // ignore
        }
      }, 180);
    });
    activeResizeObserver.observe(main);
  }
}

/**
 * Main page-entrance orchestrator called on hash route changes & initial load.
 */
export function animatePageEnter(root, routeKey) {
  if (!root || document.getElementById('app-shell')?.hidden) return false;

  const direction = getRouteDirection(lastRouteKey, routeKey);
  lastRouteKey = routeKey;

  const preserveTopbarOnEnter =
    routeKey === 'profile' &&
    profileLandingMode === 'intro' &&
    (window.scrollY || 0) < 24;
  cleanupPageMotion(root, { preserveTopbar: preserveTopbarOnEnter });
  routeAnimatedKeys = new Set();

  if (prefersReducedMotion()) {
    syncGsapFlag(false);
    return true;
  }

  const gsap = ensureGsapReady();
  if (!gsap) {
    syncGsapFlag(false);
    return false;
  }

  syncGsapFlag(true);
  const ScrollTrigger = getScrollTrigger();
  const SplitText = getSplitText();
  const scrollerEl = getScrollContainer();

  activeContext = gsap.context(() => {}, root);
  activeContext.add(() => {
    // 1. Kinetic masked headline reveals (SplitText words snapping up)
    animateHeadlines(gsap, SplitText, root);

    // 2. Crisp directional entrance for top-level cards (never transform pinned showcase or iframe card)
    const cards = collectTopLevelCards(root);
    const viewportThreshold = (window.innerHeight || 800) * 0.92;
    const aboveFold = [];
    const belowFold = [];

    for (const card of cards) {
      if (isPinnedShowcase(card)) continue;
      const rect = card.getBoundingClientRect();
      if (rect.top < viewportThreshold) {
        aboveFold.push(card);
      } else {
        belowFold.push(card);
      }
    }

    if (aboveFold.length) {
      gsap.fromTo(
        aboveFold,
        { y: 14, opacity: 0.85 },
        {
          y: 0,
          opacity: 1,
          duration: 0.4,
          stagger: Math.min(0.045, 0.18 / Math.max(1, aboveFold.length)),
          ease: 'power3.out',
          clearProps: 'transform,opacity'
        }
      );
    }

    // 3. About page step cards & hero checklist crisp micro-stagger
    const steps = Array.from(root.querySelectorAll('.ov-step-card'));
    if (steps.length) {
      gsap.fromTo(
        steps,
        { y: 14, opacity: 0.85 },
        {
          y: 0,
          opacity: 1,
          duration: 0.38,
          delay: 0.06,
          stagger: 0.04,
          ease: 'power3.out',
          clearProps: 'transform,opacity'
        }
      );
    }

    const checklist = Array.from(root.querySelectorAll('.ov-checklist__item'));
    if (checklist.length) {
      gsap.fromTo(
        checklist,
        { x: 14, opacity: 0.85 },
        {
          x: 0,
          opacity: 1,
          duration: 0.34,
          delay: 0.06,
          stagger: 0.03,
          ease: 'power3.out',
          clearProps: 'transform,opacity'
        }
      );
    }

    // 4. Route-specific pinned stages
    if (routeKey === 'profile') {
      initHeartIntroStage(gsap, ScrollTrigger, root);
    } else if (routeKey === 'about') {
      initPinnedHorizontalShowcase(gsap, ScrollTrigger, root);
    }

    // 5. Smooth GSAP fade + glide-up reveal on lower cards & sections after scrolling
    belowFold.forEach((card, idx) => {
      if (ScrollTrigger) {
        gsap.fromTo(
          card,
          { opacity: 0, y: 28, scale: 0.975, transformOrigin: 'center top' },
          {
            opacity: 1,
            y: 0,
            scale: 1,
            duration: 0.72,
            delay: Math.min(idx % 3, 2) * 0.06,
            ease: 'power3.out',
            clearProps: 'transform,opacity',
            scrollTrigger: {
              trigger: card,
              scroller: scrollerEl,
              start: 'top 90%',
              once: true
            }
          }
        );
      } else {
        gsap.fromTo(
          card,
          { opacity: 0, y: 18 },
          { opacity: 1, y: 0, duration: 0.55, ease: 'power3.out', clearProps: 'transform,opacity' }
        );
      }
    });

    // 6. Progress bars & summary numbers
    animateBarsAndNumbers(gsap, activeContext, root, routeKey);
  });

  observeAsyncAndLayout(root, routeKey, ScrollTrigger);

  // Ensure ScrollTrigger accurately measures after layout & fonts settle
  if (ScrollTrigger) {
    window.requestAnimationFrame(() => {
      try {
        ScrollTrigger.refresh();
      } catch {
        // ignore
      }
    });
    refreshTimer = window.setTimeout(() => {
      refreshTimer = null;
      try {
        ScrollTrigger.refresh();
      } catch {
        // ignore
      }
    }, 160);
  }

  return true;
}

/**
 * Lightweight re-attachment for same-route innerHTML updates (e.g. when backend sync
 * finishes refreshing Overview or Profile data). Re-attaches the Overview pinned
 * horizontal showcase and ScrollTrigger depth without replaying route glides or SplitText.
 */
export function refreshPageMotion(root, routeKey) {
  if (!root || document.getElementById('app-shell')?.hidden) return;
  if (prefersReducedMotion()) {
    cleanupPageMotion(root);
    return;
  }
  const gsap = ensureGsapReady();
  if (!gsap) {
    syncGsapFlag(false);
    return;
  }
  syncGsapFlag(true);
  const ScrollTrigger = getScrollTrigger();
  const scrollerEl = getScrollContainer();

  activeContext = gsap.context(() => {}, root);
  activeContext.add(() => {
    if (routeKey === 'profile') {
      initHeartIntroStage(gsap, ScrollTrigger, root);
    } else if (routeKey === 'about') {
      initPinnedHorizontalShowcase(gsap, ScrollTrigger, root);
    }

    const cards = collectTopLevelCards(root);
    const viewportThreshold = (window.innerHeight || 800) * 0.92;
    for (let idx = 0; idx < cards.length; idx++) {
      const card = cards[idx];
      if (isPinnedShowcase(card)) continue;
      if (card.getBoundingClientRect().top >= viewportThreshold && ScrollTrigger) {
        gsap.fromTo(
          card,
          { opacity: 0, y: 28, scale: 0.975, transformOrigin: 'center top' },
          {
            opacity: 1,
            y: 0,
            scale: 1,
            duration: 0.72,
            delay: Math.min(idx % 3, 2) * 0.06,
            ease: 'power3.out',
            clearProps: 'transform,opacity',
            scrollTrigger: {
              trigger: card,
              scroller: scrollerEl,
              start: 'top 90%',
              once: true
            }
          }
        );
      }
    }

    animateBarsAndNumbers(gsap, activeContext, root, routeKey);
  });

  observeAsyncAndLayout(root, routeKey, ScrollTrigger);

  if (ScrollTrigger) {
    window.requestAnimationFrame(() => {
      try {
        ScrollTrigger.refresh();
      } catch {
        // ignore
      }
    });
  }
}

/**
 * Delegated tactile 3D tilt hover on showcase/interactive cards and magnetic
 * pull on primary CTA buttons. Attached once globally; zero click interference.
 */
export function initGlobalHoverMotion() {
  if (typeof document === 'undefined') return;

  if (!mediaListenerBound && typeof window !== 'undefined' && window.matchMedia) {
    mediaListenerBound = true;
    try {
      const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
      mq.addEventListener?.('change', () => {
        if (mq.matches) {
          syncGsapFlag(false);
          cleanupPageMotion(document.getElementById('page-root'));
        }
      });
    } catch {
      // ignore
    }
  }

  if (hoverBound) return;
  hoverBound = true;

  const findTiltTarget = (node) => {
    if (!node || typeof node.closest !== 'function') return null;
    const card = node.closest(TILT_CARD_SELECTOR);
    if (card && !isProtectedElement(card) && !isPinnedShowcase(card)) return card;
    return null;
  };

  const findBtnTarget = (node) => {
    if (!node || typeof node.closest !== 'function') return null;
    const mag = node.closest(MAGNETIC_BTN_SELECTOR);
    if (mag && !isDisabledControl(mag) && !isProtectedElement(mag)) {
      return { el: mag, magnetic: true };
    }
    const soft = node.closest(SOFT_LIFT_BTN_SELECTOR);
    if (soft && !isDisabledControl(soft) && !isProtectedElement(soft)) {
      return { el: soft, magnetic: false };
    }
    return null;
  };

  document.addEventListener(
    'pointermove',
    (e) => {
      if (e.pointerType && e.pointerType !== 'mouse') return;
      if (!canHover() || prefersReducedMotion()) return;
      const gsap = ensureGsapReady();
      if (!gsap) return;
      syncGsapFlag(true);

      // Primary / secondary button magnetic or soft lift
      const btnMatch = findBtnTarget(e.target);
      if (btnMatch) {
        if (activeTiltEl) resetTiltElement(activeTiltEl);
        if (activeBtnEl && activeBtnEl !== btnMatch.el) resetButtonElement(activeBtnEl);
        activeBtnEl = btnMatch.el;
        if (btnMatch.magnetic) {
          const r = btnMatch.el.getBoundingClientRect();
          const dx = Math.max(-1, Math.min(1, ((e.clientX - r.left) / Math.max(1, r.width) - 0.5) * 2));
          const dy = Math.max(-1, Math.min(1, ((e.clientY - r.top) / Math.max(1, r.height) - 0.5) * 2));
          gsap.to(btnMatch.el, {
            x: dx * 5.5,
            y: dy * 3.5,
            duration: 0.2,
            ease: 'power3.out'
          });
        } else {
          gsap.to(btnMatch.el, {
            y: -2,
            duration: 0.16,
            ease: 'power3.out'
          });
        }
        return;
      } else if (activeBtnEl) {
        resetButtonElement(activeBtnEl);
      }

      // Showcase / clickable card tactile 3D tilt + spotlight
      const card = findTiltTarget(e.target);
      if (card) {
        if (activeTiltEl && activeTiltEl !== card) resetTiltElement(activeTiltEl);
        activeTiltEl = card;
        const r = card.getBoundingClientRect();
        const px = (e.clientX - r.left) / Math.max(1, r.width);
        const py = (e.clientY - r.top) / Math.max(1, r.height);
        const dx = Math.max(-1, Math.min(1, (px - 0.5) * 2));
        const dy = Math.max(-1, Math.min(1, (py - 0.5) * 2));

        card.style.setProperty('--tilt-x', `${(px * 100).toFixed(1)}%`);
        card.style.setProperty('--tilt-y', `${(py * 100).toFixed(1)}%`);

        gsap.to(card, {
          rotationY: dx * 7,
          rotationX: -dy * 6,
          y: -5,
          transformPerspective: 850,
          duration: 0.24,
          ease: 'power3.out'
        });
      } else if (activeTiltEl) {
        resetTiltElement(activeTiltEl);
      }
    },
    { passive: true }
  );

  document.addEventListener(
    'pointerout',
    (e) => {
      if (activeBtnEl && (!e.relatedTarget || !activeBtnEl.contains(e.relatedTarget))) {
        resetButtonElement(activeBtnEl);
      }
      if (activeTiltEl && (!e.relatedTarget || !activeTiltEl.contains(e.relatedTarget))) {
        resetTiltElement(activeTiltEl);
      }
    },
    { passive: true }
  );

  window.addEventListener(
    'blur',
    () => {
      resetTiltElement();
      resetButtonElement();
    },
    { passive: true }
  );
}
