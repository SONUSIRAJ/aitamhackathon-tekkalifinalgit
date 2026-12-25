import { escapeHtml, icon } from '../utils/dom.js';
import { forceTopbarVisible } from '../utils/motion.js?v=22';

function getTimeOfDayGreeting(now = new Date()) {
  const hour = now.getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
}

/**
 * Returns calm intro metadata and the dynamic time-aware greeting / display name
 * for the Beating Heart intro stage without displaying stored BPM or glucose.
 */
export function getHeartIntroTelemetry(state) {
  const profile = state?.fullProfile || {};
  const rawUserName =
    state?.authUser?.name ||
    state?.authUser?.full_name ||
    profile.identity?.full_name ||
    (state?.role === 'clinician'
      ? (state?.clinicianUser?.name || state?.clinicianUser?.fullName)
      : (state?.patient?.name || state?.patient?.fullName)) ||
    '';
  const userName = String(rawUserName).replace(/\s*\(demo\)\s*$/i, '').trim() || 'there';

  return {
    bpm: 72,
    greeting: getTimeOfDayGreeting(),
    userName
  };
}

/**
 * Renders the luminous daylight Apple Health Liquid Glass "Beating Heart"
 * opening stage at the top of #/profile.
 */
export function renderHeartIntroStage(state) {
  const t = getHeartIntroTelemetry(state);

  return `
    <section
      class="heart-stage"
      id="heart-intro-stage"
      data-bpm="${escapeHtml(String(t.bpm))}"
      aria-label="Inochi Biometric Opening Stage">

      <!-- Quiet Brand Kicker -->
      <div class="hi-topbar-label">
        <span class="hi-live-dot" aria-hidden="true"></span>
        <span>Inochi</span>
        <span class="hi-tagline" aria-hidden="true">· Detect to Protect</span>
      </div>

      <!-- Center Pinned Beating Heart Rig (Glides Left on Scroll 0% -> 45%) -->
      <div class="hi-heart-rig" id="hi-heart-rig">
        <div class="hi-rings" aria-hidden="true">
          <!-- Outer Optical Glass Ring (Ring 3 — White Specular + Cool Blue Accent) -->
          <div class="hi-ring hi-ring--3" id="hi-ring-3">
            <svg class="hi-ring-svg" viewBox="0 0 200 200">
              <circle
                cx="100" cy="100" r="99"
                fill="none"
                stroke="rgba(255, 255, 255, 0.90)"
                stroke-width="1.4"
                stroke-linecap="round"
                stroke-dasharray="52 570" />
              <circle
                cx="100" cy="100" r="99"
                fill="none"
                stroke="rgba(0, 113, 227, 0.26)"
                stroke-width="1.15"
                stroke-linecap="round"
                stroke-dasharray="32 590"
                stroke-dashoffset="-310" />
            </svg>
          </div>

          <!-- Middle Optical Glass Ring (Ring 2 — Specular White + Delicate Ruby Glint) -->
          <div class="hi-ring hi-ring--2" id="hi-ring-2">
            <svg class="hi-ring-svg hi-arc-spin-slow" viewBox="0 0 200 200">
              <circle
                cx="100" cy="100" r="99"
                fill="none"
                stroke="rgba(255, 255, 255, 0.92)"
                stroke-width="1.5"
                stroke-linecap="round"
                stroke-dasharray="76 546" />
              <circle
                cx="100" cy="100" r="99"
                fill="none"
                stroke="rgba(225, 29, 72, 0.26)"
                stroke-width="1.1"
                stroke-linecap="round"
                stroke-dasharray="28 594"
                stroke-dashoffset="-290" />
            </svg>
          </div>

          <!-- Inner Optical Glass Ring (Ring 1 — Slate Hairline + Ruby Highlight) -->
          <div class="hi-ring hi-ring--1" id="hi-ring-1">
            <svg class="hi-ring-svg hi-arc-spin-rev" viewBox="0 0 200 200">
              <circle
                cx="100" cy="100" r="99"
                fill="none"
                stroke="rgba(225, 29, 72, 0.36)"
                stroke-width="1.4"
                stroke-linecap="round"
                stroke-dasharray="58 564" />
              <circle
                cx="100" cy="100" r="99"
                fill="none"
                stroke="rgba(255, 255, 255, 0.90)"
                stroke-width="1.25"
                stroke-linecap="round"
                stroke-dasharray="38 584"
                stroke-dashoffset="-320" />
            </svg>
          </div>
        </div>

        <!-- Sculpted Layered Anatomical-Style Vector Heart -->
        <div class="hi-heart-wrap" aria-hidden="true">
          <div class="hi-heart-halo" id="hi-heart-halo"></div>
          <div class="hi-heart-beat" id="hi-heart-beat">
            <svg class="hi-heart-svg" viewBox="0 0 240 240" fill="none">
              <defs>
                <radialGradient id="hiHeartCore" cx="42%" cy="42%" r="60%">
                  <stop offset="0%" stop-color="#FDA4AF" />
                  <stop offset="30%" stop-color="#FB7185" />
                  <stop offset="68%" stop-color="#E11D48" />
                  <stop offset="100%" stop-color="#BE123C" />
                </radialGradient>
                <linearGradient id="hiVesselGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stop-color="#FB7185" stop-opacity="0.95" />
                  <stop offset="100%" stop-color="#BE123C" stop-opacity="0.92" />
                </linearGradient>
                <linearGradient id="hiSheenGrad" x1="22%" y1="12%" x2="72%" y2="85%">
                  <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.58" />
                  <stop offset="38%" stop-color="#FECDD3" stop-opacity="0.22" />
                  <stop offset="100%" stop-color="#E11D48" stop-opacity="0" />
                </linearGradient>
                <radialGradient id="hiChamberGlow" cx="56%" cy="56%" r="38%">
                  <stop offset="0%" stop-color="#FFF1F2" stop-opacity="0.58" />
                  <stop offset="52%" stop-color="#FB7185" stop-opacity="0.18" />
                  <stop offset="100%" stop-color="#E11D48" stop-opacity="0" />
                </radialGradient>
              </defs>

              <!-- Superior Vena Cava & Aortic Arch (subtle anatomical silhouette) -->
              <path d="M98 76 C92 50, 96 34, 108 32 C116 30, 118 42, 118 66" fill="url(#hiVesselGrad)" opacity="0.88" />
              <path d="M116 74 C118 46, 134 26, 154 32 C170 37, 170 58, 162 78" fill="none" stroke="url(#hiVesselGrad)" stroke-width="15" stroke-linecap="round" opacity="0.9" />
              <path d="M132 34 L132 22 M146 31 L150 20 M160 40 L169 32" stroke="#FF6B86" stroke-width="6.5" stroke-linecap="round" opacity="0.72" />
              <!-- Pulmonary trunk hint -->
              <path d="M138 82 C152 68, 170 64, 184 70" stroke="#A61C3F" stroke-width="11" stroke-linecap="round" opacity="0.8" />

              <!-- Outer Anatomical Heart Body (slightly asymmetric apex pointing lower-left/right) -->
              <path
                d="M120 78
                   C104 60, 74 62, 62 84
                   C48 110, 56 144, 78 168
                   C96 188, 114 202, 132 212
                   C140 216, 149 211, 152 203
                   C160 184, 178 164, 188 140
                   C198 114, 192 84, 170 72
                   C152 62, 132 68, 120 78 Z"
                fill="url(#hiHeartCore)" />

              <!-- Sculpted Right/Left Ventricle Depth Overlay -->
              <path
                d="M120 82
                   C136 78, 162 80, 176 98
                   C188 116, 180 144, 166 168
                   C154 186, 146 200, 140 208
                   C130 186, 128 152, 118 124
                   C112 108, 112 92, 120 82 Z"
                fill="url(#hiChamberGlow)" />

              <!-- Coronary Artery Micro-Veins -->
              <path
                d="M124 88 C128 112, 134 134, 136 162 C137 176, 140 190, 142 202
                   M132 126 C146 130, 158 142, 166 154
                   M135 148 C122 154, 108 164, 96 176"
                stroke="#FFD1DA"
                stroke-opacity="0.34"
                stroke-width="1.6"
                stroke-linecap="round"
                fill="none" />

              <!-- Specular Rim Highlight -->
              <path
                d="M120 78
                   C104 60, 74 62, 62 84
                   C48 110, 56 144, 78 168
                   C96 188, 114 202, 132 212
                   C140 216, 149 211, 152 203
                   C160 184, 178 164, 188 140
                   C198 114, 192 84, 170 72
                   C152 62, 132 68, 120 78 Z"
                fill="url(#hiSheenGrad)"
                stroke="rgba(255, 255, 255, 0.58)"
                stroke-width="1.3" />
            </svg>
          </div>
        </div>

        <!-- Minimalist ECG Pulse Line -->
        <div class="hi-telemetry">
          <svg class="hi-ecg-svg" viewBox="0 0 240 38" aria-hidden="true">
            <defs>
              <linearGradient id="hiEcgGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" stop-color="#E11D48" stop-opacity="0.22" />
                <stop offset="48%" stop-color="#E11D48" stop-opacity="1" />
                <stop offset="78%" stop-color="#FB7185" stop-opacity="0.92" />
                <stop offset="100%" stop-color="#0071E3" stop-opacity="0.26" />
              </linearGradient>
            </defs>
            <path class="hi-ecg-trace-base" d="M0 22 H58 L70 22 L76 16 L84 22 H96 L104 28 L114 4 L126 34 L136 14 L144 22 H164 L174 17 L186 22 H240" />
            <path class="hi-ecg-trace-live" id="hi-ecg-live" d="M0 22 H58 L70 22 L76 16 L84 22 H96 L104 28 L114 4 L126 34 L136 14 L144 22 H164 L174 17 L186 22 H240" />
          </svg>
        </div>
      </div>

      <!-- Ultrahuman Circular Spotlight Personal Welcome Reveal (Scroll 35% -> 80%) -->
      <div class="hi-reveal-layer" id="hi-reveal-layer">
        <div class="hi-reveal-spacer" aria-hidden="true"></div>
        <div class="hi-reveal-card" id="hi-reveal-card">
          <p class="hi-reveal-greeting">${escapeHtml(t.greeting)}</p>
          <h2 class="hi-reveal-title">Welcome, ${escapeHtml(t.userName)}</h2>
          <p class="hi-reveal-sub">
            Hope you're feeling well today. Your health workspace is ready below.
          </p>
        </div>
      </div>

      <!-- Bottom HUD: Scroll Cue, Progress Line & Skip Button -->
      <div class="hi-hud-bottom">
        <span class="hi-scroll-cue" id="hi-scroll-cue">Scroll slowly to enter &darr;</span>
        <div class="hi-scroll-progress" aria-hidden="true">
          <div class="hi-scroll-progress__fill" id="hi-scroll-progress-fill"></div>
        </div>
        <button type="button" class="hi-skip-btn" id="hi-skip-btn">
          <span>Skip</span>
          ${icon('chevronDown', 'ui-ico', 14)}
        </button>
      </div>
    </section>
  `;
}

/**
 * Smoothly scrolls directly past the pinned Beating Heart stage to #mp-profile-content.
 */
export function scrollToProfileContent(instant = false) {
  forceTopbarVisible({ lockMs: instant ? 0 : 900 });
  const target = document.getElementById('mp-profile-content');
  if (!target) return;
  const topbar = document.getElementById('topbar');
  const offset = (topbar ? Math.round(topbar.getBoundingClientRect().bottom) : 76) + 18;
  const reduced =
    instant ||
    document.documentElement.getAttribute('data-reduced-motion') === 'true' ||
    window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const y = Math.max(0, Math.round(target.getBoundingClientRect().top + window.scrollY - offset));
  window.scrollTo({ top: y, behavior: reduced ? 'instant' : 'smooth' });
}

export function syncHeartIntroGreeting(root, state) {
  const stage = root?.querySelector('#heart-intro-stage');
  if (!stage) return false;
  const t = getHeartIntroTelemetry(state);
  const greetEl = stage.querySelector('.hi-reveal-greeting');
  const titleEl = stage.querySelector('.hi-reveal-title');
  if (greetEl) greetEl.textContent = t.greeting;
  if (titleEl) titleEl.textContent = `Welcome, ${t.userName}`;
  return true;
}

export function bindHeartIntroStage(root) {
  const skipBtn = root.querySelector('#hi-skip-btn');
  if (skipBtn && !skipBtn.dataset.hiBound) {
    skipBtn.dataset.hiBound = '1';
    skipBtn.addEventListener('click', () => {
      scrollToProfileContent(false);
    });
  }
}
